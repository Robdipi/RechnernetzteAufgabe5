import socket

from rechneruebung_5 import shared, protocol





def register(nickname: str, attempt: int) -> None:
    print(f"registering as {nickname}")
    data = shared.getData("client")
    server_address = (data["Server-IP"], data["Port"])

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect(server_address)

    registration = protocol.build_registration(nickname, data["Port"], data["My-IP"])
    shared.send_tcp(sock, registration)

    reply = shared._recv_message(sock)
    result = protocol.decode_packet(reply)
    print(result)
    sock.close()
    if(result != 0):
        print("Registration failed")
        if(attempt >= shared.RESEND_ATTEMPTS):
            register(nickname, attempt+1)
    print("registered successfully")



if __name__ == '__main__':
    register(nickname="Robdipi",attempt=1)
