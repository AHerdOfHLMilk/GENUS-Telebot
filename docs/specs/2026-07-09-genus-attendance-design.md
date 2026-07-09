# GENUS Attendance System — Design

Date: 2026-07-09
Status: Approved (design review completed with owner)

## 1. Purpose

Attendance system for Guitar Ensemble NUS (~60 members), run by the secretary.
Members mark their own attendance from inside a Telegram bot; GPS keeps them
honest. Section leaders vet absence/late reasons and manage their section's
records. Admins run the whole system through a web dashboard that opens inside
Telegram (Mini App). Attendance is tracked per semester and exported to CSV at
semester close.

## 2. Architecture

One FastAPI application, one Postgres database, one Heroku deploy.

```
Heroku (Eco dyno) ── FastAPI app (uvicorn)
├── POST /webhook        Telegram updates (check-in, absence, quick vetting)
├── GET  /app/...        Mini App dashboard (role-gated HTML)
├── GET|POST /api/...    JSON/htmx endpoints backing the dashboard
├── APScheduler          in-process jobs: session auto-open / auto-close
└── Heroku Postgres      single source of truth
```

- The bot and the dashboard are two front doors into the same service layer.
  Every write (check-in, vet decision, manual edit) goes through one shared
  service function regardless of which door it came from.
- **Thin Telegram client**: no bot framework. A ~50-line dispatcher routes
  webhook JSON to handlers; outbound calls are `httpx` POSTs to the Bot API
  wrapped in a small `telegram.py` module. Conversation state lives in the
  database (`members.pending_action`), so Heroku's daily dyno restarts are
  harmless.
- Frontend: Jinja server-rendered pages + htmx partial updates + Chart.js.
  The attendance heatmap is a plain HTML table with colored cells.
- Timezone: all business logic and stored datetimes are naive Singapore-local; timeutil.now_singapore() is the single clock.

## 3. Roles & permissions

Role is a column on `members`: `member`, `section_leader`, `admin`.
Everyone — including leaders and admins — records attendance the same way.

| Action | Member | Section Leader | Admin |
|---|---|---|---|
| Check in / declare absent | yes | yes | yes |
| View own stats | yes | yes | yes |
| Vet reasons | — | own section's members (incl. admins in the section) | section leaders' reasons |
| View stats | own | own section | all |
| Edit attendance entries | — | own section | all |
| Approve registrations, roles, sections, groups | — | — | yes |
| Sessions, semester lifecycle, CSV export | — | — | yes |

