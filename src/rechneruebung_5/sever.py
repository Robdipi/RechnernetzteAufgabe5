import socket

from rechneruebung_5 import shared, protocol

Userlist = []

class User:
    nickname = None
    Port = None
    IP = None


#AddorRemove if true add if false remove
def sendChange(changeduser: User, AddorRemove):
    print(f"sending change to Users")
    changed = {"nickname": changeduser.nickname, "udp_port": changeduser.Port, "ip_addr": changeduser.IP}
    changespackage = protocol.build_update_user_list(
        [changed] if AddorRemove else [],
        [] if AddorRemove else [changed],
    )
    for user in Userlist:
        sendsuccesfully = False
        attempts = 0
        while (not sendsuccesfully):
            client_address = (user.IP, user.Port)

            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect(client_address)

            shared.send_tcp(sock, changespackage)

            reply = shared._recv_message(sock)
            result = protocol.decode_packet(reply)
            print(result)
            attempts += 1
            if attempts > shared.RESEND_ATTEMPTS:
                sendsuccesfully = True
                print("third Attempt Failed")
            if result == protocol.LIST_ACK_OK:
                sendsuccesfully = True


def add_user(user:User):
    Userlist.append(user)
    sendChange(user, True)

def remove_user(user:User):
    Userlist.remove(user)
    sendChange(user, False)




def


if __name__ == '__main__':
    import threading

    def handle(sock):
        while True:
            try:
                raw = shared._recv_message(sock)
            except (ConnectionError, OSError):
                break
            try:
                message = protocol.decode_packet(raw)




                message
            except ValueError as exc:
                print(f"invalid message: {exc}")
                continue
            print(message)
        sock.close()

    print("server started")
    data = shared.getData("server")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((data["Server-IP"], data["Port"]))
    listener.listen()
    while True:
        sock, address = listener.accept()
        print(f"connection from {address}")
        threading.Thread(target=handle, args=(sock,), daemon=True).start()