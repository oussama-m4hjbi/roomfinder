# Room finder: status (2026-12-22)

## Where it runs
**GitHub Actions** (repo github.com/oussama-m4hjbi/roomfinder, public), every 30 min at :07 and :37 UTC.
The PC can stay off. The database of rooms already seen lives on the `state` branch; each run loads it
and saves it back. Bot token + chat ids are GitHub secrets (`gh secret set -f .env` uploads them).

- Change areas/settings: edit `config.toml`, commit, `git push`. The next run uses it.
- Run now: Actions tab -> roomfinder -> "Run workflow", or `gh workflow run roomfinder.yml`
- Full list per area to someone: "Run workflow" with digest = bassem, or
  `gh workflow run roomfinder.yml -f digest=bassem` (🆕 = posted in the last 3 days or caught by the watcher)
- Do **not** also run it on the PC (`install_task.ps1`): the local `data/rooms.db` is now out of date
  and would resend alerts. To test locally use `--dry-run` only.
- Public repos: GitHub pauses scheduled workflows after 60 days without activity and emails you;
  re-enable on the Actions tab (or push any commit).

## Room list (Telegram Mini App)
https://oussama-m4hjbi.github.io/roomfinder/ (GitHub Pages, rebuilt by every run from `site/index.html` +
`rooms.json`, rooms seen in the last 14 days). The bot's **Rooms** menu button opens it inside Telegram
(set with `python run.py --set-menu`). Filters: city, town, max price, new only, has price, saved, hidden;
sort newest/cheapest. Saved/hidden are per phone (localStorage). Alerts carry an "Open <city> list" button.
Alerts: ≤3 new in a city per run = one message each (with photo); more = one grouped message.

## Search
Areas are `[[area]]` blocks in `config.toml` (name, region, province, towns, sources, optional
max_price / gender / notify). Active (Dalmine dropped 2026-12-22):
**Milano** city + 12 hinterland towns (≤€650), **Bologna** + 8 towns (≤€500), **Ferrara** + Cento,
Vigarano Mainarda, Copparo (≤€500). Seeding is per town: a new area, town or source starts with one
Telegram summary, then only new rooms and price drops.

## People
`.env` / secret `TELEGRAM_CHATS=me:<id>,friend:<id>` (older `TELEGRAM_CHAT_ID` = just "me").
Area `notify = ["friend"]` limits an area to some people; no `notify` = everyone.
To add someone: they send /start to @Daarii_bot, then `python run.py --chats` shows their id.

## Sources
- Subito.it: embedded JSON, page 1 per town (robots.txt), 4s between requests. Works from GitHub.
- Bakeca.it: JSON-LD, page 1 per town (`/luogo/<town>/`, 404 = no ads), no photos.
  **Blocks GitHub's servers (403)**, so it only works when run from a home connection.
  On the first 403 it stops for that run.
- Filters: price ≤ max, single room (shared beds / doppia / "In condivisione" dropped unless it says
  singola or uso singolo), optional gender (`gender = "uomini"|"donne"`)

## Run (local)
    .venv\Scripts\python run.py --dry-run --area Bologna
    .venv\Scripts\python run.py --chats

## Not possible / skipped
- Immobiliare.it, Idealista: anti-bot 403; stealth browser was blocked by Claude's auto mode.
- UniBg housing board = cercoalloggio.com/bergamo, needs the university login.
- UniBg residences (via Verdi, Dalmine): call opens in July each year.

## Next
1. (done) Bassem gets all alerts too (TELEGRAM_CHATS=me,bassem)
2. More places? Add `[[area]]` blocks
3. Gender filter if wanted
