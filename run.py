"""Room finder: fetch listings for every area in config.toml, keep matches, store them,
alert on new ones / price drops.

    python run.py                    # normal run (sends Telegram alerts if .env is set)
    python run.py --dry-run          # print matches, don't save or send anything
    python run.py --area Milano      # only this area (works with --dry-run too)
    python run.py --seed             # save everything silently, one summary per area
    python run.py --chats            # who messaged the bot (to add another person)
    python run.py --digest bassem    # after the run, send bassem the full list per area

A new area, town or source is seeded automatically on its first run:
you get one summary message instead of an alert for every room already online.
"""
import argparse
import html
import json
import urllib.parse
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
    return chunks(lines)


def list_button(site: str, area: dict) -> tuple[str, str] | None:
    if not site:
        return None
    return (f"📋 Open {area['name']} list", f"{site}#area={urllib.parse.quote(area['name'])}")


def send_alerts(tg, db, area: dict, events: list, chats: list[str], site: str) -> int:
    """Up to 3 events: one message each (with photo). More: one grouped message for the area."""
    button = list_button(site, area)
    try:
        if len(events) <= 3:
            for l, kind, old in events:
                tg.send(l, kind, old, chats, button)
                db.mark_notified(l.key)
                time.sleep(1)  # Telegram rate limit
            return len(events)
        new = sorted((e for e in events if e[1] == "new"), key=lambda e: (e[0].price is None, e[0].price or 0))
        drops = [e for e in events if e[1] == "price_drop"]
        link = lambda l: f'<a href="{html.escape(l.url)}">{html.escape(l.title[:45])}</a>'
        lines = [f"🏙 <b>{html.escape(area['name'])}: {len(new)} new rooms"
                 f"{f', {len(drops)} price drops' if drops else ''}</b>\n"]
        lines += [f"🆕 €{l.price or '?'} · {html.escape(l.town)} · {link(l)}" for l, _, _ in new]
        lines += [f"📉 €{l.price} (was €{old}) · {html.escape(l.town)} · {link(l)}" for l, _, old in drops]
        for msg in chunks(lines):
            tg.send_text(msg, chats, button)
            time.sleep(1)
        for l, _, _ in events:
            db.mark_notified(l.key)
        return len(events)
    except Exception as e:
        print(f"telegram error: {e}", file=sys.stderr)
        return 0


def chunks(lines: list[str]) -> list[str]:
    """Join lines into Telegram messages under the 4096-char limit, splitting between lines."""
    messages, current = [], ""
    for line in lines:
        if len(current) + len(line) + 1 > 3900:
            messages.append(current)
            current = ""
        current += line + "\n"
    return messages + [current]


