# GENUS Attendance

GENUS Attendance is a Telegram bot and companion Mini App dashboard for tracking rehearsal
attendance for the GENUS ensemble. Members register and check in to rehearsals from the
Telegram bot: check-in is GPS-gated against the rehearsal venue, so a check-in is
automatically marked Present when it lands inside the venue radius, Late once it arrives
after the grace period, or routed into a reason-vetting flow when a member declares an
absence or checks in from outside the allowed radius. Section leaders and admins vet those
reasons (approve/reject) directly from Telegram inline buttons or from the dashboard.

The dashboard is a Telegram Mini App served by the same FastAPI application: it shows a
member's own attendance record, gives section leaders and admins a live grid of who's
checked in to the open session, a pending-vetting queue, semester-wide stats, and an admin
console for managing members, groups, and sessions. Attendance data is scoped per semester,
and closing a semester exports the semester's full attendance grid as a CSV for the
ensemble's records.

## Local dev setup

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env      # then edit .env with real values
.venv/bin/alembic upgrade head
```

Run the bot (long-polling, for local development — no public URL needed):

```bash
.venv/bin/python -m app.dev_poll
```

Run the dashboard:

```bash
.venv/bin/uvicorn app.main:app --reload
```

## Local demo

`scripts/seed_demo.py` seeds a throwaway SQLite database (`genus_demo.db`) with sections,
members, a semester, a mix of open/closed sessions, attendance records, and a few pending
vetting reasons — enough to click around the dashboard without a real Telegram bot. It never
touches your real database (it uses its own file, and deletes/recreates it on every run).

```bash
.venv/bin/python scripts/seed_demo.py

DATABASE_URL=sqlite:///genus_demo.db \
SESSION_COOKIE_SECRET=demosecret \
SCHEDULER_ENABLED=false \
BOT_TOKEN= APP_BASE_URL= WEBHOOK_SECRET= \
.venv/bin/uvicorn app.main:app --reload
```

Open `http://localhost:8000/app`, press F12 to open the browser console, and paste one of
the `document.cookie = "genus_session=..."` lines the seed script prints (one each for an
admin, a section leader, and a regular member persona) to log in as that persona.

## Tests

```bash
.venv/bin/python -m pytest
```

142 tests pass. There is 1 known warning (`StarletteDeprecationWarning`, emitted by
`fastapi.testclient` about a future `httpx` dependency change) — it is benign and does not
indicate a test failure.

## Environment variables

| Variable | Description |
|---|---|
| `BOT_TOKEN` | Telegram Bot API token from BotFather. Used to call the Telegram API and to verify Mini App `initData`. |
| `WEBHOOK_SECRET` | Random string sent as the `X-Telegram-Bot-Api-Secret-Token` header on Telegram webhook requests; the app rejects webhook calls that don't present it. |
| `APP_BASE_URL` | Public base URL of the deployed app (e.g. `https://your-app.herokuapp.com`). Used to register the Telegram webhook at `{APP_BASE_URL}/webhook` on startup. |
| `DATABASE_URL` | SQLAlchemy database URL. Defaults to `sqlite:///genus_dev.db` if unset. A `postgres://` or `postgresql://` URL (as Heroku provides) is automatically rewritten to `postgresql+psycopg://`. |
| `SESSION_COOKIE_SECRET` | Secret key used to sign the dashboard's session cookie. |
| `SCHEDULER_ENABLED` | `true`/`false` (default `true`). Controls whether the background APScheduler job that auto-opens/auto-closes sessions runs in this process. |

See `.env.example` for a template.

## Deploying to Heroku

```bash
heroku create genus-attendance
heroku addons:create heroku-postgresql:mini
heroku config:set \
  BOT_TOKEN=123456:your-botfather-token \
  WEBHOOK_SECRET=$(openssl rand -hex 32) \
  APP_BASE_URL=https://genus-attendance-....herokuapp.com \
  SESSION_COOKIE_SECRET=$(openssl rand -hex 32)
git push heroku main
```

The `Procfile`'s `release` phase runs `alembic upgrade head` automatically on every deploy,
and the `web` process starts `uvicorn app.main:app` bound to Heroku's `$PORT`. On startup the
app registers its Telegram webhook at `{APP_BASE_URL}/webhook`.

### First-admin bootstrap

There is no seed admin. After deploying, register yourself as a member by sending `/start`
to the bot, then promote yourself directly in the database:

```bash
heroku pg:psql -c "UPDATE members SET role='admin', status='active' WHERE telegram_id=<your id>;"
```

From there you can approve further members and manage the ensemble from the dashboard.

## Known limitations / deferred

- The Mini App auth flow (`POST /app/auth/initdata`) is fully implemented and is the primary
  login path. A browser-based fallback using Telegram's Login Widget (`verify_login_widget`
  in `app/web/auth.py`) exists but has no route wired up (`/app/auth/widget` is not yet
  implemented) — the dashboard must currently be opened as a Telegram Mini App.
- Rehearsal venues are entered as manual latitude/longitude per session; there is no saved
  venue-preset picker yet.
