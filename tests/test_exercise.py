import runpy
import socket
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from rechneruebung_5 import client, protocol, shared
from rechneruebung_5 import sever as server

SERVER_PATH = SRC / "rechneruebung_5" / "sever.py"
LOCAL = "127.0.0.1"


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind((LOCAL, 0))
        return sock.getsockname()[1]


def start_server(port):
    original = shared.get_data

    def fake_get_data(role):
        data = original(role)
        data["My-IP"] = LOCAL
        data["Server-IP"] = LOCAL
        data["TCP Port"] = port
        data["UDP Port"] = port
        return data

    shared.get_data = fake_get_data
    thread = threading.Thread(
        target=runpy.run_path,
        args=(str(SERVER_PATH),),
        kwargs={"run_name": "__main__"},
        daemon=True,
    )
    thread.start()
    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            probe = socket.create_connection((LOCAL, port), timeout=0.2)
            probe.close()
            break
        except OSError:
            time.sleep(0.05)
    else:
        raise RuntimeError("server did not start")
    shared.get_data = original


class PeerListener:
    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((LOCAL, 0))
        self.sock.listen()
        self.port = self.sock.getsockname()[1]
        self.messages = []
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def _run(self):
        self.sock.settimeout(0.2)
        while not self.stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(2)
                try:
                    message = protocol.decode_packet(shared._recv_message(conn))
                except (OSError, ConnectionError, ValueError):
                    continue
                with self.lock:
                    self.messages.append(message)
                if message["msg_type"] == protocol.MSG_UPDATE_USER_LIST:
                    try:
                        shared.send_tcp(
                            conn,
                            protocol.build_update_user_list_ack(protocol.LIST_ACK_OK),
                        )
                    except OSError:
                        pass

    def clear(self):
        with self.lock:
            self.messages.clear()

    def wait_for(self, predicate, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                for message in self.messages:
                    if predicate(message):
                        return message
            time.sleep(0.02)
        return None

    def close(self):
        self.stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        self.thread.join(2)


def register_peer(server_port, nickname, peer_port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5)
    sock.connect((LOCAL, server_port))
    shared.send_tcp(
        sock, protocol.build_registration(nickname, peer_port, LOCAL)
    )
    response = protocol.decode_packet(shared._recv_message(sock))
    users = protocol.decode_packet(shared._recv_message(sock))
    shared.send_tcp(
        sock, protocol.build_initial_user_list_ack(protocol.LIST_ACK_OK)
    )
    return sock, response, users


class ProtocolTests(unittest.TestCase):
    def test_registration_roundtrip(self):
        frame = protocol.build_registration("alice", 5001, LOCAL)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_REGISTRATION)
        self.assertEqual(message["nickname"], "alice")
        self.assertEqual(message["udp_port"], 5001)
        self.assertEqual(message["ip_addr"], LOCAL)

    def test_registration_response_roundtrip(self):
        frame = protocol.build_registration_response(protocol.REG_FAILED_DUPLICATE_NAME)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_REGISTRATION_RESPONSE)
        self.assertEqual(message["code"], protocol.REG_FAILED_DUPLICATE_NAME)

    def test_deregistration_roundtrip(self):
        frame = protocol.build_deregistration("alice")
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_DEREGISTRATION)
        self.assertEqual(message["nickname"], "alice")

    def test_deregistration_response_roundtrip(self):
        frame = protocol.build_deregistration_response(protocol.DEREG_OK)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_DEREGISTRATION_RESPONSE)
        self.assertEqual(message["code"], protocol.DEREG_OK)

    def test_initial_user_list_roundtrip(self):
        users = [{"nickname": "alice", "udp_port": 5001, "ip_addr": LOCAL}]
        frame = protocol.build_initial_user_list(users)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_INITIAL_USER_LIST)
        self.assertEqual(message["user_count"], 1)
        self.assertEqual(message["users"], users)

    def test_initial_user_list_ack_roundtrip(self):
        frame = protocol.build_initial_user_list_ack(protocol.LIST_ACK_OK)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_INITIAL_USER_LIST_ACK)
        self.assertEqual(message["code"], protocol.LIST_ACK_OK)

    def test_update_user_list_roundtrip(self):
        added = [{"nickname": "bob", "udp_port": 5002, "ip_addr": LOCAL}]
        removed = [{"nickname": "carol", "udp_port": 5003, "ip_addr": LOCAL}]
        frame = protocol.build_update_user_list(added, removed)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_UPDATE_USER_LIST)
        self.assertEqual(message["added_users"], added)
        self.assertEqual(message["removed_users"], removed)

    def test_update_user_list_ack_roundtrip(self):
        frame = protocol.build_update_user_list_ack(protocol.LIST_ACK_OK)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_UPDATE_USER_LIST_ACK)
        self.assertEqual(message["code"], protocol.LIST_ACK_OK)

    def test_build_connection_roundtrip(self):
        frame = protocol.build_build_connection("alice", 6001)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_BUILD_CONNECTION)
        self.assertEqual(message["nickname"], "alice")
        self.assertEqual(message["tcp_port"], 6001)

    def test_ack_connection_roundtrip(self):
        frame = protocol.build_ack_connection(protocol.CONN_ACK_OK)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_ACK_CONNECTION)
        self.assertEqual(message["code"], protocol.CONN_ACK_OK)

    def test_message_roundtrip(self):
        frame = protocol.build_message("alice", "hello")
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_MESSAGE)
        self.assertEqual(message["nickname"], "alice")
        self.assertEqual(message["content"], "hello")

    def test_ack_message_roundtrip(self):
        frame = protocol.build_ack_message(protocol.MSG_ACK_OK)
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_ACK_MESSAGE)
        self.assertEqual(message["code"], protocol.MSG_ACK_OK)

    def test_broadcast_roundtrip(self):
        frame = protocol.build_broadcast("alice", "hi all")
        message = protocol.decode_packet(frame)
        self.assertEqual(message["msg_type"], protocol.MSG_BROADCAST)
        self.assertEqual(message["nickname"], "alice")
        self.assertEqual(message["content"], "hi all")

    def test_tcp_framing_reads_two_messages(self):
        first = protocol.build_message("alice", "one")
        second = protocol.build_message("bob", "two")
        left, right = socket.socketpair()
        try:
            shared.send_tcp(left, first)
            shared.send_tcp(left, second)
            self.assertEqual(shared._recv_message(right), first)
            self.assertEqual(shared._recv_message(right), second)
        finally:
            left.close()
            right.close()

    def test_unknown_message_type_is_rejected(self):
        frame = protocol.build_frame(99, b"")
        with self.assertRaises(ValueError):
            protocol.decode_packet(frame)


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.saved_users = list(client.Userlist)
        self.saved_connections = list(client.Conections)
        self.saved_nickname = client.Nickname
        client.Userlist.clear()
        client.Conections.clear()

    def tearDown(self):
        client.Userlist[:] = self.saved_users
        client.Conections[:] = self.saved_connections
        client.Nickname = self.saved_nickname

    def test_build_connection_sends_udp_notice(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.bind((LOCAL, 0))
            udp.settimeout(2)
            peer_port = udp.getsockname()[1]
            client.Nickname = "alice"
            client.Userlist.append(
                {"nickname": "bob", "udp_port": peer_port, "ip_addr": LOCAL}
            )
            original = shared.get_data
            shared.get_data = lambda role: {
                "Role": role,
                "My-IP": LOCAL,
                "Server-IP": LOCAL,
                "TCP Port": 6001,
                "UDP Port": 6001,
            }
            try:
                connection = client.buildConnection("bob")
                data, _ = udp.recvfrom(65535)
            finally:
                shared.get_data = original

        message = protocol.decode_packet(data)
        self.assertEqual(message["msg_type"], protocol.MSG_BUILD_CONNECTION)
        self.assertEqual(message["nickname"], "alice")
        self.assertEqual(message["tcp_port"], 6001)
        self.assertIsNotNone(connection)
        self.assertIn(connection, client.Conections)

    def test_message_sends_tcp_chat(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((LOCAL, 0))
            listener.listen()
            listener.settimeout(2)
            peer_port = listener.getsockname()[1]
            client.Userlist.append(
                {"nickname": "bob", "udp_port": peer_port, "ip_addr": LOCAL}
            )
            connection = client.Connection()
            connection.user = "bob"
            connection.TcpPort = peer_port
            client.Conections.append(connection)

            client.message("alice", "hello bob")

            peer, _ = listener.accept()
            with peer:
                peer.settimeout(2)
                message = protocol.decode_packet(shared._recv_message(peer))

        self.assertEqual(message["msg_type"], protocol.MSG_MESSAGE)
        self.assertEqual(message["nickname"], "alice")
        self.assertEqual(message["content"], "hello bob")

    def test_register_announces_nickname_udp_port_and_ip(self):
        port = free_port()
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((LOCAL, port))
        listener.listen()
        received = {}

        def fake_server():
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(2)
                try:
                    received["message"] = protocol.decode_packet(
                        shared._recv_message(conn)
                    )
                except (OSError, ConnectionError, ValueError):
                    return
                shared.send_tcp(
                    conn, protocol.build_registration_response(protocol.REG_OK)
                )

        thread = threading.Thread(target=fake_server, daemon=True)
        thread.start()
        original = shared.get_data
        shared.get_data = lambda role: {
            "Role": role,
            "My-IP": LOCAL,
            "Server-IP": LOCAL,
            "TCP Port": port,
            "UDP Port": port,
        }
        try:
            client.register("alice", 1)
        finally:
            shared.get_data = original
            thread.join(2)
            listener.close()

        message = received.get("message")
        self.assertIsNotNone(message)
        self.assertEqual(message["msg_type"], protocol.MSG_REGISTRATION)
        self.assertEqual(message["nickname"], "alice")
        self.assertEqual(message["udp_port"], port)
        self.assertEqual(message["ip_addr"], LOCAL)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        start_server(self.port)

    def test_registration_returns_ok_and_initial_list(self):
        peer = PeerListener()
        peer.start()
        sock = None
        try:
            sock, response, users = register_peer(self.port, "alice", peer.port)
            self.assertEqual(response["msg_type"], protocol.MSG_REGISTRATION_RESPONSE)
            self.assertEqual(response["code"], protocol.REG_OK)
            self.assertEqual(users["msg_type"], protocol.MSG_INITIAL_USER_LIST)
            self.assertIn(
                "alice", [user["nickname"] for user in users["users"]]
            )
        finally:
            if sock is not None:
                sock.close()
            peer.close()

    def test_duplicate_nickname_is_rejected(self):
        peer = PeerListener()
        peer.start()
        sock = None
        try:
            sock, _, _ = register_peer(self.port, "alice", peer.port)
            second = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            second.settimeout(5)
            second.connect((LOCAL, self.port))
            other_port = free_port()
            shared.send_tcp(
                second, protocol.build_registration("alice", other_port, LOCAL)
            )
            response = protocol.decode_packet(shared._recv_message(second))
            second.close()
            self.assertEqual(response["msg_type"], protocol.MSG_REGISTRATION_RESPONSE)
            self.assertEqual(
                response["code"], protocol.REG_FAILED_DUPLICATE_NAME
            )
        finally:
            if sock is not None:
                sock.close()
            peer.close()

    def test_join_is_sent_as_incremental_update(self):
        alice = PeerListener()
        bob = PeerListener()
        alice.start()
        bob.start()
        alice_sock = None
        bob_sock = None
        try:
            alice_sock, _, _ = register_peer(self.port, "alice", alice.port)
            alice.clear()
            bob_sock, _, _ = register_peer(self.port, "bob", bob.port)
            message = alice.wait_for(
                lambda m: m["msg_type"] == protocol.MSG_UPDATE_USER_LIST
                and any(user["nickname"] == "bob" for user in m["added_users"])
            )
            self.assertIsNotNone(message)
        finally:
            if alice_sock is not None:
                alice_sock.close()
            if bob_sock is not None:
                bob_sock.close()
            alice.close()
            bob.close()

    def test_broadcast_is_forwarded_to_peers(self):
        peer = PeerListener()
        peer.start()
        sock = None
        try:
            sock, _, _ = register_peer(self.port, "alice", peer.port)
            peer.clear()
            shared.send_tcp(sock, protocol.build_broadcast("alice", "hello all"))
            message = peer.wait_for(
                lambda m: m["msg_type"] == protocol.MSG_BROADCAST
            )
            self.assertIsNotNone(message)
            self.assertEqual(message["nickname"], "alice")
            self.assertEqual(message["content"], "hello all")
        finally:
            if sock is not None:
                sock.close()
            peer.close()

    def test_deregistration_returns_ok(self):
        peer = PeerListener()
        peer.start()
        sock = None
        try:
            sock, _, _ = register_peer(self.port, "alice", peer.port)
            shared.send_tcp(sock, protocol.build_deregistration("alice"))
            response = protocol.decode_packet(shared._recv_message(sock))
            self.assertEqual(
                response["msg_type"], protocol.MSG_DEREGISTRATION_RESPONSE
            )
            self.assertEqual(response["code"], protocol.DEREG_OK)
        finally:
            if sock is not None:
                sock.close()
            peer.close()


if __name__ == "__main__":
    unittest.main()
