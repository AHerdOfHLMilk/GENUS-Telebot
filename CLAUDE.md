# GENUS Telebot — project guide for Claude

Attendance system for Guitar Ensemble NUS (~60 members): a Telegram bot for GPS-verified
check-in + absence/late vetting, and a Telegram Mini App dashboard (role-gated) for
section leaders and admins. Built by the secretary. This file catches a fresh Claude
session up on the project; read it first.

## Current state (branches & tests)

- `main` — the complete attendance system, 152 tests green. Merged, pushed, deployable.
- `dashboard-improvements` (current working branch) — six post-launch UX changes on top of
  main, **183 tests green**:
  1. "Grid" tab renamed to "Attendance table"
  2. Setting a record to Present auto-clears the reason/approved fields (UI + server-authoritative in `edit_attendance`)
  3. Home stats relabelled "This semester so far (N completed rehearsals)" + a "Most recent rehearsal" line
  4. Groups page is interactive: click a group to expand, Add/Remove member via htmx checklists (custom groups only; sections read-only)
  5. Saved Places admin tab + a session-form dropdown that auto-fills venue name/lat/lng (new `saved_places` table + Alembic migration `3dcef816da62`)
  6. Richer applicant approval: each pending registration shows name + chosen section + Telegram ID, with Approve and Reject
  Plus a polish commit (active-member filtering fix, confirm dialogs, validation, UX).
- **Pending before merge to main:** a final double-review of the integrated `dashboard-improvements`
  branch, then merge to main. The polish commit is green but was not itself review-gated yet.

## How to run

See `README.md` for full detail. Quick reference:
- Setup: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`, copy `.env.example` to `.env`, `.venv/bin/alembic upgrade head`.
- Tests: `.venv/bin/python -m pytest` (expect 183 on this branch; 1 known StarletteDeprecationWarning from fastapi.testclient is fine).
- Local demo (no Telegram needed): `.venv/bin/python scripts/seed_demo.py`, then run uvicorn with the demo env vars printed in that script's docstring, open http://localhost:8000/app, paste a persona cookie into the browser console.
- Bot (dev, polling): `.venv/bin/python -m app.dev_poll`. Dashboard: `.venv/bin/uvicorn app.main:app --reload`.

## Architecture

- Single FastAPI app (`app/main.py::create_app`): `POST /webhook` (thin hand-rolled Telegram client, no framework), the `/app` Mini App dashboard (Jinja + htmx + Chart.js, Telegram initData HMAC auth), and an in-process APScheduler that auto-opens/closes sessions.
- Layers: `app/db/` (SQLAlchemy models + Alembic), `app/services/` (the single write path — bot and web both call these), `app/bot/` (dispatcher + handlers + notifications), `app/web/` (auth, deps, routes, templates).
- Conversation state is DB-backed (`members.pending_action`) so Heroku dyno restarts are safe.
- All business datetimes are **naive Singapore-local** via `app/timeutil.py::now_singapore()` (the only clock; tests monkeypatch it).

## Conventions (follow these)

- Style: fully descriptive variable names (no abbreviations), exactly one space around `=` (no alignment padding), **never** use ternary expressions — always explicit if/else (Python; template JS too where practical).
- TDD: every change is test-first (failing test → implement → pass). Commit bodies end with `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`.
- This project was built subagent-driven with per-task spec+quality review gates (and, for the improvements, two independent reviewers per task). Keep that rigor: review before merging to main.
- Security posture matters (real anti-cheat system): single write path, autoescaped templates (no `|safe` into script context — an earlier stats-chart XSS was fixed with `tojson`), role gates on every dashboard route, webhook secret + Secure cookie enforced in production. Don't regress these.

## Deploy (needs the owner)

Heroku (README has the steps). Prerequisites from the owner: BotFather token, their Telegram user ID, a Heroku app + Postgres Mini addon, and the rehearsal venue GPS coords. Bootstrap the first admin with:
`heroku pg:psql -c "UPDATE members SET role='admin', status='active' WHERE telegram_id=<id>;"`

## Deferred / fast-follow (non-blocking, tracked)

Browser Login Widget fallback (`/app/auth/widget`); commit-before-notify unification at the notify sites; session title in web decision DMs; module loggers; CSV formula-injection prefix hardening; rotating per-session venue code (anti-cheat escalation, held in reserve).

## Migrating to another machine

- This repo (public) carries the code + this `CLAUDE.md` + `.remember/remember.md` (handoff).
- Your **global** Claude config (coding-style CLAUDE.md, settings, plugins) and this project's
  **memory** live in your private `AHerdOfHLMilk/claude-essentials` repo, under
  `Claude memory and preferences/`. On the new machine: clone it to `~/.claude/my-plugins`,
  restore the global CLAUDE.md/settings from `Global/`, and copy the project memory from
  `Claude memory and preferences/GENUS Telebot/memory/` into the new machine's
  `~/.claude/projects/<project-slug>/memory/` (the slug is derived from the repo's absolute path,
  so it will differ per machine — copy the files in, don't rely on the path matching).
- `.superpowers/` (build scaffolding) and `.env` / `*.db` are intentionally NOT in this repo.
