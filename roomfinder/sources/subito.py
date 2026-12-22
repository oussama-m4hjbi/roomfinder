"""Subito.it rooms (camere/posti letto). Reads only page 1 of each town search
(newest first); robots.txt disallows the pagination parameter."""
import json
import logging
import time

from scrapling.fetchers import FetcherSession

from ..models import Listing, price_from_text

log = logging.getLogger(__name__)
SEARCH = "https://www.subito.it/annunci-{region}/affitto/camere-posti-letto/{province}/{town}/"


def _feature(ad: dict, name: str) -> str:
    values = ad.get("features", {}).get(name, {}).get("values") or [{}]
    return str(values[0].get("value") or "")


def _parse(ad: dict) -> Listing | None:
    if ad.get("kind") != "AdItem":
        return None
    price_txt = _feature(ad, "/price").replace("€", "").replace(".", "").strip()
    price = int(price_txt) if price_txt.isdigit() else price_from_text(ad.get("body", ""))
    images = ad.get("images") or []
    return Listing(
        source="subito",
        id=ad["urn"].rsplit(":", 1)[-1],
        title=(ad.get("subject") or "").strip(),
        url=ad.get("urls", {}).get("default", ""),
        town=ad.get("geo", {}).get("town", {}).get("value", ""),
        price=price,
        date=ad.get("date", ""),
        room_type=_feature(ad, "/room_type"),
        body=ad.get("body", ""),
        image=f"{images[0]['cdnBaseUrl']}?rule=gallery-desktop-1x-auto" if images else None,
        extras={"furnished": _feature(ad, "/furnished"), "gender": _feature(ad, "/gender")},
    )


def fetch(area: dict, delay: float) -> list[Listing] | None:
    """Returns the listings, or None if every request failed (so nothing gets seeded)."""
    out: list[Listing] = []
    ok = False
    with FetcherSession(impersonate="chrome") as session:
        for i, town in enumerate(area["towns"]):
            if i:
                time.sleep(delay)
            url = SEARCH.format(region=area["region"], province=area["province"], town=town)
            try:
                page = session.get(url, stealthy_headers=True)
            except Exception as e:  # network error: skip this town for this run
                log.warning("subito %s: %s", town, e)
                continue
            if page.status != 200:
                log.warning("subito %s: HTTP %s, skipped (check the town/province slug)", town, page.status)
                continue
            raw = page.css("script#__NEXT_DATA__::text").get()
            if not raw:
                log.warning("subito %s: no data block (layout changed or blocked)", town)
                continue
            ok = True
            items = json.loads(raw)["props"]["pageProps"]["initialState"]["items"]
            for ad in items.get("originalList", []):
                if (l := _parse(ad)):
                    out.append(l)
    return out if ok else None
