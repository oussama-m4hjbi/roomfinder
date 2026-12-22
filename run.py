"""Room finder: fetch listings for every area in config.toml, keep matches, store them,
alert on new ones / price drops.

    python run.py                    # normal run (sends Telegram alerts if .env is set)
    python run.py --dry-run          # print matches, don't save or send anything
    python run.py --area Milano      # only this area (works with --dry-run too)
    python run.py --seed             # save everything silently, one summary per area
    python run.py --chats            # who messaged the bot (to add another person)

A new area, or a new source in an area, is seeded automatically on its first run:
you get one summary message instead of an alert for every room already online.
"""
import argparse
import html
import logging
import os
import sys
import time
import tomllib
from pathlib import Path

from roomfinder.db import DB
from roomfinder.models import gender_ok, looks_single
from roomfinder.notify import Telegram, format_message
from roomfinder.sources import bakeca, subito

ROOT = Path(__file__).parent
SOURCES = {"subito": subito.fetch, "bakeca": bakeca.fetch}


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def load_areas(cfg: dict) -> list[dict]:
    areas = cfg.get("area", [])
    if not areas and "subito" in cfg:  # old single-area config
        areas = [{"name": "Dalmine", "sources": ["subito"], **cfg["subito"]}]
    for a in areas:
        for k in ("max_price", "room", "gender"):
            a.setdefault(k, cfg.get(k))
        a.setdefault("sources", list(SOURCES))
    return areas


def matches(listings, area) -> list:
    out = []
    for l in listings:
        if l.price is not None and area["max_price"] and l.price > area["max_price"]:
            continue
        if area.get("room") == "single" and not looks_single(l):
            continue
        if not gender_ok(l, area.get("gender")):
            continue
        out.append(l)
    return out


def summary(area: dict, rows: list) -> list[str]:
    """One or more Telegram messages (each under the 4096-char limit, split between lines)."""
    rows = sorted(rows, key=lambda x: (x.price is None, x.price or 0))
    lines = [f"🏠 <b>{len(rows)} rooms available now · {html.escape(area['name'])}</b> "
             f"(≤ €{area['max_price']})\n"]
    lines += [f'€{l.price or "?"} · {html.escape(l.town)} · <a href="{html.escape(l.url)}">'
              f'{html.escape(l.title[:45])}</a> <i>({l.source})</i>' for l in rows]
    lines.append("\nFrom now on you'll only get new rooms and price drops here.")
    messages, current = [], ""
    for line in lines:
        if len(current) + len(line) + 1 > 3900:
            messages.append(current)
            current = ""
        current += line + "\n"
    return messages + [current]


def main():
    if "--log" in sys.argv or sys.stdout is None:  # scheduled task: write to data/run.log
        (ROOT / "data").mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(ROOT / "data" / "run.log", "a", encoding="utf-8", buffering=1)
        print(f"\n=== {time.strftime('%Y-%m-%d %H:%M')} ===")
    else:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", action="store_true", help="write output to data/run.log")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--area", help="run only the area with this name")
    ap.add_argument("--chats", action="store_true",
                    help="list people who messaged the bot (to find a new person's chat id)")
    ap.add_argument("--seed", action="store_true",
                    help="save everything, send one summary per area instead of one alert each")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout, force=True)
    logging.getLogger("scrapling").setLevel(logging.WARNING)
    load_env()
    cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    delay = cfg.get("delay_seconds", 4)
    if args.chats:
        for chat_id, name in Telegram().recent_chats():
            print(f"{chat_id}  {name}")
        print("(add them to .env as  TELEGRAM_CHATS=me:<your id>,name:<their id>)")
        return

    areas = load_areas(cfg)
    if args.area:
        areas = [a for a in areas if a["name"].lower() == args.area.lower()]
        if not areas:
            sys.exit(f"no area named {args.area!r} in config.toml")

    db = None if args.dry_run else DB(ROOT / "data" / "rooms.db")
    tg = Telegram()
    if not args.dry_run and not tg.enabled:
        print("Telegram not configured (.env missing) — saving only.")

    handled, sent = set(), 0
    for area in areas:
        found_by_source, to_seed = {}, []
        chats = tg.chats_for(area.get("notify")) if tg.enabled else []
        for name in area["sources"]:
            if name not in SOURCES:
                print(f"[{area['name']}] unknown source {name!r}, skipped")
                continue
            found = SOURCES[name](area, delay)
            if found is None:
                print(f"[{area['name']}] {name}: failed this run")
                continue
            found = [l for l in found if l.key not in handled]
            for l in found:
                l.area = area["name"]
                handled.add(l.key)
            kept = matches(found, area)
            print(f"[{area['name']}] {name}: {len(found)} fetched, {len(kept)} match")
            found_by_source[name] = kept

        if args.dry_run:
            for kept in found_by_source.values():
                for l in sorted(kept, key=lambda x: x.date, reverse=True):
                    print("\n" + format_message(l, "new", None))
            continue

        for name, kept in found_by_source.items():
            if args.seed or not db.is_seeded(area["name"], name):
                for l in kept:
                    db.upsert(l)
                    db.mark_notified(l.key)
                db.mark_seeded(area["name"], name)
                to_seed += kept
                continue
            for l in kept:
                kind, old = db.upsert(l)
                if kind == "seen":
                    continue
                print(f"{kind}: {l.title} ({l.town}, €{l.price or '?'}, {l.source})")
                if tg.enabled:
                    try:
                        tg.send(l, kind, old, chats)
                        db.mark_notified(l.key)
                        sent += 1
                        time.sleep(1)  # Telegram rate limit
                    except Exception as e:
                        print(f"telegram error: {e}", file=sys.stderr)
        db.commit()
        if to_seed:
            print(f"[{area['name']}] seeded {len(to_seed)} listings")
            if tg.enabled:
                for msg in summary(area, to_seed):
                    try:
                        tg.send_text(msg, chats)
                        time.sleep(1)
                    except Exception as e:
                        print(f"telegram error: {e}", file=sys.stderr)

    if not args.dry_run:
        print(f"done, {sent} alerts sent")


if __name__ == "__main__":
    main()
