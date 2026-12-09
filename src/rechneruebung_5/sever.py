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







if __name__ == '__main__':
    import threading

    def handle(sock):
        registered_nickname = None
        while True:
            try:
                raw = shared._recv_message(sock)
            except (ConnectionError, OSError):
                break
            try:
                message = protocol.decode_packet(raw)
            except ValueError as exc:
                print(f"invalid message: {exc}")
                continue

            msg_type = message["msg_type"]

            if msg_type == protocol.MSG_REGISTRATION:
                nickname = message["nickname"]
                ip = message["ip_addr"]
                port = message["udp_port"]

                if any(u.IP == ip and u.Port == port for u in Userlist):
                    shared.send_tcp(sock, protocol.build_registration_response(protocol.REG_FAILED_DUPLICATE_IP_PORT))
                elif any(u.nickname == nickname for u in Userlist):
                    shared.send_tcp(sock, protocol.build_registration_response(protocol.REG_FAILED_DUPLICATE_NAME))
                else:
                    user = User()
                    user.nickname = nickname
                    user.IP = ip
                    user.Port = port
                    add_user(user)
                    registered_nickname = nickname
                    shared.send_tcp(sock, protocol.build_registration_response(protocol.REG_OK))

                    # --------------- Initialization ------------------

                    notInitialized = True
                    attempts = 0
                    while notInitialized and attempts < shared.RESEND_ATTEMPTS:
                        users = [
                            {"nickname": u.nickname, "udp_port": u.Port, "ip_addr": u.IP}
                            for u in Userlist
                        ]
                        shared.send_tcp(sock, protocol.build_initial_user_list(users))
                        try:
                            reply = protocol.decode_packet(shared._recv_message(sock))
                        except (ConnectionError, OSError, ValueError) as exc:
                            print(f"initial list ack failed: {exc}")
                            attempts += 1
                            continue
                        attempts += 1
                        if reply["msg_type"] == protocol.MSG_INITIAL_USER_LIST_ACK and reply["code"] == protocol.LIST_ACK_OK:
                            notInitialized = False
                        else:
                            print(f"initial list not acknowledged (attempt {attempts})")
                    if notInitialized:
                        print("initialisation failed after maximum attempts")
            elif msg_type == protocol.MSG_DEREGISTRATION:
                nickname = message["nickname"]
                user = next((u for u in Userlist if u.nickname == nickname), None)

                if user is None:
                    shared.send_tcp(sock, protocol.build_deregistration_response(protocol.DEREG_FAILED_NONEXISTENT_NAME))
                elif registered_nickname is None or nickname != registered_nickname:
                    shared.send_tcp(sock, protocol.build_deregistration_response(protocol.DEREG_FAILED_FORBIDDEN_SESSION))
                else:
                    remove_user(user)
                    registered_nickname = None
                    shared.send_tcp(sock, protocol.build_deregistration_response(protocol.DEREG_OK))

            elif msg_type == protocol.MSG_BROADCAST:
                for user in Userlist:
                    target = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    try:
                        target.connect((user.IP, user.Port))
                        shared.send_tcp(target, raw)
                    except OSError as exc:
                        print(f"broadcast to {user.nickname} failed: {exc}")
                    finally:
                        target.close()

            else:
                print(message)
        sock.close()

    print("server started")
    data = shared.get_data("server")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((data["Server-IP"], data["TCP Port"]))
    listener.listen()
    while True:
        sock, address = listener.accept()
        print(f"connection from {address}")
        threading.Thread(target=handle, args=(sock,), daemon=True).start()