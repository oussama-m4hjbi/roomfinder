import re
import unicodedata
from dataclasses import dataclass, field

PRICE_IN_TEXT = re.compile(
    r"(?:€\s*(\d{3,4})"
    r"|(\d{3,4})(?:[.,]00)?\s*(?:€|euro|eur\b|al mese|mensili|/mese|utenze|spese|tutto compreso))",
    re.I)
SINGLE_HINTS = ("singol", "uso singol", "camera singola", "stanza singola")
SHARED = ("posto letto", "posti letto", "doppia", "condivisa", "tripla")
WOMEN_ONLY = ("solo ragazze", "solo donne", "solo studentesse", "solo femmine", "only girls", "only women")
MEN_ONLY = ("solo ragazzi", "solo uomini", "solo studenti maschi", "solo maschi", "only boys", "only men")


@dataclass
class Listing:
    source: str
    id: str
    title: str
    url: str
    town: str
    price: int | None
    date: str = ""
    room_type: str = ""
    body: str = ""
    image: str | None = None
    extras: dict = field(default_factory=dict)
    area: str = ""

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"


def slug(text: str) -> str:
    """'Osio Sotto' -> 'osio-sotto', 'Città Alta' -> 'citta-alta'."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def price_from_text(text: str) -> int | None:
    """Find a plausible monthly rent (150-1500 €) written in free text."""
    for m in PRICE_IN_TEXT.finditer(text or ""):
        value = int(m.group(1) or m.group(2))
        if 150 <= value <= 1500:
            return value
    return None


def looks_single(listing: Listing) -> bool:
    room_type = listing.room_type.lower()
    title = listing.title.lower()
    text = f"{title} {listing.body}".lower()
    if room_type.startswith("singol"):
        return True
    if any(h in title for h in SINGLE_HINTS) or re.search(r"\bdus\b", title) or "uso singol" in text:
        return True
    if any(h in title for h in SHARED):  # "Posto letto", "Stanza doppia", "Stanza condivisa"
        return False
    if room_type.startswith("in condivisione") or any(h in text for h in SHARED):
        return any(h in text for h in ("camera singola", "stanza singola"))
    return True


def gender_ok(listing: Listing, wanted: str) -> bool:
    """wanted: 'any', 'uomini' or 'donne'. Mixed or unspecified listings always pass."""
    wanted = (wanted or "any").lower()
    if wanted == "any":
        return True
    g = str(listing.extras.get("gender", "")).lower()
    text = f"{listing.title} {listing.body}".lower()
    if wanted == "uomini":
        return g != "donne" and not any(h in text for h in WOMEN_ONLY)
    if wanted == "donne":
        return g != "uomini" and not any(h in text for h in MEN_ONLY)
    return True
