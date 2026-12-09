import json
import threading
from datetime import datetime, timezone
from pathlib import Path

DATA_PATH = Path(__file__).with_name("uidata.json")
LOCK = threading.RLock()


def _default_data():
    return {"contacts": [], "chats": {}}


def load_data():
    with LOCK:
        try:
            raw = DATA_PATH.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, ValueError):
            return _default_data()
        if not isinstance(data, dict):
            return _default_data()
        contacts = data.get("contacts")
        chats = data.get("chats")
        if not isinstance(contacts, list):
            contacts = []
        if not isinstance(chats, dict):
            chats = {}
        return {"contacts": contacts, "chats": chats}


def save_data(data):
    with LOCK:
        tmp = DATA_PATH.with_name(DATA_PATH.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(DATA_PATH)


def get_contacts():
    contacts = []
    for entry in load_data()["contacts"]:
        if isinstance(entry, dict) and isinstance(entry.get("nickname"), str):
            if entry["nickname"].strip():
                contacts.append(dict(entry))
    return contacts


def add_contact(nickname, ip_addr="", udp_port=None):
    nickname = (nickname or "").strip()
    if not nickname:
        raise ValueError("nickname is required")
    with LOCK:
        data = load_data()
        contact = next(
            (c for c in data["contacts"] if c.get("nickname") == nickname), None
        )
        if contact is None:
            contact = {"nickname": nickname}
            data["contacts"].append(contact)
        if ip_addr and ip_addr.strip():
            contact["ip_addr"] = ip_addr.strip()
        if udp_port:
            payload = int(udp_port)
            if not 1 <= payload <= 65535:
                raise ValueError("port must be between 1 and 65535")
            contact["udp_port"] = payload
        save_data(data)
        return dict(contact)


def remove_contact(nickname):
    with LOCK:
        data = load_data()
        data["contacts"] = [
            c for c in data["contacts"] if c.get("nickname") != nickname
        ]
        data["chats"].pop(nickname, None)
        save_data(data)


def get_chat(nickname):
    messages = load_data()["chats"].get(nickname, [])
    if not isinstance(messages, list):
        return []
    return [dict(m) for m in messages if isinstance(m, dict)]


def add_message(nickname, sender, text):
    text = (text or "").strip()
    if not text:
        return None
    message = {
        "sender": sender,
        "text": text,
        "time": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
    }
    with LOCK:
        data = load_data()
        chat = data["chats"].get(nickname)
        if not isinstance(chat, list):
            chat = []
            data["chats"][nickname] = chat
        chat.append(message)
        save_data(data)
    return dict(message)


def clear_chat(nickname):
    with LOCK:
        data = load_data()
        data["chats"][nickname] = []
        save_data(data)
