import html
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .models import Listing

API = "https://api.telegram.org/bot{token}/{method}"


def format_message(l: Listing, kind: str, old_price: int | None) -> str:
    price = f"€{l.price}" if l.price else "price ?"
    head = "🆕 New room" if kind == "new" else f"📉 Price drop (was €{old_price})"
    extras = ", ".join(f"{k}: {v}" for k, v in l.extras.items() if v)
    return (f"<b>{head}</b> · {html.escape(l.town)}\n"
            f"<b>{html.escape(l.title)}</b>\n{price} · {html.escape(l.room_type or '-')}"
            f"{' · ' + html.escape(extras) if extras else ''}\n"
            f"{'posted ' + l.date[:16] + ' ' if l.date else ''}on {l.source}"
            f"{' · area ' + html.escape(l.area) if l.area else ''}\n{l.url}")


def recipients() -> dict[str, str]:
    """People who get alerts, from .env:
        TELEGRAM_CHATS=me:111111111,friend:222222222   (name:chat_id, comma separated)
    or the older single  TELEGRAM_CHAT_ID=111111111  (then the only person is "me")."""
    out = {}
    for part in os.environ.get("TELEGRAM_CHATS", "").split(","):
        if ":" in part:
            name, chat = part.split(":", 1)
            out[name.strip()] = chat.strip()
    if not out and os.environ.get("TELEGRAM_CHAT_ID"):
        out["me"] = os.environ["TELEGRAM_CHAT_ID"].strip()
    return out


def _markup(button: tuple[str, str] | None) -> dict:
    if not button:
        return {}
    label, url = button
    return {"reply_markup": json.dumps({"inline_keyboard": [[{"text": label, "web_app": {"url": url}}]]})}


class Telegram:
    def __init__(self):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN")
        self.people = recipients()

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.people)

    def chats_for(self, names: list[str] | None) -> list[str]:
        """Chat ids for an area's  notify = [...]  list; no list means everyone."""
        if not names:
            return list(self.people.values())
        missing = [n for n in names if n not in self.people]
        if missing:
            print(f"notify: {missing} not in TELEGRAM_CHATS, skipped")
        return [self.people[n] for n in names if n in self.people]

    def _call(self, method: str, **params):
        data = urllib.parse.urlencode(params).encode()
        req = urllib.request.Request(API.format(token=self.token, method=method), data=data)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:  # surface Telegram's reason, e.g. "can't parse entities"
            raise RuntimeError(f"Telegram {e.code}: {e.read().decode(errors='replace')[:300]}") from None

    def send_text(self, text: str, chats: list[str], button: tuple[str, str] | None = None):
        """button = (label, url): opens the room list inside Telegram (Mini App)."""
        extra = _markup(button)
        for chat in chats:
            self._call("sendMessage", chat_id=chat, text=text, parse_mode="HTML",
                       disable_web_page_preview="true", **extra)

    def send(self, l: Listing, kind: str, old_price: int | None, chats: list[str],
             button: tuple[str, str] | None = None):
        text = format_message(l, kind, old_price)
        extra = _markup(button)
        for chat in chats:
            if l.image:
                try:
                    self._call("sendPhoto", chat_id=chat, photo=l.image, caption=text, parse_mode="HTML", **extra)
                    continue
                except Exception:
                    pass  # fall back to text if Telegram can't fetch the photo
            self._call("sendMessage", chat_id=chat, text=text, parse_mode="HTML", **extra)

    def set_menu_button(self, label: str, url: str):
        """The button next to the message box that opens the room list, for everyone."""
        return self._call("setChatMenuButton", menu_button=json.dumps(
            {"type": "web_app", "text": label, "web_app": {"url": url}}))

    def recent_chats(self) -> list[tuple[str, str]]:
        """(chat_id, name) of everyone who recently messaged the bot."""
        seen = {}
        for u in self._call("getUpdates").get("result", []):
            msg = u.get("message") or u.get("my_chat_member") or {}
            chat = msg.get("chat") or {}
            if chat.get("id"):
                name = chat.get("title") or " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")]))
                seen[str(chat["id"])] = f"{name} (@{chat['username']})" if chat.get("username") else name
        return list(seen.items())
