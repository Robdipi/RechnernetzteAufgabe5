import socket

from rechneruebung_5 import protocol

RESEND_ATTEMPTS = 3

def get_data(role):
    data = {
        "Role": role,
        "My-IP": "127.0.0.1",
        "Server-IP": "127.0.0.1",
        "TCP Port": 8000,
        "UDP Port": 8001,

    }
    if role == "server":
        data["My-IP"] = data["Server-IP"]
    return data



def send_tcp(sock: socket.socket, message: bytes) -> None:
    sock.sendall(message)


def send_udp(sock: socket.socket, message: bytes, address: tuple[str, int]) -> None:
    sock.sendto(message, address)

def _recv_exactly(sock: socket.socket, count: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < count:
        chunk = sock.recv(count - len(chunks))
        if not chunk:
            raise ConnectionError("server closed the connection")
        chunks.extend(chunk)
    return bytes(chunks)


def _recv_message(sock: socket.socket) -> bytes:
    header = _recv_exactly(sock, protocol.HEADER.size)
    _, length = protocol.HEADER.unpack(header)
    payload = _recv_exactly(sock, length)
    return header + payload