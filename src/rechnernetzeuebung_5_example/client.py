"""
client.py
=========

Interactive chat peer ("client").

How a peer works
----------------
* It opens a **UDP socket** that other peers use to ask it for a chat.
* It opens a **TCP listening socket** that other peers connect to.
* It connects to the **server over TCP** and registers with
  (nickname, IP, UDP port).

Starting a chat with another peer
---------------------------------
1. The *initiator* sends a UDP ``SESSION_REQUEST`` containing its own open TCP
   port to the partner's UDP port.
2. The *partner* (the receiver of the request) opens the TCP connection back to
   the initiator's IP + TCP port (the assignment requires this direction).
3. Both sides exchange ``HELLO`` on the new TCP connection to identify
   themselves, then chat with ``CHAT`` messages.

Threads
-------
* main thread        : reads commands from the user
* server reader      : receives USER_LIST / USER_JOINED / USER_LEFT / BROADCAST
* UDP receiver       : receives SESSION_REQUEST from other peers
* TCP accept loop    : accepts incoming chat connections
* per-chat reader    : reads CHAT messages of one chat session

Run it with::

    python -m rechnernetzeuebung_5_example.client --server 127.0.0.1 --port 5000 --nick alice
"""

from __future__ import annotations

import argparse
import socket
import threading
import time

from . import protocol as p

# How long we wait for a partner to connect back before giving up on a session.
SESSION_TIMEOUT_SECONDS = 10.0


class ChatSession:
    """A direct TCP chat connection to exactly one other peer."""

    def __init__(self, nickname: str) -> None:
        self.nickname = nickname
        self.sock: socket.socket | None = None
        self.connected = threading.Event()      # set once the TCP link is up
        self.send_lock = threading.Lock()       # one writer at a time
        # Messages typed before the connection was ready.  They are flushed as
        # soon as the connection is established.
        self.pending_texts: list[str] = []

    def attach(self, sock: socket.socket) -> None:
        """Attach the freshly established TCP socket and flush queued texts."""
        with self.send_lock:
            self.sock = sock
            queued = self.pending_texts
            self.pending_texts = []
            self.connected.set()
        for text in queued:
            self.send_chat(text)

    def send_chat(self, text: str) -> None:
        """Send a chat message, or queue it if the connection is not up yet."""
        with self.send_lock:
            if self.sock is None:
                self.pending_texts.append(text)
                return
            p.send_tcp(self.sock, p.make(p.CHAT, text=text))