Reason routing: member → their section leader; section leader → all admins
(first to act wins); admin → their own section leader. If the submitter's
section has no leader (early setup, vacancy), the reason routes to all admins.
No conflict-of-interest handling by design (owner's decision).

## 4. Data model

Unified groups model: a *section* is a group of kind `section`; admins can
create `custom` groups (e.g. "Chamber ensemble") through the dashboard.
Every member belongs to exactly one section-group and any number of custom
groups. Sessions target the whole ensemble (`group_id NULL`) or any group.

```
groups          id, name, kind[section|custom], active
group_members   group_id, member_id
members         id, telegram_id (unique), full_name,
                role[member|section_leader|admin],
                section_group_id -> groups,
                status[pending|active|removed],
                pending_action (nullable; bot conversation state)
semesters       id, name, start_date, end_date, status[active|closed]
sessions        id, semester_id, title, date, start_time, end_time,
                group_id -> groups (NULL = whole ensemble),
                venue_name, venue_lat, venue_lng, radius_m, grace_minutes,
                status[scheduled|open|closed]
attendance      id, session_id, member_id,
                status[present|late|absent],
                reason (nullable),
                reason_status[none|unexcused|pending|approved|rejected],
                checkin_lat, checkin_lng, checkin_accuracy_m, checkin_at,
                source[self|auto|manual_edit],
                edited_by -> members (nullable), edited_at (nullable)
                UNIQUE (session_id, member_id)
audit_log       id, actor_id -> members, action, entity, entity_id,
                before (JSON), after (JSON), at
```

`reason_status` lifecycle:
- `none` — present, nothing to vet
- `unexcused` — auto-marked absent at session close, no reason given
- `pending` — reason submitted, awaiting vetting
- `approved` / `rejected` — vetted by the appropriate approver

## 5. Bot flows

Commands and buttons are deliberately minimal; the dashboard carries the
complex UI.

- **/start** — unknown user: registration (full name → pick section from
  inline buttons → status `pending`; admins notified). Known user: main menu.
  Open registration with admin approval (owner's decision).
- **Check-in** — main menu shows a native location-request button whenever a
  session the member is expected at is open. If more than one such session is
  open simultaneously, the bot first asks which session via inline buttons.
  On location received, validate in order:
  1. session open,
  2. GPS `horizontal_accuracy` <= 100 m,
  3. haversine distance to venue <= session `radius_m` (default 150 m).
  Within `start_time + grace_minutes` (default 15) → **Present**; after →
  **Late**, and the bot immediately asks for a reason (free text → `pending`).
  Out of radius → rejected, distance shown.
- **Can't attend** — asks for a reason → **Absent**, `pending`. Available
  from session creation (advance declaration) until **24 h after session
  end** (grace window, owner's decision). Within the window, a reason from an
  auto-absent member flips `unexcused → pending`. After the window the bot
  refuses and directs them to their section leader.
- **/mystats** — own P/L/A counts, attendance %, flagged entries.
- **Dashboard button** — opens the Mini App (everyone; role decides views).
- **Vetting DMs** — reason submitted → routed approver gets a DM with inline
  Approve / Reject buttons plus a dashboard link. Same service call as the
  dashboard queue.

### Session lifecycle (automatic)

- Auto-open 30 min before `start_time`: bot pushes a check-in prompt to all
  expected members.
- Auto-close at `end_time`: every expected member without a record →
  **Absent / unexcused** (`source=auto`); each section leader receives a
  digest of unexcused + pending counts for their section.
- APScheduler jobs are re-derived from the sessions table on boot (restart
  safe). No admin babysitting required.

### No-show policy

Auto-Absent unexcused at session close (owner's decision). Unexcused entries
appear in the leader's queue for follow-up; follow-up conversations are out
of scope.

## 6. GPS anti-cheat posture

GPS raises the cost of cheating; it does not eliminate spoofing (mock-location
apps exist). Layers, in order of value:

1. Time window — check-in only while the session is open.
2. Radius check — default 150 m (indoor GPS drift tolerance).
3. Accuracy gate — reject fixes with `horizontal_accuracy` > 100 m.
4. Audit trail — raw coords + accuracy stored on every check-in; suspicious
   patterns (identical coords weekly, dead-center pins) are queryable.

Held in reserve (not built now): rotating per-session venue code as a second
factor if cheating is actually observed.

## 7. Dashboard (Telegram Mini App)

Single URL; server renders by role.

| Page | Member | Section Leader | Admin |
|---|---|---|---|
| Home / my stats | yes | yes | yes |
| Vetting queue (approve/reject + note) | — | own section | SL reasons + all |
| Attendance grid (member x session heatmap; click cell to edit) | — | own section | all |
| Stats & charts (trends, section compare, at-risk list) | — | own section | all |
| Members admin (approve pending, roles, sections) | — | — | yes |
| Groups admin (create custom groups, manage membership) | — | — | yes |
| Sessions (create/edit, venue presets, group targeting) | — | — | yes |
| Semester (create, close → CSV, archives) | — | — | yes |
| Audit log viewer | — | — | yes |

Every dashboard write goes through the same service layer as the bot and
records `audit_log` + `edited_by`.

### Auth

- Mini App: Telegram supplies signed `initData`; server verifies the HMAC
  (secret derived from the bot token), looks up the member, and issues a
  short-lived signed session cookie for subsequent htmx requests.
- Plain browser fallback (big screens): Telegram Login Widget at the same
  URL; same verification pattern, same cookie.
- No passwords anywhere. Role checks on every request server-side.

## 8. Semester lifecycle & CSV export

- One `active` semester at a time. Sessions belong to a semester.
- Close semester (admin): marks it `closed`, generates the CSV, and sends it
  as a document in the admin's Telegram chat; archives remain viewable and
  re-exportable in the dashboard.
- CSV shape: rows = members (name, section), columns = session dates,
  cells = `P` / `L` / `A` plus reason-status suffix for vetted entries;
  summary columns (totals, attendance %) at the end.

## 9. Configuration & deploy

Env vars only — no secrets in the repo (public repo):

| Var | Purpose |
|---|---|
| `BOT_TOKEN` | BotFather token |
| `WEBHOOK_SECRET` | secret token Telegram echoes back; webhook rejects mismatches |
| `APP_BASE_URL` | public https URL (webhook + Mini App links) |
| `DATABASE_URL` | Heroku Postgres; `postgres://` rewritten to `postgresql+psycopg://` |
| `SESSION_COOKIE_SECRET` | signs dashboard session cookies |

- `Procfile`: `release: alembic upgrade head` and `web: uvicorn app.main:app`.
- App registers its own webhook (with secret token) on startup.
- Local dev: SQLite + a ~20-line `getUpdates` polling loop
  (`python -m app.dev_poll`) so no public URL/tunnel is needed; identical
  handlers to the webhook path.

## 10. Testing strategy

pytest; no real Telegram anywhere.

- Recorded Telegram update JSON fixtures POSTed to `/webhook` via FastAPI
  TestClient; outbound Bot API calls captured by a fake transport. Assert
  end-to-end behavior (e.g. check-in from 2 km away → rejection message).
- Frozen-clock tests for every time boundary: Present/Late cutoff, 24 h
  grace window, auto-open/auto-close.
- Direct unit tests with known-good vectors: haversine distance, `initData`
  HMAC verification.
- Scheduler jobs are plain functions; tested without APScheduler running.
- Dashboard: route-level tests asserting role gating (member cannot reach
  vetting queue, leader cannot reach other sections' data) and htmx
  fragment correctness.

## 11. Project structure

```
app/
├── main.py              FastAPI app, startup (webhook registration, scheduler)
├── config.py            env parsing, DATABASE_URL rewrite, constants
├── db/
│   ├── models.py        SQLAlchemy models (section 4)
│   └── session.py       engine/session management
├── services/            shared business logic (single write path)
│   ├── attendance.py    check-in validation, status derivation, no-show sweep
│   ├── vetting.py       reason routing, approve/reject
│   ├── members.py       registration, approval, roles, groups
│   ├── sessions.py      session/semester lifecycle
│   ├── stats.py         aggregates for dashboard + /mystats
│   ├── export.py        CSV generation
│   └── geo.py           haversine, accuracy gate
├── bot/
│   ├── telegram.py      thin Bot API client (httpx)
│   ├── dispatcher.py    webhook update routing
│   └── handlers/        checkin, absence, registration, vetting callbacks
├── web/
│   ├── auth.py          initData HMAC, login widget verify, session cookie
│   ├── routes/          dashboard pages + htmx endpoints
│   └── templates/       Jinja + htmx + Chart.js
├── scheduler.py         APScheduler setup, auto-open/auto-close jobs
└── dev_poll.py          local getUpdates loop (dev only)
alembic/                 migrations
tests/
Procfile, runtime pinning, requirements.txt, .env.example
```

## 12. Defaults (owner-tunable per session or globally)

| Setting | Default |
|---|---|
| Check-in radius | 150 m |
| GPS accuracy gate | 100 m |
| Late grace period | 15 min after start |
| Session auto-open | 30 min before start |
| Retro reason window | 24 h after session end |
| Timezone | Asia/Singapore |

## 13. Out of scope

- Following up with members whose reasons were rejected (human process).
- Rotating venue codes (reserved anti-cheat escalation).
- Payments, media handling, inline queries — not needed by this bot.
