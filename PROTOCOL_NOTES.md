# Protocol Design Notes — Server-based Peer-to-Peer Group Chat

Source: `1.odt` (Vorlesung Rechnernetze, Laborübung, Prof. Dr. Dirk Staehle)

This document summarizes what the assignment asks for and what you must decide
and specify before writing any code. It is a **design checklist**, not a finished
protocol — the actual message formats and state machines are your team's job
(and must be agreed with at least one other team so the implementations are
interoperable).

---

## 1. What has to be built

A **group chat** with three logical functions:

| Component | Role |
|-----------|------|
| **Server** | Central instance started first. Manages the user registry, sends the user list and incremental updates, provides broadcast. |
| **Client / Peer** | Registers with the server, receives the user list and updates, chats directly with other peers over TCP, can send broadcast messages through the server. |
| **Peer-to-peer chat** | Direct TCP connection between two clients, set up by exchanging the open TCP port via UDP. |

You must specify **two protocols**:

1. **Client ↔ Server protocol** — runs over **TCP**.
2. **Client ↔ Client chat protocol** (session setup + chat) — signaling over
   **UDP**, message exchange over **TCP**.

The specification must define **syntax** and **logic**: message order, message
formats, and the reaction to misbehaviour (malformed, missing, or unexpected
messages).

---

## 2. Functional requirements to capture in the protocol

### 2.1 Registration
- A peer starts and registers with the server, providing at minimum:
  - **Nickname**
  - **IP address**
  - **UDP port** (the port on which the peer can be reached for signaling)
- Decide: does the client report its own IP, or does the server use the TCP
  source address? (NAT/VPN makes this non-trivial — think about which is more
  robust.)
- Decide: is the nickname unique? What happens on a duplicate nickname?

### 2.2 Initial user list
- After registration the server sends the peer the **full list of currently
  registered users** (nickname, IP address, UDP port for each).

### 2.3 Incremental updates
- While a client is active, the server pushes updates when users join or leave.
- **Only the change is transmitted, not the whole list.** So you need distinct
  "user joined" and "user left" messages (or a delta representation).

### 2.4 Broadcast
- A peer can send a message to the server which the server forwards to **all
  registered peers**.
- Decide: does the sender also receive its own broadcast? How are delivery
  failures to a single peer handled (drop that peer, ignore, retry)?

### 2.5 Peer-to-peer session setup (the tricky part)
- If user A wants to chat with user B and **no TCP session exists yet**:
  1. A (the **initiator**) tells B **over UDP** its own **open TCP port**.
  2. B then **opens a TCP connection back to A** (using A's IP from the user
     list + the TCP port received over UDP).
  3. That TCP connection is used for the actual chat messages.
- Note the direction: the **receiver** of the UDP notice connects to the
  **initiator**, not the other way around.
- After the session exists, both sides can exchange chat messages over TCP.

### 2.6 Deregistration
- A peer logs off; the server removes it and notifies the remaining clients
  (an "update / user left" event).

---

## 3. Decisions you MUST make explicit in the spec

Interoperability between teams fails most often because these are left implicit.

### 3.1 Encoding and framing
- **Text vs. binary.** If text: which encoding (e.g. UTF-8)? If binary: endianness.
- **TCP framing is mandatory** — TCP is a byte stream, so the receiver must be
  able to find message boundaries. Pick one and define it precisely:
  - Length-prefix (e.g. fixed-width decimal/4-byte big-endian length),
  - Delimiter (e.g. `\n` / NUL) with escaping rules,
  - or fixed-size fields.
- **UDP datagrams** are self-delimiting (one message per datagram) — state this
  and still define a message format and version/signature.
- Define **max message length** and what to do when exceeded (reject, disconnect).

### 3.2 Message format
For each message define exactly:
- A **message type** identifier (string token or numeric opcode).
- **Field order, types, sizes, separators.**
- Mandatory vs. optional fields.
- A **protocol version** field (strongly recommended, since multiple teams
  implement it).
- Field constraints: nickname charset/length, IPv4 only?, port range 1–65535.

### 3.3 Message catalogue (what the two protocols need)
You must enumerate every message both directions. The list will look roughly like:

**Client → Server (TCP)**
- REGISTER (nickname, [IP], UDP port)
- DEREGISTER / LOGOUT (nickname)
- BROADCAST (text)

**Server → Client (TCP)**
- REGISTER_OK / REGISTER_ERROR (e.g. nickname taken)
- USER_LIST (full list, on registration)
- USER_JOINED (nickname, IP, UDP port) — incremental
- USER_LEFT (nickname) — incremental
- BROADCAST (sender nickname, text) — forwarded message
- (optionally) ERROR / BYE

