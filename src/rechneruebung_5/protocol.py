import struct

# ---------------------------------------------------------------------------
# Constants from protocol1
# ---------------------------------------------------------------------------

# Message types (1 byte)
MSG_REGISTRATION = 0
MSG_REGISTRATION_RESPONSE = 1
MSG_DEREGISTRATION = 2
MSG_DEREGISTRATION_RESPONSE = 3
MSG_INITIAL_USER_LIST = 4
MSG_INITIAL_USER_LIST_ACK = 5
MSG_UPDATE_USER_LIST = 6
MSG_UPDATE_USER_LIST_ACK = 7
MSG_BUILD_CONNECTION = 8
MSG_ACK_CONNECTION = 9
MSG_MESSAGE = 10
MSG_ACK_MESSAGE = 11
MSG_BROADCAST = 12

# End-of-segment marker as written in protocol1 ("0X00").
# TODO: confirm the exact byte sequence with the team (ASCII "0X00" vs. hex bytes).
ENDSIG = b"0X00"

# Registration Response codes (protocol1, MsgType 1)
REG_OK = 0
REG_FAILED_UNKNOWN = 1
REG_FAILED_DUPLICATE_NAME = 2
REG_FAILED_DUPLICATE_IP_PORT = 3

# Deregistration Response codes (protocol1, MsgType 3)
DEREG_OK = 0
DEREG_FAILED_UNKNOWN = 1
DEREG_FAILED_NONEXISTENT_NAME = 2
DEREG_FAILED_FORBIDDEN_SESSION = 3

# Initial/Update User List Acknowledge codes (protocol1, MsgType 5/7)
LIST_ACK_OK = 0
LIST_ACK_FAILED_INCOMPLETE_DATA = 1

# Ack Connection codes (protocol1, MsgType 9)
CONN_ACK_OK = 0
CONN_ACK_FAILED_NO_REASON = 1
CONN_ACK_FAILED_NO_TCP_PORT = 2

# Ack Message codes (protocol1, MsgType 11)
MSG_ACK_OK = 0
MSG_ACK_FAILED_NO_REASON = 1
MSG_ACK_FAILED_CORRUPTED = 2

"""
    Netzwerk-Byte-Reihenfolge:  Big Endian          !
    ID:                         Unsigned Integer    I
    Operation:                  UTF-8               3s, davor mit .encode('UTF-8') und .decode('UTF-8') codieren
    Menge Zahlen:               Unsigned Short      H
    Zahlen:                     Signed Integer      i

    Ergebnis:                   Signed Integer      i
    """

HEADER = struct.Struct("!BI")
CODE = struct.Struct("!B")


def build_frame(msg_type: int, payload: bytes) -> bytes:
    return HEADER.pack(msg_type, len(payload)) + payload


def decode_frame(data: bytes):
    if len(data) < HEADER.size:
        raise ValueError("truncated header")
    msg_type, length = HEADER.unpack(data[:HEADER.size])
    payload = data[HEADER.size:HEADER.size + length]
    if len(payload) != length:
        raise ValueError(f"payload shorter than declared ({len(payload)} < {length})")
    return msg_type, payload, length


def build_registration(nickname: str, udp_port, ip_addr: str) -> bytes:
    payload = (
        nickname.encode("utf-8")
        + ENDSIG
        + str(udp_port).encode("ascii")
        + ENDSIG
        + ip_addr.encode("ascii")
    )
    return build_frame(MSG_REGISTRATION, payload)


def decode_registration(payload: bytes) -> dict:
    nickname_raw, port_raw, ip_raw = payload.split(ENDSIG, 2)
    return {
        "nickname": nickname_raw.decode("utf-8"),
        "udp_port": int(port_raw.decode("ascii")),
        "ip_addr": ip_raw.decode("ascii"),
    }


def build_registration_response(code: int) -> bytes:
    return build_frame(MSG_REGISTRATION_RESPONSE, CODE.pack(code))


def decode_registration_response(payload: bytes) -> dict:
    return {"code": CODE.unpack(payload)[0]}


def build_deregistration(nickname: str) -> bytes:
    return build_frame(MSG_DEREGISTRATION, nickname.encode("utf-8"))


def decode_deregistration(payload: bytes) -> dict:
    return {"nickname": payload.decode("utf-8")}


def build_deregistration_response(code: int) -> bytes:
    return build_frame(MSG_DEREGISTRATION_RESPONSE, CODE.pack(code))


def decode_deregistration_response(payload: bytes) -> dict:
    return {"code": CODE.unpack(payload)[0]}


def build_initial_user_list(users: list[dict]) -> bytes:
    entries = b"".join(
        user["nickname"].encode("utf-8")
        + ENDSIG
        + str(user["udp_port"]).encode("ascii")
        + ENDSIG
        + user["ip_addr"].encode("ascii")
        + ENDSIG
        for user in users
    )
    payload = str(len(users)).encode("ascii") + ENDSIG + entries
    return build_frame(MSG_INITIAL_USER_LIST, payload)


def decode_initial_user_list(payload: bytes) -> dict:
    tokens = [token for token in payload.split(ENDSIG) if token]
    user_count = int(tokens[0].decode("ascii"))
    users = []
    position = 1
    for _ in range(user_count):
        users.append(
            {
                "nickname": tokens[position].decode("utf-8"),
                "udp_port": int(tokens[position + 1].decode("ascii")),
                "ip_addr": tokens[position + 2].decode("ascii"),
            }
        )
        position += 3
    return {"user_count": user_count, "users": users}


def build_initial_user_list_ack(code: int) -> bytes:
    return build_frame(MSG_INITIAL_USER_LIST_ACK, CODE.pack(code))