def digest(area: dict, rows: list[dict]) -> list[str]:
    """Everything stored for an area. On top, rooms that are new: posted in the last 3 days, or
    first seen more than an hour after the area's first run (caught by the watcher)."""
    if not rows:
        return [f"🏙 <b>{html.escape(area['name'])}</b>: nothing stored yet."]
    recent = time.strftime("%Y-%m-%d", time.localtime(time.time() - 3 * 86400))
    started = min(r["first_seen"] for r in rows)
    caught = time.strftime("%Y-%m-%dT%H:%M:%S",
                           time.localtime(time.mktime(time.strptime(started[:19], "%Y-%m-%dT%H:%M:%S")) + 3600))
    is_new = lambda r: (r["posted"] or "")[:10] >= recent or r["first_seen"] > caught
    new = sorted((r for r in rows if is_new(r)), key=lambda r: r["posted"] or r["first_seen"], reverse=True)
    old = sorted((r for r in rows if not is_new(r)), key=lambda r: (r["price"] is None, r["price"] or 0))
    line = lambda r, tag: (f'{tag}€{r["price"] or "?"} · {html.escape(r["town"])} · <a href="{html.escape(r["url"])}">'
                           f'{html.escape(r["title"][:45])}</a> <i>({r["source"]})</i>')
    lines = [f"🏙 <b>{html.escape(area['name'])}: {len(rows)} rooms found</b> (≤ €{area['max_price']}, "
             f"{len(new)} new)\n"]
    if new:
        lines += ["<b>🆕 New</b> (posted in the last 3 days, or just appeared)"] + [line(r, "🆕 ") for r in new] + [""]
    if old:
        lines += ["<b>Found before</b> (older ones may already be taken)"] + [line(r, "") for r in old]
    return chunks(lines)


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
    ap.add_argument("--digest", metavar="NAME",
                    help="after the run, send NAME (from TELEGRAM_CHATS) the full list per area")
    ap.add_argument("--set-menu", action="store_true",
                    help="put the 'Rooms' button (opens the web list) next to the bot's message box")
    ap.add_argument("--seed", action="store_true",
                    help="save everything, send one summary per area instead of one alert each")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout, force=True)
    logging.getLogger("scrapling").setLevel(logging.WARNING)
    load_env()
    cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    delay = cfg.get("delay_seconds", 4)
    site = cfg.get("site_url", "")
    if args.set_menu:
        print(Telegram().set_menu_button("Rooms", site))
        return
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

    digest_chats = tg.chats_for([args.digest]) if args.digest and tg.enabled else []
    handled, sent = set(), 0
    for area in areas:
        found_by_source, to_seed, events = {}, [], []
        chats = tg.chats_for(area.get("notify")) if tg.enabled else []
        for name in area["sources"]:
            if name not in SOURCES:
                print(f"[{area['name']}] unknown source {name!r}, skipped")
                continue
            per_town, total = {}, 0
            for i, town in enumerate(area["towns"]):
                if i:
                    time.sleep(delay)
                found = SOURCES[name]({**area, "towns": [town]}, delay)
                if found is None:
                    if getattr(sys.modules[SOURCES[name].__module__], "_blocked", False):
                        break  # the site blocked us: don't wait through the other towns
                    continue
                found = [l for l in found if l.key not in handled]
                for l in found:
                    l.area = area["name"]
                    handled.add(l.key)
                total += len(found)
                per_town[town] = matches(found, area)
            if not per_town:
                print(f"[{area['name']}] {name}: failed this run")
                continue
            print(f"[{area['name']}] {name}: {len(per_town)}/{len(area['towns'])} towns, "
                  f"{total} fetched, {sum(map(len, per_town.values()))} match")
            found_by_source[name] = per_town

        if args.dry_run:
            for per_town in found_by_source.values():
                for l in sorted([l for k in per_town.values() for l in k], key=lambda x: x.date, reverse=True):
                    print("\n" + format_message(l, "new", None))
            continue

        for name, per_town in found_by_source.items():
            for town, kept in per_town.items():
                if args.seed or not db.town_seeded(area["name"], name, town):
                    for l in kept:
                        db.upsert(l)
                        db.mark_notified(l.key)
                        db.mark_seeded_listing(l.key)
                    db.mark_seeded(area["name"], f"{name}:{town}")
                    to_seed += kept
                    continue
                for l in kept:
                    kind, old = db.upsert(l)
                    if kind != "seen":
                        print(f"{kind}: {l.title} ({l.town}, €{l.price or '?'}, {l.source})")
                        events.append((l, kind, old))
        if events and tg.enabled:
            sent += send_alerts(tg, db, area, events, chats, site)
        db.commit()
        if to_seed:
            print(f"[{area['name']}] seeded {len(to_seed)} listings")
            seed_chats = [c for c in chats if c not in digest_chats]  # the digest covers them
            if tg.enabled and seed_chats:
                for msg in summary(area, to_seed):
                    try:
                        tg.send_text(msg, seed_chats, list_button(site, area))
                        time.sleep(1)
                    except Exception as e:
                        print(f"telegram error: {e}", file=sys.stderr)

    if not args.dry_run:
        print(f"done, {sent} alerts sent")
        export = db.export(load_areas(cfg))  # all areas, even with --area
        (ROOT / "data" / "rooms.json").write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")
        print(f"rooms.json: {len(export['rooms'])} rooms")
    if digest_chats:
        for area in areas:
            for msg in digest(area, db.area_listings(area["sources"], area["towns"], area["max_price"])):
                tg.send_text(msg, digest_chats, list_button(site, area))
                time.sleep(1)
        print(f"digest sent to {args.digest}")


if __name__ == "__main__":
    main()
