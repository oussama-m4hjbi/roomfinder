# Room finder: status (2026-12-22)

## Search
Areas live in `config.toml` as `[[area]]` blocks (name, region, province, towns, sources,
optional max_price / gender). Active: **Dalmine** (8 towns around UniBg engineering, max €500)
and **Milano** (city, max €650; seeded 2026-12-22, 37 rooms). Commented example: Bergamo city. A new area/source is auto-seeded: one Telegram
summary, then only new rooms and price drops.

## Done
- `.venv`: Python 3.12 with scrapling 0.5.1 and its browsers installed
- Sources:
  - Subito.it (`roomfinder/sources/subito.py`): embedded JSON, page 1 per town (robots.txt), 4s between requests
  - Bakeca.it (`roomfinder/sources/bakeca.py`): JSON-LD, page 1 per town (`/luogo/<town>/`; 404 = no ads); no photos
- Filters: price ≤ max, single-room heuristics (shared beds / doppia / "In condivisione" dropped unless it says singola or uso singolo), optional gender (`gender = "uomini"|"donne"`)
- SQLite `data/rooms.db`: new listings, price drops, `seeded` table (area, source)
- Telegram alerts via @Daarii_bot (photo + caption for Subito, text for Bakeca)
- 2026-12-22: first multi-area run, 4 new Subito rooms alerted

## Run
    .venv\Scripts\python run.py --dry-run             # just print matches
    .venv\Scripts\python run.py --dry-run --area Milano
    .venv\Scripts\python run.py                       # save + alert

- Bakeca can return 403 after a burst of requests (seen during testing); those towns are skipped for that run

## Not possible / skipped
- Immobiliare.it and Idealista: 403 anti-bot for plain requests; using a stealth browser
  was blocked by Claude's auto mode, so they're left out. Check them by hand or with their own alerts.
- UniBg housing board = cercoalloggio.com/bergamo, needs the university login. Check by hand.
- UniBg residences (via Verdi, Dalmine): call opens in July each year.

## Next
1. Scheduled task: user runs `install_task.ps1` (Claude is not permitted to create it); log in data/run.log
2. More places? Add `[[area]]` blocks (Milano done; Milano could be split by zone/hinterland towns)
3. Gender filter: set it if wanted
