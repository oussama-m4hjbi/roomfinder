import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .models import Listing, slug

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    key TEXT PRIMARY KEY, source TEXT, title TEXT, url TEXT, town TEXT,
    price INTEGER, posted TEXT, room_type TEXT, extras TEXT,
    first_seen TEXT, last_seen TEXT, notified INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS price_history (key TEXT, price INTEGER, seen TEXT);
CREATE TABLE IF NOT EXISTS seeded (area TEXT, source TEXT, at TEXT, PRIMARY KEY (area, source));
"""


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(path)
        self.con.executescript(SCHEMA)
        # Databases from before areas existed: Subito around Dalmine was already seeded.
        if (not self.con.execute("SELECT 1 FROM seeded").fetchone()
                and self.con.execute("SELECT 1 FROM listings WHERE source='subito'").fetchone()):
            self.mark_seeded("Dalmine", "subito")
            self.commit()
        if "image" not in [c[1] for c in self.con.execute("PRAGMA table_info(listings)")]:
            self.con.execute("ALTER TABLE listings ADD COLUMN image TEXT")
        if "seeded" not in [c[1] for c in self.con.execute("PRAGMA table_info(listings)")]:
            # 1 = saved during a first run (was already online), 0 = caught as new by the watcher
            self.con.execute("ALTER TABLE listings ADD COLUMN seeded INTEGER DEFAULT 1")
        # (source, town) pairs we already hold listings for: those towns count as seeded
        self.known_towns = {(src, slug(town)) for src, town in
                            self.con.execute("SELECT DISTINCT source, town FROM listings")}

    def town_seeded(self, area: str, source: str, town: str) -> bool:
        return self.is_seeded(area, f"{source}:{town}") or (source, slug(town)) in self.known_towns

    def area_listings(self, sources: list[str], towns: list[str], max_price: int | None) -> list[dict]:
        """Everything stored for these towns, newest first-seen first."""
        wanted = {slug(t) for t in towns}
        rows = self.con.execute(
            "SELECT source, title, url, town, price, posted, first_seen, last_seen FROM listings "
            "WHERE source IN (%s) ORDER BY first_seen DESC" % ",".join("?" * len(sources)), sources)
        cols = ("source", "title", "url", "town", "price", "posted", "first_seen", "last_seen")
        return [r for r in (dict(zip(cols, row)) for row in rows)
                if slug(r["town"]) in wanted and (r["price"] is None or not max_price or r["price"] <= max_price)]

    def is_seeded(self, area: str, source: str) -> bool:
        return self.con.execute("SELECT 1 FROM seeded WHERE area=? AND source=?",
                                (area, source)).fetchone() is not None

    def mark_seeded(self, area: str, source: str):
        self.con.execute("INSERT OR IGNORE INTO seeded VALUES (?,?,?)",
                         (area, source, datetime.now().isoformat(timespec="seconds")))

    def upsert(self, l: Listing) -> tuple[str, int | None]:
        """Returns ("new"|"price_drop"|"seen", old_price)."""
        now = datetime.now().isoformat(timespec="seconds")
        row = self.con.execute("SELECT price FROM listings WHERE key=?", (l.key,)).fetchone()
        if row is None:
            self.con.execute(
                "INSERT INTO listings (key, source, title, url, town, price, posted, room_type, extras, "
                "first_seen, last_seen, notified, image, seeded) VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,0)",
                (l.key, l.source, l.title, l.url, l.town, l.price, l.date, l.room_type,
                 json.dumps(l.extras, ensure_ascii=False), now, now, l.image))
            self.con.execute("INSERT INTO price_history VALUES (?,?,?)", (l.key, l.price, now))
            return "new", None
        old = row[0]
        self.con.execute("UPDATE listings SET last_seen=?, price=?, title=?, extras=?, "
                         "image=COALESCE(?, image) WHERE key=?",
                         (now, l.price, l.title, json.dumps(l.extras, ensure_ascii=False), l.image, l.key))
        if l.price is not None and old is not None and l.price < old:
            self.con.execute("INSERT INTO price_history VALUES (?,?,?)", (l.key, l.price, now))
            return "price_drop", old
        return "seen", old

    def export(self, areas: list[dict], days: int = 14) -> dict:
        """Rooms seen in the last `days` days, tagged with their area, for the web list."""
        town_area = {slug(t): a["name"] for a in areas for t in a["towns"]}
        since = datetime.fromtimestamp(datetime.now().timestamp() - days * 86400).isoformat(timespec="seconds")
        rooms = []
        for key, source, title, url, town, price, posted, room_type, extras, first, last, image, seeded in self.con.execute(
                "SELECT key, source, title, url, town, price, posted, room_type, extras, first_seen, last_seen, image, seeded "
                "FROM listings WHERE last_seen >= ? ORDER BY first_seen DESC", (since,)):
            area = town_area.get(slug(town))
            if not area:
                continue
            ex = json.loads(extras or "{}")
            rooms.append({"id": key, "area": area, "source": source, "title": title, "url": url, "town": town,
                          "price": price, "posted": posted or "", "first_seen": first, "last_seen": last,
                          "room_type": room_type or "", "gender": ex.get("gender", ""),
                          "furnished": ex.get("furnished", ""), "image": image, "seeded": bool(seeded)})
        return {"updated": datetime.now().astimezone().isoformat(timespec="seconds"),
                "areas": [{"name": a["name"], "max_price": a["max_price"], "towns": a["towns"]} for a in areas],
                "rooms": rooms}

    def mark_seeded_listing(self, key: str):
        self.con.execute("UPDATE listings SET seeded=1 WHERE key=?", (key,))

    def mark_notified(self, key: str):
        self.con.execute("UPDATE listings SET notified=1 WHERE key=?", (key,))

    def commit(self):
        self.con.commit()
