"""
server.py
=========

The central chat server.

Responsibilities
----------------
* Accept TCP connections from clients.
* Keep a registry of registered users (nickname, IP, UDP port).
* On registration: send the newcomer the full user list.
* On join / leave: tell the *other* clients about the change (only the delta,
  as required by the assignment -- not the whole list again).
* Forward broadcast messages to every registered client.

Run it with::

    python -m rechnernetzeuebung_5_example.server --host 0.0.0.0 --port 5000

The server speaks the length-prefixed JSON protocol defined in protocol.py.
"""

from __future__ import annotations

import argparse
import socket
import threading

from . import protocol as p


class ClientConnection:
    """Everything the server knows about one connected client.

    Each client has exactly one TCP connection to the server.  The server may
    also send messages to this client from different threads (e.g. a broadcast
    triggered by another client), so we keep a per-client send lock to make sure
    two threads never interleave bytes of two messages on the same socket.
    """

    def __init__(self, sock: socket.socket, address: tuple[str, int]) -> None:
        self.sock = sock
        self.address = address
        self.nickname: str | None = None
        self.ip: str | None = None          # IP other peers should connect to
        self.udp_port: int | None = None     # UDP port for signalling
        self.send_lock = threading.Lock()

    def send(self, message: dict) -> None:
        """Send a message to this client (thread-safe)."""
        with self.send_lock:
            p.send_tcp(self.sock, message)

    def public_info(self) -> dict:
        """The part of our state that is shared with other clients."""
        return {
            "nickname": self.nickname,
            "ip": self.ip,
            "udp_port": self.udp_port,
        }


