import math
import queue
import random
import socket
import threading
from datetime import datetime
import tkinter as tk
import tkinter.font as tkfont

from rechneruebung_5 import protocol, shared
from rechneruebung_5.UI import Uidata

WHITE = "#ffffff"
YELLOW = "#f7ce5b"
OLIVE = "#af9b46"
INK = "#1f1300"
CARD = "#fffdf8"


def hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def blend(color_a, color_b, amount):
    amount = max(0.0, min(1.0, amount))
    ra, ga, ba = hex_to_rgb(color_a)
    rb, gb, bb = hex_to_rgb(color_b)
    return "#%02x%02x%02x" % (
        round(ra + (rb - ra) * amount),
        round(ga + (gb - ga) * amount),
        round(ba + (bb - ba) * amount),
    )


def rounded_rect(canvas, x1, y1, x2, y2, radius, **options):
    radius = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    points = (
        x1 + radius,
        y1,
        x2 - radius,
        y1,
        x2,
        y1,
        x2,
        y1 + radius,
        x2,
        y2 - radius,
        x2,
        y2,
        x2 - radius,
        y2,
        x1 + radius,
        y2,
        x1,
        y2,
        x1,
        y2 - radius,
        x1,
        y1 + radius,
        x1,
        y1,
    )
    return canvas.create_polygon(
        points, smooth=True, splinesteps=36, **options
    )


def draw_shadow(canvas, x1, y1, x2, y2, radius, spread=18, layers=7):
    for index in range(layers, 0, -1):
        fraction = index / layers
        pad = spread * fraction
        color = blend(WHITE, INK, 0.035 + 0.025 * (1 - fraction))
        rounded_rect(
            canvas,
            x1 - pad,
            y1 + pad * 0.35,
            x2 + pad,
            y2 + pad,
            radius + pad * 0.3,
            fill=color,
            outline="",
        )


def wrap_text(text, font, max_width):
    lines = []
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            lines.append("")
            continue
        words = paragraph.split(" ")
        current = ""
        for word in words:
            candidate = word if not current else current + " " + word
            if font.measure(candidate) <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines or [""]


