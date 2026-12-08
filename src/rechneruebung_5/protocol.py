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

# Formats
FORMAT_FRAME = '!II'
FORMAT_REG


def build_frame(msg_type: int, payload: bytes) -> bytes:
    return struct.pack(FORMAT_FRAME, msg_type, payload.__len__() )+ payload



def decode_frame(data: bytes):
    return struct.unpack(FORMAT_FRAME, data)


def build_registration(nickname: str, udp_port, ip_addr: str) -> bytes:
    """Build a Registration packet (client -> server)."""
    pass


def decode_registration(payload: bytes) -> dict:
    """Decode a Registration packet payload.

    Expected result keys: nickname, udp_port, ip_addr
    """
    pass


def build_registration_response(code: int) -> bytes:
    pass


def decode_registration_response(payload: bytes) -> dict:
    pass


def build_deregistration(nickname: str) -> bytes:
    pass


def decode_deregistration(payload: bytes) -> dict:
    pass


def build_deregistration_response(code: int) -> bytes:
    pass


def decode_deregistration_response(payload: bytes) -> dict:
    pass


def build_initial_user_list(users: list[dict]) -> bytes:
    pass


def decode_initial_user_list(payload: bytes) -> dict:
    pass


def build_initial_user_list_ack(code: int) -> bytes:
    """Build an Initial User List Acknowledge packet (client -> server)."""
    pass


def decode_initial_user_list_ack(payload: bytes) -> dict:
    """Decode an Initial User List Acknowledge packet payload.

    Expected result keys: code
    """
    pass


def build_update_user_list(added_users: list[dict], removed_users: list[dict]) -> bytes:
    pass


def decode_update_user_list(payload: bytes) -> dict:
    pass


def build_update_user_list_ack(code: int) -> bytes:
    pass


def decode_update_user_list_ack(payload: bytes) -> dict:
    pass


def build_build_connection(nickname: str, tcp_port) -> bytes:
    pass


def decode_build_connection(payload: bytes) -> dict:
    pass


def build_ack_connection(code: int) -> bytes:
    pass


def decode_ack_connection(payload: bytes) -> dict:
    pass


def build_message(nickname: str, content: str) -> bytes:
    pass


def decode_message(payload: bytes) -> dict:
    pass


def build_ack_message(code: int) -> bytes:
    """Build an Ack Message packet (client -> client)."""
    pass


def decode_ack_message(payload: bytes) -> dict:
    """Decode an Ack Message packet payload.

    Expected result keys: code
    """
    pass


def build_broadcast(nickname: str, content: str) -> bytes:
    """Build a Broadcast packet.

    Client -> server: request to broadcast.
    Server -> clients: forwarded broadcast (sender receives it too, per protocol1).
    """
    pass


def decode_broadcast(payload: bytes) -> dict:
    """Decode a Broadcast packet payload.

    Expected result keys: nickname, content
    """
    pass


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
    pass