class ChatServer:
    """The chat server itself."""

    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = port

        # nickname -> ClientConnection for all currently registered users.
        self.clients: dict[str, ClientConnection] = {}
        # Guards self.clients, since many client threads access it at once.
        self.lock = threading.Lock()

    # ------------------------------------------------------------------
    # Startup / accept loop
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Bind the listening socket and accept clients forever."""
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Allows us to restart the server quickly without "address in use".
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((self.host, self.port))
        listener.listen()
        print(f"[server] listening on {self.host}:{self.port}")

        try:
            while True:
                client_sock, address = listener.accept()
                print(f"[server] new TCP connection from {address[0]}:{address[1]}")
                # One thread per client -> slow clients cannot block others.
                thread = threading.Thread(
                    target=self.handle_client,
                    args=(client_sock, address),
                    daemon=True,
                )
                thread.start()
        except KeyboardInterrupt:
            print("\n[server] shutting down")
        finally:
            listener.close()

    # ------------------------------------------------------------------
    # One client
    # ------------------------------------------------------------------

    def handle_client(self, sock: socket.socket, address: tuple[str, int]) -> None:
        """Registration phase, then the steady-state message loop."""
        conn = ClientConnection(sock, address)
        try:
            if not self._handle_registration(conn):
                return  # registration failed; nothing more to do

            self._message_loop(conn)

        except p.ProtocolError as exc:
            print(f"[server] protocol error from {conn.nickname or address[0]}: {exc}")
        except OSError as exc:
            print(f"[server] connection error for {conn.nickname or address[0]}: {exc}")
        finally:
            # Always clean up, whether we left normally or through an error.
            self._remove_client(conn)
            try:
                sock.close()
            except OSError:
                pass

    def _handle_registration(self, conn: ClientConnection) -> bool:
        """Process the first message.  Return True if the client is registered."""
        message = p.recv_tcp(conn.sock)
        if message is None:
            return False  # client disconnected before registering

        if message.get("type") != p.REGISTER:
            conn.send(p.make(p.ERROR, reason="expected REGISTER as first message"))
            return False

        nickname = message.get("nickname")
        udp_port = message.get("udp_port")
        # The client MAY report its own IP (useful behind NAT/VPN).  If it does
        # not, we use the source address of the TCP connection.
        advertised_ip = message.get("ip") or conn.address[0]

        # --- validate input before touching shared state ---
        if not p.valid_nickname(nickname):
            conn.send(p.make(p.REGISTER_ERROR, reason="invalid nickname"))
            return False
        if not p.valid_port(udp_port):
            conn.send(p.make(p.REGISTER_ERROR, reason="invalid udp_port"))
            return False

        conn.nickname = nickname
        conn.ip = advertised_ip
        conn.udp_port = udp_port

        # --- atomically check uniqueness and insert into the registry ---
        with self.lock:
            if nickname in self.clients:
                names_taken = True
                existing_users: list[dict] = []
            else:
                names_taken = False
                # Snapshot of everybody else, for the initial user list.
                existing_users = [c.public_info() for c in self.clients.values()]
                self.clients[nickname] = conn

        if names_taken:
            conn.send(p.make(p.REGISTER_ERROR, reason="nickname already taken"))
            return False

        print(f"[server] registered {nickname} ({advertised_ip}, udp {udp_port})")

        # --- tell the new client it is in, and give it the full user list ---
        conn.send(p.make(p.REGISTER_OK))
        conn.send(p.make(p.USER_LIST, users=existing_users))

        # --- tell everybody else that a new user arrived (delta only) ---
        self._notify_others(
            exclude=nickname,
            message=p.make(p.USER_JOINED, user=conn.public_info()),
        )
        return True

    def _message_loop(self, conn: ClientConnection) -> None:
        """Handle messages from a registered client until it leaves or fails."""
        while True:
            message = p.recv_tcp(conn.sock)
            if message is None:
                return  # clean disconnect

            message_type = message.get("type")

            if message_type == p.BROADCAST:
                text = message.get("text")
                if not isinstance(text, str):
                    conn.send(p.make(p.ERROR, reason="BROADCAST without text"))
                    continue
                self._handle_broadcast(conn, text)

            elif message_type == p.DEREGISTER:
                print(f"[server] {conn.nickname} deregistered")
                return

            else:
                # Unexpected message in the steady state: report it but do not
                # kill the connection (the client may recover).
                conn.send(
                    p.make(p.ERROR, reason=f"unexpected message type: {message_type}")
                )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _safe_send(self, conn: ClientConnection, message: dict) -> None:
        """Send, but never let one broken client crash a broadcast."""
        try:
            conn.send(message)
        except OSError:
            # The client is probably gone; the reader thread will clean it up.
            pass

    def _notify_others(self, exclude: str, message: dict) -> None:
        """Send `message` to every registered client except `exclude`."""
        with self.lock:
            targets = [c for name, c in self.clients.items() if name != exclude]
        for conn in targets:
            self._safe_send(conn, message)

    def _handle_broadcast(self, sender: ClientConnection, text: str) -> None:
        """Forward a broadcast to every registered client (including sender)."""
        forwarded = p.make(p.BROADCAST, **{"from": sender.nickname, "text": text})
        with self.lock:
            targets = list(self.clients.values())
        for conn in targets:
            self._safe_send(conn, forwarded)

    def _remove_client(self, conn: ClientConnection) -> None:
        """Remove a client from the registry and notify the others."""
        removed = False
        with self.lock:
            # Only remove if this connection is still the registered one for
            # that nickname (protects against races with a re-registration).
            if conn.nickname is not None and self.clients.get(conn.nickname) is conn:
                del self.clients[conn.nickname]
                removed = True

        if removed:
            print(f"[server] {conn.nickname} left")
            self._notify_others(
                exclude=conn.nickname,
                message=p.make(p.USER_LEFT, nickname=conn.nickname),
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Server-based peer-to-peer chat server")
    parser.add_argument("--host", default="0.0.0.0", help="interface to bind (default: all)")
    parser.add_argument("--port", type=int, default=5000, help="TCP port for clients")
    args = parser.parse_args()

    ChatServer(args.host, args.port).start()


if __name__ == "__main__":
    main()
