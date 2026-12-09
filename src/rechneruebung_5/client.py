import socket
import threading

from rechneruebung_5 import shared, protocol
from rechneruebung_5.UI import Uidata




Userlist = []
Conections = []
Nickname = None

class Connection:
    user = None
    TcpPort = None



def message(nickname, content):
    packet = protocol.build_message(nickname, content)
    for connection in Conections:
        peer = next((u for u in Userlist if u["nickname"] == connection.user), None)
        if peer is None:
            print(f"no known address for {connection.user}")
            continue
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.connect((peer["ip_addr"], connection.TcpPort))
            shared.send_tcp(sock, packet)
        except OSError as exc:
            print(f"could not message {connection.user}: {exc}")
        finally:
            sock.close()

def buildConnection(nickname):
    peer = next((u for u in Userlist if u["nickname"] == nickname), None)
    if peer is None:
        print(f"no known address for {nickname}")
        return None

    data = shared.get_data("client")
    packet = protocol.build_build_connection(Nickname, data["UDP Port"])

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        shared.send_udp(sock, packet, (peer["ip_addr"], peer["udp_port"]))
    except OSError as exc:
        print(f"could not build connection to {nickname}: {exc}")
        return None
    finally:
        sock.close()

    connection = Connection()
    connection.user = nickname
    connection.TcpPort = peer["udp_port"]
    Conections.append(connection)
    return connection

def register(nickname: str, attempt: int) -> None:
    global Nickname
    Nickname = nickname
    print(f"registering as {nickname}")
    data = shared.get_data("client")
    server_address = (data["Server-IP"], data["TCP Port"])

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect(server_address)

    registration = protocol.build_registration(nickname, data["UDP Port"], data["My-IP"])
    shared.send_tcp(sock, registration)

    reply = shared._recv_message(sock)
    result = protocol.decode_packet(reply)
    print(result)
    sock.close()
    if(result != protocol.REG_OK):
        print("Registration failed")
        if(attempt >= shared.RESEND_ATTEMPTS):
            register(nickname, attempt+1)
    print("registered successfully")

def deregister(nickname: str, attempt: int = 1) -> None:
    global Nickname
    print(f"deregistering as {nickname}")
    data = shared.get_data("client")
    server_address = (data["Server-IP"], data["TCP Port"])

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect(server_address)

    deregistration = protocol.build_deregistration(nickname)
    shared.send_tcp(sock, deregistration)

    reply = shared._recv_message(sock)
    result = protocol.decode_packet(reply)
    print(result)
    sock.close()
    if(result["code"] != protocol.DEREG_OK):
        print("Deregistration failed")
        if(attempt < shared.RESEND_ATTEMPTS):
            deregister(nickname, attempt+1)
    else:
        if Nickname == nickname:
            Nickname = None
        print("deregistered successfully")

def _listen_udp():
    data = shared.get_data("client")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("", data["UDP Port"]))
    while True:
        try:
            raw, address = sock.recvfrom(65535)
        except OSError:
            break
        try:
            packet = protocol.decode_packet(raw)
        except ValueError:
            print(f"UDP from {address}: {raw!r}")
        else:
            print(f"UDP from {address}: {packet}")
            msg_type = packet["msg_type"]
            if msg_type == protocol.MSG_BUILD_CONNECTION:
                connection = Connection()
                connection.user = packet["nickname"]
                connection.TcpPort = packet["tcp_port"]
                Conections.append(connection)
                threading.Thread(
                    target=_connect_peer,
                    args=(address[0], connection.TcpPort),
                    daemon=True,
                ).start()




def _connect_peer(ip, port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((ip, port))
    except OSError as exc:
        print(f"could not connect to {ip}:{port}: {exc}")
        sock.close()
        return
    _listen_tcp_connection(sock, (ip, port))


def _listen_tcp_connection(sock, address):
    while True:
        try:
            raw = shared._recv_message(sock)
        except (ConnectionError, OSError):
            break
        try:
            packet = protocol.decode_packet(raw)
        except ValueError:
            print(f"TCP from {address}: {raw!r}")
        else:
            print(f"TCP from {address}: {packet}")
            msg_type = packet["msg_type"]
            if (msg_type == protocol.MSG_MESSAGE):
                print(f"{packet['nickname']}: {packet['content']}")
                receiveMessage(packet['nickname'], packet['content'])
                shared.send_tcp(sock, protocol.build_ack_message(protocol.MSG_ACK_OK))

    sock.close()


def _listen_tcp():
    data = shared.get_data("client")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("", data["UDP Port"]))
    listener.listen()
    while True:
        try:
            sock, address = listener.accept()
        except OSError:
            break
        threading.Thread(
            target=_listen_tcp_connection, args=(sock, address), daemon=True
        ).start()


def _receive_loop():
    threading.Thread(target=_listen_udp, daemon=True).start()
    threading.Thread(target=_listen_tcp, daemon=True).start()
    data = shared.get_data("client")
    server_address = (data["Server-IP"], data["TCP Port"])
    while(True):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect(server_address)

        sock._degram
        message = protocol.decode_packet(shared._recv_message(sock))
        msg_type = message["msg_type"]
        if msg_type == protocol.MSG_UPDATE_USER_LIST:
            for user in message["removed_users"]:
                Userlist.remove(user)
            for user in message["added_users"]:
                Userlist.append(user)
            shared.send_tcp(sock, protocol.build_update_user_list_ack(protocol.LIST_ACK_OK))
        elif msg_type == protocol.MSG_INITIAL_USER_LIST:
            Userlist.clear()
            Userlist.extend(message["users"])
            shared.send_tcp(sock, protocol.build_initial_user_list_ack(protocol.LIST_ACK_OK))




#-------------------------------------------------

def receiveMessage(param, param1):
    Uidata.add_message(param, param, param1)


if __name__ == '__main__':
    import sys

    from rechneruebung_5.UI import UImain

    UImain.main(sys.modules[__name__])