class ChatClient:
    """The interactive peer."""

    def __init__(
        self,
        nickname: str,
        server_host: str,
        server_port: int,
        advertise_ip: str | None = None,
        udp_port: int = 0,
        tcp_port: int = 0,
    ) -> None:
        self.nickname = nickname
        self.server_host = server_host
        self.server_port = server_port
        self.advertise_ip = advertise_ip
        self.requested_udp_port = udp_port
        self.requested_tcp_port = tcp_port

        self.server_sock: socket.socket | None = None
        self.server_send_lock = threading.Lock()

        self.udp_sock: socket.socket | None = None
        self.tcp_listener: socket.socket | None = None
        self.udp_port = 0   # actual port, filled in during start()
        self.tcp_port = 0   # actual port, filled in during start()

        # nickname -> {"ip": ..., "udp_port": ...} for all other users
        self.users: dict[str, dict] = {}
        # nickname -> ChatSession
        self.sessions: dict[str, ChatSession] = {}
        # Protects self.users and self.sessions.
        self.lock = threading.Lock()

        self.running = True

    # ==================================================================
    # Startup
    # ==================================================================

    def start(self) -> None:
        if not self._start_udp():
            return
        if not self._start_tcp_listener():
            return
        if not self._connect_and_register():
            return

        # Server messages are handled in the background.
        threading.Thread(target=self._server_loop, daemon=True).start()

        # The user interaction runs in the main thread.
        self._command_loop()

    def _start_udp(self) -> bool:
        """Bind the UDP socket used for peer signalling."""
        self.udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.udp_sock.bind(("0.0.0.0", self.requested_udp_port))
        except OSError as exc:
            print(f"[client] could not bind UDP socket: {exc}")
            return False
        # Port 0 in the request means "any free port"; read back the real one.
        self.udp_port = self.udp_sock.getsockname()[1]
        threading.Thread(target=self._udp_loop, daemon=True).start()
        return True

    def _start_tcp_listener(self) -> bool:
        """Bind the TCP socket that incoming chat partners connect to."""
        self.tcp_listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.tcp_listener.bind(("0.0.0.0", self.requested_tcp_port))
            self.tcp_listener.listen()
        except OSError as exc:
            print(f"[client] could not bind TCP listener: {exc}")
            return False
        self.tcp_port = self.tcp_listener.getsockname()[1]
        threading.Thread(target=self._accept_loop, daemon=True).start()
        return True

    def _connect_and_register(self) -> bool:
        """Connect to the server and send REGISTER.  Wait for the answer."""
        try:
            self.server_sock = socket.create_connection(
                (self.server_host, self.server_port)
            )
        except OSError as exc:
            print(f"[client] could not connect to server: {exc}")
            return False

        register = p.make(p.REGISTER, nickname=self.nickname, udp_port=self.udp_port)
        # Only send an explicit IP if the user requested one; otherwise the
        # server uses the IP it sees on the TCP connection.
        if self.advertise_ip:
            register["ip"] = self.advertise_ip

        try:
            self._send_server(register)
            answer = p.recv_tcp(self.server_sock)
        except (p.ProtocolError, OSError) as exc:
            print(f"[client] registration failed: {exc}")
            return False

        if answer is None:
            print("[client] server closed the connection during registration")
            return False
        if answer.get("type") == p.REGISTER_ERROR:
            print(f"[client] registration rejected: {answer.get('reason')}")
            return False
        if answer.get("type") != p.REGISTER_OK:
            print(f"[client] unexpected answer to REGISTER: {answer.get('type')}")
            return False

        print(
            f"[client] registered as '{self.nickname}' "
            f"(TCP {self.tcp_port}, UDP {self.udp_port})"
        )
        return True

    # ==================================================================
    # Server connection (TCP)
    # ==================================================================

    def _send_server(self, message: dict) -> None:
        """Send a message to the server (thread-safe)."""
        assert self.server_sock is not None
        with self.server_send_lock:
            p.send_tcp(self.server_sock, message)

    def _server_loop(self) -> None:
        """Handle messages from the server until the connection ends."""
        assert self.server_sock is not None
        try:
            while self.running:
                message = p.recv_tcp(self.server_sock)
                if message is None:
                    break
                self._handle_server_message(message)
        except (p.ProtocolError, OSError) as exc:
            print(f"\n[client] server connection problem: {exc}")
        finally:
            if self.running:
                print("\n[client] disconnected from server")
                self.running = False

    def _handle_server_message(self, message: dict) -> None:
        message_type = message.get("type")

        if message_type == p.USER_LIST:
            users = message.get("users", [])
            with self.lock:
                self.users = {
                    user["nickname"]: user
                    for user in users
                    if isinstance(user, dict) and user.get("nickname") != self.nickname
                }
                names = sorted(self.users)
            print(f"\n[client] user list received ({len(names)}): {', '.join(names) or '-'}")

        elif message_type == p.USER_JOINED:
            user = message.get("user", {})
            nickname = user.get("nickname")
            if not isinstance(nickname, str) or nickname == self.nickname:
                return
            with self.lock:
                self.users[nickname] = user
            print(f"\n[client] '{nickname}' joined ({user.get('ip')})")

        elif message_type == p.USER_LEFT:
            nickname = message.get("nickname")
            if not isinstance(nickname, str):
                return
            with self.lock:
                self.users.pop(nickname, None)
                session = self.sessions.pop(nickname, None)
            if session is not None:
                self._close_session(session)
            print(f"\n[client] '{nickname}' left")

        elif message_type == p.BROADCAST:
            sender = message.get("from", "?")
            text = message.get("text", "")
            print(f"\n[broadcast] {sender}: {text}")

        elif message_type == p.ERROR:
            print(f"\n[client] server error: {message.get('reason')}")

        else:
            print(f"\n[client] ignoring unexpected server message: {message_type}")

    # ==================================================================
    # Peer signalling (UDP)
    # ==================================================================

    def _udp_loop(self) -> None:
        """Receive SESSION_REQUEST messages from other peers."""
        assert self.udp_sock is not None
        while self.running:
            try:
                message, address = p.recv_udp(self.udp_sock)
            except OSError:
                break  # socket closed during shutdown
            except p.ProtocolError as exc:
                print(f"\n[client] ignoring invalid UDP packet: {exc}")
                continue

            if message.get("type") == p.SESSION_REQUEST:
                self._handle_session_request(message, address)
            else:
                print(f"\n[client] ignoring unexpected UDP message: {message.get('type')}")

    def _handle_session_request(self, message: dict, address: tuple[str, int]) -> None:
        """React to "please connect to me" by opening the TCP connection back."""
        initiator = message.get("nickname")
        initiator_tcp_port = message.get("tcp_port")
        initiator_ip = address[0]  # use the real sender IP, not a claimed one

        if not p.valid_nickname(initiator) or not p.valid_port(initiator_tcp_port):
            print("\n[client] ignoring malformed SESSION_REQUEST")
            return
        if initiator == self.nickname:
            return

        with self.lock:
            existing = self.sessions.get(initiator)
            already_connected = existing is not None and existing.connected.is_set()
            we_also_asked = existing is not None and not existing.connected.is_set()

        if already_connected:
            # We already have a chat with this peer; ignore the duplicate request.
            return

        # Simultaneous initiation: both peers asked each other at the same time.
        # Tie-break by nickname so that exactly one connection is established:
        # the lexicographically smaller nickname stays the initiator (keeps
        # waiting for the partner to connect), the larger one connects.
        if we_also_asked and self.nickname < initiator:
            return

        # Otherwise we are the "target": connect to the initiator over TCP.
        threading.Thread(
            target=self._connect_to_peer,
            args=(initiator, initiator_ip, initiator_tcp_port),
            daemon=True,
        ).start()

    def _connect_to_peer(self, peer: str, ip: str, port: int) -> None:
        """Open the TCP connection to the initiator (we are the target)."""
        try:
            sock = socket.create_connection((ip, port), timeout=SESSION_TIMEOUT_SECONDS)
            sock.settimeout(None)
        except OSError as exc:
            print(f"\n[client] could not connect back to {peer} ({ip}:{port}): {exc}")
            return
        self._run_chat_connection(sock, expected_peer=peer)

    # ==================================================================
    # Chat connection (TCP): handshake + reading
    # ==================================================================

    def _accept_loop(self) -> None:
        """Accept incoming chat connections (we are the initiator side)."""
        assert self.tcp_listener is not None
        while self.running:
            try:
                sock, address = self.tcp_listener.accept()
            except OSError:
                break
            sock.settimeout(None)
            # The partner will send HELLO so we learn who it is.
            threading.Thread(
                target=self._run_chat_connection,
                args=(sock, None),
                daemon=True,
            ).start()

    def _run_chat_connection(
        self, sock: socket.socket, expected_peer: str | None
    ) -> None:
        """Perform the HELLO handshake and then read chat messages.

        Used both for outgoing connections (expected_peer known) and incoming
        connections (expected_peer is None, learned from HELLO).
        """
        peer = expected_peer
        try:
            # Both sides send their nickname immediately.
            p.send_tcp(sock, p.make(p.HELLO, nickname=self.nickname))
            hello = p.recv_tcp(sock)
            if hello is None or hello.get("type") != p.HELLO:
                print("\n[chat] handshake failed (no HELLO)")
                sock.close()
                return

            peer = hello.get("nickname")
            if not p.valid_nickname(peer):
                print("\n[chat] handshake without a valid nickname")
                sock.close()
                return
            if expected_peer is not None and peer != expected_peer:
                print(f"\n[chat] unexpected peer '{peer}' (expected '{expected_peer}')")
                sock.close()
                return

            # Find (or create) the session for this peer and attach the socket.
            with self.lock:
                session = self.sessions.get(peer)
                if session is not None and session.connected.is_set():
                    # We somehow got a second connection; keep the first one.
                    print(f"\n[chat] ignoring duplicate connection from {peer}")
                    sock.close()
                    return
                if session is None:
                    session = ChatSession(peer)
                    self.sessions[peer] = session

            session.attach(sock)
            print(f"\n[chat] session with '{peer}' established")

            self._chat_reader(sock, peer, session)

        except (p.ProtocolError, OSError) as exc:
            print(f"\n[chat] connection with '{peer or '?'}' failed: {exc}")
        finally:
            self._remove_session_socket(peer, sock)
            try:
                sock.close()
            except OSError:
                pass

    def _chat_reader(self, sock: socket.socket, peer: str, session: ChatSession) -> None:
        """Read CHAT messages on an established chat connection."""
        while self.running:
            message = p.recv_tcp(sock)
            if message is None:
                break  # peer closed the connection

            message_type = message.get("type")
            if message_type == p.CHAT:
                text = message.get("text")
                if isinstance(text, str):
                    print(f"\n[{peer}] {text}")
                else:
                    print(f"\n[chat] ignoring CHAT without text from {peer}")
            elif message_type == p.CLOSE:
                break
            else:
                print(f"\n[chat] ignoring unexpected message from {peer}: {message_type}")

        print(f"\n[chat] session with '{peer}' closed")

    def _remove_session_socket(self, peer: str | None, sock: socket.socket) -> None:
        """Remove a session from the table if it still uses this socket."""
        if peer is None:
            return
        with self.lock:
            session = self.sessions.get(peer)
            if session is not None and session.sock is sock:
                del self.sessions[peer]
                session.connected.clear()
                session.sock = None

    # ==================================================================
    # Sending chats (initiated by the user)
    # ==================================================================

    def send_to_peer(self, nickname: str, text: str) -> None:
        """Send a chat message, starting a new session if necessary."""
        target_address: tuple[str, int] | None = None

        with self.lock:
            session = self.sessions.get(nickname)

            if session is None:
                # No session yet: look up the partner and start one.
                user = self.users.get(nickname)
                if user is None:
                    print(f"[client] unknown user '{nickname}' (see /users)")
                    return
                session = ChatSession(nickname)
                session.pending_texts.append(text)
                self.sessions[nickname] = session
                target_address = (user["ip"], user["udp_port"])

            elif not session.connected.is_set():
                # Session is still being established: queue the message.
                session.pending_texts.append(text)
                print(f"[client] connecting to '{nickname}', message queued")
                return

        if target_address is not None:
            # Brand-new session: ask the partner to connect back to us via UDP.
            self._send_session_request(nickname, target_address[0], target_address[1])
            self._start_pending_timeout(nickname)
        else:
            # Session already connected: send straight away.
            try:
                session.send_chat(text)
                print(f"[you -> {nickname}] {text}")
            except OSError as exc:
                print(f"[client] could not send to '{nickname}': {exc}")

    def _send_session_request(self, peer: str, ip: str, udp_port: int) -> None:
        """Tell a peer our TCP port so it can connect to us."""
        assert self.udp_sock is not None
        request = p.make(p.SESSION_REQUEST, nickname=self.nickname, tcp_port=self.tcp_port)
        try:
            p.send_udp(self.udp_sock, request, (ip, udp_port))
            print(f"[client] asking '{peer}' to connect to us (UDP {ip}:{udp_port})")
        except OSError as exc:
            print(f"[client] failed to send session request to '{peer}': {exc}")

    def _start_pending_timeout(self, peer: str) -> None:
        """Give up on a session if the partner never connects back (UDP loss)."""

        def check() -> None:
            time.sleep(SESSION_TIMEOUT_SECONDS)
            with self.lock:
                session = self.sessions.get(peer)
                if session is not None and not session.connected.is_set():
                    del self.sessions[peer]
                    print(f"\n[client] session with '{peer}' timed out")

        threading.Thread(target=check, daemon=True).start()

    # ==================================================================
    # User commands
    # ==================================================================

    def _command_loop(self) -> None:
        self._print_help()
        while self.running:
            try:
                line = input()
            except (EOFError, KeyboardInterrupt):
                break
            if not line.strip():
                continue
            self._handle_command(line.strip())
        self.quit()

    def _handle_command(self, line: str) -> None:
        if line in ("/quit", "/exit"):
            self.running = False

        elif line == "/help":
            self._print_help()

        elif line == "/users":
            with self.lock:
                users = dict(self.users)
            if not users:
                print("[client] no other users online")
            else:
                for nickname, info in sorted(users.items()):
                    print(f"  {nickname:20} {info.get('ip')}:{info.get('udp_port')}")

        elif line.startswith("/msg "):
            parts = line.split(" ", 2)
            if len(parts) < 3:
                print("usage: /msg <nickname> <text>")
            else:
                self.send_to_peer(parts[1], parts[2])

        elif line.startswith("/all ") or line.startswith("/broadcast "):
            text = line.split(" ", 1)[1]
            try:
                self._send_server(p.make(p.BROADCAST, text=text))
                print(f"[you -> all] {text}")
            except OSError as exc:
                print(f"[client] could not send broadcast: {exc}")

        else:
            print("[client] unknown command, type /help")

    @staticmethod
    def _print_help() -> None:
        print(
            "\nCommands:\n"
            "  /users                     list online users\n"
            "  /msg <nickname> <text>     send a private chat message\n"
            "  /all <text>                broadcast to everyone\n"
            "  /help                      show this help\n"
            "  /quit                      leave the chat\n"
        )

    # ==================================================================
    # Shutdown
    # ==================================================================

    def _close_session(self, session: ChatSession) -> None:
        """Politely close one chat session."""
        sock = session.sock
        if sock is not None:
            try:
                p.send_tcp(sock, p.make(p.CLOSE))
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        session.connected.clear()
        session.sock = None

    def quit(self) -> None:
        """Deregister from the server and close everything."""
        self.running = False

        with self.lock:
            sessions = list(self.sessions.values())
            self.sessions.clear()

        for session in sessions:
            self._close_session(session)

        if self.server_sock is not None:
            try:
                self._send_server(p.make(p.DEREGISTER))
            except OSError:
                pass
            try:
                self.server_sock.close()
            except OSError:
                pass

        for sock in (self.udp_sock, self.tcp_listener):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

        print("[client] goodbye")


def main() -> None:
    parser = argparse.ArgumentParser(description="Peer-to-peer chat client")
    parser.add_argument("--nick", required=True, help="your nickname")
    parser.add_argument("--server", default="127.0.0.1", help="server host")
    parser.add_argument("--port", type=int, default=5000, help="server TCP port")
    parser.add_argument(
        "--advertise-ip",
        default=None,
        help="IP other peers should use (default: the IP the server sees)",
    )
    parser.add_argument("--udp-port", type=int, default=0, help="local UDP port (0 = any)")
    parser.add_argument("--tcp-port", type=int, default=0, help="local TCP port (0 = any)")
    args = parser.parse_args()

    client = ChatClient(
        nickname=args.nick,
        server_host=args.server,
        server_port=args.port,
        advertise_ip=args.advertise_ip,
        udp_port=args.udp_port,
        tcp_port=args.tcp_port,
    )
    client.start()


if __name__ == "__main__":
    main()