def decode_initial_user_list_ack(payload: bytes) -> dict:
    return {"code": CODE.unpack(payload)[0]}


def build_update_user_list(added_users: list[dict], removed_users: list[dict]) -> bytes:
    added = b"".join(
        user["nickname"].encode("utf-8")
        + ENDSIG
        + str(user["udp_port"]).encode("ascii")
        + ENDSIG
        + user["ip_addr"].encode("ascii")
        + ENDSIG
        for user in added_users
    )
    removed = b"".join(
        user["nickname"].encode("utf-8")
        + ENDSIG
        + str(user["udp_port"]).encode("ascii")
        + ENDSIG
        + user["ip_addr"].encode("ascii")
        + ENDSIG
        for user in removed_users
    )
    payload = (
        str(len(added_users)).encode("ascii")
        + ENDSIG
        + added
        + ENDSIG
        + str(len(removed_users)).encode("ascii")
        + ENDSIG
        + removed
    )
    return build_frame(MSG_UPDATE_USER_LIST, payload)


def decode_update_user_list(payload: bytes) -> dict:
    tokens = [token for token in payload.split(ENDSIG) if token]
    position = 0
    added_count = int(tokens[position].decode("ascii"))
    position += 1
    added_users = []
    for _ in range(added_count):
        added_users.append(
            {
                "nickname": tokens[position].decode("utf-8"),
                "udp_port": int(tokens[position + 1].decode("ascii")),
                "ip_addr": tokens[position + 2].decode("ascii"),
            }
        )
        position += 3
    removed_count = int(tokens[position].decode("ascii"))
    position += 1
    removed_users = []
    for _ in range(removed_count):
        removed_users.append(
            {
                "nickname": tokens[position].decode("utf-8"),
                "udp_port": int(tokens[position + 1].decode("ascii")),
                "ip_addr": tokens[position + 2].decode("ascii"),
            }
        )
        position += 3
    return {
        "added_count": added_count,
        "added_users": added_users,
        "removed_count": removed_count,
        "removed_users": removed_users,
    }


def build_update_user_list_ack(code: int) -> bytes:
    return build_frame(MSG_UPDATE_USER_LIST_ACK, CODE.pack(code))


def decode_update_user_list_ack(payload: bytes) -> dict:
    return {"code": CODE.unpack(payload)[0]}


def build_build_connection(nickname: str, tcp_port) -> bytes:
    payload = (
        nickname.encode("utf-8")
        + ENDSIG
        + str(tcp_port).encode("ascii")
        + ENDSIG
    )
    return build_frame(MSG_BUILD_CONNECTION, payload)


def decode_build_connection(payload: bytes) -> dict:
    body = payload[:-len(ENDSIG)] if payload.endswith(ENDSIG) else payload
    nickname_raw, port_raw = body.split(ENDSIG, 1)
    return {
        "nickname": nickname_raw.decode("utf-8"),
        "tcp_port": int(port_raw.decode("ascii")),
    }


def build_ack_connection(code: int) -> bytes:
    return build_frame(MSG_ACK_CONNECTION, CODE.pack(code))


def decode_ack_connection(payload: bytes) -> dict:
    return {"code": CODE.unpack(payload)[0]}


def build_message(nickname: str, content: str) -> bytes:
    payload = (
        nickname.encode("utf-8")
        + ENDSIG
        + content.encode("utf-8")
        + ENDSIG
    )
    return build_frame(MSG_MESSAGE, payload)


def decode_message(payload: bytes) -> dict:
    body = payload[:-len(ENDSIG)] if payload.endswith(ENDSIG) else payload
    nickname_raw, content_raw = body.split(ENDSIG, 1)
    return {
        "nickname": nickname_raw.decode("utf-8"),
        "content": content_raw.decode("utf-8"),
    }


def build_ack_message(code: int) -> bytes:
    return build_frame(MSG_ACK_MESSAGE, CODE.pack(code))


def decode_ack_message(payload: bytes) -> dict:
    return {"code": CODE.unpack(payload)[0]}


def build_broadcast(nickname: str, content: str) -> bytes:
    payload = (
        nickname.encode("utf-8")
        + ENDSIG
        + content.encode("utf-8")
        + ENDSIG
    )
    return build_frame(MSG_BROADCAST, payload)


def decode_broadcast(payload: bytes) -> dict:
    body = payload[:-len(ENDSIG)] if payload.endswith(ENDSIG) else payload
    nickname_raw, content_raw = body.split(ENDSIG, 1)
    return {
        "nickname": nickname_raw.decode("utf-8"),
        "content": content_raw.decode("utf-8"),
    }


DECODERS = {
    MSG_REGISTRATION: decode_registration,
    MSG_REGISTRATION_RESPONSE: decode_registration_response,
    MSG_DEREGISTRATION: decode_deregistration,
    MSG_DEREGISTRATION_RESPONSE: decode_deregistration_response,
    MSG_INITIAL_USER_LIST: decode_initial_user_list,
    MSG_INITIAL_USER_LIST_ACK: decode_initial_user_list_ack,
    MSG_UPDATE_USER_LIST: decode_update_user_list,
    MSG_UPDATE_USER_LIST_ACK: decode_update_user_list_ack,
    MSG_BUILD_CONNECTION: decode_build_connection,
    MSG_ACK_CONNECTION: decode_ack_connection,
    MSG_MESSAGE: decode_message,
    MSG_ACK_MESSAGE: decode_ack_message,
    MSG_BROADCAST: decode_broadcast,
}


def decode_packet(data: bytes) -> dict:
    msg_type, payload, length = decode_frame(data)
    decoder = DECODERS.get(msg_type)
    if decoder is None:
        raise ValueError(f"unknown MsgType {msg_type}")
    return {"msg_type": msg_type, **decoder(payload)}
