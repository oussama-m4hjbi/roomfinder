"""Bakeca.it rooms ("offro camera"). Page 1 of each town (newest first), read from the
schema.org JSON-LD the page embeds. A 404 means the town has no ads right now.
Bakeca shows no photos on the list page, so these alerts are text only."""
import html
import json
import logging
import time

from scrapling.fetchers import FetcherSession

from ..models import Listing, price_from_text, slug

log = logging.getLogger(__name__)
SEARCH = "https://{province}.bakeca.it/annunci/offro-camera/luogo/{town}/"
_blocked = False  # Bakeca refuses some networks (e.g. GitHub's servers): stop trying for this run


def _parse(d: dict) -> Listing | None:
    types = d.get("@type") or []
    if "Room" not in (types if isinstance(types, list) else [types]):
        return None
    body = html.unescape(d.get("description") or "")
    title = html.unescape(d.get("name") or "").strip()
    offer = d.get("offers") or {}
    try:
        price = int(float(offer.get("price") or 0))
    except ValueError:
        price = 0
    if price < 100:  # placeholder prices like "1"
        price = price_from_text(body)
    return Listing(
        source="bakeca",
        id=str(d.get("productID") or d.get("url")),
        title=title,
        url=d.get("url", ""),
        town=(d.get("address") or {}).get("addressLocality", ""),
        price=price,
        room_type="Singola" if "singol" in f"{title} {body}".lower() else "",
        body=body,
        extras={"by": (offer.get("seller") or {}).get("name", "")},
    )


def fetch(area: dict, delay: float) -> list[Listing] | None:
    """Returns the listings, or None if every request failed (so nothing gets seeded)."""
    global _blocked
    if _blocked:
        return None
    out: list[Listing] = []
    ok = False
    with FetcherSession(impersonate="chrome") as session:
        for i, town in enumerate(area["towns"]):
            if i:
                time.sleep(delay)
            url = SEARCH.format(province=area["province"], town=slug(town).replace("-", "+"))
            try:
                page = session.get(url, stealthy_headers=True)
            except Exception as e:
                log.warning("bakeca %s: %s", town, e)
                continue
            if page.status == 404:  # no rooms in this town right now
                ok = True
                continue
            if page.status == 403:
                log.warning("bakeca: blocked (HTTP 403), skipping Bakeca for the rest of this run")
                _blocked = True
                return out or None
            if page.status != 200:
                log.warning("bakeca %s: HTTP %s, skipped", town, page.status)
                continue
            ok = True
            for raw in page.css('script[type="application/ld+json"]::text').getall():
                try:
                    if (l := _parse(json.loads(raw))):
                        out.append(l)
                except (ValueError, AttributeError):
                    continue
    return out if ok else None