class MercuryMessenger(tk.Tk):
    def __init__(self, client_module=None):
        super().__init__()
        if client_module is None:
            from rechneruebung_5 import client as client_module
        self.client = client_module
        self.W = 1180
        self.H = 760
        self.resizable(False, False)
        self.configure(bg=WHITE)
        self._center()
        self.canvas = tk.Canvas(
            self, width=self.W, height=self.H, bg=WHITE, highlightthickness=0, bd=0
        )
        self.canvas.pack(fill="both", expand=True)
        self._pick_fonts()
        self.nickname = getattr(self.client, "Nickname", None)
        self.online = {}
        self.contacts = []
        self.selected = None
        self._id_counter = 0
        self._t = 0.0
        self._alive = True
        self.ui_queue = queue.Queue()
        self._toast_after = None
        self.broadcast_bg = None
        self.broadcast_glow = None
        self.reg_nickname = None
        self.reg_status = None
        self._registering = False
        self.server_socket = None
        self.peer_listener = None
        self._make_blobs()
        self._show_registration()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(40, self._tick)

    def _center(self):
        self.update_idletasks()
        x = max(0, (self.winfo_screenwidth() - self.W) // 2)
        y = max(0, (self.winfo_screenheight() - self.H) // 2)
        self.geometry(f"{self.W}x{self.H}+{x}+{y}")

    def _pick_fonts(self):
        families = set(tkfont.families(self))

        def pick(*names):
            for name in names:
                if name in families:
                    return name
            return "DejaVu Sans"

        sans = pick(
            "Inter",
            "Segoe UI",
            "Helvetica Neue",
            "Nunito",
            "Arial",
            "DejaVu Sans",
            "Liberation Sans",
        )
        self.font_title = tkfont.Font(family=sans, size=25, weight="bold")
        self.font_subtitle = tkfont.Font(family=sans, size=10)
        self.font_h2 = tkfont.Font(family=sans, size=14, weight="bold")
        self.font_body = tkfont.Font(family=sans, size=11)
        self.font_small = tkfont.Font(family=sans, size=9)
        self.font_tiny = tkfont.Font(family=sans, size=8)
        self.font_contact = tkfont.Font(family=sans, size=11, weight="bold")
        self.font_button = tkfont.Font(family=sans, size=10, weight="bold")
        self.font_big = tkfont.Font(family=sans, size=17, weight="bold")

    def _make_blobs(self):
        rng = random.Random(11)
        specs = [
            (-140, 90, 270, 0.20, 0.10, 0.08),
            (1010, -120, 320, 0.20, -0.08, 0.09),
            (780, 600, 250, 0.16, 0.07, -0.07),
            (-90, 590, 240, 0.16, 0.06, 0.08),
            (430, -160, 300, 0.11, -0.05, 0.10),
            (1180, 330, 210, 0.15, -0.07, -0.08),
        ]
        accents = [YELLOW, OLIVE]
        self.blobs = []
        for index, (x, y, radius, strength, vx, vy) in enumerate(specs):
            accent = accents[index % len(accents)]
            self.blobs.append(
                {
                    "x": x,
                    "y": y,
                    "r": radius,
                    "color": blend(WHITE, accent, strength),
                    "halo": blend(WHITE, accent, strength * 0.45),
                    "vx": vx,
                    "vy": vy,
                    "phase": rng.random() * math.tau,
                }
            )

    def _show_registration(self):
        c = self.canvas
        c.delete("all")
        self._draw_background()
        x1, y1, x2, y2 = 330, 150, 850, 610
        draw_shadow(c, x1, y1, x2, y2, 30, spread=20, layers=8)
        rounded_rect(c, x1, y1, x2, y2, 30, fill=CARD, outline="")
        cx = (x1 + x2) / 2
        self._circle_label(cx, 215, 34, YELLOW, "M", self.font_big)
        c.create_text(
            cx, 268, text="Mercury Messenger", fill=INK, font=self.font_title
        )
        c.create_text(
            cx,
            298,
            text="Register to start chatting",
            fill=blend(INK, WHITE, 0.48),
            font=self.font_subtitle,
        )
        c.create_text(
            x1 + 60,
            354,
            text="NICKNAME",
            anchor="w",
            fill=blend(INK, WHITE, 0.35),
            font=self.font_tiny,
        )
        rounded_rect(
            c,
            x1 + 60,
            370,
            x2 - 60,
            424,
            18,
            fill=blend(WHITE, YELLOW, 0.12),
            outline="",
        )
        self.reg_nickname = tk.Entry(
            self,
            bd=0,
            bg=blend(WHITE, YELLOW, 0.12),
            fg=INK,
            insertbackground=INK,
            font=self.font_body,
            highlightthickness=0,
        )
        self.reg_nickname.place(
            x=x1 + 78, y=384, width=(x2 - x1) - 156, height=26
        )
        self.reg_nickname.bind("<Return>", lambda e: self._submit_registration())
        self.reg_status = c.create_text(
            x1 + 60,
            450,
            text="Your nickname is shared with the server.",
            anchor="w",
            fill=blend(INK, WHITE, 0.5),
            font=self.font_small,
        )
        data = shared.get_data("client")
        c.create_text(
            x1 + 60,
            476,
            text=f"Server {data['Server-IP']}:{data['TCP Port']}  ·  Local {data['My-IP']} · UDP {data['UDP Port']}",
            anchor="w",
            fill=blend(INK, WHITE, 0.62),
            font=self.font_tiny,
        )
        self._pill_button(
            x1 + 60,
            510,
            x2 - 60,
            566,
            "Register",
            self._submit_registration,
            fill=YELLOW,
        )
        c.create_text(
            cx,
            590,
            text="You must register before entering the messenger.",
            fill=blend(INK, WHITE, 0.6),
            font=self.font_tiny,
        )
        self.after(120, self._focus_registration)

    def _focus_registration(self):
        if self._alive and self.reg_nickname is not None:
            try:
                self.reg_nickname.focus_force()
            except tk.TclError:
                pass

    def _set_registration_status(self, text, error=False):
        if self.reg_status is not None:
            self.canvas.itemconfigure(
                self.reg_status,
                text=text,
                fill=OLIVE if error else blend(INK, WHITE, 0.5),
            )

    def _submit_registration(self):
        if self._registering or not self._alive:
            return
        nickname = self.reg_nickname.get().strip() if self.reg_nickname else ""
        if not nickname:
            self._set_registration_status(
                "Enter a nickname to continue.", error=True
            )
            self._focus_registration()
            return
        if len(nickname) > 32:
            self._set_registration_status("Use at most 32 characters.", error=True)
            self._focus_registration()
            return
        if not self._start_peer_listener():
            return
        self._registering = True
        self._set_registration_status("Registering with the server...")
        threading.Thread(
            target=self._register_worker, args=(nickname,), daemon=True
        ).start()

    def _register_worker(self, nickname):
        data = shared.get_data("client")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(5)
            sock.connect((data["Server-IP"], data["TCP Port"]))
            shared.send_tcp(
                sock,
                protocol.build_registration(nickname, data["UDP Port"], data["My-IP"]),
            )
            response = protocol.decode_packet(shared._recv_message(sock))
            if response.get("msg_type") != protocol.MSG_REGISTRATION_RESPONSE:
                raise ValueError("unexpected registration response")
            if response.get("code") != protocol.REG_OK:
                reasons = {
                    protocol.REG_FAILED_DUPLICATE_NAME: "That nickname is already taken.",
                    protocol.REG_FAILED_DUPLICATE_IP_PORT: "That address is already registered.",
                }
                reason = reasons.get(
                    response.get("code"), "The server rejected the registration."
                )
                sock.close()
                self.ui_queue.put(lambda m=reason: self._registration_failed(m))
                return
            initial = protocol.decode_packet(shared._recv_message(sock))
            if initial.get("msg_type") != protocol.MSG_INITIAL_USER_LIST:
                raise ValueError("the server did not send the user list")
            shared.send_tcp(
                sock, protocol.build_initial_user_list_ack(protocol.LIST_ACK_OK)
            )
            users = list(initial.get("users", []))
            self.ui_queue.put(
                lambda n=nickname, u=users, s=sock: self._registration_succeeded(
                    n, u, s
                )
            )
        except (OSError, ValueError) as exc:
            try:
                sock.close()
            except OSError:
                pass
            message = str(exc).strip() or "Could not reach the server."
            self.ui_queue.put(lambda m=message: self._registration_failed(m))

    def _registration_failed(self, message):
        self._registering = False
        self._set_registration_status(message, error=True)
        self._focus_registration()

    def _registration_succeeded(self, nickname, users, sock):
        self._registering = False
        self.nickname = nickname
        self.client.Nickname = nickname
        if not hasattr(self.client, "Userlist"):
            self.client.Userlist = []
        self.client.Userlist[:] = [
            dict(user) for user in users if isinstance(user, dict)
        ]
        self.server_socket = sock
        threading.Thread(
            target=self._session_loop, args=(sock,), daemon=True
        ).start()
        self._show_main_ui()
        self._toast("Registered as " + nickname)

    def _show_main_ui(self):
        if self.reg_nickname is not None:
            try:
                self.reg_nickname.destroy()
            except tk.TclError:
                pass
            self.reg_nickname = None
        self.reg_status = None
        self.canvas.delete("all")
        self.broadcast_bg = None
        self.broadcast_glow = None
        self._build()
        self._refresh_contacts()
        self.after(1200, self._auto_refresh)
        if self.entry is not None:
            self.entry.focus_set()

    def _session_loop(self, sock):
        try:
            sock.settimeout(None)
        except OSError:
            pass
        while self._alive:
            try:
                message = protocol.decode_packet(shared._recv_message(sock))
            except (OSError, ValueError):
                break
            msg_type = message.get("msg_type")
            if msg_type == protocol.MSG_UPDATE_USER_LIST:
                removed = list(message.get("removed_users", []))
                added = list(message.get("added_users", []))
                try:
                    shared.send_tcp(
                        sock,
                        protocol.build_update_user_list_ack(protocol.LIST_ACK_OK),
                    )
                except OSError:
                    break
                self.ui_queue.put(
                    lambda r=removed, a=added: self._apply_user_update(r, a)
                )
            elif msg_type == protocol.MSG_MESSAGE:
                nickname = message.get("nickname", "")
                content = message.get("content", "")
                if content:
                    Uidata.add_message(nickname, nickname, content)
                    self.ui_queue.put(
                        lambda: self._refresh_contacts(render_chat=False)
                    )
                try:
                    shared.send_tcp(
                        sock, protocol.build_ack_message(protocol.MSG_ACK_OK)
                    )
                except OSError:
                    break
            elif msg_type == protocol.MSG_BROADCAST:
                nickname = message.get("nickname", "")
                content = message.get("content", "")
                if content:
                    Uidata.add_message("__broadcast__", nickname, content)
                    self.ui_queue.put(
                        lambda n=nickname, c=content: self._toast(f"{n}: {c}")
                    )
        try:
            sock.close()
        except OSError:
            pass

    def _apply_user_update(self, removed, added):
        if not hasattr(self.client, "Userlist"):
            self.client.Userlist = []
        users = self.client.Userlist
        removed_names = {
            user.get("nickname") for user in removed if isinstance(user, dict)
        }
        if removed_names:
            users[:] = [
                user for user in users if user.get("nickname") not in removed_names
            ]
        for user in added:
            if not isinstance(user, dict):
                continue
            existing = next(
                (
                    item
                    for item in users
                    if item.get("nickname") == user.get("nickname")
                ),
                None,
            )
            if existing is not None:
                existing.update(user)
            else:
                users.append(dict(user))
        self._refresh_contacts(render_chat=False)

    def _start_peer_listener(self):
        if self.peer_listener is not None:
            return True
        data = shared.get_data("client")
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("", data["UDP Port"]))
            listener.listen()
        except OSError as exc:
            listener.close()
            self._set_registration_status(
                f"Could not open chat port {data['UDP Port']}: {exc}", error=True
            )
            return False
        self.peer_listener = listener
        threading.Thread(
            target=self._peer_accept_loop, args=(listener,), daemon=True
        ).start()
        return True

    def _peer_accept_loop(self, listener):
        while self._alive:
            try:
                sock, address = listener.accept()
            except OSError:
                break
            threading.Thread(
                target=self._handle_incoming, args=(sock, address), daemon=True
            ).start()

    def _handle_incoming(self, sock, address):
        try:
            sock.settimeout(5)
            while self._alive:
                try:
                    message = protocol.decode_packet(shared._recv_message(sock))
                except (OSError, ValueError, ConnectionError):
                    break
                msg_type = message.get("msg_type")
                if msg_type == protocol.MSG_UPDATE_USER_LIST:
                    removed = list(message.get("removed_users", []))
                    added = list(message.get("added_users", []))
                    self.ui_queue.put(
                        lambda r=removed, a=added: self._apply_user_update(r, a)
                    )
                    try:
                        shared.send_tcp(
                            sock,
                            protocol.build_update_user_list_ack(
                                protocol.LIST_ACK_OK
                            ),
                        )
                    except OSError:
                        break
                elif msg_type == protocol.MSG_INITIAL_USER_LIST:
                    users = list(message.get("users", []))
                    self.ui_queue.put(
                        lambda u=users: self._replace_userlist(u)
                    )
                    try:
                        shared.send_tcp(
                            sock,
                            protocol.build_initial_user_list_ack(
                                protocol.LIST_ACK_OK
                            ),
                        )
                    except OSError:
                        break
                elif msg_type == protocol.MSG_MESSAGE:
                    nickname = message.get("nickname", "")
                    content = message.get("content", "")
                    if content:
                        Uidata.add_message(nickname, nickname, content)
                        self.ui_queue.put(
                            lambda: self._refresh_contacts(render_chat=False)
                        )
                    try:
                        shared.send_tcp(
                            sock,
                            protocol.build_ack_message(protocol.MSG_ACK_OK),
                        )
                    except OSError:
                        break
                elif msg_type == protocol.MSG_BROADCAST:
                    nickname = message.get("nickname", "")
                    content = message.get("content", "")
                    if content:
                        Uidata.add_message("__broadcast__", nickname, content)
                        self.ui_queue.put(
                            lambda n=nickname, c=content: self._toast(f"{n}: {c}")
                        )
                elif msg_type == protocol.MSG_BUILD_CONNECTION:
                    try:
                        shared.send_tcp(
                            sock,
                            protocol.build_ack_connection(protocol.CONN_ACK_OK),
                        )
                    except OSError:
                        break
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def _replace_userlist(self, users):
        if not hasattr(self.client, "Userlist"):
            self.client.Userlist = []
        self.client.Userlist[:] = [
            dict(user) for user in users if isinstance(user, dict)
        ]
        self._refresh_contacts(render_chat=False)

    def _build(self):
        c = self.canvas
        self._draw_background()
        self._circle_label(58, 58, 26, YELLOW, "M", self.font_h2)
        c.create_text(
            98, 44, text="Mercury Messenger", anchor="w", fill=INK, font=self.font_title
        )
        c.create_text(
            100,
            76,
            text="Group chat, reimagined",
            anchor="w",
            fill=blend(INK, WHITE, 0.52),
            font=self.font_subtitle,
        )
        self._build_broadcast_button()
        for x1, y1, x2, y2 in ((28, 120, 348, 732), (364, 120, 1152, 732)):
            draw_shadow(c, x1, y1, x2, y2, 26)
            rounded_rect(c, x1, y1, x2, y2, 26, fill=CARD, outline="")
        c.create_text(
            52,
            150,
            text="CONTACTS",
            anchor="w",
            fill=blend(INK, WHITE, 0.35),
            font=self.font_tiny,
        )
        c.create_text(52, 172, text="People", anchor="w", fill=INK, font=self.font_h2)
        self._circle_button(316, 160, 18, YELLOW, "+", self._open_add_contact)
        c.create_line(48, 196, 328, 196, fill=blend(INK, WHITE, 0.86), width=1)
        self.contact_canvas = tk.Canvas(
            self, bg=CARD, highlightthickness=0, bd=0
        )
        self.contact_canvas.place(x=40, y=208, width=296, height=508)
        self.contact_canvas.bind(
            "<MouseWheel>", lambda e: self.contact_canvas.yview_scroll(
                int(-e.delta / 120), "units"
            )
        )
        self.contact_canvas.bind(
            "<Button-4>", lambda e: self.contact_canvas.yview_scroll(-2, "units")
        )
        self.contact_canvas.bind(
            "<Button-5>", lambda e: self.contact_canvas.yview_scroll(2, "units")
        )
        self._render_chat_header()
        self.chat_canvas = tk.Canvas(self, bg=CARD, highlightthickness=0, bd=0)
        self.chat_canvas.place(x=380, y=200, width=756, height=436)
        self.chat_canvas.bind(
            "<MouseWheel>",
            lambda e: self.chat_canvas.yview_scroll(int(-e.delta / 120), "units"),
        )
        self.chat_canvas.bind(
            "<Button-4>", lambda e: self.chat_canvas.yview_scroll(-2, "units")
        )
        self.chat_canvas.bind(
            "<Button-5>", lambda e: self.chat_canvas.yview_scroll(2, "units")
        )
        rounded_rect(
            c, 380, 652, 1136, 716, 22, fill=blend(WHITE, YELLOW, 0.10), outline=""
        )
        self.entry = tk.Entry(
            self,
            bd=0,
            bg=blend(WHITE, YELLOW, 0.10),
            fg=INK,
            insertbackground=INK,
            font=self.font_body,
            highlightthickness=0,
        )
        self.entry.place(x=400, y=670, width=620, height=28)
        self.entry.bind("<Return>", lambda e: self._send_current())
        self._pill_button(
            1048, 658, 1124, 710, "Send", self._send_current, fill=YELLOW
        )

    def _circle_label(self, cx, cy, radius, fill, text, font):
        self.canvas.create_oval(
            cx - radius, cy - radius, cx + radius, cy + radius, fill=fill, outline=""
        )
        self.canvas.create_text(cx, cy, text=text, fill=INK, font=font)

    def _circle_button(self, cx, cy, radius, fill, text, command):
        tag = f"circle{self._id_counter}"
        self._id_counter += 1
        circle = self.canvas.create_oval(
            cx - radius,
            cy - radius,
            cx + radius,
            cy + radius,
            fill=fill,
            outline="",
            tags=(tag,),
        )
        self.canvas.create_text(cx, cy, text=text, fill=INK, font=self.font_h2, tags=(tag,))
        hover = blend(YELLOW, OLIVE, 0.30)
        self.canvas.tag_bind(
            tag, "<Enter>", lambda e: self.canvas.itemconfigure(circle, fill=hover)
        )
        self.canvas.tag_bind(
            tag, "<Leave>", lambda e: self.canvas.itemconfigure(circle, fill=fill)
        )
        self.canvas.tag_bind(tag, "<Button-1>", lambda e: command())
        return tag

    def _pill_button(self, x1, y1, x2, y2, text, command, fill=YELLOW):
        tag = f"pill{self._id_counter}"
        self._id_counter += 1
        background = rounded_rect(
            self.canvas, x1, y1, x2, y2, 18, fill=fill, outline="", tags=(tag,)
        )
        self.canvas.create_text(
            (x1 + x2) / 2,
            (y1 + y2) / 2,
            text=text,
            fill=INK,
            font=self.font_button,
            tags=(tag,),
        )
        self.canvas.tag_bind(
            tag,
            "<Enter>",
            lambda e: self.canvas.itemconfigure(
                background, fill=blend(fill, INK, 0.08)
            ),
        )
        self.canvas.tag_bind(
            tag, "<Leave>", lambda e: self.canvas.itemconfigure(background, fill=fill)
        )
        self.canvas.tag_bind(tag, "<Button-1>", lambda e: command())
        return tag

    def _build_broadcast_button(self):
        c = self.canvas
        x1, y1, x2, y2 = 952, 34, 1148, 86
        draw_shadow(c, x1, y1, x2, y2, 26, spread=10, layers=5)
        self.broadcast_glow = rounded_rect(
            c, x1 - 3, y1 - 3, x2 + 3, y2 + 3, 29, fill="", outline=OLIVE, width=2
        )
        self.broadcast_bg = rounded_rect(
            c, x1, y1, x2, y2, 26, fill=YELLOW, outline=""
        )
        text = c.create_text(
            (x1 + x2) / 2,
            (y1 + y2) / 2,
            text="BROADCAST",
            fill=INK,
            font=self.font_button,
        )
        tag = "broadcastbtn"
        for item in (self.broadcast_glow, self.broadcast_bg, text):
            c.itemconfigure(item, tags=(tag,))
        c.tag_bind(tag, "<Button-1>", lambda e: self._open_broadcast())

    def _draw_background(self):
        c = self.canvas
        c.delete("bg")
        for blob in self.blobs:
            bob = math.sin(self._t * 0.7 + blob["phase"]) * 12
            x = blob["x"]
            y = blob["y"] + bob
            r = blob["r"]
            c.create_oval(
                x - r * 1.07,
                y - r * 1.07,
                x + r * 1.07,
                y + r * 1.07,
                fill=blob["halo"],
                outline="",
                tags="bg",
            )
            c.create_oval(
                x - r, y - r, x + r, y + r, fill=blob["color"], outline="", tags="bg"
            )
        c.tag_lower("bg")

    def _update_blobs(self):
        for blob in self.blobs:
            blob["x"] += blob["vx"]
            blob["y"] += blob["vy"]
            if blob["x"] < -blob["r"] * 1.6:
                blob["vx"] = abs(blob["vx"])
            if blob["x"] > self.W + blob["r"] * 1.6:
                blob["vx"] = -abs(blob["vx"])
            if blob["y"] < -blob["r"] * 1.6:
                blob["vy"] = abs(blob["vy"])
            if blob["y"] > self.H + blob["r"] * 1.6:
                blob["vy"] = -abs(blob["vy"])

    def _pulse_broadcast(self):
        if not self.broadcast_bg:
            return
        glow = 0.5 + 0.5 * math.sin(self._t * 2.2)
        self.canvas.itemconfigure(
            self.broadcast_bg, fill=blend(YELLOW, OLIVE, 0.12 + 0.22 * glow)
        )
        self.canvas.itemconfigure(
            self.broadcast_glow,
            outline=blend(YELLOW, OLIVE, 0.75 - 0.35 * glow),
        )

    def _tick(self):
        if not self._alive:
            return
        self._t += 0.06
        self._update_blobs()
        self._draw_background()
        self._pulse_broadcast()
        self._drain_queue()
        self.after(45, self._tick)

    def _drain_queue(self):
        while True:
            try:
                task = self.ui_queue.get_nowait()
            except queue.Empty:
                return
            try:
                task()
            except Exception:
                pass

    def _auto_refresh(self):
        if not self._alive:
            return
        self._refresh_contacts(render_chat=False)
        self.after(2000, self._auto_refresh)

    def _refresh_contacts(self, render_chat=True):
        if not self._alive or not hasattr(self, "contact_canvas"):
            return
        stored = {
            contact["nickname"]: dict(contact)
            for contact in Uidata.get_contacts()
            if contact.get("nickname")
        }
        online = {}
        for user in list(getattr(self.client, "Userlist", [])):
            if isinstance(user, dict) and user.get("nickname"):
                online[user["nickname"]] = user
        merged = {}
        for name, contact in stored.items():
            contact["online"] = name in online
            if name in online:
                contact["ip_addr"] = online[name].get(
                    "ip_addr", contact.get("ip_addr")
                )
                contact["udp_port"] = online[name].get(
                    "udp_port", contact.get("udp_port")
                )
            merged[name] = contact
        self.online = online
        self.contacts = sorted(
            merged.values(), key=lambda c: (not c.get("online"), c["nickname"].lower())
        )
        names = [contact["nickname"] for contact in self.contacts]
        previous = self.selected
        if self.selected not in names:
            self.selected = names[0] if names else None
        self._render_contacts()
        self._render_chat_header()
        if render_chat or self.selected != previous:
            self._render_chat()

    def _render_contacts(self):
        c = self.contact_canvas
        c.delete("all")
        width = 296
        if not self.contacts:
            c.create_text(
                width / 2,
                120,
                text="No contacts yet",
                fill=blend(INK, WHITE, 0.5),
                font=self.font_body,
            )
            c.create_text(
                width / 2,
                142,
                text="Tap + and type a username",
                fill=blend(INK, WHITE, 0.62),
                font=self.font_small,
            )
            c.configure(scrollregion=(0, 0, width, 260))
            return
        y = 0
        for contact in self.contacts:
            self._draw_contact_row(c, contact, y, width)
            y += 66
        c.configure(scrollregion=(0, 0, width, max(y, 1)))

    def _draw_contact_row(self, canvas, contact, y, width):
        name = contact["nickname"]
        selected = name == self.selected
        tag = f"contact:{name}"
        background = (
            blend(WHITE, YELLOW, 0.38) if selected else CARD
        )
        row = rounded_rect(
            canvas, 0, y + 2, width, y + 62, 18, fill=background, outline="", tags=(tag,)
        )
        avatar = YELLOW if contact.get("online") else blend(WHITE, OLIVE, 0.22)
        canvas.create_oval(
            14, y + 14, 54, y + 54, fill=avatar, outline="", tags=(tag,)
        )
        canvas.create_text(
            34,
            y + 34,
            text=name[:1].upper(),
            fill=INK,
            font=self.font_contact,
            tags=(tag,),
        )
        canvas.create_text(
            66,
            y + 24,
            text=name,
            anchor="w",
            fill=INK,
            font=self.font_contact,
            tags=(tag,),
        )
        status = "Online" if contact.get("online") else "Offline"
        canvas.create_text(
            66,
            y + 42,
            text=status,
            anchor="w",
            fill=blend(INK, WHITE, 0.45),
            font=self.font_small,
            tags=(tag,),
        )
        dot = OLIVE if contact.get("online") else blend(WHITE, INK, 0.22)
        canvas.create_oval(
            width - 26, y + 28, width - 18, y + 36, fill=dot, outline="", tags=(tag,)
        )
        hover = blend(WHITE, YELLOW, 0.16)
        canvas.tag_bind(
            tag,
            "<Enter>",
            lambda e: canvas.itemconfigure(row, fill=background if selected else hover),
        )
        canvas.tag_bind(
            tag,
            "<Leave>",
            lambda e: canvas.itemconfigure(row, fill=background),
        )
        canvas.tag_bind(tag, "<Button-1>", lambda e: self._select_contact(name))

    def _render_chat_header(self):
        c = self.canvas
        c.delete("chatheader")
        if not self.selected:
            return
        contact = next(
            (item for item in self.contacts if item["nickname"] == self.selected), None
        )
        c.create_oval(392, 138, 432, 178, fill=YELLOW, outline="", tags="chatheader")
        c.create_text(
            412,
            158,
            text=self.selected[:1].upper(),
            fill=INK,
            font=self.font_contact,
            tags="chatheader",
        )
        c.create_text(
            446,
            148,
            text=self.selected,
            anchor="w",
            fill=INK,
            font=self.font_h2,
            tags="chatheader",
        )
        status = "Online" if contact and contact.get("online") else "Offline"
        c.create_text(
            446,
            168,
            text=status,
            anchor="w",
            fill=blend(INK, WHITE, 0.45),
            font=self.font_small,
            tags="chatheader",
        )
        c.create_line(
            380, 196, 1136, 196, fill=blend(INK, WHITE, 0.88), width=1, tags="chatheader"
        )

    def _render_chat(self):
        c = self.chat_canvas
        c.delete("all")
        width = 756
        if not self.selected:
            c.create_text(
                width / 2,
                200,
                text="Select a contact",
                fill=blend(INK, WHITE, 0.45),
                font=self.font_big,
            )
            c.create_text(
                width / 2,
                228,
                text="Your conversations live here.",
                fill=blend(INK, WHITE, 0.62),
                font=self.font_body,
            )
            c.configure(scrollregion=(0, 0, width, 440))
            return
        messages = Uidata.get_chat(self.selected)
        if not messages:
            c.create_text(
                width / 2,
                200,
                text="Say hello to " + self.selected,
                fill=blend(INK, WHITE, 0.45),
                font=self.font_big,
            )
            c.create_text(
                width / 2,
                228,
                text="Messages are saved on this device.",
                fill=blend(INK, WHITE, 0.62),
                font=self.font_body,
            )
            c.configure(scrollregion=(0, 0, width, 440))
            return
        y = 8
        pad = 14
        line_height = self.font_body.metrics("linespace")
        max_text = 420
        for message in messages:
            text = message.get("text", "")
            sender = message.get("sender", "")
            is_me = sender == self.nickname
            lines = wrap_text(text, self.font_body, max_text)
            text_width = max(self.font_body.measure(line) for line in lines)
            bubble_width = min(max_text, max(text_width, 70)) + 2 * pad
            bubble_height = len(lines) * line_height + 2 * pad
            x = width - 24 - bubble_width if is_me else 24
            fill = YELLOW if is_me else blend(WHITE, OLIVE, 0.14)
            rounded_rect(
                c, x, y, x + bubble_width, y + bubble_height, 18, fill=fill, outline=""
            )
            c.create_text(
                x + pad,
                y + pad,
                text="\n".join(lines),
                anchor="nw",
                fill=INK,
                font=self.font_body,
                justify="left",
            )
            label = self._format_time(message.get("time"))
            if is_me:
                c.create_text(
                    x + bubble_width,
                    y + bubble_height + 3,
                    text=label,
                    anchor="ne",
                    fill=blend(INK, WHITE, 0.55),
                    font=self.font_tiny,
                )
            else:
                prefix = (sender + " · ") if sender else ""
                c.create_text(
                    x,
                    y + bubble_height + 3,
                    text=prefix + label,
                    anchor="nw",
                    fill=blend(INK, WHITE, 0.55),
                    font=self.font_tiny,
                )
            y += bubble_height + 20
        c.configure(scrollregion=(0, 0, width, max(y, 440)))
        c.yview_moveto(1.0)

    def _format_time(self, value):
        if not value:
            return ""
        try:
            return datetime.fromisoformat(value).strftime("%H:%M")
        except ValueError:
            return ""

    def _select_contact(self, nickname):
        self.selected = nickname
        self._render_contacts()
        self._render_chat_header()
        self._render_chat()
        if self.entry:
            self.entry.focus_set()

    def _send_current(self):
        text = self.entry.get().strip()
        if not text:
            return
        if not self.selected:
            self._toast("Add a contact first")
            return
        self.entry.delete(0, "end")
        self._send_chat(self.selected, text)

    def _send_chat(self, nickname, text):
        Uidata.add_message(nickname, self.nickname, text)
        if nickname == self.selected:
            self._render_chat()
        threading.Thread(
            target=self._network_send_chat, args=(nickname, text), daemon=True
        ).start()

    def _resolve(self, nickname):
        for user in list(getattr(self.client, "Userlist", [])):
            if isinstance(user, dict) and user.get("nickname") == nickname:
                ip = user.get("ip_addr")
                port = user.get("udp_port")
                if ip and port:
                    return str(ip), int(port)
        contact = next(
            (
                item
                for item in Uidata.get_contacts()
                if item.get("nickname") == nickname
            ),
            None,
        )
        if contact and contact.get("ip_addr") and contact.get("udp_port"):
            return str(contact["ip_addr"]), int(contact["udp_port"])
        return None

    def _network_send_chat(self, nickname, text):
        info = self._resolve(nickname)
        if not info:
            self.ui_queue.put(
                lambda: self._toast("Saved locally · no address for " + nickname)
            )
            return
        ip, port = info
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(2.5)
                sock.connect((ip, port))
                shared.send_tcp(sock, protocol.build_message(self.nickname, text))
            self.ui_queue.put(lambda: self._toast("Message sent to " + nickname))
        except OSError:
            self.ui_queue.put(
                lambda: self._toast("Saved locally · " + nickname + " is offline")
            )

    def _broadcast(self, text):
        text = (text or "").strip()
        if not text:
            return
        Uidata.add_message("__broadcast__", self.nickname, text)
        threading.Thread(
            target=self._network_broadcast, args=(text,), daemon=True
        ).start()

    def _network_broadcast(self, text):
        packet = protocol.build_broadcast(self.nickname, text)
        data = shared.get_data("client")
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(2.5)
                sock.connect((data["Server-IP"], data["TCP Port"]))
                shared.send_tcp(sock, packet)
            self.ui_queue.put(lambda: self._toast("Broadcast sent to the server"))
            return
        except OSError:
            pass
        sent = 0
        for contact in self.contacts:
            info = self._resolve(contact["nickname"])
            if not info:
                continue
            ip, port = info
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.settimeout(2.0)
                    sock.connect((ip, port))
                    shared.send_tcp(sock, packet)
                sent += 1
            except OSError:
                continue
        self.ui_queue.put(
            lambda count=sent: self._toast(f"Broadcast sent to {count} contact(s)")
        )

    def _toast(self, text):
        c = self.canvas
        c.delete("toast")
        if self._toast_after:
            try:
                self.after_cancel(self._toast_after)
            except tk.TclError:
                pass
        x = self.W / 2
        y = self.H - 30
        width = self.font_small.measure(text) + 44
        rounded_rect(
            c, x - width / 2, y - 18, x + width / 2, y + 18, 18, fill=INK, outline="", tags="toast"
        )
        c.create_text(x, y, text=text, fill=WHITE, font=self.font_small, tags="toast")
        self._toast_after = self.after(2600, lambda: c.delete("toast"))

    def _open_add_contact(self):
        AddContactDialog(self)

    def _open_broadcast(self):
        BroadcastDialog(self)

    def _close(self):
        self._alive = False
        if self.server_socket is not None:
            if self.nickname:
                try:
                    shared.send_tcp(
                        self.server_socket,
                        protocol.build_deregistration(self.nickname),
                    )
                except OSError:
                    pass
            try:
                self.server_socket.close()
            except OSError:
                pass
            self.server_socket = None
        if self.peer_listener is not None:
            try:
                self.peer_listener.close()
            except OSError:
                pass
            self.peer_listener = None
        if self._toast_after is not None:
            try:
                self.after_cancel(self._toast_after)
            except tk.TclError:
                pass
            self._toast_after = None
        self.destroy()


class BaseDialog(tk.Toplevel):
    def __init__(self, app, width, height):
        super().__init__(app)
        self.app = app
        self.width = width
        self.height = height
        self.overrideredirect(True)
        try:
            self.attributes("-alpha", 0.98)
        except tk.TclError:
            pass
        self.configure(bg=blend(WHITE, YELLOW, 0.05))
        app.update_idletasks()
        x = app.winfo_rootx() + (app.winfo_width() - width) // 2
        y = app.winfo_rooty() + (app.winfo_height() - height) // 2
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.transient(app)
        self.canvas = tk.Canvas(
            self,
            width=width,
            height=height,
            bg=blend(WHITE, YELLOW, 0.05),
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self.bind("<Escape>", lambda e: self._close())
        self.after(10, self._activate)

    def _activate(self):
        self.lift()
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.focus_force()
        for child in self.winfo_children():
            if isinstance(child, tk.Entry):
                child.focus_force()
                break

    def _button(self, x1, y1, x2, y2, text, command, fill):
        tag = f"dialog{id(command)}"
        background = rounded_rect(
            self.canvas, x1, y1, x2, y2, 16, fill=fill, outline="", tags=(tag,)
        )
        self.canvas.create_text(
            (x1 + x2) / 2,
            (y1 + y2) / 2,
            text=text,
            fill=INK,
            font=self.app.font_button,
            tags=(tag,),
        )
        self.canvas.tag_bind(
            tag,
            "<Enter>",
            lambda e: self.canvas.itemconfigure(
                background, fill=blend(fill, INK, 0.08)
            ),
        )
        self.canvas.tag_bind(
            tag, "<Leave>", lambda e: self.canvas.itemconfigure(background, fill=fill)
        )
        self.canvas.tag_bind(tag, "<Button-1>", lambda e: command())

    def _close(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


class BroadcastDialog(BaseDialog):
    def __init__(self, app):
        width, height = 560, 300
        super().__init__(app, width, height)
        c = self.canvas
        draw_shadow(c, 24, 16, width - 24, height - 24, 26, spread=14, layers=6)
        rounded_rect(c, 24, 16, width - 24, height - 24, 26, fill=CARD, outline="")
        c.create_text(
            52,
            52,
            text="BROADCAST",
            anchor="w",
            fill=OLIVE,
            font=self.app.font_tiny,
        )
        c.create_text(
            52,
            80,
            text="Message everyone",
            anchor="w",
            fill=INK,
            font=self.app.font_big,
        )
        c.create_text(
            52,
            108,
            text="This will be sent to all connected users.",
            anchor="w",
            fill=blend(INK, WHITE, 0.5),
            font=self.app.font_small,
        )
        rounded_rect(
            c, 52, 136, width - 52, 188, 18, fill=blend(WHITE, YELLOW, 0.12), outline=""
        )
        self.entry = tk.Entry(
            self,
            bd=0,
            bg=blend(WHITE, YELLOW, 0.12),
            fg=INK,
            insertbackground=INK,
            font=self.app.font_body,
            highlightthickness=0,
        )
        self.entry.place(x=70, y=152, width=width - 140, height=24)
        self.entry.bind("<Return>", lambda e: self._send())
        self._button(52, 210, 172, 254, "Cancel", self._close, blend(WHITE, OLIVE, 0.18))
        self._button(width - 172, 210, width - 52, 254, "Send", self._send, YELLOW)
        self.entry.focus_force()

    def _send(self):
        text = self.entry.get().strip()
        if not text:
            return
        self.app._broadcast(text)
        self._close()


class AddContactDialog(BaseDialog):
    def __init__(self, app):
        width, height = 520, 380
        super().__init__(app, width, height)
        c = self.canvas
        draw_shadow(c, 24, 16, width - 24, height - 24, 26, spread=14, layers=6)
        rounded_rect(c, 24, 16, width - 24, height - 24, 26, fill=CARD, outline="")
        c.create_text(
            52,
            52,
            text="NEW CONTACT",
            anchor="w",
            fill=OLIVE,
            font=self.app.font_tiny,
        )
        c.create_text(
            52, 80, text="Add by username", anchor="w", fill=INK, font=self.app.font_big
        )
        c.create_text(
            52,
            108,
            text="Type a nickname; the address is filled from the user list.",
            anchor="w",
            fill=blend(INK, WHITE, 0.5),
            font=self.app.font_small,
        )
        c.create_text(
            52,
            150,
            text="NICKNAME",
            anchor="w",
            fill=blend(INK, WHITE, 0.35),
            font=self.app.font_tiny,
        )
        rounded_rect(
            c,
            52,
            166,
            width - 52,
            212,
            16,
            fill=blend(WHITE, YELLOW, 0.10),
            outline="",
        )
        self.nickname = tk.Entry(
            self,
            bd=0,
            bg=blend(WHITE, YELLOW, 0.10),
            fg=INK,
            insertbackground=INK,
            font=self.app.font_body,
            highlightthickness=0,
        )
        self.nickname.place(x=70, y=182, width=width - 140, height=24)
        self.nickname.bind("<KeyRelease>", lambda e: self._update_hint())
        self.hint = c.create_text(
            52,
            232,
            text="",
            anchor="w",
            fill=blend(INK, WHITE, 0.5),
            font=self.app.font_small,
        )
        self.error = c.create_text(
            52,
            258,
            text="",
            anchor="w",
            fill=OLIVE,
            font=self.app.font_small,
        )
        self._button(52, 286, 172, 332, "Cancel", self._close, blend(WHITE, OLIVE, 0.18))
        self._button(
            width - 172, 286, width - 52, 332, "Add contact", self._add, YELLOW
        )
        self._update_hint()
        self.nickname.focus_force()

    def _users(self):
        return [
            user
            for user in list(getattr(self.app.client, "Userlist", []))
            if isinstance(user, dict) and user.get("nickname")
        ]

    def _lookup(self, nickname):
        wanted = nickname.lower()
        for user in self._users():
            if str(user.get("nickname", "")).lower() == wanted:
                return user
        return None

    def _update_hint(self):
        text = self.nickname.get().strip()
        self.canvas.itemconfigure(self.error, text="")
        if not text:
            names = [
                user["nickname"]
                for user in self._users()
                if user.get("nickname") != self.app.nickname
            ]
            if names:
                preview = ", ".join(names[:4])
                self.canvas.itemconfigure(
                    self.hint,
                    text="Online now: " + preview,
                    fill=blend(INK, WHITE, 0.5),
                )
            else:
                self.canvas.itemconfigure(
                    self.hint,
                    text="No other users are online right now.",
                    fill=blend(INK, WHITE, 0.5),
                )
            return
        user = self._lookup(text)
        if user is not None:
            ip_addr = user.get("ip_addr") or "unknown IP"
            port = user.get("udp_port") or "unknown port"
            self.canvas.itemconfigure(
                self.hint,
                text=f"Autofilled: {ip_addr} · port {port}",
                fill=OLIVE,
            )
            return
        partial = [
            user["nickname"]
            for user in self._users()
            if user["nickname"].lower().startswith(text.lower())
            and user["nickname"].lower() != text.lower()
        ]
        if partial:
            self.canvas.itemconfigure(
                self.hint,
                text="Did you mean: " + ", ".join(partial[:3]),
                fill=blend(INK, WHITE, 0.5),
            )
        else:
            self.canvas.itemconfigure(
                self.hint,
                text="No matching user in the user list.",
                fill=blend(INK, WHITE, 0.5),
            )

    def _add(self):
        text = self.nickname.get().strip()
        if not text:
            self.canvas.itemconfigure(self.error, text="A username is required.")
            return
        user = self._lookup(text)
        if user is not None:
            nickname = user["nickname"]
            try:
                Uidata.add_contact(
                    nickname, user.get("ip_addr", ""), user.get("udp_port")
                )
            except ValueError as exc:
                self.canvas.itemconfigure(self.error, text=str(exc))
                return
            self.app._refresh_contacts(render_chat=False)
            self.app._select_contact(nickname)
            self.app._toast("Added " + nickname)
            self._close()
            return
        existing = next(
            (
                contact
                for contact in Uidata.get_contacts()
                if str(contact.get("nickname", "")).lower() == text.lower()
            ),
            None,
        )
        if existing is not None:
            self.app._refresh_contacts(render_chat=False)
            self.app._select_contact(existing["nickname"])
            self.app._toast(existing["nickname"] + " is offline")
            self._close()
            return
        self.canvas.itemconfigure(
            self.error, text="No user named " + text + " in the user list."
        )


def main(client_module=None):
    app = MercuryMessenger(client_module)
    app.mainloop()


if __name__ == "__main__":
    main()