**Client → Client signaling (UDP)**
- SESSION_REQUEST / "connect to me at TCP port P" (initiator → target)
- (optionally) ACK / REJECT, port-busy, unknown-user responses

**Client ↔ Client chat (TCP)**
- CHAT_MESSAGE (sender nickname, text)
- (optionally) HELLO/IDENTIFY, CLOSE/LEAVE, ACK if you want reliability semantics

For each message, state **who may send it, in which state, and what is sent in
reply**.

### 3.4 Ordering and state machines
- Define the **legal sequence** per connection, e.g.:
  - Client: `REGISTER → (REGISTER_OK + USER_LIST) → steady state`.
  - Chat: `UDP port notice → TCP connect → CHAT messages → close`.
- What is the peer's state **before** registration, **during** registration
  (awaiting OK), and **after**? A client must not send chat traffic before the
  session is set up.
- Server: which messages are accepted from unregistered clients?

### 3.5 Bad-path / error handling (explicitly required!)
For **every** message, specify what happens on:
- **Missing** expected message (timeout) — how long, how many retries, then what?
  - Especially for **UDP**, since datagrams can be lost: is a retransmit timer
    needed, or is a lost session request simply abandoned / retried by the user?
- **Malformed** message (wrong field count, bad type, unparseable, too long) —
  drop and log? reply with ERROR? close the connection?
- **Unexpected** message in the current state (e.g. chat data before session
  established, second REGISTER) — ignore / error / disconnect.
- **Duplicate** messages (e.g. duplicate UDP port notice for an existing
  session) — how to detect and what to do (idempotent? ignore? rebuild?).
- **Unknown peer / stale entry** in the user list — what if the IP/UDP port is
  no longer valid or the TCP connect fails (connection refused/timeout)?
- **Simultaneous initiation**: A and B both send UDP notices at the same time.
  Decide how to resolve (e.g. lower nickname wins, or reuse an existing session)
  to avoid two TCP connections.
- **Server unavailable / connection loss**: what does the client do — retry,
  notify user, exit?

### 3.6 Reliability notes
- TCP already guarantees delivery/order — do not re-implement that, but still
  handle connection resets and partial reads (framing!).
- **UDP is unreliable**: design the signalling to tolerate loss (timeouts,
  limited retries, or accept that the user retries manually). Decide whether the
  UDP notice needs an acknowledgement.

### 3.7 Addressing & identity
- How is a chat partner identified: nickname, IP, or (IP, port)? Nicknames can
  change/disappear — define stability.
- IPv4 vs IPv6 policy.
- Port strategy on the client: who picks the listening TCP port and the UDP
  port, are they fixed or dynamic, how are they communicated?

### 3.8 Security / robustness (lightweight, but state your assumptions)
- No authentication is required, but decide:
  - Max message size to prevent abuse,
  - Nickname validation (charset, length),
  - Handling of forged/unknown senders.
- Note that running behind NAT/VPN (MeshNet) affects whether clients can reach
  each other directly — mention the assumed reachability model.

---

## 4. Deliverable checklist for the spec document

- [ ] Message catalogue for **Client↔Server (TCP)** with exact byte/field layout.
- [ ] Message catalogue for **chat signalling (UDP)** with exact layout.
- [ ] Message catalogue for **chat traffic (TCP)** with exact layout.
- [ ] TCP **framing** rule (how message end is detected).
- [ ] Encoding, max sizes, field constraints, protocol version.
- [ ] **State machines** / legal message order for client, server, chat session.
- [ ] **Bad-path behaviour** for: missing, malformed, unexpected, duplicate
      messages; timeouts; failed TCP connects; simultaneous initiation.
- [ ] Registration / duplicate-nickname / deregistration rules.
- [ ] Broadcast semantics (does sender get it? delivery-failure handling?).
- [ ] Identity & addressing rules (nickname/IP/port, IPv4/IPv6).
- [ ] Agreed with **at least one other team** (cross-team interoperable spec).

---

## 5. Common pitfalls that the assignment is testing

1. **No framing** → cannot split a TCP byte stream into messages. (Boundary is
   explicitly called out in the assignment.)
2. **Ignoring UDP loss** → session setup randomly fails; spec must say what
   happens.
3. **Only the "good path"** → the assignment explicitly requires the "bad path"
   (no message, wrong message, unexpected message).
4. **Ambiguous field formats** → teams' implementations don't interoperate.
5. **No version field** → no way to evolve the protocol safely.
6. **Unclear who connects to whom** → the *receiver* of the UDP notice opens the
   TCP connection to the *initiator*.
7. **Simultaneous connection setup** → two redundant TCP sessions.
8. **Stale user-list entries** → connecting to a peer that already left.
