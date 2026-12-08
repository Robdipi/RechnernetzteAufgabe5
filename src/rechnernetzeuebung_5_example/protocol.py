"""
protocol.py
===========

Shared building blocks for the chat protocol.

The chat uses three different transports, and this module hides the
"plumbing" (framing / parsing) so that server and client code can simply
work with Python dictionaries:

* Client <-> Server communication  :  TCP
* Client <-> Client signalling     :  UDP (one message per datagram)
* Client <-> Client chat           :  TCP

TCP is a *byte stream*: it does not preserve message boundaries.  We therefore
prefix every TCP message with a 4-byte big-endian length, followed by exactly
that many bytes of UTF-8 encoded JSON.  This makes the end of a message
detectable, which is one of the explicit requirements of the assignment.

UDP datagrams already have a boundary (one datagram = one message), so there we
just send the JSON bytes directly.

Every message is a JSON object with at least a "type" field, e.g.::

    {"type": "REGISTER", "nickname": "alice", "udp_port": 40001}
"""

from __future__ import annotations

import json
import socket
import struct

# ---------------------------------------------------------------------------
# Limits and constants
# ---------------------------------------------------------------------------

#: A sanity limit so a malicious/broken peer cannot make us allocate huge
#: buffers.  Anything larger is treated as a protocol error.
MAX_MESSAGE_BYTES = 1_000_000  # 1 MB

#: Size of the length prefix used for TCP framing (4 bytes, unsigned).
LENGTH_PREFIX = struct.Struct("!I")  # "!I" = big-endian unsigned 32-bit integer

#: Maximum length of a nickname (the assignment does not fix one, but a limit
#: keeps the messages small and predictable across teams).
NICKNAME_MAX_LENGTH = 32

# ---------------------------------------------------------------------------
# Message type names.  Using constants avoids typos and documents the protocol.
# ---------------------------------------------------------------------------

# --- Client -> Server ---
REGISTER = "REGISTER"          # register with nickname, ip and udp_port
DEREGISTER = "DEREGISTER"      # log off gracefully
# BROADCAST is sent by a client to the server, and forwarded by the server.

# --- Server -> Client ---
REGISTER_OK = "REGISTER_OK"            # registration accepted
REGISTER_ERROR = "REGISTER_ERROR"      # registration rejected (e.g. name taken)
USER_LIST = "USER_LIST"                # full list of users (after registration)
USER_JOINED = "USER_JOINED"            # incremental update: a user joined
USER_LEFT = "USER_LEFT"                # incremental update: a user left
BROADCAST = "BROADCAST"                # server -> client broadcast message
ERROR = "ERROR"                        # generic error notification

# --- Client <-> Client (signalling over UDP) ---
SESSION_REQUEST = "SESSION_REQUEST"    # "please connect to me on this TCP port"

# --- Client <-> Client (chat over TCP) ---
HELLO = "HELLO"        # identify ourselves right after the TCP connection opens
CHAT = "CHAT"          # a normal chat message
CLOSE = "CLOSE"        # politely close the chat session


class ProtocolError(Exception):
    """Raised when a message cannot be parsed or violates the protocol."""


# ---------------------------------------------------------------------------
# Message helpers
# ---------------------------------------------------------------------------


def make(message_type: str, **fields) -> dict:
    """Create a message dictionary with the given type and extra fields.

    Example::

        make(REGISTER, nickname="alice", udp_port=40001)
        # -> {"type": "REGISTER", "nickname": "alice", "udp_port": 40001}
    """
    message = {"type": message_type}
    message.update(fields)
    return message


def encode(message: dict) -> bytes:
    """Turn a message dictionary into UTF-8 encoded JSON bytes."""
    return json.dumps(message, ensure_ascii=False).encode("utf-8")


def decode(payload: bytes) -> dict:
    """Turn UTF-8 JSON bytes back into a message dictionary.

    Raises ProtocolError if the bytes are not valid JSON, not an object, or
    do not contain a "type" field.  Callers decide how to react (usually by
    ignoring the message or closing the connection).
    """
    try:
        message = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"malformed JSON: {exc}") from exc

    if not isinstance(message, dict):
        raise ProtocolError("message is not a JSON object")
    if "type" not in message or not isinstance(message["type"], str):
        raise ProtocolError("message has no string 'type' field")
    return message


# ---------------------------------------------------------------------------
# TCP framing: send and receive length-prefixed messages
# ---------------------------------------------------------------------------


def send_tcp(sock: socket.socket, message: dict) -> None:
    """Send one length-prefixed JSON message over a TCP socket."""
    payload = encode(message)
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ProtocolError(f"message too large ({len(payload)} bytes)")
    # sendall() takes care of partial writes for us.
    sock.sendall(LENGTH_PREFIX.pack(len(payload)) + payload)


def _recv_exact(sock: socket.socket, count: int) -> bytes | None:
    """Read exactly `count` bytes, or return None if the peer closed cleanly.

    TCP may deliver data in arbitrary chunks, so we loop until we have enough.
    """
    chunks = []
    remaining = count
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            # Connection closed.  If it closes mid-message that is an error,
            # which the caller detects because fewer bytes than requested came.
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def recv_tcp(sock: socket.socket) -> dict | None:
    """Receive one length-prefixed JSON message from a TCP socket.

    Returns None if the connection was closed cleanly *between* messages.
    Raises ProtocolError for a broken/invalid message.
    """
    header = _recv_exact(sock, LENGTH_PREFIX.size)
    if header is None:
        return None  # clean end of stream

    (length,) = LENGTH_PREFIX.unpack(header)
    if length == 0 or length > MAX_MESSAGE_BYTES:
        raise ProtocolError(f"invalid message length: {length}")

    payload = _recv_exact(sock, length)
    if payload is None:
        raise ProtocolError("connection closed in the middle of a message")

    return decode(payload)


# ---------------------------------------------------------------------------
# UDP: one JSON message per datagram
# ---------------------------------------------------------------------------


def send_udp(sock: socket.socket, message: dict, address: tuple[str, int]) -> None:
    """Send one JSON message as a single UDP datagram."""
    payload = encode(message)
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ProtocolError(f"message too large ({len(payload)} bytes)")
    sock.sendto(payload, address)


def recv_udp(sock: socket.socket, buffer_size: int = 65535) -> tuple[dict, tuple[str, int]]:
    """Receive one UDP datagram and decode it.

    Returns the message and the sender address.  Raises ProtocolError if the
    datagram is not a valid message (UDP senders cannot be trusted).
    """
    data, address = sock.recvfrom(buffer_size)
    return decode(data), address


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def valid_nickname(name: object) -> bool:
    """A nickname must be a non-empty, printable string without whitespace."""
    return (
        isinstance(name, str)
        and 0 < len(name) <= NICKNAME_MAX_LENGTH
        and all(ch.isprintable() and not ch.isspace() for ch in name)
    )


def valid_port(port: object) -> bool:
    """A port must be an integer in the valid TCP/UDP range 1..65535."""
    return isinstance(port, int) and not isinstance(port, bool) and 1 <= port <= 65535
