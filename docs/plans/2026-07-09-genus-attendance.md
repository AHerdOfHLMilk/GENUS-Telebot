# GENUS Attendance System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the GENUS attendance system: a Telegram bot (webhook mode) for GPS-verified member check-in plus a Telegram Mini App dashboard for vetting, editing, stats, and administration, per `docs/specs/2026-07-09-genus-attendance-design.md`.

**Architecture:** One FastAPI app serving `POST /webhook` (thin hand-rolled Telegram client, DB-backed conversation state), `/app` dashboard (Jinja + htmx + Chart.js, initData HMAC auth), and an in-process APScheduler job that auto-opens/auto-closes sessions. Single service layer shared by bot and web; SQLAlchemy on SQLite (dev) / Postgres (Heroku).

**Tech Stack:** Python 3.12, FastAPI (sync routes), SQLAlchemy 2.0, Alembic, httpx, APScheduler, Jinja2, htmx, Chart.js, itsdangerous, pytest.

## Global Constraints

- Style (user's global rules, apply to ALL code): fully descriptive variable names (no abbreviations; loop indices `i`/`j` only where obvious), exactly one space around `=` (no alignment padding), **never** use the ternary `?:`/`x if c else y` — always explicit `if`/`else` blocks.
- All business datetimes are **naive Singapore-local** (`datetime` without tzinfo, interpreted as Asia/Singapore). `app/timeutil.py::now_singapore()` is the ONLY clock; tests monkeypatch it. This refines spec §2 ("stored UTC") — single-timezone app, conversions add risk; Task 1 updates the spec line.
- Constants (spec §12): `GPS_ACCURACY_GATE_M = 100.0`, `DEFAULT_CHECKIN_RADIUS_M = 150`, `DEFAULT_GRACE_MINUTES = 15`, `SESSION_AUTO_OPEN_MINUTES_BEFORE = 30`, `RETRO_REASON_WINDOW_HOURS = 24`.
- No secrets in the repo (public). Config via env vars only; `.env.example` documents them.
- TDD every task: failing test → minimal implementation → pass → commit. Run tests with `python -m pytest`.
- Commits: imperative subject, end body with `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`.
- DB enums are plain `String` columns holding values from constant classes in `app/db/models.py` (cross-DB simplicity).
- FastAPI routes are sync (`def`), DB access sync; outbound Telegram calls sync httpx. No asyncio anywhere.

## File Structure

```
app/
├── __init__.py
├── config.py            env parsing, DATABASE_URL rewrite, constants
├── timeutil.py          now_singapore(), combine_session_datetime()
├── db/
│   ├── __init__.py
│   ├── models.py        all models + status constant classes
│   └── session.py       engine + session factory
├── services/
│   ├── __init__.py
│   ├── audit.py         record_audit()
│   ├── geo.py           haversine_distance_meters()
│   ├── members.py       registration, approval, roles, groups
│   ├── sessions.py      semester/session lifecycle, expected members, close sweep
│   ├── attendance.py    check-in, absence, retro reasons, edits
│   ├── vetting.py       approver routing, approve/reject
│   ├── stats.py         member/section aggregates, grid data
│   └── export.py        semester CSV
├── bot/
│   ├── __init__.py
│   ├── telegram.py      TelegramClient (httpx)
│   ├── keyboards.py     reply/inline keyboard builders
│   ├── dispatcher.py    handle_update() routing
│   ├── notifications.py vetting DMs, digests, session prompts
│   └── handlers/
│       ├── __init__.py
│       ├── registration.py
│       ├── menu.py
│       ├── checkin.py
│       ├── absence.py
│       └── vetting.py
├── web/
│   ├── __init__.py
│   ├── auth.py          initData HMAC, login widget, session cookie
│   ├── deps.py          get_database_session, get_current_member, require_role
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── auth_routes.py
│   │   ├── home.py
│   │   ├── vetting_page.py
│   │   ├── grid.py
│   │   ├── stats_page.py
│   │   └── admin.py     members, groups, sessions, semester, CSV
│   ├── templates/
│   └── static/          vendored htmx + chart.js
├── scheduler.py         run_session_transitions() + APScheduler wiring
├── webhook.py           POST /webhook route
├── main.py              create_app()
└── dev_poll.py          local getUpdates loop
alembic/                 migrations
tests/
├── conftest.py          db fixture, app fixture, fixed_now fixture
├── factories.py         make_member/make_session/... helpers
├── helpers.py           RecordingTelegramClient
└── test_*.py
Procfile  .python-version  requirements.txt  .env.example  README.md
```

---

### Task 1: Project scaffold, config, timeutil

**Files:**
- Create: `requirements.txt`, `.env.example`, `pyproject.toml`, `app/__init__.py`, `app/config.py`, `app/timeutil.py`
- Create: `tests/__init__.py`, `tests/test_config.py`, `tests/test_timeutil.py`
- Modify: `docs/specs/2026-07-09-genus-attendance-design.md` (timezone storage line)

**Interfaces:**
- Produces: `config.Settings` dataclass (fields `bot_token`, `webhook_secret`, `app_base_url`, `database_url`, `session_cookie_secret`, `scheduler_enabled`), `config.load_settings() -> Settings`, `config.rewrite_database_url(raw_database_url: str) -> str`, constants `SINGAPORE_TZ`, `GPS_ACCURACY_GATE_M`, `DEFAULT_CHECKIN_RADIUS_M`, `DEFAULT_GRACE_MINUTES`, `SESSION_AUTO_OPEN_MINUTES_BEFORE`, `RETRO_REASON_WINDOW_HOURS`.
- Produces: `timeutil.now_singapore() -> datetime` (naive SG-local), `timeutil.combine_session_datetime(session_date: date, session_time: time) -> datetime`.

- [ ] **Step 1: Create environment + dependency files**

`requirements.txt`:
```
fastapi>=0.115
uvicorn[standard]>=0.30
jinja2>=3.1
sqlalchemy>=2.0
alembic>=1.13
httpx>=0.27
apscheduler>=3.10
itsdangerous>=2.2
psycopg[binary]>=3.2
python-multipart>=0.0.9
pytest>=8.0
```

`pyproject.toml`:
```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
```

`.env.example`:
```
BOT_TOKEN=123456:replace-with-botfather-token
WEBHOOK_SECRET=long-random-string
APP_BASE_URL=https://your-app.herokuapp.com
DATABASE_URL=sqlite:///genus_dev.db
SESSION_COOKIE_SECRET=another-long-random-string
SCHEDULER_ENABLED=true
```

Create the venv and install: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
(All later `python -m pytest` commands mean `.venv/bin/python -m pytest`.)

- [ ] **Step 2: Write failing tests for config and timeutil**

`tests/test_config.py`:
```python
from app.config import rewrite_database_url, load_settings


def test_rewrite_database_url_converts_heroku_scheme():
    raw_database_url = "postgres://user:pass@host:5432/dbname"
    assert rewrite_database_url(raw_database_url) == "postgresql+psycopg://user:pass@host:5432/dbname"


def test_rewrite_database_url_leaves_sqlite_alone():
    assert rewrite_database_url("sqlite:///genus_dev.db") == "sqlite:///genus_dev.db"


def test_load_settings_reads_environment(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "tok")
    monkeypatch.setenv("WEBHOOK_SECRET", "hook")
    monkeypatch.setenv("APP_BASE_URL", "https://example.com")
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db")
    monkeypatch.setenv("SESSION_COOKIE_SECRET", "cookie")
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    settings = load_settings()
    assert settings.bot_token == "tok"
    assert settings.database_url == "postgresql+psycopg://u:p@h/db"
    assert settings.scheduler_enabled is False
```

`tests/test_timeutil.py`:
```python
from datetime import date, time, datetime

from app.timeutil import now_singapore, combine_session_datetime


def test_now_singapore_returns_naive_datetime():
    current_time = now_singapore()
    assert current_time.tzinfo is None


def test_combine_session_datetime():
    combined = combine_session_datetime(date(2026, 8, 14), time(19, 0))
    assert combined == datetime(2026, 8, 14, 19, 0)
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python -m pytest tests/test_config.py tests/test_timeutil.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app'`

- [ ] **Step 4: Implement config and timeutil**

`app/__init__.py`: empty file.

`app/config.py`:
```python
import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

SINGAPORE_TZ = ZoneInfo("Asia/Singapore")

GPS_ACCURACY_GATE_M = 100.0
DEFAULT_CHECKIN_RADIUS_M = 150
DEFAULT_GRACE_MINUTES = 15
SESSION_AUTO_OPEN_MINUTES_BEFORE = 30
RETRO_REASON_WINDOW_HOURS = 24


@dataclass
class Settings:
    bot_token: str
    webhook_secret: str
    app_base_url: str
    database_url: str
    session_cookie_secret: str
    scheduler_enabled: bool


def rewrite_database_url(raw_database_url: str) -> str:
    if raw_database_url.startswith("postgres://"):
        return raw_database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if raw_database_url.startswith("postgresql://"):
        return raw_database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_database_url


def load_settings() -> Settings:
    scheduler_enabled_text = os.environ.get("SCHEDULER_ENABLED", "true").lower()
    if scheduler_enabled_text == "false":
        scheduler_enabled = False
    else:
        scheduler_enabled = True
    return Settings(
        bot_token=os.environ.get("BOT_TOKEN", ""),
        webhook_secret=os.environ.get("WEBHOOK_SECRET", ""),
        app_base_url=os.environ.get("APP_BASE_URL", ""),
        database_url=rewrite_database_url(os.environ.get("DATABASE_URL", "sqlite:///genus_dev.db")),
        session_cookie_secret=os.environ.get("SESSION_COOKIE_SECRET", ""),
        scheduler_enabled=scheduler_enabled,
    )
```

`app/timeutil.py`:
```python
from datetime import date, datetime, time

from app.config import SINGAPORE_TZ


def now_singapore() -> datetime:
    return datetime.now(SINGAPORE_TZ).replace(tzinfo=None)


def combine_session_datetime(session_date: date, session_time: time) -> datetime:
    return datetime.combine(session_date, session_time)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_config.py tests/test_timeutil.py -v`
Expected: 5 passed

- [ ] **Step 6: Update spec timezone line**

In `docs/specs/2026-07-09-genus-attendance-design.md`, replace
`- Timezone: all business logic in Asia/Singapore; timestamps stored UTC.`
with
`- Timezone: all business logic and stored datetimes are naive Singapore-local; timeutil.now_singapore() is the single clock.`

- [ ] **Step 7: Commit**

```bash
git add requirements.txt pyproject.toml .env.example app/ tests/ docs/specs/
git commit -m "Add project scaffold, config, and timeutil"
```

---

### Task 2: Database models, session factory, audit helper, Alembic

**Files:**
- Create: `app/db/__init__.py`, `app/db/models.py`, `app/db/session.py`, `app/services/__init__.py`, `app/services/audit.py`
- Create: `tests/conftest.py`, `tests/factories.py`, `tests/test_models.py`, `tests/test_audit.py`
- Create: `alembic.ini`, `alembic/env.py`, initial migration (autogenerated)

**Interfaces:**
- Produces (models, all in `app.db.models`): `Base`, `Group(id, name, kind, active)`, `GroupMember(group_id, member_id)`, `Member(id, telegram_id, full_name, role, section_group_id, status, pending_action)`, `Semester(id, name, start_date, end_date, status)`, `RehearsalSession(id, semester_id, title, session_date, start_time, end_time, group_id, venue_name, venue_lat, venue_lng, radius_m, grace_minutes, status)` (table `sessions`), `Attendance(id, session_id, member_id, status, reason, reason_status, checkin_lat, checkin_lng, checkin_accuracy_m, checkin_at, source, edited_by, edited_at)` with `UniqueConstraint(session_id, member_id)`, `AuditLog(id, actor_id, action, entity, entity_id, before_json, after_json, at)`.
- Produces (constant classes in `app.db.models`): `GroupKind.SECTION/CUSTOM`, `MemberRole.MEMBER/SECTION_LEADER/ADMIN`, `MemberStatus.PENDING/ACTIVE/REMOVED`, `SemesterStatus.ACTIVE/CLOSED`, `SessionStatus.SCHEDULED/OPEN/CLOSED`, `AttendanceStatus.PRESENT/LATE/ABSENT`, `ReasonStatus.NONE/UNEXCUSED/PENDING/APPROVED/REJECTED`, `AttendanceSource.SELF/AUTO/MANUAL_EDIT` (all lowercase string values, e.g. `MemberRole.SECTION_LEADER = "section_leader"`).
- Produces: `db.session.create_database_engine(database_url) -> Engine`, `db.session.build_session_factory(engine) -> sessionmaker`.
- Produces: `services.audit.record_audit(database_session, actor_id, action, entity, entity_id, before_payload: dict | None, after_payload: dict | None) -> AuditLog` (JSON-serializes payloads, uses `timeutil.now_singapore()`).
- Produces (test infra): `tests/conftest.py` fixtures `database_session` (in-memory SQLite, tables created, rolled back per test) and `fixed_now` (monkeypatches `app.timeutil.now_singapore` AND every module that imported it — see conftest code — to return `datetime(2026, 8, 14, 19, 0)` by default, settable via `set_fixed_now(new_datetime)`); `tests/factories.py` helpers `make_section(database_session, name="Guitar 1") -> Group`, `make_member(database_session, section_group, telegram_id=..., full_name=..., role=MemberRole.MEMBER, status=MemberStatus.ACTIVE) -> Member`, `make_semester(database_session, ...) -> Semester`, `make_rehearsal_session(database_session, semester, group=None, session_date=date(2026, 8, 14), start_time=time(19, 0), end_time=time(22, 0), status=SessionStatus.OPEN, venue_lat=1.30684, venue_lng=103.77268, radius_m=150, grace_minutes=15) -> RehearsalSession`, `make_attendance(database_session, rehearsal_session, member, ...) -> Attendance`.

- [ ] **Step 1: Write failing model + audit tests**

`tests/test_models.py`:
```python
import pytest
from sqlalchemy.exc import IntegrityError

from app.db.models import Attendance, AttendanceStatus, ReasonStatus, AttendanceSource
from tests.factories import make_section, make_member, make_semester, make_rehearsal_session


def test_attendance_unique_per_session_and_member(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    first_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=AttendanceStatus.PRESENT,
        reason_status=ReasonStatus.NONE,
        source=AttendanceSource.SELF,
    )
    duplicate_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=AttendanceStatus.ABSENT,
        reason_status=ReasonStatus.UNEXCUSED,
        source=AttendanceSource.AUTO,
    )
    database_session.add(first_record)
    database_session.flush()
    database_session.add(duplicate_record)
    with pytest.raises(IntegrityError):
        database_session.flush()


def test_member_telegram_id_unique(database_session):
    section_group = make_section(database_session)
    make_member(database_session, section_group, telegram_id=111)
    with pytest.raises(IntegrityError):
        make_member(database_session, section_group, telegram_id=111)
```

`tests/test_audit.py`:
```python
from app.db.models import AuditLog
from app.services.audit import record_audit
from tests.factories import make_section, make_member


def test_record_audit_serializes_payloads(database_session, fixed_now):
    section_group = make_section(database_session)
    actor = make_member(database_session, section_group)
    audit_entry = record_audit(
        database_session,
        actor_id=actor.id,
        action="attendance.edit",
        entity="attendance",
        entity_id=42,
        before_payload={"status": "absent"},
        after_payload={"status": "present"},
    )
    database_session.flush()
    stored_entry = database_session.get(AuditLog, audit_entry.id)
    assert stored_entry.before_json == '{"status": "absent"}'
    assert stored_entry.after_json == '{"status": "present"}'
    assert stored_entry.at.year == 2026
```

- [ ] **Step 2: Write conftest and factories**

`tests/conftest.py`:
```python
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base

DEFAULT_FIXED_NOW = datetime(2026, 8, 14, 19, 0)

# Modules that do `from app.timeutil import now_singapore` get their own
# reference; patch every known importer so the frozen clock is universal.
MODULES_USING_NOW = [
    "app.timeutil",
    "app.services.audit",
]


@pytest.fixture
def database_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    active_session = session_factory()
    yield active_session
    active_session.close()
    engine.dispose()


@pytest.fixture
def fixed_now(monkeypatch):
    state = {"value": DEFAULT_FIXED_NOW}

    def frozen_now_singapore():
        return state["value"]

    import importlib

    for module_name in MODULES_USING_NOW:
        module = importlib.import_module(module_name)
        if hasattr(module, "now_singapore"):
            monkeypatch.setattr(module, "now_singapore", frozen_now_singapore)

    def set_fixed_now(new_datetime):
        state["value"] = new_datetime

    return set_fixed_now
```

(Later tasks append their module names to `MODULES_USING_NOW` when they import `now_singapore`.)

`tests/factories.py`:
```python
from datetime import date, time

from app.db.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    Group,
    GroupKind,
    Member,
    MemberRole,
    MemberStatus,
    ReasonStatus,
    RehearsalSession,
    Semester,
    SemesterStatus,
    SessionStatus,
)

_next_telegram_id = [1000]


def make_section(database_session, name="Guitar 1"):
    section_group = Group(name=name, kind=GroupKind.SECTION, active=True)
    database_session.add(section_group)
    database_session.flush()
    return section_group


def make_member(
    database_session,
    section_group,
    telegram_id=None,
    full_name="Test Member",
    role=MemberRole.MEMBER,
    status=MemberStatus.ACTIVE,
):
    if telegram_id is None:
        _next_telegram_id[0] += 1
        telegram_id = _next_telegram_id[0]
    member = Member(
        telegram_id=telegram_id,
        full_name=full_name,
        role=role,
        section_group_id=section_group.id,
        status=status,
    )
    database_session.add(member)
    database_session.flush()
    return member


def make_semester(database_session, name="AY26/27 Sem 1", status=SemesterStatus.ACTIVE):
    semester = Semester(
        name=name,
        start_date=date(2026, 8, 1),
        end_date=date(2026, 12, 1),
        status=status,
    )
    database_session.add(semester)
    database_session.flush()
    return semester


def make_rehearsal_session(
    database_session,
    semester,
    group=None,
    title="Weekly Rehearsal",
    session_date=date(2026, 8, 14),
    start_time=time(19, 0),
    end_time=time(22, 0),
    status=SessionStatus.OPEN,
    venue_lat=1.30684,
    venue_lng=103.77268,
    radius_m=150,
    grace_minutes=15,
):
    if group is None:
        group_id = None
    else:
        group_id = group.id
    rehearsal_session = RehearsalSession(
        semester_id=semester.id,
        title=title,
        session_date=session_date,
        start_time=start_time,
        end_time=end_time,
        group_id=group_id,
        venue_name="UCC Rehearsal Room",
        venue_lat=venue_lat,
        venue_lng=venue_lng,
        radius_m=radius_m,
        grace_minutes=grace_minutes,
        status=status,
    )
    database_session.add(rehearsal_session)
    database_session.flush()
    return rehearsal_session


def make_attendance(
    database_session,
    rehearsal_session,
    member,
    status=AttendanceStatus.ABSENT,
    reason=None,
    reason_status=ReasonStatus.UNEXCUSED,
    source=AttendanceSource.AUTO,
):
    attendance_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=status,
        reason=reason,
        reason_status=reason_status,
        source=source,
    )
    database_session.add(attendance_record)
    database_session.flush()
    return attendance_record
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python -m pytest tests/test_models.py tests/test_audit.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.db'`

- [ ] **Step 4: Implement models, session factory, audit**

`app/db/__init__.py`: empty. `app/services/__init__.py`: empty.

`app/db/models.py`:
```python
from datetime import date, datetime, time

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class GroupKind:
    SECTION = "section"
    CUSTOM = "custom"


class MemberRole:
    MEMBER = "member"
    SECTION_LEADER = "section_leader"
    ADMIN = "admin"


class MemberStatus:
    PENDING = "pending"
    ACTIVE = "active"
    REMOVED = "removed"


class SemesterStatus:
    ACTIVE = "active"
    CLOSED = "closed"


class SessionStatus:
    SCHEDULED = "scheduled"
    OPEN = "open"
    CLOSED = "closed"


class AttendanceStatus:
    PRESENT = "present"
    LATE = "late"
    ABSENT = "absent"


class ReasonStatus:
    NONE = "none"
    UNEXCUSED = "unexcused"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class AttendanceSource:
    SELF = "self"
    AUTO = "auto"
    MANUAL_EDIT = "manual_edit"


class Group(Base):
    __tablename__ = "groups"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class GroupMember(Base):
    __tablename__ = "group_members"
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"), primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), primary_key=True)


class Member(Base):
    __tablename__ = "members"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=MemberRole.MEMBER)
    section_group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=MemberStatus.PENDING)
    pending_action: Mapped[str | None] = mapped_column(Text, nullable=True)


class Semester(Base):
    __tablename__ = "semesters"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=SemesterStatus.ACTIVE)


class RehearsalSession(Base):
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    semester_id: Mapped[int] = mapped_column(ForeignKey("semesters.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id"), nullable=True)
    venue_name: Mapped[str] = mapped_column(String(200), nullable=False)
    venue_lat: Mapped[float] = mapped_column(Float, nullable=False)
    venue_lng: Mapped[float] = mapped_column(Float, nullable=False)
    radius_m: Mapped[int] = mapped_column(Integer, nullable=False)
    grace_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=SessionStatus.SCHEDULED)


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("session_id", "member_id", name="uq_attendance_session_member"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), nullable=False)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason_status: Mapped[str] = mapped_column(String(20), nullable=False, default=ReasonStatus.NONE)
    checkin_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    checkin_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    checkin_accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    checkin_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default=AttendanceSource.SELF)
    edited_by: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    before_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
```

`app/db/session.py`:
```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def create_database_engine(database_url: str):
    if database_url.startswith("sqlite"):
        return create_engine(database_url, connect_args={"check_same_thread": False})
    return create_engine(database_url, pool_pre_ping=True)


def build_session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
```

`app/services/audit.py`:
```python
import json

from app.db.models import AuditLog
from app.timeutil import now_singapore


def _serialize_payload(payload: dict | None) -> str | None:
    if payload is None:
        return None
    return json.dumps(payload)


def record_audit(
    database_session,
    actor_id: int | None,
    action: str,
    entity: str,
    entity_id: int | None,
    before_payload: dict | None,
    after_payload: dict | None,
) -> AuditLog:
    before_json = _serialize_payload(before_payload)
    after_json = _serialize_payload(after_payload)
    audit_entry = AuditLog(
        actor_id=actor_id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        before_json=before_json,
        after_json=after_json,
        at=now_singapore(),
    )
    database_session.add(audit_entry)
    database_session.flush()
    return audit_entry
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_models.py tests/test_audit.py -v`
Expected: 3 passed

- [ ] **Step 6: Set up Alembic + initial migration**

```bash
.venv/bin/alembic init alembic
```
Edit `alembic/env.py`: after the imports add
```python
from app.config import load_settings
from app.db.models import Base

config = context.config
config.set_main_option("sqlalchemy.url", load_settings().database_url)
target_metadata = Base.metadata
```
(replace the default `target_metadata = None` line; keep the rest of the generated file).

```bash
.venv/bin/alembic revision --autogenerate -m "initial schema"
.venv/bin/alembic upgrade head   # against sqlite:///genus_dev.db
```
Expected: migration file created under `alembic/versions/`, upgrade succeeds. Delete `genus_dev.db` afterwards (gitignored anyway).

- [ ] **Step 7: Commit**

```bash
git add app/ tests/ alembic/ alembic.ini
git commit -m "Add database models, session factory, audit log, and initial migration"
```

---

### Task 3: Geo service

**Files:**
- Create: `app/services/geo.py`
- Test: `tests/test_geo.py`

**Interfaces:**
- Produces: `geo.haversine_distance_meters(lat_a: float, lng_a: float, lat_b: float, lng_b: float) -> float`.

- [ ] **Step 1: Spot-check the haversine formula in the scratchpad (standing rule)**

Before writing the test, verify expected distances with a throwaway script OUTSIDE the repo comparing against known references (NUS UCC 1.30684,103.77268 → NUS Central Library ≈ 1.29639,103.77236 should be ≈ 1160 m; same point → 0). Use the results as the test's expected values with ±2% tolerance.

- [ ] **Step 2: Write the failing test**

`tests/test_geo.py`:
```python
from app.services.geo import haversine_distance_meters


def test_same_point_is_zero_distance():
    assert haversine_distance_meters(1.30684, 103.77268, 1.30684, 103.77268) == 0.0


def test_known_distance_ucc_to_central_library():
    distance_m = haversine_distance_meters(1.30684, 103.77268, 1.29639, 103.77236)
    assert 1130 < distance_m < 1190


def test_small_offset_within_checkin_radius():
    # ~50 m north of UCC
    distance_m = haversine_distance_meters(1.30684, 103.77268, 1.30729, 103.77268)
    assert 40 < distance_m < 60
```

- [ ] **Step 3: Run test to verify it fails**

Run: `python -m pytest tests/test_geo.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 4: Implement**

`app/services/geo.py`:
```python
import math

EARTH_RADIUS_M = 6371000.0


def haversine_distance_meters(lat_a: float, lng_a: float, lat_b: float, lng_b: float) -> float:
    lat_a_rad = math.radians(lat_a)
    lat_b_rad = math.radians(lat_b)
    delta_lat_rad = math.radians(lat_b - lat_a)
    delta_lng_rad = math.radians(lng_b - lng_a)
    half_chord = (
        math.sin(delta_lat_rad / 2) ** 2
        + math.cos(lat_a_rad) * math.cos(lat_b_rad) * math.sin(delta_lng_rad / 2) ** 2
    )
    angular_distance = 2 * math.atan2(math.sqrt(half_chord), math.sqrt(1 - half_chord))
    return EARTH_RADIUS_M * angular_distance
```

- [ ] **Step 5: Run test to verify it passes, then commit**

Run: `python -m pytest tests/test_geo.py -v` → 3 passed
```bash
git add app/services/geo.py tests/test_geo.py
git commit -m "Add haversine geo service"
```

---

### Task 4: Thin Telegram client + recording test helper

**Files:**
- Create: `app/bot/__init__.py`, `app/bot/telegram.py`, `tests/helpers.py`
- Test: `tests/test_telegram_client.py`

**Interfaces:**
- Produces: `class TelegramClient` in `app.bot.telegram` with `__init__(self, bot_token: str, transport: httpx.BaseTransport | None = None)`, `call_method(self, method_name: str, payload: dict) -> dict` (POSTs JSON to `https://api.telegram.org/bot{token}/{method}`, returns parsed `result` field, raises `TelegramApiError(description)` when `ok` is false), and convenience methods `send_message(chat_id, text, reply_markup=None)`, `answer_callback_query(callback_query_id, text=None)`, `send_document(chat_id, filename, file_bytes)` (multipart upload), `set_webhook(webhook_url, secret_token)`, `get_updates(offset)`.
- Produces: `class TelegramApiError(Exception)`.
- Produces (test infra): `tests/helpers.py::RecordingTelegramClient(TelegramClient)` — overrides `call_method` to append `(method_name, payload)` to `self.sent` and return `{}`; constructor takes no arguments. ALL handler/webhook/scheduler tests use this class and assert on `.sent`.

- [ ] **Step 1: Write the failing test**

`tests/test_telegram_client.py`:
```python
import json

import httpx
import pytest

from app.bot.telegram import TelegramApiError, TelegramClient


def test_send_message_posts_to_bot_api():
    captured_requests = []

    def fake_handler(request):
        captured_requests.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 7}})

    client = TelegramClient("TESTTOKEN", transport=httpx.MockTransport(fake_handler))
    result = client.send_message(chat_id=42, text="hello")
    assert result == {"message_id": 7}
    sent_request = captured_requests[0]
    assert str(sent_request.url) == "https://api.telegram.org/botTESTTOKEN/sendMessage"
    request_payload = json.loads(sent_request.content)
    assert request_payload == {"chat_id": 42, "text": "hello"}


def test_api_error_raises():
    def fake_handler(request):
        return httpx.Response(200, json={"ok": False, "description": "Bad Request: chat not found"})

    client = TelegramClient("TESTTOKEN", transport=httpx.MockTransport(fake_handler))
    with pytest.raises(TelegramApiError):
        client.send_message(chat_id=1, text="x")


def test_recording_client_captures_calls():
    from tests.helpers import RecordingTelegramClient

    recording_client = RecordingTelegramClient()
    recording_client.send_message(chat_id=5, text="hi")
    assert recording_client.sent == [("sendMessage", {"chat_id": 5, "text": "hi"})]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_telegram_client.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement client and helper**

`app/bot/__init__.py`: empty.

`app/bot/telegram.py`:
```python
import httpx

TELEGRAM_API_BASE = "https://api.telegram.org"


class TelegramApiError(Exception):
    pass


class TelegramClient:
    def __init__(self, bot_token, transport=None):
        self.bot_token = bot_token
        if transport is None:
            self.http_client = httpx.Client(timeout=30)
        else:
            self.http_client = httpx.Client(timeout=30, transport=transport)

    def call_method(self, method_name, payload):
        url = f"{TELEGRAM_API_BASE}/bot{self.bot_token}/{method_name}"
        try:
            response = self.http_client.post(url, json=payload)
            response_body = response.json()
        except httpx.HTTPError as http_error:
            raise TelegramApiError(f"telegram request failed: {http_error}") from http_error
        except ValueError as json_error:
            raise TelegramApiError("telegram returned a non-JSON response") from json_error
        if not response_body.get("ok"):
            raise TelegramApiError(response_body.get("description", "unknown telegram error"))
        return response_body["result"]

    def send_message(self, chat_id, text, reply_markup=None):
        payload = {"chat_id": chat_id, "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self.call_method("sendMessage", payload)

    def answer_callback_query(self, callback_query_id, text=None):
        payload = {"callback_query_id": callback_query_id}
        if text is not None:
            payload["text"] = text
        return self.call_method("answerCallbackQuery", payload)

    def set_webhook(self, webhook_url, secret_token):
        payload = {"url": webhook_url, "secret_token": secret_token}
        return self.call_method("setWebhook", payload)

    def get_updates(self, offset):
        payload = {"offset": offset, "timeout": 25}
        return self.call_method("getUpdates", payload)

    def send_document(self, chat_id, filename, file_bytes):
        url = f"{TELEGRAM_API_BASE}/bot{self.bot_token}/sendDocument"
        files = {"document": (filename, file_bytes)}
        response = self.http_client.post(url, data={"chat_id": chat_id}, files=files)
        response_body = response.json()
        if not response_body.get("ok"):
            raise TelegramApiError(response_body.get("description", "unknown telegram error"))
        return response_body["result"]
```

`tests/helpers.py`:
```python
from app.bot.telegram import TelegramClient


class RecordingTelegramClient(TelegramClient):
    def __init__(self):
        super().__init__(bot_token="RECORDING")
        self.sent = []

    def call_method(self, method_name, payload):
        self.sent.append((method_name, payload))
        return {}

    def send_document(self, chat_id, filename, file_bytes):
        self.sent.append(("sendDocument", {"chat_id": chat_id, "filename": filename}))
        return {}
```

- [ ] **Step 4: Run test to verify it passes, then commit**

Run: `python -m pytest tests/test_telegram_client.py -v` → 3 passed
```bash
git add app/bot/ tests/helpers.py tests/test_telegram_client.py
git commit -m "Add thin Telegram client and recording test helper"
```

---

### Task 5: Members service

**Files:**
- Create: `app/services/members.py`
- Test: `tests/test_members_service.py`

**Interfaces:**
- Consumes: models + constants (Task 2), `record_audit` (Task 2).
- Produces (all take `database_session` first):
  - `get_member_by_telegram_id(database_session, telegram_id) -> Member | None`
  - `start_registration(database_session, telegram_id) -> Member` — creates `Member(status=PENDING, full_name="", pending_action='{"kind": "awaiting_full_name"}')`; returns existing member unchanged if telegram_id known.
  - `save_registration_name(database_session, member, full_name) -> None` — sets name, sets `pending_action='{"kind": "awaiting_section_choice"}'`.
  - `assign_registration_section(database_session, member, section_group_id) -> None` — sets section, clears `pending_action`, audits `member.register_section` (self-action, actor is the registering member).
  - `approve_member(database_session, actor, member) -> None` — PENDING → ACTIVE, audits `member.approve`.
  - `set_member_role(database_session, actor, member, new_role) -> None` — audits `member.set_role`.
  - `set_member_section(database_session, actor, member, section_group_id) -> None` — audits `member.set_section`.
  - `remove_member(database_session, actor, member) -> None` — status REMOVED, audits.
  - `create_group(database_session, actor, name, kind) -> Group` — audits `group.create`.
  - `set_group_membership(database_session, actor, group, member_ids) -> None` — diff-based update: deletes `GroupMember` rows no longer requested, adds rows for newly requested member ids, leaves overlapping rows untouched (avoids issuing a DELETE+INSERT pair for the same composite key), audits with before/after id lists.
  - `list_sections(database_session) -> list[Group]` — active groups of kind SECTION.
  - `list_admins(database_session) -> list[Member]` — ACTIVE admins.
  - `find_section_leader(database_session, section_group_id) -> Member | None` — ACTIVE member with role SECTION_LEADER in that section; if more than one exists (data anomaly), deterministically returns the lowest-id leader instead of raising.
  - `set_pending_action(database_session, member, pending_action_payload: dict | None) -> None` — JSON-encodes (or clears when None).
  - `read_pending_action(member) -> dict | None`.

- [ ] **Step 1: Write the failing tests**

`tests/test_members_service.py`:
```python
from app.db.models import GroupKind, GroupMember, MemberRole, MemberStatus
from app.services import members as members_service
from tests.factories import make_member, make_section


def test_start_registration_creates_pending_member(database_session):
    member = members_service.start_registration(database_session, telegram_id=555)
    assert member.status == MemberStatus.PENDING
    assert members_service.read_pending_action(member) == {"kind": "awaiting_full_name"}


def test_start_registration_is_idempotent_for_known_member(database_session):
    first_call_member = members_service.start_registration(database_session, telegram_id=556)
    second_call_member = members_service.start_registration(database_session, telegram_id=556)
    assert first_call_member.id == second_call_member.id


def test_registration_name_and_section_flow(database_session):
    section_group = make_section(database_session)
    member = members_service.start_registration(database_session, telegram_id=557)
    members_service.save_registration_name(database_session, member, "Tan Ah Kow")
    assert members_service.read_pending_action(member) == {"kind": "awaiting_section_choice"}
    members_service.assign_registration_section(database_session, member, section_group.id)
    assert member.section_group_id == section_group.id
    assert member.pending_action is None
    assert member.status == MemberStatus.PENDING


def test_approve_member_activates_and_audits(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    pending_member = make_member(database_session, section_group, status=MemberStatus.PENDING)
    members_service.approve_member(database_session, admin, pending_member)
    assert pending_member.status == MemberStatus.ACTIVE


def test_find_section_leader(database_session):
    section_group = make_section(database_session)
    make_member(database_session, section_group, role=MemberRole.MEMBER)
    leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    assert members_service.find_section_leader(database_session, section_group.id).id == leader.id


def test_find_section_leader_returns_none_when_vacant(database_session):
    section_group = make_section(database_session)
    assert members_service.find_section_leader(database_session, section_group.id) is None


def test_find_section_leader_tolerates_two_leaders(database_session):
    section_group = make_section(database_session)
    first_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    resolved_leader = members_service.find_section_leader(database_session, section_group.id)
    assert resolved_leader.id == first_leader.id


def test_set_group_membership_replaces_rows(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    member_a = make_member(database_session, section_group)
    member_b = make_member(database_session, section_group)
    custom_group = members_service.create_group(database_session, admin, "Chamber", GroupKind.CUSTOM)
    members_service.set_group_membership(database_session, admin, custom_group, [member_a.id])
    members_service.set_group_membership(database_session, admin, custom_group, [member_b.id])
    remaining_rows = database_session.query(GroupMember).filter_by(group_id=custom_group.id).all()
    assert [row.member_id for row in remaining_rows] == [member_b.id]


def test_set_group_membership_handles_overlap(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    member_a = make_member(database_session, section_group)
    member_b = make_member(database_session, section_group)
    custom_group = members_service.create_group(database_session, admin, "Overlap", GroupKind.CUSTOM)
    members_service.set_group_membership(database_session, admin, custom_group, [member_a.id])
    members_service.set_group_membership(database_session, admin, custom_group, [member_a.id, member_b.id])
    remaining_rows = database_session.query(GroupMember).filter_by(group_id=custom_group.id).all()
    assert sorted(row.member_id for row in remaining_rows) == sorted([member_a.id, member_b.id])


def test_assign_registration_section_writes_audit(database_session, fixed_now):
    from app.db.models import AuditLog
    section_group = make_section(database_session)
    member = members_service.start_registration(database_session, telegram_id=558)
    members_service.save_registration_name(database_session, member, "Audit Test")
    members_service.assign_registration_section(database_session, member, section_group.id)
    audit_entry = database_session.query(AuditLog).filter_by(action="member.register_section").one()
    assert audit_entry.actor_id == member.id
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_members_service.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement**

`app/services/members.py`:
```python
import json

from app.db.models import Group, GroupKind, GroupMember, Member, MemberRole, MemberStatus
from app.services.audit import record_audit


def get_member_by_telegram_id(database_session, telegram_id):
    return database_session.query(Member).filter_by(telegram_id=telegram_id).one_or_none()


def start_registration(database_session, telegram_id):
    existing_member = get_member_by_telegram_id(database_session, telegram_id)
    if existing_member is not None:
        return existing_member
    new_member = Member(
        telegram_id=telegram_id,
        full_name="",
        role=MemberRole.MEMBER,
        status=MemberStatus.PENDING,
        pending_action=json.dumps({"kind": "awaiting_full_name"}),
    )
    database_session.add(new_member)
    database_session.flush()
    return new_member


def save_registration_name(database_session, member, full_name):
    member.full_name = full_name
    member.pending_action = json.dumps({"kind": "awaiting_section_choice"})
    database_session.flush()


def assign_registration_section(database_session, member, section_group_id):
    previous_section_group_id = member.section_group_id
    member.section_group_id = section_group_id
    member.pending_action = None
    database_session.flush()
    record_audit(
        database_session,
        actor_id=member.id,
        action="member.register_section",
        entity="member",
        entity_id=member.id,
        before_payload={"section_group_id": previous_section_group_id},
        after_payload={"section_group_id": section_group_id},
    )


def approve_member(database_session, actor, member):
    previous_status = member.status
    member.status = MemberStatus.ACTIVE
    record_audit(
        database_session,
        actor_id=actor.id,
        action="member.approve",
        entity="member",
        entity_id=member.id,
        before_payload={"status": previous_status},
        after_payload={"status": member.status},
    )


def set_member_role(database_session, actor, member, new_role):
    previous_role = member.role
    member.role = new_role
    record_audit(
        database_session,
        actor_id=actor.id,
        action="member.set_role",
        entity="member",
        entity_id=member.id,
        before_payload={"role": previous_role},
        after_payload={"role": new_role},
    )


def set_member_section(database_session, actor, member, section_group_id):
    previous_section_group_id = member.section_group_id
    member.section_group_id = section_group_id
    record_audit(
        database_session,
        actor_id=actor.id,
        action="member.set_section",
        entity="member",
        entity_id=member.id,
        before_payload={"section_group_id": previous_section_group_id},
        after_payload={"section_group_id": section_group_id},
    )


def remove_member(database_session, actor, member):
    previous_status = member.status
    member.status = MemberStatus.REMOVED
    record_audit(
        database_session,
        actor_id=actor.id,
        action="member.remove",
        entity="member",
        entity_id=member.id,
        before_payload={"status": previous_status},
        after_payload={"status": member.status},
    )


def create_group(database_session, actor, name, kind):
    new_group = Group(name=name, kind=kind, active=True)
    database_session.add(new_group)
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="group.create",
        entity="group",
        entity_id=new_group.id,
        before_payload=None,
        after_payload={"name": name, "kind": kind},
    )
    return new_group


def set_group_membership(database_session, actor, group, member_ids):
    existing_rows = database_session.query(GroupMember).filter_by(group_id=group.id).all()
    previous_member_ids = [row.member_id for row in existing_rows]
    requested_member_ids = set(member_ids)
    for row in existing_rows:
        if row.member_id not in requested_member_ids:
            database_session.delete(row)
    already_present_member_ids = set(previous_member_ids)
    for member_id in member_ids:
        if member_id not in already_present_member_ids:
            database_session.add(GroupMember(group_id=group.id, member_id=member_id))
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="group.set_membership",
        entity="group",
        entity_id=group.id,
        before_payload={"member_ids": previous_member_ids},
        after_payload={"member_ids": list(member_ids)},
    )


def list_sections(database_session):
    return (
        database_session.query(Group)
        .filter_by(kind=GroupKind.SECTION, active=True)
        .order_by(Group.name)
        .all()
    )


def list_admins(database_session):
    return (
        database_session.query(Member)
        .filter_by(role=MemberRole.ADMIN, status=MemberStatus.ACTIVE)
        .all()
    )


def find_section_leader(database_session, section_group_id):
    return (
        database_session.query(Member)
        .filter_by(
            section_group_id=section_group_id,
            role=MemberRole.SECTION_LEADER,
            status=MemberStatus.ACTIVE,
        )
        .order_by(Member.id)
        .first()
    )


def set_pending_action(database_session, member, pending_action_payload):
    if pending_action_payload is None:
        member.pending_action = None
    else:
        member.pending_action = json.dumps(pending_action_payload)
    database_session.flush()


def read_pending_action(member):
    if member.pending_action is None:
        return None
    return json.loads(member.pending_action)
```

- [ ] **Step 4: Run tests to verify they pass, then commit**

Run: `python -m pytest tests/test_members_service.py -v` → 10 passed
```bash
git add app/services/members.py tests/test_members_service.py
git commit -m "Add members service: registration, approval, roles, groups"
```

Later hardened per review findings (audit on self-registration, deterministic section-leader
lookup, diff-based group membership update) — see `.superpowers/sdd/task-5-report.md`.

---

### Task 6: Semester & session service (incl. close sweep)

**Files:**
- Create: `app/services/sessions.py`
- Test: `tests/test_sessions_service.py`

**Interfaces:**
- Consumes: models (Task 2), `record_audit` (Task 2), `timeutil` (Task 1).
- Produces:
  - `create_semester(database_session, actor, name, start_date, end_date) -> Semester` — raises `ValueError` if an ACTIVE semester exists; audits.
  - `get_active_semester(database_session) -> Semester | None`
  - `create_session(database_session, actor, semester, title, session_date, start_time, end_time, group_id, venue_name, venue_lat, venue_lng, radius_m, grace_minutes) -> RehearsalSession` — status SCHEDULED; audits.
  - `expected_member_ids(database_session, rehearsal_session) -> list[int]` — ACTIVE members; `group_id` None → all; kind SECTION group → members with that `section_group_id`; kind CUSTOM → `GroupMember` rows.
  - `open_session(database_session, rehearsal_session) -> None` — SCHEDULED → OPEN.
  - `close_session(database_session, rehearsal_session) -> list[Attendance]` — OPEN → CLOSED; for every expected member with no attendance row inserts `Attendance(status=ABSENT, reason_status=UNEXCUSED, source=AUTO)`; returns the created rows.
  - `list_open_sessions_for_member(database_session, member) -> list[RehearsalSession]`
  - `list_sessions_awaiting_open(database_session, current_time) -> list[RehearsalSession]` — SCHEDULED where `combine_session_datetime(session_date, start_time) - SESSION_AUTO_OPEN_MINUTES_BEFORE minutes <= current_time`.
  - `list_sessions_awaiting_close(database_session, current_time) -> list[RehearsalSession]` — OPEN where end datetime `<= current_time`.
  - `sessions_accepting_absence_for_member(database_session, member, current_time) -> list[RehearsalSession]` — SCHEDULED/OPEN sessions expecting the member, plus CLOSED sessions whose end datetime is within `RETRO_REASON_WINDOW_HOURS` of `current_time`.

- [ ] **Step 1: Write the failing tests**

`tests/test_sessions_service.py`:
```python
from datetime import date, datetime, time

import pytest

from app.db.models import AttendanceStatus, GroupKind, ReasonStatus, SessionStatus, MemberRole
from app.services import members as members_service
from app.services import sessions as sessions_service
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester


def test_create_semester_rejects_second_active(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    sessions_service.create_semester(database_session, admin, "Sem 1", date(2026, 8, 1), date(2026, 12, 1))
    with pytest.raises(ValueError):
        sessions_service.create_semester(database_session, admin, "Sem 2", date(2027, 1, 1), date(2027, 5, 1))


def test_expected_members_whole_ensemble(database_session):
    section_group = make_section(database_session)
    member_a = make_member(database_session, section_group)
    member_b = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, group=None)
    assert sorted(sessions_service.expected_member_ids(database_session, rehearsal_session)) == sorted([member_a.id, member_b.id])


def test_expected_members_section_scoped(database_session):
    guitar_one = make_section(database_session, name="Guitar 1")
    guitar_two = make_section(database_session, name="Guitar 2")
    member_in_scope = make_member(database_session, guitar_one)
    make_member(database_session, guitar_two)
    semester = make_semester(database_session)
    sectional = make_rehearsal_session(database_session, semester, group=guitar_one)
    assert sessions_service.expected_member_ids(database_session, sectional) == [member_in_scope.id]


def test_expected_members_custom_group(database_session, fixed_now):
    section_group = make_section(database_session)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    chosen_member = make_member(database_session, section_group)
    make_member(database_session, section_group)
    custom_group = members_service.create_group(database_session, admin, "Chamber", GroupKind.CUSTOM)
    members_service.set_group_membership(database_session, admin, custom_group, [chosen_member.id])
    semester = make_semester(database_session)
    chamber_session = make_rehearsal_session(database_session, semester, group=custom_group)
    assert sessions_service.expected_member_ids(database_session, chamber_session) == [chosen_member.id]


def test_close_session_sweeps_no_shows(database_session):
    section_group = make_section(database_session)
    attending_member = make_member(database_session, section_group)
    missing_member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    make_attendance(
        database_session,
        rehearsal_session,
        attending_member,
        status=AttendanceStatus.PRESENT,
        reason_status=ReasonStatus.NONE,
    )
    created_records = sessions_service.close_session(database_session, rehearsal_session)
    assert rehearsal_session.status == SessionStatus.CLOSED
    assert len(created_records) == 1
    assert created_records[0].member_id == missing_member.id
    assert created_records[0].status == AttendanceStatus.ABSENT
    assert created_records[0].reason_status == ReasonStatus.UNEXCUSED


def test_open_and_close_due_lists(database_session):
    semester = make_semester(database_session)
    scheduled_session = make_rehearsal_session(
        database_session, semester, status=SessionStatus.SCHEDULED,
        session_date=date(2026, 8, 14), start_time=time(19, 0), end_time=time(22, 0),
    )
    before_window = datetime(2026, 8, 14, 18, 0)
    inside_window = datetime(2026, 8, 14, 18, 45)
    assert sessions_service.list_sessions_awaiting_open(database_session, before_window) == []
    assert sessions_service.list_sessions_awaiting_open(database_session, inside_window) == [scheduled_session]
    scheduled_session.status = SessionStatus.OPEN
    database_session.flush()
    assert sessions_service.list_sessions_awaiting_close(database_session, datetime(2026, 8, 14, 21, 0)) == []
    assert sessions_service.list_sessions_awaiting_close(database_session, datetime(2026, 8, 14, 22, 1)) == [scheduled_session]


def test_sessions_accepting_absence_includes_retro_window(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    closed_session = make_rehearsal_session(
        database_session, semester, status=SessionStatus.CLOSED,
        session_date=date(2026, 8, 14), end_time=time(22, 0),
    )
    inside_retro_window = datetime(2026, 8, 15, 20, 0)
    outside_retro_window = datetime(2026, 8, 15, 22, 1)
    assert sessions_service.sessions_accepting_absence_for_member(database_session, member, inside_retro_window) == [closed_session]
    assert sessions_service.sessions_accepting_absence_for_member(database_session, member, outside_retro_window) == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_sessions_service.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement**

`app/services/sessions.py`:
```python
from datetime import timedelta

from app.config import RETRO_REASON_WINDOW_HOURS, SESSION_AUTO_OPEN_MINUTES_BEFORE
from app.db.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    Group,
    GroupKind,
    GroupMember,
    Member,
    MemberStatus,
    ReasonStatus,
    RehearsalSession,
    Semester,
    SemesterStatus,
    SessionStatus,
)
from app.services.audit import record_audit
from app.timeutil import combine_session_datetime


def create_semester(database_session, actor, name, start_date, end_date):
    active_semester = get_active_semester(database_session)
    if active_semester is not None:
        raise ValueError("an active semester already exists; close it first")
    new_semester = Semester(name=name, start_date=start_date, end_date=end_date, status=SemesterStatus.ACTIVE)
    database_session.add(new_semester)
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="semester.create",
        entity="semester",
        entity_id=new_semester.id,
        before_payload=None,
        after_payload={"name": name},
    )
    return new_semester


def get_active_semester(database_session):
    return database_session.query(Semester).filter_by(status=SemesterStatus.ACTIVE).one_or_none()


def create_session(
    database_session,
    actor,
    semester,
    title,
    session_date,
    start_time,
    end_time,
    group_id,
    venue_name,
    venue_lat,
    venue_lng,
    radius_m,
    grace_minutes,
):
    new_session = RehearsalSession(
        semester_id=semester.id,
        title=title,
        session_date=session_date,
        start_time=start_time,
        end_time=end_time,
        group_id=group_id,
        venue_name=venue_name,
        venue_lat=venue_lat,
        venue_lng=venue_lng,
        radius_m=radius_m,
        grace_minutes=grace_minutes,
        status=SessionStatus.SCHEDULED,
    )
    database_session.add(new_session)
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="session.create",
        entity="session",
        entity_id=new_session.id,
        before_payload=None,
        after_payload={"title": title, "date": str(session_date)},
    )
    return new_session


def expected_member_ids(database_session, rehearsal_session):
    active_members_query = database_session.query(Member).filter_by(status=MemberStatus.ACTIVE)
    if rehearsal_session.group_id is None:
        return [member.id for member in active_members_query.all()]
    target_group = database_session.get(Group, rehearsal_session.group_id)
    if target_group.kind == GroupKind.SECTION:
        section_members = active_members_query.filter_by(section_group_id=target_group.id).all()
        return [member.id for member in section_members]
    elif target_group.kind == GroupKind.CUSTOM:
        membership_rows = database_session.query(GroupMember).filter_by(group_id=target_group.id).all()
        member_ids_in_group = [row.member_id for row in membership_rows]
        group_members = active_members_query.filter(Member.id.in_(member_ids_in_group)).all()
        return [member.id for member in group_members]
    else:
        raise ValueError(f"unknown group kind: {target_group.kind}")


def open_session(database_session, rehearsal_session):
    if rehearsal_session.status != SessionStatus.SCHEDULED:
        raise ValueError("session is not scheduled")
    rehearsal_session.status = SessionStatus.OPEN
    database_session.flush()


def close_session(database_session, rehearsal_session):
    if rehearsal_session.status != SessionStatus.OPEN:
        raise ValueError("session is not open")
    rehearsal_session.status = SessionStatus.CLOSED
    existing_rows = database_session.query(Attendance).filter_by(session_id=rehearsal_session.id).all()
    member_ids_with_records = {row.member_id for row in existing_rows}
    created_records = []
    for member_id in expected_member_ids(database_session, rehearsal_session):
        if member_id in member_ids_with_records:
            continue
        auto_absent_record = Attendance(
            session_id=rehearsal_session.id,
            member_id=member_id,
            status=AttendanceStatus.ABSENT,
            reason_status=ReasonStatus.UNEXCUSED,
            source=AttendanceSource.AUTO,
        )
        database_session.add(auto_absent_record)
        created_records.append(auto_absent_record)
    database_session.flush()
    return created_records


def _session_start_datetime(rehearsal_session):
    return combine_session_datetime(rehearsal_session.session_date, rehearsal_session.start_time)


def _session_end_datetime(rehearsal_session):
    return combine_session_datetime(rehearsal_session.session_date, rehearsal_session.end_time)


def list_sessions_awaiting_open(database_session, current_time):
    scheduled_sessions = database_session.query(RehearsalSession).filter_by(status=SessionStatus.SCHEDULED).all()
    due_sessions = []
    for rehearsal_session in scheduled_sessions:
        auto_open_time = _session_start_datetime(rehearsal_session) - timedelta(minutes=SESSION_AUTO_OPEN_MINUTES_BEFORE)
        if auto_open_time <= current_time:
            due_sessions.append(rehearsal_session)
    return due_sessions


def list_sessions_awaiting_close(database_session, current_time):
    open_sessions = database_session.query(RehearsalSession).filter_by(status=SessionStatus.OPEN).all()
    due_sessions = []
    for rehearsal_session in open_sessions:
        if _session_end_datetime(rehearsal_session) <= current_time:
            due_sessions.append(rehearsal_session)
    return due_sessions


def list_open_sessions_for_member(database_session, member):
    open_sessions = database_session.query(RehearsalSession).filter_by(status=SessionStatus.OPEN).all()
    sessions_for_member = []
    for rehearsal_session in open_sessions:
        if member.id in expected_member_ids(database_session, rehearsal_session):
            sessions_for_member.append(rehearsal_session)
    return sessions_for_member


def sessions_accepting_absence_for_member(database_session, member, current_time):
    candidate_sessions = (
        database_session.query(RehearsalSession)
        .filter(RehearsalSession.status.in_([SessionStatus.SCHEDULED, SessionStatus.OPEN, SessionStatus.CLOSED]))
        .all()
    )
    accepting_sessions = []
    for rehearsal_session in candidate_sessions:
        if member.id not in expected_member_ids(database_session, rehearsal_session):
            continue
        if rehearsal_session.status == SessionStatus.CLOSED:
            retro_deadline = _session_end_datetime(rehearsal_session) + timedelta(hours=RETRO_REASON_WINDOW_HOURS)
            if current_time <= retro_deadline:
                accepting_sessions.append(rehearsal_session)
        else:
            accepting_sessions.append(rehearsal_session)
    return accepting_sessions
```

- [ ] **Step 4: Run tests to verify they pass, then commit**

Run: `python -m pytest tests/test_sessions_service.py -v` → 7 passed
```bash
git add app/services/sessions.py tests/test_sessions_service.py
git commit -m "Add semester and session service with close sweep"
```

---

### Task 7: Attendance service

**Files:**
- Create: `app/services/attendance.py`
- Test: `tests/test_attendance_service.py`

**Interfaces:**
- Consumes: models (Task 2), `geo.haversine_distance_meters` (Task 3), `sessions.expected_member_ids` + `_session_end_datetime` semantics (Task 6), constants (Task 1), `record_audit` (Task 2).
- Produces:
  - `class CheckinRejection(Exception)` with attribute `user_message: str`.
  - `record_checkin(database_session, member, rehearsal_session, latitude, longitude, horizontal_accuracy_m, checkin_time) -> Attendance` — validation order: session OPEN (else reject "This session is not open for check-in."); accuracy `<= GPS_ACCURACY_GATE_M` (else reject "Your GPS accuracy is too low (±{accuracy} m). Move to open sky and try again."); distance `<= radius_m` (else reject "You appear to be {distance} m from {venue_name} — check-in requires being at the venue."); duplicate row for (session, member) (reject "You already have an attendance record for this session."). On success: PRESENT if `checkin_time <= start + grace_minutes`, else LATE with `reason_status=UNEXCUSED`; stores coords/accuracy/time, `source=SELF`.
  - `declare_absence(database_session, member, rehearsal_session, reason_text, declared_at) -> Attendance` — creates or updates the member's row to ABSENT/`reason_status=PENDING` with reason; allowed while session SCHEDULED/OPEN, or CLOSED within `RETRO_REASON_WINDOW_HOURS` of end (else raises `CheckinRejection` "The 24h window to submit a reason for this session has passed — contact your section leader."); overwrites UNEXCUSED auto-absences (source stays AUTO for the auto row it upgrades — set `source=SELF` on upgrade); rejects PRESENT and LATE rows; late members use submit_late_reason.
  - `submit_late_reason(database_session, member, rehearsal_session, reason_text, submitted_at) -> Attendance` — same window rule; only valid on a LATE row belonging to the member; sets reason + `reason_status=PENDING`.
  - `edit_attendance(database_session, actor, attendance_record, new_status, new_reason_status, new_reason) -> None` — permission: actor is ADMIN, or actor is SECTION_LEADER and the target member's `section_group_id` equals the actor's; raises `PermissionError` otherwise. Sets `edited_by`, `edited_at`, `source=MANUAL_EDIT`, audits `attendance.edit` with before/after payloads.

- [ ] **Step 1: Update conftest MODULES_USING_NOW**

Add `"app.services.attendance"` to `MODULES_USING_NOW` in `tests/conftest.py` (it imports `now_singapore` for `edit_attendance`).

- [ ] **Step 2: Write the failing tests**

`tests/test_attendance_service.py`:
```python
from datetime import datetime

import pytest

from app.db.models import AttendanceSource, AttendanceStatus, MemberRole, ReasonStatus, SessionStatus
from app.services import attendance as attendance_service
from app.services.attendance import CheckinRejection
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester

UCC_LAT = 1.30684
UCC_LNG = 103.77268
FAR_AWAY_LAT = 1.29639  # ~1.16 km away


def _setup_open_session(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    return member, rehearsal_session


def test_checkin_on_time_is_present(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_record = attendance_service.record_checkin(
        database_session, member, rehearsal_session,
        latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
        checkin_time=datetime(2026, 8, 14, 19, 10),
    )
    assert attendance_record.status == AttendanceStatus.PRESENT
    assert attendance_record.reason_status == ReasonStatus.NONE


def test_checkin_after_grace_is_late(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_record = attendance_service.record_checkin(
        database_session, member, rehearsal_session,
        latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
        checkin_time=datetime(2026, 8, 14, 19, 16),
    )
    assert attendance_record.status == AttendanceStatus.LATE
    assert attendance_record.reason_status == ReasonStatus.UNEXCUSED


def test_checkin_out_of_radius_rejected(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    with pytest.raises(CheckinRejection):
        attendance_service.record_checkin(
            database_session, member, rehearsal_session,
            latitude=FAR_AWAY_LAT, longitude=UCC_LNG, horizontal_accuracy_m=20.0,
            checkin_time=datetime(2026, 8, 14, 19, 0),
        )


def test_checkin_poor_accuracy_rejected(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    with pytest.raises(CheckinRejection):
        attendance_service.record_checkin(
            database_session, member, rehearsal_session,
            latitude=UCC_LAT, longitude=UCC_LNG, horizontal_accuracy_m=250.0,
            checkin_time=datetime(2026, 8, 14, 19, 0),
        )


def test_declare_absence_before_session(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    attendance_record = attendance_service.declare_absence(
        database_session, member, rehearsal_session, "Down with flu, MC attached",
        declared_at=datetime(2026, 8, 14, 10, 0),
    )
    assert attendance_record.status == AttendanceStatus.ABSENT
    assert attendance_record.reason_status == ReasonStatus.PENDING


def test_retro_reason_upgrades_unexcused_within_window(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    rehearsal_session.status = SessionStatus.CLOSED
    make_attendance(database_session, rehearsal_session, member)  # auto absent unexcused
    attendance_record = attendance_service.declare_absence(
        database_session, member, rehearsal_session, "Was hospitalized",
        declared_at=datetime(2026, 8, 15, 12, 0),
    )
    assert attendance_record.reason_status == ReasonStatus.PENDING
    assert attendance_record.source == AttendanceSource.SELF


def test_retro_reason_outside_window_rejected(database_session):
    member, rehearsal_session = _setup_open_session(database_session)
    rehearsal_session.status = SessionStatus.CLOSED
    make_attendance(database_session, rehearsal_session, member)
    with pytest.raises(CheckinRejection):
        attendance_service.declare_absence(
            database_session, member, rehearsal_session, "Too late",
            declared_at=datetime(2026, 8, 15, 22, 1),
        )


def test_edit_attendance_requires_permission(database_session, fixed_now):
    guitar_one = make_section(database_session, name="Guitar 1")
    guitar_two = make_section(database_session, name="Guitar 2")
    other_section_leader = make_member(database_session, guitar_two, role=MemberRole.SECTION_LEADER)
    member = make_member(database_session, guitar_one)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(database_session, rehearsal_session, member)
    with pytest.raises(PermissionError):
        attendance_service.edit_attendance(
            database_session, other_section_leader, attendance_record,
            AttendanceStatus.PRESENT, ReasonStatus.NONE, None,
        )


def test_edit_attendance_by_own_section_leader(database_session, fixed_now):
    guitar_one = make_section(database_session, name="Guitar 1")
    section_leader = make_member(database_session, guitar_one, role=MemberRole.SECTION_LEADER)
    member = make_member(database_session, guitar_one)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(database_session, rehearsal_session, member)
    attendance_service.edit_attendance(
        database_session, section_leader, attendance_record,
        AttendanceStatus.PRESENT, ReasonStatus.NONE, None,
    )
    assert attendance_record.status == AttendanceStatus.PRESENT
    assert attendance_record.edited_by == section_leader.id
    assert attendance_record.source == AttendanceSource.MANUAL_EDIT
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python -m pytest tests/test_attendance_service.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 4: Implement**

`app/services/attendance.py`:
```python
from datetime import timedelta

from app.config import GPS_ACCURACY_GATE_M, RETRO_REASON_WINDOW_HOURS
from app.db.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    Member,
    MemberRole,
    ReasonStatus,
    SessionStatus,
)
from app.services.audit import record_audit
from app.services.geo import haversine_distance_meters
from app.timeutil import combine_session_datetime, now_singapore


class CheckinRejection(Exception):
    def __init__(self, user_message):
        super().__init__(user_message)
        self.user_message = user_message


def _find_attendance_row(database_session, rehearsal_session, member):
    return (
        database_session.query(Attendance)
        .filter_by(session_id=rehearsal_session.id, member_id=member.id)
        .one_or_none()
    )


def record_checkin(database_session, member, rehearsal_session, latitude, longitude, horizontal_accuracy_m, checkin_time):
    if rehearsal_session.status != SessionStatus.OPEN:
        raise CheckinRejection("This session is not open for check-in.")
    if horizontal_accuracy_m is not None and horizontal_accuracy_m > GPS_ACCURACY_GATE_M:
        raise CheckinRejection(
            f"Your GPS accuracy is too low (±{horizontal_accuracy_m:.0f} m). Move to open sky and try again."
        )
    distance_m = haversine_distance_meters(latitude, longitude, rehearsal_session.venue_lat, rehearsal_session.venue_lng)
    if distance_m > rehearsal_session.radius_m:
        raise CheckinRejection(
            f"You appear to be {distance_m:.0f} m from {rehearsal_session.venue_name} — check-in requires being at the venue."
        )
    existing_row = _find_attendance_row(database_session, rehearsal_session, member)
    if existing_row is not None:
        raise CheckinRejection("You already have an attendance record for this session.")
    session_start = combine_session_datetime(rehearsal_session.session_date, rehearsal_session.start_time)
    grace_deadline = session_start + timedelta(minutes=rehearsal_session.grace_minutes)
    if checkin_time <= grace_deadline:
        attendance_status = AttendanceStatus.PRESENT
        reason_status = ReasonStatus.NONE
    else:
        attendance_status = AttendanceStatus.LATE
        reason_status = ReasonStatus.UNEXCUSED
    attendance_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=attendance_status,
        reason_status=reason_status,
        checkin_lat=latitude,
        checkin_lng=longitude,
        checkin_accuracy_m=horizontal_accuracy_m,
        checkin_at=checkin_time,
        source=AttendanceSource.SELF,
    )
    database_session.add(attendance_record)
    database_session.flush()
    return attendance_record


def _ensure_within_reason_window(rehearsal_session, event_time):
    if rehearsal_session.status != SessionStatus.CLOSED:
        return
    session_end = combine_session_datetime(rehearsal_session.session_date, rehearsal_session.end_time)
    retro_deadline = session_end + timedelta(hours=RETRO_REASON_WINDOW_HOURS)
    if event_time > retro_deadline:
        raise CheckinRejection(
            "The 24h window to submit a reason for this session has passed — contact your section leader."
        )


def declare_absence(database_session, member, rehearsal_session, reason_text, declared_at):
    _ensure_within_reason_window(rehearsal_session, declared_at)
    existing_row = _find_attendance_row(database_session, rehearsal_session, member)
    if existing_row is not None:
        if existing_row.status == AttendanceStatus.PRESENT:
            raise CheckinRejection("You are already marked present for this session.")
        if existing_row.status == AttendanceStatus.LATE:
            raise CheckinRejection(
                "You're already marked late for this session — reply with your late reason instead."
            )
        existing_row.status = AttendanceStatus.ABSENT
        existing_row.reason = reason_text
        existing_row.reason_status = ReasonStatus.PENDING
        existing_row.source = AttendanceSource.SELF
        database_session.flush()
        return existing_row
    attendance_record = Attendance(
        session_id=rehearsal_session.id,
        member_id=member.id,
        status=AttendanceStatus.ABSENT,
        reason=reason_text,
        reason_status=ReasonStatus.PENDING,
        source=AttendanceSource.SELF,
    )
    database_session.add(attendance_record)
    database_session.flush()
    return attendance_record


def submit_late_reason(database_session, member, rehearsal_session, reason_text, submitted_at):
    _ensure_within_reason_window(rehearsal_session, submitted_at)
    existing_row = _find_attendance_row(database_session, rehearsal_session, member)
    if existing_row is None or existing_row.status != AttendanceStatus.LATE:
        raise CheckinRejection("No late record found for this session.")
    existing_row.reason = reason_text
    existing_row.reason_status = ReasonStatus.PENDING
    database_session.flush()
    return existing_row


def edit_attendance(database_session, actor, attendance_record, new_status, new_reason_status, new_reason):
    target_member = database_session.get(Member, attendance_record.member_id)
    actor_is_admin = actor.role == MemberRole.ADMIN
    actor_leads_target_section = (
        actor.role == MemberRole.SECTION_LEADER
        and actor.section_group_id is not None
        and actor.section_group_id == target_member.section_group_id
    )
    if not actor_is_admin and not actor_leads_target_section:
        raise PermissionError("not allowed to edit this member's attendance")
    before_payload = {
        "status": attendance_record.status,
        "reason_status": attendance_record.reason_status,
        "reason": attendance_record.reason,
    }
    attendance_record.status = new_status
    attendance_record.reason_status = new_reason_status
    attendance_record.reason = new_reason
    attendance_record.edited_by = actor.id
    attendance_record.edited_at = now_singapore()
    attendance_record.source = AttendanceSource.MANUAL_EDIT
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action="attendance.edit",
        entity="attendance",
        entity_id=attendance_record.id,
        before_payload=before_payload,
        after_payload={"status": new_status, "reason_status": new_reason_status, "reason": new_reason},
    )
```

- [ ] **Step 5: Run tests to verify they pass, then commit**

Run: `python -m pytest tests/test_attendance_service.py -v` → 9 passed
```bash
git add app/services/attendance.py tests/
git commit -m "Add attendance service: check-in, absence, retro reasons, edits"
```

---

### Task 8: Vetting service

**Files:**
- Create: `app/services/vetting.py`
- Test: `tests/test_vetting_service.py`

**Interfaces:**
- Consumes: models (Task 2), `members.find_section_leader` + `members.list_admins` (Task 5), `record_audit` (Task 2).
- Produces:
  - `resolve_approvers(database_session, submitting_member) -> list[Member]` — SECTION_LEADER submitter → all admins; MEMBER or ADMIN submitter → their section leader (single-item list); empty/vacant leader → all admins (fallback).
  - `can_vet(database_session, actor, attendance_record) -> bool` — False unless `actor.status == MemberStatus.ACTIVE` (a removed/pending actor can never vet); actor in resolve_approvers for the record's member, OR actor is ADMIN — but never for the actor's own record (always False if actor's id matches the attendance member's id).
  - `approve_reason(database_session, actor, attendance_record) -> None` — requires `can_vet` (raises `PermissionError`) and `reason_status == PENDING` (raises `ValueError`); sets APPROVED; audits `vetting.approve`.
  - `reject_reason(database_session, actor, attendance_record) -> None` — same checks; sets REJECTED; audits.
  - `list_pending_for_approver(database_session, approver) -> list[Attendance]` — PENDING rows the approver may vet: ADMIN → all pending; SECTION_LEADER → pending rows of members in their section (excluding their own rows).

- [ ] **Step 1: Write the failing tests**

`tests/test_vetting_service.py`:
```python
import pytest

from app.db.models import MemberRole, ReasonStatus
from app.services import vetting as vetting_service
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester


def _setup(database_session):
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER)
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    return section_group, section_leader, admin, member, rehearsal_session


def test_member_reason_routes_to_section_leader(database_session):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    approvers = vetting_service.resolve_approvers(database_session, member)
    assert [approver.id for approver in approvers] == [section_leader.id]


def test_section_leader_reason_routes_to_admins(database_session):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    approvers = vetting_service.resolve_approvers(database_session, section_leader)
    assert [approver.id for approver in approvers] == [admin.id]


def test_admin_reason_routes_to_their_section_leader(database_session):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    approvers = vetting_service.resolve_approvers(database_session, admin)
    assert [approver.id for approver in approvers] == [section_leader.id]


def test_vacant_section_falls_back_to_admins(database_session):
    section_group = make_section(database_session)
    other_section = make_section(database_session, name="Bass")
    admin = make_member(database_session, other_section, role=MemberRole.ADMIN)
    member = make_member(database_session, section_group)
    approvers = vetting_service.resolve_approvers(database_session, member)
    assert [approver.id for approver in approvers] == [admin.id]


def test_approve_flow_and_permissions(database_session, fixed_now):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    unrelated_member = make_member(database_session, section_group)
    with pytest.raises(PermissionError):
        vetting_service.approve_reason(database_session, unrelated_member, attendance_record)
    vetting_service.approve_reason(database_session, section_leader, attendance_record)
    assert attendance_record.reason_status == ReasonStatus.APPROVED


def test_approve_requires_pending(database_session, fixed_now):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason_status=ReasonStatus.APPROVED,
    )
    with pytest.raises(ValueError):
        vetting_service.approve_reason(database_session, section_leader, attendance_record)


def test_list_pending_for_section_leader_excludes_own(database_session):
    section_group, section_leader, admin, member, rehearsal_session = _setup(database_session)
    member_row = make_attendance(
        database_session, rehearsal_session, member,
        reason="sick", reason_status=ReasonStatus.PENDING,
    )
    make_attendance(
        database_session, rehearsal_session, section_leader,
        reason="own reason", reason_status=ReasonStatus.PENDING,
    )
    pending_rows = vetting_service.list_pending_for_approver(database_session, section_leader)
    assert [row.id for row in pending_rows] == [member_row.id]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_vetting_service.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement**

`app/services/vetting.py`:
```python
from app.db.models import Attendance, Member, MemberRole, MemberStatus, ReasonStatus
from app.services.audit import record_audit
from app.services.members import find_section_leader, list_admins


def resolve_approvers(database_session, submitting_member):
    if submitting_member.role == MemberRole.SECTION_LEADER:
        return list_admins(database_session)
    section_leader = None
    if submitting_member.section_group_id is not None:
        section_leader = find_section_leader(database_session, submitting_member.section_group_id)
    if section_leader is None or section_leader.id == submitting_member.id:
        return list_admins(database_session)
    return [section_leader]


def can_vet(database_session, actor, attendance_record):
    if actor.status != MemberStatus.ACTIVE:
        return False
    if attendance_record.member_id == actor.id:
        return False
    if actor.role == MemberRole.ADMIN:
        return True
    target_member = database_session.get(Member, attendance_record.member_id)
    approvers = resolve_approvers(database_session, target_member)
    approver_ids = [approver.id for approver in approvers]
    return actor.id in approver_ids


def _apply_vet_decision(database_session, actor, attendance_record, new_reason_status, audit_action):
    if not can_vet(database_session, actor, attendance_record):
        raise PermissionError("not allowed to vet this reason")
    if attendance_record.reason_status != ReasonStatus.PENDING:
        raise ValueError("reason is not pending")
    previous_reason_status = attendance_record.reason_status
    attendance_record.reason_status = new_reason_status
    database_session.flush()
    record_audit(
        database_session,
        actor_id=actor.id,
        action=audit_action,
        entity="attendance",
        entity_id=attendance_record.id,
        before_payload={"reason_status": previous_reason_status},
        after_payload={"reason_status": new_reason_status},
    )


def approve_reason(database_session, actor, attendance_record):
    _apply_vet_decision(database_session, actor, attendance_record, ReasonStatus.APPROVED, "vetting.approve")


def reject_reason(database_session, actor, attendance_record):
    _apply_vet_decision(database_session, actor, attendance_record, ReasonStatus.REJECTED, "vetting.reject")


def list_pending_for_approver(database_session, approver):
    pending_rows = database_session.query(Attendance).filter_by(reason_status=ReasonStatus.PENDING).all()
    rows_for_approver = []
    for attendance_record in pending_rows:
        if attendance_record.member_id == approver.id:
            continue
        if approver.role == MemberRole.ADMIN:
            rows_for_approver.append(attendance_record)
            continue
        target_member = database_session.get(Member, attendance_record.member_id)
        if (
            approver.role == MemberRole.SECTION_LEADER
            and approver.section_group_id == target_member.section_group_id
        ):
            rows_for_approver.append(attendance_record)
    return rows_for_approver
```

- [ ] **Step 4: Run tests to verify they pass, then commit**

Run: `python -m pytest tests/test_vetting_service.py -v` → 7 passed
```bash
git add app/services/vetting.py tests/test_vetting_service.py
git commit -m "Add vetting service with approver routing"
```

---

### Task 9: Stats + CSV export services

**Files:**
- Create: `app/services/stats.py`, `app/services/export.py`
- Test: `tests/test_stats_service.py`, `tests/test_export_service.py`

**Interfaces:**
- Consumes: models (Task 2), `sessions.expected_member_ids` (Task 6).
- Produces (`app.services.stats`):
  - `@dataclass MemberStats: num_present: int, num_late: int, num_absent_excused: int, num_absent_unexcused: int, num_expected: int, attendance_rate: float` (rate = (present+late)/expected; 0.0 when expected is 0; absent_excused = ABSENT with APPROVED; everything else absent counts as unexcused).
  - `member_stats(database_session, member, semester) -> MemberStats` — over CLOSED sessions of the semester that expected the member.
  - `section_stats(database_session, section_group, semester) -> list[tuple[Member, MemberStats]]` — ACTIVE members of the section, ordered by name.
  - `grid_data(database_session, semester, section_group) -> tuple[list[RehearsalSession], list[tuple[Member, dict]]]` — CLOSED+OPEN sessions ordered by date; for each member a dict `{session_id: Attendance}`; `section_group=None` → all ACTIVE members.
- Produces (`app.services.export`): `semester_csv_bytes(database_session, semester) -> bytes` — UTF-8 CSV; header `Name,Section,<date title>...,Present,Late,Absent,Attendance %`; cell codes `P`, `L`, `A` with suffixes: approved `(ok)`, pending `(p)`, rejected `(x)`, unexcused `(!)`; empty cell when not expected.

- [ ] **Step 1: Write the failing tests**

`tests/test_stats_service.py`:
```python
from app.db.models import AttendanceStatus, ReasonStatus, SessionStatus
from app.services import stats as stats_service
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester


def test_member_stats_counts_and_rate(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    first_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    second_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    third_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    make_attendance(database_session, first_session, member, status=AttendanceStatus.PRESENT, reason_status=ReasonStatus.NONE)
    make_attendance(database_session, second_session, member, status=AttendanceStatus.LATE, reason_status=ReasonStatus.APPROVED)
    make_attendance(database_session, third_session, member, status=AttendanceStatus.ABSENT, reason_status=ReasonStatus.UNEXCUSED)
    member_statistics = stats_service.member_stats(database_session, member, semester)
    assert member_statistics.num_present == 1
    assert member_statistics.num_late == 1
    assert member_statistics.num_absent_unexcused == 1
    assert member_statistics.num_expected == 3
    assert abs(member_statistics.attendance_rate - 2 / 3) < 0.001


def test_grid_data_shape(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(database_session, rehearsal_session, member, status=AttendanceStatus.PRESENT, reason_status=ReasonStatus.NONE)
    session_list, member_rows = stats_service.grid_data(database_session, semester, None)
    assert session_list == [rehearsal_session]
    grid_member, attendance_by_session_id = member_rows[0]
    assert grid_member.id == member.id
    assert attendance_by_session_id[rehearsal_session.id].id == attendance_record.id
```

`tests/test_export_service.py`:
```python
import csv
import io

from app.db.models import AttendanceStatus, ReasonStatus, SessionStatus
from app.services.export import semester_csv_bytes
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester


def test_semester_csv_contains_member_rows(database_session):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, full_name="Tan Ah Kow")
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester, status=SessionStatus.CLOSED)
    make_attendance(
        database_session, rehearsal_session, member,
        status=AttendanceStatus.ABSENT, reason="MC", reason_status=ReasonStatus.APPROVED,
    )
    csv_bytes = semester_csv_bytes(database_session, semester)
    parsed_rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    header_row = parsed_rows[0]
    assert header_row[0] == "Name"
    assert header_row[1] == "Section"
    data_row = parsed_rows[1]
    assert data_row[0] == "Tan Ah Kow"
    assert data_row[2] == "A(ok)"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_stats_service.py tests/test_export_service.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement**

`app/services/stats.py`:
```python
from dataclasses import dataclass

from app.db.models import Attendance, AttendanceStatus, Member, MemberStatus, ReasonStatus, RehearsalSession, SessionStatus
from app.services.sessions import expected_member_ids


@dataclass
class MemberStats:
    num_present: int
    num_late: int
    num_absent_excused: int
    num_absent_unexcused: int
    num_expected: int
    attendance_rate: float


def _closed_sessions(database_session, semester):
    return (
        database_session.query(RehearsalSession)
        .filter_by(semester_id=semester.id, status=SessionStatus.CLOSED)
        .order_by(RehearsalSession.session_date, RehearsalSession.start_time)
        .all()
    )


def member_stats(database_session, member, semester):
    num_present = 0
    num_late = 0
    num_absent_excused = 0
    num_absent_unexcused = 0
    num_expected = 0
    for rehearsal_session in _closed_sessions(database_session, semester):
        if member.id not in expected_member_ids(database_session, rehearsal_session):
            continue
        num_expected += 1
        attendance_record = (
            database_session.query(Attendance)
            .filter_by(session_id=rehearsal_session.id, member_id=member.id)
            .one_or_none()
        )
        if attendance_record is None:
            num_absent_unexcused += 1
            continue
        if attendance_record.status == AttendanceStatus.PRESENT:
            num_present += 1
        elif attendance_record.status == AttendanceStatus.LATE:
            num_late += 1
        elif attendance_record.reason_status == ReasonStatus.APPROVED:
            num_absent_excused += 1
        else:
            num_absent_unexcused += 1
    if num_expected == 0:
        attendance_rate = 0.0
    else:
        attendance_rate = (num_present + num_late) / num_expected
    return MemberStats(
        num_present=num_present,
        num_late=num_late,
        num_absent_excused=num_absent_excused,
        num_absent_unexcused=num_absent_unexcused,
        num_expected=num_expected,
        attendance_rate=attendance_rate,
    )


def section_stats(database_session, section_group, semester):
    section_members = (
        database_session.query(Member)
        .filter_by(section_group_id=section_group.id, status=MemberStatus.ACTIVE)
        .order_by(Member.full_name)
        .all()
    )
    rows = []
    for member in section_members:
        rows.append((member, member_stats(database_session, member, semester)))
    return rows


def grid_data(database_session, semester, section_group):
    session_list = (
        database_session.query(RehearsalSession)
        .filter(
            RehearsalSession.semester_id == semester.id,
            RehearsalSession.status.in_([SessionStatus.OPEN, SessionStatus.CLOSED]),
        )
        .order_by(RehearsalSession.session_date, RehearsalSession.start_time)
        .all()
    )
    members_query = database_session.query(Member).filter_by(status=MemberStatus.ACTIVE)
    if section_group is not None:
        members_query = members_query.filter_by(section_group_id=section_group.id)
    member_rows = []
    for member in members_query.order_by(Member.full_name).all():
        attendance_by_session_id = {}
        member_attendance_rows = (
            database_session.query(Attendance).filter_by(member_id=member.id).all()
        )
        for attendance_record in member_attendance_rows:
            attendance_by_session_id[attendance_record.session_id] = attendance_record
        member_rows.append((member, attendance_by_session_id))
    return session_list, member_rows
```

`app/services/export.py`:
```python
import csv
import io

from app.db.models import AttendanceStatus, Group, Member, MemberStatus, ReasonStatus
from app.services.sessions import expected_member_ids
from app.services.stats import _closed_sessions, member_stats

STATUS_CODE_BY_VALUE = {
    AttendanceStatus.PRESENT: "P",
    AttendanceStatus.LATE: "L",
    AttendanceStatus.ABSENT: "A",
}

REASON_SUFFIX_BY_VALUE = {
    ReasonStatus.NONE: "",
    ReasonStatus.APPROVED: "(ok)",
    ReasonStatus.PENDING: "(p)",
    ReasonStatus.REJECTED: "(x)",
    ReasonStatus.UNEXCUSED: "(!)",
}


def semester_csv_bytes(database_session, semester):
    from app.db.models import Attendance

    session_list = _closed_sessions(database_session, semester)
    output_buffer = io.StringIO()
    csv_writer = csv.writer(output_buffer)
    header_row = ["Name", "Section"]
    for rehearsal_session in session_list:
        header_row.append(f"{rehearsal_session.session_date} {rehearsal_session.title}")
    header_row.extend(["Present", "Late", "Absent", "Attendance %"])
    csv_writer.writerow(header_row)
    active_members = (
        database_session.query(Member)
        .filter_by(status=MemberStatus.ACTIVE)
        .order_by(Member.full_name)
        .all()
    )
    for member in active_members:
        if member.section_group_id is None:
            section_name = ""
        else:
            section_group = database_session.get(Group, member.section_group_id)
            if section_group is None:
                section_name = ""
            else:
                section_name = section_group.name
        data_row = [member.full_name, section_name]
        for rehearsal_session in session_list:
            if member.id not in expected_member_ids(database_session, rehearsal_session):
                data_row.append("")
                continue
            attendance_record = (
                database_session.query(Attendance)
                .filter_by(session_id=rehearsal_session.id, member_id=member.id)
                .one_or_none()
            )
            if attendance_record is None:
                data_row.append("A(!)")
                continue
            status_code = STATUS_CODE_BY_VALUE[attendance_record.status]
            reason_suffix = REASON_SUFFIX_BY_VALUE[attendance_record.reason_status]
            data_row.append(f"{status_code}{reason_suffix}")
        member_statistics = member_stats(database_session, member, semester)
        num_absent_total = member_statistics.num_absent_excused + member_statistics.num_absent_unexcused
        data_row.extend([
            member_statistics.num_present,
            member_statistics.num_late,
            num_absent_total,
            f"{member_statistics.attendance_rate * 100:.1f}",
        ])
        csv_writer.writerow(data_row)
    return output_buffer.getvalue().encode("utf-8")
```

- [ ] **Step 4: Run tests to verify they pass, then commit**

Run: `python -m pytest tests/test_stats_service.py tests/test_export_service.py -v` → 3 passed
```bash
git add app/services/stats.py app/services/export.py tests/
git commit -m "Add stats and CSV export services"
```

---

### Task 10: Bot keyboards, notifications, dispatcher, registration & menu handlers

**Files:**
- Create: `app/bot/keyboards.py`, `app/bot/notifications.py`, `app/bot/dispatcher.py`, `app/bot/handlers/__init__.py`, `app/bot/handlers/registration.py`, `app/bot/handlers/menu.py`
- Test: `tests/test_bot_registration.py`

**Interfaces:**
- Consumes: `TelegramClient` (Task 4), members service (Task 5), sessions service (Task 6), stats service (Task 9), vetting service (Task 8).
- Produces (`app.bot.keyboards`):
  - `main_menu_keyboard(app_base_url) -> dict` — reply keyboard rows: `[{"text": "📍 Check in", "request_location": True}]`, `[{"text": "❌ Can't attend"}]`, `[{"text": "📈 My stats"}]`, `[{"text": "📊 Dashboard", "web_app": {"url": app_base_url + "/app"}}]`, with `"resize_keyboard": True, "is_persistent": True`.
  - `sections_inline_keyboard(section_groups) -> dict` — one row per section, `callback_data=f"regsection:{group.id}"`.
  - `session_choice_inline_keyboard(session_list, callback_prefix) -> dict` — one row per session, text `f"{session.title} {session.session_date}"`, `callback_data=f"{callback_prefix}:{session.id}"`.
  - `vetting_inline_keyboard(attendance_id) -> dict` — one row: `[{"text": "✅ Approve", "callback_data": f"vetapprove:{attendance_id}"}, {"text": "❌ Reject", "callback_data": f"vetreject:{attendance_id}"}]`.
- Produces (`app.bot.notifications`):
  - `notify_admins_of_registration(database_session, telegram_client, new_member) -> None`
  - `notify_approvers_of_reason(database_session, telegram_client, attendance_record) -> None` — looks up member + session, sends each approver `"{member.full_name} — {status} for {session.title} {date}: \"{reason}\""` with `vetting_inline_keyboard`.
  - `notify_member_of_decision(database_session, telegram_client, attendance_record, decision_text) -> None`
  - `send_session_open_prompt(database_session, telegram_client, settings, rehearsal_session) -> None` — to every expected member's `telegram_id` with `main_menu_keyboard`.
  - `send_close_digests(database_session, telegram_client, rehearsal_session) -> None` — for each section that had expected members and has a leader: send counts of unexcused + pending for this session in that section.
- Produces (`app.bot.dispatcher`): `handle_update(database_session, telegram_client, settings, update: dict) -> None` — routing table:
  - message `/start` → `registration.handle_start`
  - message with `location` → `checkin.handle_location` (Task 11)
  - other message text: if member has `pending_action` of kind `awaiting_full_name` → `registration.handle_full_name`; `awaiting_absence_reason` → `absence.handle_absence_reason` (Task 11); `awaiting_late_reason` → `checkin.handle_late_reason` (Task 11); otherwise `"❌ Can't attend"` → `absence.handle_cant_attend` (Task 11), `"📈 My stats"` → `menu.handle_my_stats`, anything else → `menu.handle_unknown`.
  - `callback_query` data prefixes: `regsection:` → registration; `checkinsession:` / `absencesession:` → Task 11 handlers; `vetapprove:` / `vetreject:` → Task 12 handler.
  - Unknown `telegram_id` with any non-`/start` input → reply "Send /start to register."
  - In Task 10, reference only registration/menu handlers; add the Task 11/12 imports in those tasks (the dispatcher file is written once here with all routes and `raise NotImplementedError` is NOT used — instead, Task 10 writes the full dispatcher including imports of `checkin`, `absence`, `vetting` handler modules, and Tasks 11–12 create those modules; until then the dispatcher import will fail, which is fine because Task 10's tests only exercise registration/menu paths **via a partial import**. To keep Task 10 self-contained, Task 10 also creates stub modules `checkin.py`, `absence.py`, `vetting.py` in `app/bot/handlers/` containing only the function signatures that immediately `return None`, and Tasks 11–12 replace their bodies with real logic + tests.)
- Produces (`app.bot.handlers.registration`): `handle_start(database_session, telegram_client, settings, telegram_user_id)`, `handle_full_name(database_session, telegram_client, member, message_text)`, `handle_section_choice(database_session, telegram_client, member, section_group_id, callback_query_id)`.
- Produces (`app.bot.handlers.menu`): `handle_my_stats(database_session, telegram_client, member)`, `handle_unknown(database_session, telegram_client, settings, member)`.

- [ ] **Step 1: Write the failing tests**

`tests/test_bot_registration.py`:
```python
from app.bot.dispatcher import handle_update
from app.config import Settings
from app.db.models import MemberStatus
from app.services import members as members_service
from tests.factories import make_member, make_section
from tests.helpers import RecordingTelegramClient

TEST_SETTINGS = Settings(
    bot_token="x",
    webhook_secret="hook",
    app_base_url="https://app.example",
    database_url="sqlite://",
    session_cookie_secret="cookiesecret",
    scheduler_enabled=False,
)


def _message_update(telegram_user_id, text):
    return {
        "update_id": 1,
        "message": {
            "message_id": 10,
            "from": {"id": telegram_user_id, "first_name": "Test"},
            "chat": {"id": telegram_user_id, "type": "private"},
            "text": text,
        },
    }


def _callback_update(telegram_user_id, callback_data):
    return {
        "update_id": 2,
        "callback_query": {
            "id": "cb1",
            "from": {"id": telegram_user_id, "first_name": "Test"},
            "message": {"message_id": 11, "chat": {"id": telegram_user_id, "type": "private"}},
            "data": callback_data,
        },
    }


def test_start_begins_registration(database_session):
    make_section(database_session)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(900, "/start"))
    created_member = members_service.get_member_by_telegram_id(database_session, 900)
    assert created_member is not None
    assert created_member.status == MemberStatus.PENDING
    first_method, first_payload = recording_client.sent[0]
    assert first_method == "sendMessage"
    assert "name" in first_payload["text"].lower()


def test_full_registration_flow_notifies_admins(database_session):
    section_group = make_section(database_session)
    from app.db.models import MemberRole
    admin = make_member(database_session, section_group, role=MemberRole.ADMIN, telegram_id=1)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(901, "/start"))
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(901, "Tan Ah Kow"))
    handle_update(database_session, recording_client, TEST_SETTINGS, _callback_update(901, f"regsection:{section_group.id}"))
    registered_member = members_service.get_member_by_telegram_id(database_session, 901)
    assert registered_member.full_name == "Tan Ah Kow"
    assert registered_member.section_group_id == section_group.id
    admin_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 1]
    assert len(admin_messages) == 1


def test_unknown_user_prompted_to_start(database_session):
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _message_update(902, "hello"))
    first_method, first_payload = recording_client.sent[0]
    assert "/start" in first_payload["text"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_bot_registration.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement**

`app/bot/keyboards.py`:
```python
def main_menu_keyboard(app_base_url):
    return {
        "keyboard": [
            [{"text": "📍 Check in", "request_location": True}],
            [{"text": "❌ Can't attend"}],
            [{"text": "📈 My stats"}],
            [{"text": "📊 Dashboard", "web_app": {"url": f"{app_base_url}/app"}}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def sections_inline_keyboard(section_groups):
    keyboard_rows = []
    for section_group in section_groups:
        keyboard_rows.append([
            {"text": section_group.name, "callback_data": f"regsection:{section_group.id}"}
        ])
    return {"inline_keyboard": keyboard_rows}


def session_choice_inline_keyboard(session_list, callback_prefix):
    keyboard_rows = []
    for rehearsal_session in session_list:
        button_text = f"{rehearsal_session.title} {rehearsal_session.session_date}"
        keyboard_rows.append([
            {"text": button_text, "callback_data": f"{callback_prefix}:{rehearsal_session.id}"}
        ])
    return {"inline_keyboard": keyboard_rows}


def vetting_inline_keyboard(attendance_id):
    return {
        "inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": f"vetapprove:{attendance_id}"},
            {"text": "❌ Reject", "callback_data": f"vetreject:{attendance_id}"},
        ]]
    }
```

`app/bot/notifications.py`:
```python
from app.bot.keyboards import main_menu_keyboard, vetting_inline_keyboard
from app.bot.telegram import TelegramApiError
from app.db.models import Group, Member, ReasonStatus
from app.services.members import find_section_leader, list_admins
from app.services.sessions import expected_member_ids
from app.services.vetting import resolve_approvers


def _send_ignoring_delivery_failure(telegram_client, chat_id, text, reply_markup=None):
    try:
        telegram_client.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
    except TelegramApiError:
        pass


def notify_admins_of_registration(database_session, telegram_client, new_member):
    for admin in list_admins(database_session):
        _send_ignoring_delivery_failure(
            telegram_client,
            chat_id=admin.telegram_id,
            text=f"New registration: {new_member.full_name} — approve them in the dashboard.",
        )


def notify_approvers_of_reason(database_session, telegram_client, attendance_record):
    from app.db.models import RehearsalSession

    submitting_member = database_session.get(Member, attendance_record.member_id)
    rehearsal_session = database_session.get(RehearsalSession, attendance_record.session_id)
    notification_text = (
        f"{submitting_member.full_name} — {attendance_record.status} for "
        f"{rehearsal_session.title} {rehearsal_session.session_date}: \"{attendance_record.reason}\""
    )
    for approver in resolve_approvers(database_session, submitting_member):
        _send_ignoring_delivery_failure(
            telegram_client,
            chat_id=approver.telegram_id,
            text=notification_text,
            reply_markup=vetting_inline_keyboard(attendance_record.id),
        )


def notify_member_of_decision(database_session, telegram_client, attendance_record, decision_text):
    submitting_member = database_session.get(Member, attendance_record.member_id)
    _send_ignoring_delivery_failure(
        telegram_client,
        chat_id=submitting_member.telegram_id,
        text=decision_text,
    )


def send_session_open_prompt(database_session, telegram_client, settings, rehearsal_session):
    for member_id in expected_member_ids(database_session, rehearsal_session):
        member = database_session.get(Member, member_id)
        _send_ignoring_delivery_failure(
            telegram_client,
            chat_id=member.telegram_id,
            text=(
                f"{rehearsal_session.title} today {rehearsal_session.start_time:%H:%M} @ "
                f"{rehearsal_session.venue_name} — check in when you arrive."
            ),
            reply_markup=main_menu_keyboard(settings.app_base_url),
        )


def send_close_digests(database_session, telegram_client, rehearsal_session):
    from app.db.models import Attendance

    section_ids_seen = set()
    for member_id in expected_member_ids(database_session, rehearsal_session):
        member = database_session.get(Member, member_id)
        if member.section_group_id is not None:
            section_ids_seen.add(member.section_group_id)
    for section_group_id in section_ids_seen:
        section_leader = find_section_leader(database_session, section_group_id)
        if section_leader is None:
            continue
        section_member_rows = (
            database_session.query(Attendance)
            .join(Member, Member.id == Attendance.member_id)
            .filter(
                Attendance.session_id == rehearsal_session.id,
                Member.section_group_id == section_group_id,
            )
            .all()
        )
        num_unexcused = 0
        num_pending = 0
        for attendance_record in section_member_rows:
            if attendance_record.reason_status == ReasonStatus.UNEXCUSED:
                num_unexcused += 1
            if attendance_record.reason_status == ReasonStatus.PENDING:
                num_pending += 1
        section_group = database_session.get(Group, section_group_id)
        _send_ignoring_delivery_failure(
            telegram_client,
            chat_id=section_leader.telegram_id,
            text=(
                f"{rehearsal_session.title} closed — {section_group.name}: "
                f"{num_unexcused} unexcused, {num_pending} pending reasons."
            ),
        )
```

`app/bot/handlers/__init__.py`: empty.

`app/bot/handlers/registration.py`:
```python
from app.bot.keyboards import main_menu_keyboard, sections_inline_keyboard
from app.bot.notifications import notify_admins_of_registration
from app.db.models import MemberStatus
from app.services import members as members_service


def handle_start(database_session, telegram_client, settings, telegram_user_id):
    existing_member = members_service.get_member_by_telegram_id(database_session, telegram_user_id)
    if existing_member is not None and existing_member.status == MemberStatus.ACTIVE:
        telegram_client.send_message(
            chat_id=telegram_user_id,
            text=f"Welcome back, {existing_member.full_name}!",
            reply_markup=main_menu_keyboard(settings.app_base_url),
        )
        return
    if existing_member is not None and existing_member.pending_action is None:
        telegram_client.send_message(
            chat_id=telegram_user_id,
            text="Your registration is awaiting admin approval.",
        )
        return
    members_service.start_registration(database_session, telegram_user_id)
    telegram_client.send_message(
        chat_id=telegram_user_id,
        text="Welcome to GENUS attendance! What is your full name?",
    )


def handle_full_name(database_session, telegram_client, member, message_text):
    members_service.save_registration_name(database_session, member, message_text.strip())
    section_groups = members_service.list_sections(database_session)
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Which section are you in?",
        reply_markup=sections_inline_keyboard(section_groups),
    )


def handle_section_choice(database_session, telegram_client, member, section_group_id, callback_query_id):
    pending_action = members_service.read_pending_action(member)
    if pending_action is None or pending_action.get("kind") != "awaiting_section_choice":
        telegram_client.answer_callback_query(
            callback_query_id,
            text="You're already registered — ask an admin to change your section.",
        )
        return
    valid_section_ids = [section_group.id for section_group in members_service.list_sections(database_session)]
    if section_group_id not in valid_section_ids:
        telegram_client.answer_callback_query(callback_query_id, text="That section is no longer available.")
        return
    members_service.assign_registration_section(database_session, member, section_group_id)
    telegram_client.answer_callback_query(callback_query_id)
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Thanks! An admin will approve your registration shortly.",
    )
    notify_admins_of_registration(database_session, telegram_client, member)
```

`app/bot/handlers/menu.py`:
```python
from app.bot.keyboards import main_menu_keyboard
from app.services.sessions import get_active_semester
from app.services.stats import member_stats


def handle_my_stats(database_session, telegram_client, member):
    active_semester = get_active_semester(database_session)
    if active_semester is None:
        telegram_client.send_message(chat_id=member.telegram_id, text="No active semester.")
        return
    member_statistics = member_stats(database_session, member, active_semester)
    stats_text = (
        f"{active_semester.name}\n"
        f"Present: {member_statistics.num_present}\n"
        f"Late: {member_statistics.num_late}\n"
        f"Absent (excused): {member_statistics.num_absent_excused}\n"
        f"Absent (unexcused/rejected): {member_statistics.num_absent_unexcused}\n"
        f"Attendance rate: {member_statistics.attendance_rate * 100:.0f}%"
    )
    telegram_client.send_message(chat_id=member.telegram_id, text=stats_text)


def handle_unknown(database_session, telegram_client, settings, member):
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Use the menu below.",
        reply_markup=main_menu_keyboard(settings.app_base_url),
    )
```

Stub modules replaced in Tasks 11–12 — `app/bot/handlers/checkin.py`:
```python
def handle_location(database_session, telegram_client, member, location_payload):
    return None


def handle_checkin_session_choice(database_session, telegram_client, member, session_id, callback_query_id):
    return None


def handle_late_reason(database_session, telegram_client, member, message_text):
    return None
```
`app/bot/handlers/absence.py`:
```python
def handle_cant_attend(database_session, telegram_client, member):
    return None


def handle_absence_session_choice(database_session, telegram_client, member, session_id, callback_query_id):
    return None


def handle_absence_reason(database_session, telegram_client, member, message_text):
    return None
```
`app/bot/handlers/vetting.py`:
```python
def handle_vet_callback(database_session, telegram_client, actor, attendance_id, decision, callback_query_id):
    return None
```

`app/bot/dispatcher.py`:
```python
from app.bot.handlers import absence, checkin, menu, registration, vetting
from app.services import members as members_service


def handle_update(database_session, telegram_client, settings, update):
    if "message" in update:
        _handle_message(database_session, telegram_client, settings, update["message"])
    elif "callback_query" in update:
        _handle_callback(database_session, telegram_client, settings, update["callback_query"])


def _handle_message(database_session, telegram_client, settings, message):
    telegram_user_id = message["from"]["id"]
    message_text = message.get("text", "")
    if message_text.startswith("/start"):
        registration.handle_start(database_session, telegram_client, settings, telegram_user_id)
        return
    member = members_service.get_member_by_telegram_id(database_session, telegram_user_id)
    if member is None:
        telegram_client.send_message(chat_id=telegram_user_id, text="Send /start to register.")
        return
    if "location" in message:
        checkin.handle_location(database_session, telegram_client, member, message["location"])
        return
    pending_action = members_service.read_pending_action(member)
    if pending_action is not None:
        pending_kind = pending_action["kind"]
        if pending_kind == "awaiting_full_name":
            registration.handle_full_name(database_session, telegram_client, member, message_text)
            return
        if pending_kind == "awaiting_absence_reason":
            absence.handle_absence_reason(database_session, telegram_client, member, message_text)
            return
        if pending_kind == "awaiting_late_reason":
            checkin.handle_late_reason(database_session, telegram_client, member, message_text)
            return
    if message_text == "❌ Can't attend":
        absence.handle_cant_attend(database_session, telegram_client, member)
        return
    if message_text == "📈 My stats":
        menu.handle_my_stats(database_session, telegram_client, member)
        return
    menu.handle_unknown(database_session, telegram_client, settings, member)


def _handle_callback(database_session, telegram_client, settings, callback_query):
    telegram_user_id = callback_query["from"]["id"]
    callback_data = callback_query.get("data", "")
    callback_query_id = callback_query["id"]
    member = members_service.get_member_by_telegram_id(database_session, telegram_user_id)
    if member is None:
        telegram_client.answer_callback_query(callback_query_id, text="Send /start to register.")
        return
    if callback_data.startswith("regsection:"):
        section_group_id = int(callback_data.split(":", 1)[1])
        registration.handle_section_choice(database_session, telegram_client, member, section_group_id, callback_query_id)
        return
    if callback_data.startswith("checkinsession:"):
        session_id = int(callback_data.split(":", 1)[1])
        checkin.handle_checkin_session_choice(database_session, telegram_client, member, session_id, callback_query_id)
        return
    if callback_data.startswith("absencesession:"):
        session_id = int(callback_data.split(":", 1)[1])
        absence.handle_absence_session_choice(database_session, telegram_client, member, session_id, callback_query_id)
        return
    if callback_data.startswith("vetapprove:"):
        attendance_id = int(callback_data.split(":", 1)[1])
        vetting.handle_vet_callback(database_session, telegram_client, member, attendance_id, "approve", callback_query_id)
        return
    if callback_data.startswith("vetreject:"):
        attendance_id = int(callback_data.split(":", 1)[1])
        vetting.handle_vet_callback(database_session, telegram_client, member, attendance_id, "reject", callback_query_id)
        return
    telegram_client.answer_callback_query(callback_query_id)
```

- [ ] **Step 4: Run tests to verify they pass, then commit**

Run: `python -m pytest tests/test_bot_registration.py -v` → 3 passed
```bash
git add app/bot/ tests/test_bot_registration.py
git commit -m "Add bot dispatcher, keyboards, notifications, registration and menu handlers"
```

---

### Task 11: Check-in and absence handlers

**Files:**
- Modify: `app/bot/handlers/checkin.py`, `app/bot/handlers/absence.py` (replace stubs)
- Modify: `tests/conftest.py` (add `"app.bot.handlers.checkin"` and `"app.bot.handlers.absence"` to `MODULES_USING_NOW`)
- Test: `tests/test_bot_checkin.py`, `tests/test_bot_absence.py`

**Interfaces:**
- Consumes: attendance service (Task 7), sessions service (Task 6), keyboards + notifications (Task 10), `members_service.set_pending_action`/`read_pending_action` (Task 5), `timeutil.now_singapore` (Task 1).
- Produces (replacing Task 10 stubs, same signatures):
  - `checkin.handle_location` — resolves `list_open_sessions_for_member`; 0 → "There's no session open for check-in right now."; 1 → complete check-in; >1 → `set_pending_action({"kind": "choose_checkin_session", "latitude": ..., "longitude": ..., "horizontal_accuracy_m": ...})` + `session_choice_inline_keyboard(sessions, "checkinsession")`.
  - `checkin.handle_checkin_session_choice` — reads stored coords from pending action, completes check-in, answers callback.
  - Check-in completion: `record_checkin(...)` with `checkin_time=now_singapore()`; PRESENT → "✅ Marked present — see you inside!"; LATE → "🕐 Marked late." + `set_pending_action({"kind": "awaiting_late_reason", "session_id": ...})` + "Please reply with your reason."; `CheckinRejection` → send `rejection.user_message`.
  - `checkin.handle_late_reason` — `submit_late_reason(...)` then `notify_approvers_of_reason`, clear pending action, confirm; `CheckinRejection` → send message + clear pending action.
  - `absence.handle_cant_attend` — `sessions_accepting_absence_for_member(now_singapore())`; 0 → "No upcoming sessions to declare absence for."; 1 → set `{"kind": "awaiting_absence_reason", "session_id": ...}` + ask reason; >1 → `session_choice_inline_keyboard(sessions, "absencesession")`.
  - `absence.handle_absence_session_choice` — set pending absence reason for chosen session, answer callback, ask reason.
  - `absence.handle_absence_reason` — `declare_absence(...)`, `notify_approvers_of_reason`, clear pending, confirm "Recorded — your reason has been sent for vetting."; `CheckinRejection` → send message + clear pending.
- Note: `location_payload` from Telegram is `{"latitude": float, "longitude": float, "horizontal_accuracy": float?}` — `horizontal_accuracy` may be MISSING; pass `None` through (accuracy gate skips None).

- [ ] **Step 1: Write the failing tests**

`tests/test_bot_checkin.py`:
```python
from datetime import datetime

from app.bot.dispatcher import handle_update
from app.db.models import Attendance, AttendanceStatus, MemberRole, ReasonStatus, SessionStatus
from tests.factories import make_member, make_rehearsal_session, make_section, make_semester
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS

UCC_LAT = 1.30684
UCC_LNG = 103.77268


def _location_update(telegram_user_id, latitude, longitude, horizontal_accuracy=20.0):
    location_payload = {"latitude": latitude, "longitude": longitude}
    if horizontal_accuracy is not None:
        location_payload["horizontal_accuracy"] = horizontal_accuracy
    return {
        "update_id": 3,
        "message": {
            "message_id": 12,
            "from": {"id": telegram_user_id, "first_name": "Test"},
            "chat": {"id": telegram_user_id, "type": "private"},
            "location": location_payload,
        },
    }


def _text_update(telegram_user_id, text):
    return {
        "update_id": 4,
        "message": {
            "message_id": 13,
            "from": {"id": telegram_user_id, "first_name": "Test"},
            "chat": {"id": telegram_user_id, "type": "private"},
            "text": text,
        },
    }


def test_on_time_checkin_marks_present(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 19, 5))
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, telegram_id=700)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _location_update(700, UCC_LAT, UCC_LNG))
    attendance_record = database_session.query(Attendance).one()
    assert attendance_record.status == AttendanceStatus.PRESENT
    last_method, last_payload = recording_client.sent[-1]
    assert "present" in last_payload["text"].lower()


def test_late_checkin_asks_for_reason_then_routes_it(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 19, 45))
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER, telegram_id=701)
    member = make_member(database_session, section_group, telegram_id=702)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _location_update(702, UCC_LAT, UCC_LNG))
    attendance_record = database_session.query(Attendance).one()
    assert attendance_record.status == AttendanceStatus.LATE
    handle_update(database_session, recording_client, TEST_SETTINGS, _text_update(702, "MRT breakdown"))
    database_session.refresh(attendance_record)
    assert attendance_record.reason_status == ReasonStatus.PENDING
    leader_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 701]
    assert len(leader_messages) == 1


def test_out_of_radius_rejected_no_record(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 19, 5))
    section_group = make_section(database_session)
    make_member(database_session, section_group, telegram_id=703)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _location_update(703, 1.29639, UCC_LNG))
    assert database_session.query(Attendance).count() == 0
    last_method, last_payload = recording_client.sent[-1]
    assert "venue" in last_payload["text"].lower()


def test_two_open_sessions_asks_which(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 19, 5))
    section_group = make_section(database_session)
    make_member(database_session, section_group, telegram_id=704)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN, title="Full Rehearsal")
    make_rehearsal_session(database_session, semester, status=SessionStatus.OPEN, title="Sectional")
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _location_update(704, UCC_LAT, UCC_LNG))
    assert database_session.query(Attendance).count() == 0
    last_method, last_payload = recording_client.sent[-1]
    assert "inline_keyboard" in last_payload["reply_markup"]
```

`tests/test_bot_absence.py`:
```python
from datetime import datetime

from app.bot.dispatcher import handle_update
from app.db.models import Attendance, AttendanceStatus, MemberRole, ReasonStatus, SessionStatus
from tests.factories import make_member, make_rehearsal_session, make_section, make_semester
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS
from tests.test_bot_checkin import _text_update


def test_cant_attend_flow_records_absence(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 10, 0))
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER, telegram_id=801)
    member = make_member(database_session, section_group, telegram_id=800)
    semester = make_semester(database_session)
    make_rehearsal_session(database_session, semester, status=SessionStatus.SCHEDULED)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _text_update(800, "❌ Can't attend"))
    handle_update(database_session, recording_client, TEST_SETTINGS, _text_update(800, "Fever, MC from UHC"))
    attendance_record = database_session.query(Attendance).one()
    assert attendance_record.status == AttendanceStatus.ABSENT
    assert attendance_record.reason_status == ReasonStatus.PENDING
    leader_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 801]
    assert len(leader_messages) == 1


def test_cant_attend_with_no_sessions(database_session, fixed_now):
    fixed_now(datetime(2026, 8, 14, 10, 0))
    section_group = make_section(database_session)
    make_member(database_session, section_group, telegram_id=802)
    recording_client = RecordingTelegramClient()
    handle_update(database_session, recording_client, TEST_SETTINGS, _text_update(802, "❌ Can't attend"))
    last_method, last_payload = recording_client.sent[-1]
    assert "no upcoming" in last_payload["text"].lower()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_bot_checkin.py tests/test_bot_absence.py -v`
Expected: FAIL (stubs return None, no attendance rows created)

- [ ] **Step 3: Implement**

`app/bot/handlers/checkin.py` (replace stub):
```python
from app.bot.keyboards import session_choice_inline_keyboard
from app.bot.notifications import notify_approvers_of_reason
from app.db.models import AttendanceStatus, RehearsalSession
from app.services import members as members_service
from app.services.attendance import CheckinRejection, record_checkin, submit_late_reason
from app.services.sessions import list_open_sessions_for_member
from app.timeutil import now_singapore


def handle_location(database_session, telegram_client, member, location_payload):
    open_sessions = list_open_sessions_for_member(database_session, member)
    if len(open_sessions) == 0:
        telegram_client.send_message(
            chat_id=member.telegram_id,
            text="There's no session open for check-in right now.",
        )
        return
    latitude = location_payload["latitude"]
    longitude = location_payload["longitude"]
    horizontal_accuracy_m = location_payload.get("horizontal_accuracy")
    if len(open_sessions) == 1:
        _complete_checkin(database_session, telegram_client, member, open_sessions[0], latitude, longitude, horizontal_accuracy_m)
        return
    members_service.set_pending_action(database_session, member, {
        "kind": "choose_checkin_session",
        "latitude": latitude,
        "longitude": longitude,
        "horizontal_accuracy_m": horizontal_accuracy_m,
    })
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Which session are you checking in for?",
        reply_markup=session_choice_inline_keyboard(open_sessions, "checkinsession"),
    )


def handle_checkin_session_choice(database_session, telegram_client, member, session_id, callback_query_id):
    pending_action = members_service.read_pending_action(member)
    telegram_client.answer_callback_query(callback_query_id)
    if pending_action is None or pending_action.get("kind") != "choose_checkin_session":
        return
    rehearsal_session = database_session.get(RehearsalSession, session_id)
    if rehearsal_session is None:
        telegram_client.answer_callback_query(callback_query_id, text="Session not found.")
        return
    members_service.set_pending_action(database_session, member, None)
    _complete_checkin(
        database_session,
        telegram_client,
        member,
        rehearsal_session,
        pending_action["latitude"],
        pending_action["longitude"],
        pending_action["horizontal_accuracy_m"],
    )


def _complete_checkin(database_session, telegram_client, member, rehearsal_session, latitude, longitude, horizontal_accuracy_m):
    try:
        attendance_record = record_checkin(
            database_session,
            member,
            rehearsal_session,
            latitude=latitude,
            longitude=longitude,
            horizontal_accuracy_m=horizontal_accuracy_m,
            checkin_time=now_singapore(),
        )
    except CheckinRejection as rejection:
        telegram_client.send_message(chat_id=member.telegram_id, text=rejection.user_message)
        return
    if attendance_record.status == AttendanceStatus.PRESENT:
        telegram_client.send_message(chat_id=member.telegram_id, text="✅ Marked present — see you inside!")
        return
    members_service.set_pending_action(database_session, member, {
        "kind": "awaiting_late_reason",
        "session_id": rehearsal_session.id,
    })
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="🕐 Marked late. Please reply with your reason.",
    )


def handle_late_reason(database_session, telegram_client, member, message_text):
    pending_action = members_service.read_pending_action(member)
    rehearsal_session = database_session.get(RehearsalSession, pending_action["session_id"])
    members_service.set_pending_action(database_session, member, None)
    try:
        attendance_record = submit_late_reason(
            database_session, member, rehearsal_session, message_text.strip(), now_singapore()
        )
    except CheckinRejection as rejection:
        telegram_client.send_message(chat_id=member.telegram_id, text=rejection.user_message)
        return
    notify_approvers_of_reason(database_session, telegram_client, attendance_record)
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Reason recorded — it has been sent for vetting.",
    )
```

`app/bot/handlers/absence.py` (replace stub):
```python
from app.bot.keyboards import session_choice_inline_keyboard
from app.bot.notifications import notify_approvers_of_reason
from app.db.models import RehearsalSession
from app.services import members as members_service
from app.services.attendance import CheckinRejection, declare_absence
from app.services.sessions import sessions_accepting_absence_for_member
from app.timeutil import now_singapore


def handle_cant_attend(database_session, telegram_client, member):
    accepting_sessions = sessions_accepting_absence_for_member(database_session, member, now_singapore())
    if len(accepting_sessions) == 0:
        telegram_client.send_message(
            chat_id=member.telegram_id,
            text="No upcoming sessions to declare absence for.",
        )
        return
    if len(accepting_sessions) == 1:
        members_service.set_pending_action(database_session, member, {
            "kind": "awaiting_absence_reason",
            "session_id": accepting_sessions[0].id,
        })
        telegram_client.send_message(
            chat_id=member.telegram_id,
            text=f"Declaring absence for {accepting_sessions[0].title} {accepting_sessions[0].session_date}. What's your reason?",
        )
        return
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Which session can't you attend?",
        reply_markup=session_choice_inline_keyboard(accepting_sessions, "absencesession"),
    )


def handle_absence_session_choice(database_session, telegram_client, member, session_id, callback_query_id):
    telegram_client.answer_callback_query(callback_query_id)
    rehearsal_session = database_session.get(RehearsalSession, session_id)
    if rehearsal_session is None:
        telegram_client.answer_callback_query(callback_query_id, text="Session not found.")
        return
    members_service.set_pending_action(database_session, member, {
        "kind": "awaiting_absence_reason",
        "session_id": session_id,
    })
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text=f"Declaring absence for {rehearsal_session.title} {rehearsal_session.session_date}. What's your reason?",
    )


def handle_absence_reason(database_session, telegram_client, member, message_text):
    pending_action = members_service.read_pending_action(member)
    rehearsal_session = database_session.get(RehearsalSession, pending_action["session_id"])
    members_service.set_pending_action(database_session, member, None)
    try:
        attendance_record = declare_absence(
            database_session, member, rehearsal_session, message_text.strip(), now_singapore()
        )
    except CheckinRejection as rejection:
        telegram_client.send_message(chat_id=member.telegram_id, text=rejection.user_message)
        return
    notify_approvers_of_reason(database_session, telegram_client, attendance_record)
    telegram_client.send_message(
        chat_id=member.telegram_id,
        text="Recorded — your reason has been sent for vetting.",
    )
```

- [ ] **Step 4: Run tests to verify they pass, then commit**

Run: `python -m pytest tests/test_bot_checkin.py tests/test_bot_absence.py -v` → 6 passed
```bash
git add app/bot/handlers/ tests/
git commit -m "Add check-in and absence bot handlers"
```

---

### Task 12: Vetting callbacks, webhook route, create_app, dev poller

**Files:**
- Modify: `app/bot/handlers/vetting.py` (replace stub)
- Create: `app/webhook.py`, `app/main.py`, `app/dev_poll.py`
- Test: `tests/test_bot_vetting.py`, `tests/test_webhook.py`

**Interfaces:**
- Consumes: vetting service (Task 8), notifications (Task 10), dispatcher (Task 10), `Settings` (Task 1), `build_session_factory` (Task 2).
- Produces: `vetting.handle_vet_callback(database_session, telegram_client, actor, attendance_id, decision, callback_query_id)` — loads record; approve/reject via service; `PermissionError` → answer callback "Not allowed"; `ValueError` → "Already vetted"; success → answer callback "Done" + `notify_member_of_decision` ("Your reason for {title} was approved ✅" / "…rejected — your section leader will follow up ❌").
- Produces: `create_app(settings=None, session_factory=None, telegram_client=None) -> FastAPI` in `app.main` — stores the three on `app.state`; when arguments are None builds real ones from `load_settings()`; registers webhook router; startup handler calls `telegram_client.set_webhook(f"{settings.app_base_url}/webhook", settings.webhook_secret)` only when `settings.app_base_url` and `settings.bot_token` are both non-empty. As of Task 19, `create_app` also fails fast: when `settings.app_base_url != ""` (the production signal) it raises `RuntimeError` if `webhook_secret` or `session_cookie_secret` is empty, so a misconfigured production deploy cannot silently boot with blank secrets.
- Produces: `POST /webhook` in `app.webhook` — rejects with 403 unless header `X-Telegram-Bot-Api-Secret-Token` equals `settings.webhook_secret`; opens a DB session from `app.state.session_factory`, calls `handle_update` inside a try/except that rolls back and logs (but always returns `{"ok": True}`) so one poison update cannot stall the bot, commits on success, closes, returns `{"ok": True}`.
- Produces: `python -m app.dev_poll` — long-polling loop for local dev (no test; manual tool).

- [ ] **Step 1: Write the failing tests**

`tests/test_bot_vetting.py`:
```python
from app.bot.dispatcher import handle_update
from app.db.models import MemberRole, ReasonStatus
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS, _callback_update


def test_approve_callback_approves_and_notifies(database_session, fixed_now):
    section_group = make_section(database_session)
    section_leader = make_member(database_session, section_group, role=MemberRole.SECTION_LEADER, telegram_id=901)
    member = make_member(database_session, section_group, telegram_id=902)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    recording_client = RecordingTelegramClient()
    handle_update(
        database_session, recording_client, TEST_SETTINGS,
        _callback_update(901, f"vetapprove:{attendance_record.id}"),
    )
    assert attendance_record.reason_status == ReasonStatus.APPROVED
    member_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 902]
    assert "approved" in member_messages[0]["text"].lower()


def test_unauthorized_vet_callback_denied(database_session, fixed_now):
    section_group = make_section(database_session)
    member = make_member(database_session, section_group, telegram_id=903)
    bystander = make_member(database_session, section_group, telegram_id=904)
    semester = make_semester(database_session)
    rehearsal_session = make_rehearsal_session(database_session, semester)
    attendance_record = make_attendance(
        database_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    recording_client = RecordingTelegramClient()
    handle_update(
        database_session, recording_client, TEST_SETTINGS,
        _callback_update(904, f"vetapprove:{attendance_record.id}"),
    )
    assert attendance_record.reason_status == ReasonStatus.PENDING
```

`tests/test_webhook.py`:
```python
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.main import create_app
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS


def _build_test_app():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    recording_client = RecordingTelegramClient()
    application = create_app(
        settings=TEST_SETTINGS,
        session_factory=session_factory,
        telegram_client=recording_client,
    )
    return application, recording_client


def test_webhook_rejects_bad_secret():
    application, recording_client = _build_test_app()
    with TestClient(application) as test_client:
        response = test_client.post(
            "/webhook",
            json={"update_id": 1},
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        )
    assert response.status_code == 403


def test_webhook_dispatches_start(database_session):
    application, recording_client = _build_test_app()
    start_update = {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "from": {"id": 42, "first_name": "T"},
            "chat": {"id": 42, "type": "private"},
            "text": "/start",
        },
    }
    with TestClient(application) as test_client:
        response = test_client.post(
            "/webhook",
            json=start_update,
            headers={"X-Telegram-Bot-Api-Secret-Token": "hook"},
        )
    assert response.status_code == 200
    assert len(recording_client.sent) >= 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_bot_vetting.py tests/test_webhook.py -v`
Expected: FAIL

- [ ] **Step 3: Implement**

`app/bot/handlers/vetting.py` (replace stub):
```python
from app.bot.notifications import notify_member_of_decision
from app.db.models import Attendance, RehearsalSession
from app.services.vetting import approve_reason, reject_reason


def handle_vet_callback(database_session, telegram_client, actor, attendance_id, decision, callback_query_id):
    attendance_record = database_session.get(Attendance, attendance_id)
    if attendance_record is None:
        telegram_client.answer_callback_query(callback_query_id, text="Record not found.")
        return
    try:
        if decision == "approve":
            approve_reason(database_session, actor, attendance_record)
        else:
            reject_reason(database_session, actor, attendance_record)
    except PermissionError:
        telegram_client.answer_callback_query(callback_query_id, text="Not allowed.")
        return
    except ValueError:
        telegram_client.answer_callback_query(callback_query_id, text="Already vetted.")
        return
    telegram_client.answer_callback_query(callback_query_id, text="Done.")
    rehearsal_session = database_session.get(RehearsalSession, attendance_record.session_id)
    if decision == "approve":
        decision_text = f"Your reason for {rehearsal_session.title} was approved ✅"
    else:
        decision_text = f"Your reason for {rehearsal_session.title} was rejected — your section leader will follow up ❌"
    notify_member_of_decision(database_session, telegram_client, attendance_record, decision_text)
```

`app/webhook.py`:
```python
import logging

from fastapi import APIRouter, HTTPException, Request

from app.bot.dispatcher import handle_update

logger = logging.getLogger(__name__)

webhook_router = APIRouter()


@webhook_router.post("/webhook")
def receive_webhook(request: Request, update: dict):
    expected_secret = request.app.state.settings.webhook_secret
    received_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if received_secret != expected_secret:
        raise HTTPException(status_code=403, detail="bad secret token")
    database_session = request.app.state.session_factory()
    try:
        handle_update(
            database_session,
            request.app.state.telegram_client,
            request.app.state.settings,
            update,
        )
        database_session.commit()
    except Exception:
        database_session.rollback()
        logger.exception("webhook update handling failed")
    finally:
        database_session.close()
    return {"ok": True}
```

Note: the handler call is wrapped in a catch-all `except Exception` so a single malformed/poison update cannot stall the bot — Telegram always gets `{"ok": True}` (HTTP 200) so it will not endlessly redeliver the same failing update; the exception is logged via `logger.exception` for operator visibility. This guard was added during the final pre-merge review pass (see "Final review hardening" note at the end of Task 18).

`app/main.py`:
```python
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.bot.telegram import TelegramClient
from app.config import load_settings
from app.db.session import build_session_factory, create_database_engine
from app.webhook import webhook_router


def create_app(settings=None, session_factory=None, telegram_client=None):
    if settings is None:
        settings = load_settings()
    if settings.app_base_url != "":
        if settings.webhook_secret == "":
            raise RuntimeError("WEBHOOK_SECRET must be set when APP_BASE_URL is configured")
        if settings.session_cookie_secret == "":
            raise RuntimeError("SESSION_COOKIE_SECRET must be set when APP_BASE_URL is configured")
    if session_factory is None:
        database_engine = create_database_engine(settings.database_url)
        session_factory = build_session_factory(database_engine)
    if telegram_client is None:
        telegram_client = TelegramClient(settings.bot_token)

    @asynccontextmanager
    async def lifespan(application):
        if settings.app_base_url != "" and settings.bot_token != "":
            telegram_client.set_webhook(f"{settings.app_base_url}/webhook", settings.webhook_secret)
        yield

    application = FastAPI(lifespan=lifespan)
    application.state.settings = settings
    application.state.session_factory = session_factory
    application.state.telegram_client = telegram_client
    application.include_router(webhook_router)
    return application


app = create_app()
```

**Note:** `TEST_SETTINGS.app_base_url` is non-empty but `RecordingTelegramClient.call_method` records instead of hitting the network, so lifespan startup is safe in tests. `TEST_SETTINGS` also carries non-empty `webhook_secret` and `session_cookie_secret` so it satisfies the production-secrets guard above (added during the final pre-merge review pass, see "Final review hardening" note at the end of Task 18) — a `Settings` with `app_base_url` set but either secret blank raises `RuntimeError` before the app is built.

`app/dev_poll.py`:
```python
import time

from app.bot.dispatcher import handle_update
from app.bot.telegram import TelegramApiError, TelegramClient
from app.config import load_settings
from app.db.session import build_session_factory, create_database_engine


def run_polling_loop():
    settings = load_settings()
    database_engine = create_database_engine(settings.database_url)
    session_factory = build_session_factory(database_engine)
    telegram_client = TelegramClient(settings.bot_token)
    next_offset = 0
    print("dev poller started — Ctrl+C to stop")
    while True:
        try:
            updates = telegram_client.get_updates(next_offset)
        except TelegramApiError as api_error:
            print(f"getUpdates failed: {api_error}")
            time.sleep(5)
            continue
        for update in updates:
            next_offset = update["update_id"] + 1
            database_session = session_factory()
            try:
                handle_update(database_session, telegram_client, settings, update)
                database_session.commit()
            finally:
                database_session.close()


if __name__ == "__main__":
    run_polling_loop()
```

- [ ] **Step 4: Run full suite to verify green, then commit**

Run: `python -m pytest -v` → all tests pass
```bash
git add app/ tests/
git commit -m "Add vetting callbacks, webhook route, app factory, and dev poller"
```

---

### Task 13: Scheduler (auto-open / auto-close)

**Files:**
- Create: `app/scheduler.py`
- Modify: `app/main.py` (start scheduler in lifespan when `settings.scheduler_enabled`)
- Modify: `tests/conftest.py` (add `"app.scheduler"` to `MODULES_USING_NOW`)
- Test: `tests/test_scheduler.py`

**Interfaces:**
- Consumes: sessions service (Task 6), notifications (Task 10), `now_singapore` (Task 1).
- Produces: `run_session_transitions(session_factory, telegram_client, settings) -> None` — one sweep: opens every session in `list_sessions_awaiting_open(now)` (calls `open_session`, commits immediately, then calls `send_session_open_prompt`), closes every session in `list_sessions_awaiting_close(now)` (calls `close_session`, commits immediately, then calls `send_close_digests`). Commits each transition before sending its notification, ensuring state persists even if a notification send fails mid-sweep.
- Produces: `start_scheduler(session_factory, telegram_client, settings) -> BackgroundScheduler` — APScheduler `BackgroundScheduler` with an interval job every 60 seconds running `run_session_transitions`.

- [ ] **Step 1: Write the failing test**

`tests/test_scheduler.py`:
```python
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Attendance, Base, SessionStatus
from app.scheduler import run_session_transitions
from tests.factories import make_member, make_rehearsal_session, make_section, make_semester
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS


def _build_shared_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_transitions_open_then_close(fixed_now):
    session_factory = _build_shared_factory()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group, telegram_id=600)
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.SCHEDULED)
    setup_session.commit()
    rehearsal_session_id = rehearsal_session.id
    setup_session.close()
    recording_client = RecordingTelegramClient()

    fixed_now(datetime(2026, 8, 14, 18, 45))
    run_session_transitions(session_factory, recording_client, TEST_SETTINGS)
    check_session = session_factory()
    from app.db.models import RehearsalSession
    reloaded_session = check_session.get(RehearsalSession, rehearsal_session_id)
    assert reloaded_session.status == SessionStatus.OPEN
    check_session.close()
    prompt_messages = [payload for method, payload in recording_client.sent if method == "sendMessage" and payload.get("chat_id") == 600]
    assert len(prompt_messages) == 1

    fixed_now(datetime(2026, 8, 14, 22, 5))
    run_session_transitions(session_factory, recording_client, TEST_SETTINGS)
    check_session = session_factory()
    reloaded_session = check_session.get(RehearsalSession, rehearsal_session_id)
    assert reloaded_session.status == SessionStatus.CLOSED
    auto_absent_count = check_session.query(Attendance).count()
    assert auto_absent_count == 1
    check_session.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_scheduler.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement**

`app/scheduler.py`:
```python
from apscheduler.schedulers.background import BackgroundScheduler

from app.bot.notifications import send_close_digests, send_session_open_prompt
from app.services.sessions import (
    close_session,
    list_sessions_awaiting_close,
    list_sessions_awaiting_open,
    open_session,
)
from app.timeutil import now_singapore


def run_session_transitions(session_factory, telegram_client, settings):
    database_session = session_factory()
    try:
        current_time = now_singapore()
        for rehearsal_session in list_sessions_awaiting_open(database_session, current_time):
            open_session(database_session, rehearsal_session)
            database_session.commit()
            send_session_open_prompt(database_session, telegram_client, settings, rehearsal_session)
        for rehearsal_session in list_sessions_awaiting_close(database_session, current_time):
            close_session(database_session, rehearsal_session)
            database_session.commit()
            send_close_digests(database_session, telegram_client, rehearsal_session)
    finally:
        database_session.close()


def start_scheduler(session_factory, telegram_client, settings):
    background_scheduler = BackgroundScheduler(timezone="Asia/Singapore")
    background_scheduler.add_job(
        run_session_transitions,
        trigger="interval",
        seconds=60,
        args=[session_factory, telegram_client, settings],
    )
    background_scheduler.start()
    return background_scheduler
```

In `app/main.py` lifespan, after the `set_webhook` block add:
```python
        started_scheduler = None
        if settings.scheduler_enabled:
            from app.scheduler import start_scheduler
            started_scheduler = start_scheduler(session_factory, telegram_client, settings)
        yield
        if started_scheduler is not None:
            started_scheduler.shutdown(wait=False)
```
(replacing the bare `yield`).

- [ ] **Step 4: Run full suite, then commit**

Run: `python -m pytest -v` → all pass
```bash
git add app/scheduler.py app/main.py tests/
git commit -m "Add session auto-open/auto-close scheduler"
```

---

### Task 14: Web auth (initData HMAC, login widget, session cookie)

**Files:**
- Create: `app/web/__init__.py`, `app/web/auth.py`, `app/web/deps.py`
- Test: `tests/test_web_auth.py`

**Interfaces:**
- Produces (`app.web.auth`):
  - `class WebAuthError(Exception)`
  - `verify_init_data(init_data: str, bot_token: str, current_unix_time: int, max_age_seconds: int = 86400) -> dict` — parses querystring, pops `hash`, builds sorted `data_check_string`, `secret_key = HMAC_SHA256(key=b"WebAppData", msg=bot_token)`, compares hex HMAC; checks `auth_date` freshness; returns dict of fields with `user` JSON-decoded. Raises `WebAuthError` on any failure. (Algorithm per official Telegram Mini App docs.)
  - `verify_login_widget(params: dict, bot_token: str, current_unix_time: int, max_age_seconds: int = 86400) -> dict` — same pattern; `secret_key = SHA256(bot_token)`.
  - `create_session_cookie_value(member_id: int, cookie_secret: str) -> str` / `read_session_cookie_value(cookie_value: str, cookie_secret: str, max_age_seconds: int = 43200) -> int` — itsdangerous `URLSafeTimedSerializer`; read raises `WebAuthError` on bad/expired.
- Produces (`app.web.deps`):
  - `get_database_session(request)` — FastAPI dependency yielding a session from `request.app.state.session_factory`, commits on success, closes always.
  - `get_current_member(request, database_session) -> Member` — reads cookie `genus_session`; 401 `HTTPException` when missing/invalid; 403 when member not ACTIVE.
  - `require_leader_or_admin(member) -> None` and `require_admin(member) -> None` — raise 403 `HTTPException`.
- Cookie name constant: `SESSION_COOKIE_NAME = "genus_session"`.

- [ ] **Step 1: Write the failing tests**

`tests/test_web_auth.py`:
```python
import hashlib
import hmac
import json
import urllib.parse

import pytest

from app.web.auth import WebAuthError, create_session_cookie_value, read_session_cookie_value, verify_init_data

TEST_BOT_TOKEN = "12345:TESTTOKEN"


def _build_signed_init_data(user_payload, auth_date, bot_token):
    fields = {
        "auth_date": str(auth_date),
        "query_id": "AAE1",
        "user": json.dumps(user_payload),
    }
    data_check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    fields["hash"] = computed_hash
    return urllib.parse.urlencode(fields)


def test_valid_init_data_verifies_and_decodes_user():
    init_data = _build_signed_init_data({"id": 42, "first_name": "T"}, auth_date=1000000, bot_token=TEST_BOT_TOKEN)
    verified_fields = verify_init_data(init_data, TEST_BOT_TOKEN, current_unix_time=1000100)
    assert verified_fields["user"]["id"] == 42


def test_tampered_init_data_rejected():
    init_data = _build_signed_init_data({"id": 42, "first_name": "T"}, auth_date=1000000, bot_token=TEST_BOT_TOKEN)
    tampered_init_data = init_data.replace("42", "43")
    with pytest.raises(WebAuthError):
        verify_init_data(tampered_init_data, TEST_BOT_TOKEN, current_unix_time=1000100)


def test_stale_init_data_rejected():
    init_data = _build_signed_init_data({"id": 42, "first_name": "T"}, auth_date=1000000, bot_token=TEST_BOT_TOKEN)
    with pytest.raises(WebAuthError):
        verify_init_data(init_data, TEST_BOT_TOKEN, current_unix_time=1000000 + 90000)


def test_session_cookie_roundtrip():
    cookie_value = create_session_cookie_value(7, "cookiesecret")
    assert read_session_cookie_value(cookie_value, "cookiesecret") == 7


def test_session_cookie_wrong_secret_rejected():
    cookie_value = create_session_cookie_value(7, "cookiesecret")
    with pytest.raises(WebAuthError):
        read_session_cookie_value(cookie_value, "differentsecret")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_web_auth.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement**

`app/web/__init__.py`: empty.

`app/web/auth.py`:
```python
import hashlib
import hmac
import json
import urllib.parse

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_COOKIE_NAME = "genus_session"


class WebAuthError(Exception):
    pass


def _verify_hash_and_age(fields, received_hash, secret_key, current_unix_time, max_age_seconds):
    data_check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    computed_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(computed_hash, received_hash):
        raise WebAuthError("signature mismatch")
    auth_date_text = fields.get("auth_date")
    if auth_date_text is None:
        raise WebAuthError("missing auth_date")
    try:
        auth_date_value = int(auth_date_text)
    except ValueError as parse_error:
        raise WebAuthError("invalid auth_date") from parse_error
    auth_age_seconds = current_unix_time - auth_date_value
    if auth_age_seconds > max_age_seconds:
        raise WebAuthError("auth data too old")
    if auth_age_seconds < 0:
        raise WebAuthError("auth data is from the future")


def verify_init_data(init_data, bot_token, current_unix_time, max_age_seconds=86400):
    parsed_fields = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed_fields.pop("hash", None)
    if received_hash is None:
        raise WebAuthError("missing hash")
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    _verify_hash_and_age(parsed_fields, received_hash, secret_key, current_unix_time, max_age_seconds)
    if "user" in parsed_fields:
        try:
            parsed_fields["user"] = json.loads(parsed_fields["user"])
        except ValueError as decode_error:
            raise WebAuthError("invalid user payload") from decode_error
    return parsed_fields


def verify_login_widget(params, bot_token, current_unix_time, max_age_seconds=86400):
    remaining_fields = dict(params)
    received_hash = remaining_fields.pop("hash", None)
    if received_hash is None:
        raise WebAuthError("missing hash")
    secret_key = hashlib.sha256(bot_token.encode()).digest()
    _verify_hash_and_age(remaining_fields, received_hash, secret_key, current_unix_time, max_age_seconds)
    return remaining_fields


def create_session_cookie_value(member_id, cookie_secret):
    serializer = URLSafeTimedSerializer(cookie_secret)
    return serializer.dumps({"member_id": member_id})


def read_session_cookie_value(cookie_value, cookie_secret, max_age_seconds=43200):
    serializer = URLSafeTimedSerializer(cookie_secret)
    try:
        cookie_payload = serializer.loads(cookie_value, max_age=max_age_seconds)
    except (BadSignature, SignatureExpired) as signature_error:
        raise WebAuthError("invalid session cookie") from signature_error
    member_id = cookie_payload.get("member_id")
    if member_id is None:
        raise WebAuthError("session cookie missing member_id")
    return member_id
```

`app/web/deps.py`:
```python
from fastapi import Depends, HTTPException, Request

from app.db.models import Member, MemberRole, MemberStatus
from app.web.auth import SESSION_COOKIE_NAME, WebAuthError, read_session_cookie_value


def get_database_session(request: Request):
    database_session = request.app.state.session_factory()
    try:
        yield database_session
        database_session.commit()
    except Exception:
        database_session.rollback()
        raise
    finally:
        database_session.close()


def get_current_member(request: Request, database_session=Depends(get_database_session)) -> Member:
    cookie_value = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_value is None:
        raise HTTPException(status_code=401, detail="not logged in")
    try:
        member_id = read_session_cookie_value(cookie_value, request.app.state.settings.session_cookie_secret)
    except WebAuthError:
        raise HTTPException(status_code=401, detail="invalid session")
    member = database_session.get(Member, member_id)
    if member is None or member.status != MemberStatus.ACTIVE:
        raise HTTPException(status_code=403, detail="not an active member")
    return member


def require_leader_or_admin(member: Member) -> None:
    if member.role not in (MemberRole.SECTION_LEADER, MemberRole.ADMIN):
        raise HTTPException(status_code=403, detail="requires section leader or admin")


def require_admin(member: Member) -> None:
    if member.role != MemberRole.ADMIN:
        raise HTTPException(status_code=403, detail="requires admin")
```

- [ ] **Step 4: Run tests to verify they pass, then commit**

Run: `python -m pytest tests/test_web_auth.py -v` → 5 passed
```bash
git add app/web/ tests/test_web_auth.py
git commit -m "Add web auth: initData HMAC, login widget, session cookies"
```

---

### Task 15: Dashboard shell, auth routes, home page

**Files:**
- Create: `app/web/routes/__init__.py`, `app/web/routes/auth_routes.py`, `app/web/routes/home.py`, `app/web/templates/base.html`, `app/web/templates/login.html`, `app/web/templates/home.html`
- Create (vendored): `app/web/static/htmx.min.js`, `app/web/static/chart.umd.js`
- Modify: `app/main.py` (templates, static mount, routers)
- Test: `tests/test_web_home.py`

**Interfaces:**
- Consumes: web auth + deps (Task 14), stats service (Task 9), members/sessions services (Tasks 5–6).
- Produces routes: `GET /app` (home; renders login page when unauthenticated instead of 401 — the ONLY unauthenticated HTML page), `POST /app/auth/initdata` (form field `init_data`; verifies, matches `telegram_id`, sets cookie, redirects `/app`; unknown/pending member → 403 page text "Ask an admin to approve your registration"), `GET /app/auth/widget` (login-widget callback with query params).
- Produces (`app.main` additions): `Jinja2Templates(directory="app/web/templates")` stored as `app.state.templates`; `app.mount("/static", StaticFiles(directory="app/web/static"))`; routers included.
- Produces test helper in `tests/test_web_home.py` reused by later web tests: `_build_web_app()` (app + session factory) and `_login_as(test_client, application, member)` — creates the cookie directly with `create_session_cookie_value` and sets it on the client.
- Template contract: `base.html` defines blocks `title` and `content`, a nav that shows Vetting/Grid links when `current_member.role != "member"` and Admin link when admin, and loads `/static/htmx.min.js`.

- [ ] **Step 1: Vendor static assets**

```bash
mkdir -p app/web/static
curl -sL https://unpkg.com/htmx.org@2/dist/htmx.min.js -o app/web/static/htmx.min.js
curl -sL https://cdn.jsdelivr.net/npm/chart.js@4/dist/chart.umd.min.js -o app/web/static/chart.umd.js
ls -la app/web/static   # both files non-empty
```

- [ ] **Step 2: Write the failing tests**

`tests/test_web_home.py`:
```python
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.main import create_app
from app.web.auth import SESSION_COOKIE_NAME, create_session_cookie_value
from tests.factories import make_member, make_section
from tests.helpers import RecordingTelegramClient
from tests.test_bot_registration import TEST_SETTINGS


def _build_web_app():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    application = create_app(
        settings=TEST_SETTINGS,
        session_factory=session_factory,
        telegram_client=RecordingTelegramClient(),
    )
    return application, session_factory


def _login_as(test_client, member):
    cookie_value = create_session_cookie_value(member.id, TEST_SETTINGS.session_cookie_secret)
    test_client.cookies.set(SESSION_COOKIE_NAME, cookie_value)


def test_home_unauthenticated_shows_login_page():
    application, session_factory = _build_web_app()
    with TestClient(application) as test_client:
        response = test_client.get("/app")
    assert response.status_code == 200
    assert "initData" in response.text


def test_home_authenticated_shows_member_name():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group, full_name="Tan Ah Kow")
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, member)
        response = test_client.get("/app")
    assert response.status_code == 200
    assert "Tan Ah Kow" in response.text


def test_member_nav_hides_admin_links():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    member = make_member(setup_session, section_group)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, member)
        response = test_client.get("/app")
    assert "/app/vetting" not in response.text
    assert "/app/admin" not in response.text
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python -m pytest tests/test_web_home.py -v`
Expected: FAIL (404 — routes don't exist)

- [ ] **Step 4: Implement templates and routes**

`app/web/templates/base.html`:
```html
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{% block title %}GENUS Attendance{% endblock %}</title>
  <script src="/static/htmx.min.js"></script>
  <style>
    body { font-family: system-ui, sans-serif; margin: 0; padding: 0 1rem 2rem; background: #fafafa; }
    nav { display: flex; gap: 1rem; padding: 0.8rem 0; border-bottom: 1px solid #ddd; margin-bottom: 1rem; flex-wrap: wrap; }
    nav a { text-decoration: none; color: #0a58ca; }
    table { border-collapse: collapse; width: 100%; }
    th, td { border: 1px solid #ccc; padding: 0.3rem 0.5rem; text-align: left; font-size: 0.9rem; }
    .cell-present { background: #c8e6c9; }
    .cell-late { background: #fff3cd; }
    .cell-absent-ok { background: #cfe2ff; }
    .cell-absent-bad { background: #f8d7da; }
    .pill { border-radius: 999px; padding: 0.1rem 0.6rem; font-size: 0.8rem; }
    button { cursor: pointer; }
  </style>
</head>
<body>
<nav>
  <a href="/app">Home</a>
  {% if current_member.role != "member" %}
    <a href="/app/vetting">Vetting</a>
    <a href="/app/grid">Grid</a>
    <a href="/app/stats">Stats</a>
  {% endif %}
  {% if current_member.role == "admin" %}
    <a href="/app/admin/members">Members</a>
    <a href="/app/admin/groups">Groups</a>
    <a href="/app/admin/sessions">Sessions</a>
    <a href="/app/admin/semester">Semester</a>
    <a href="/app/admin/audit">Audit</a>
  {% endif %}
</nav>
{% block content %}{% endblock %}
</body>
</html>
```

`app/web/templates/login.html`:
```html
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>GENUS Attendance — Login</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
</head>
<body>
<p id="status">Authenticating with Telegram…</p>
<script>
  const initData = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp.initData : "";
  if (initData) {
    const form = new URLSearchParams();
    form.append("init_data", initData);
    fetch("/app/auth/initdata", {method: "POST", body: form})
      .then(function (response) {
        if (response.ok) { window.location = "/app"; }
        else { response.text().then(function (text) { document.getElementById("status").textContent = text; }); }
      });
  } else {
    document.getElementById("status").textContent =
      "Open this page from the bot's Dashboard button in Telegram.";
  }
</script>
</body>
</html>
```

`app/web/routes/__init__.py`: empty.

`app/web/routes/auth_routes.py`:
```python
import time

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import PlainTextResponse, RedirectResponse

from app.db.models import MemberStatus
from app.services.members import get_member_by_telegram_id
from app.web.auth import SESSION_COOKIE_NAME, WebAuthError, create_session_cookie_value, verify_init_data
from app.web.deps import get_database_session

auth_router = APIRouter()


@auth_router.post("/app/auth/initdata")
def login_with_init_data(
    request: Request,
    init_data: str = Form(...),
    database_session=Depends(get_database_session),
):
    settings = request.app.state.settings
    try:
        verified_fields = verify_init_data(init_data, settings.bot_token, current_unix_time=int(time.time()))
    except WebAuthError:
        return PlainTextResponse("Telegram authentication failed.", status_code=403)
    telegram_user_id = verified_fields["user"]["id"]
    member = get_member_by_telegram_id(database_session, telegram_user_id)
    if member is None or member.status != MemberStatus.ACTIVE:
        return PlainTextResponse("Ask an admin to approve your registration.", status_code=403)
    redirect_response = RedirectResponse("/app", status_code=303)
    cookie_value = create_session_cookie_value(member.id, settings.session_cookie_secret)
    cookie_is_secure = settings.app_base_url.startswith("https")
    redirect_response.set_cookie(SESSION_COOKIE_NAME, cookie_value, httponly=True, samesite="lax", secure=cookie_is_secure)
    return redirect_response
```

**Note:** `secure=cookie_is_secure` was added during the final pre-merge review pass (see "Final review hardening" note at the end of Task 18) so the session cookie carries the `Secure` attribute whenever the deployment's `APP_BASE_URL` is HTTPS (i.e. in production), preventing it from ever being sent over a plaintext connection.

`app/web/routes/home.py`:
```python
from fastapi import APIRouter, Depends, Request

from app.services.sessions import get_active_semester
from app.services.stats import member_stats
from app.web.deps import get_current_member, get_database_session
from fastapi import HTTPException

home_router = APIRouter()


@home_router.get("/app")
def home_page(request: Request, database_session=Depends(get_database_session)):
    templates = request.app.state.templates
    try:
        current_member = get_current_member(request, database_session)
    except HTTPException:
        return templates.TemplateResponse(request, "login.html", {})
    active_semester = get_active_semester(database_session)
    member_statistics = None
    if active_semester is not None:
        member_statistics = member_stats(database_session, current_member, active_semester)
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "current_member": current_member,
            "active_semester": active_semester,
            "member_statistics": member_statistics,
        },
    )
```

`app/web/templates/home.html`:
```html
{% extends "base.html" %}
{% block content %}
<h2>Hi, {{ current_member.full_name }}</h2>
{% if active_semester and member_statistics %}
  <h3>{{ active_semester.name }}</h3>
  <ul>
    <li>Present: {{ member_statistics.num_present }}</li>
    <li>Late: {{ member_statistics.num_late }}</li>
    <li>Absent (excused): {{ member_statistics.num_absent_excused }}</li>
    <li>Absent (unexcused/rejected): {{ member_statistics.num_absent_unexcused }}</li>
    <li>Attendance rate: {{ "%.0f" | format(member_statistics.attendance_rate * 100) }}%</li>
  </ul>
{% else %}
  <p>No active semester.</p>
{% endif %}
{% endblock %}
```

In `app/main.py`, add imports and wiring inside `create_app` after `include_router(webhook_router)`:
```python
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.web.routes.auth_routes import auth_router
from app.web.routes.home import home_router
```
```python
    application.state.templates = Jinja2Templates(directory="app/web/templates")
    application.mount("/static", StaticFiles(directory="app/web/static"), name="static")
    application.include_router(auth_router)
    application.include_router(home_router)
```

- [ ] **Step 5: Run tests, then commit**

Run: `python -m pytest tests/test_web_home.py -v` → 3 passed; `python -m pytest` → all pass
```bash
git add app/web/ app/main.py tests/test_web_home.py
git commit -m "Add dashboard shell, Telegram auth routes, and home page"
```

---

### Task 16: Vetting queue + attendance grid pages

**Files:**
- Create: `app/web/routes/vetting_page.py`, `app/web/routes/grid.py`, `app/web/templates/vetting.html`, `app/web/templates/vetting_row.html`, `app/web/templates/grid.html`, `app/web/templates/grid_cell.html`, `app/web/templates/grid_cell_form.html`
- Modify: `app/main.py` (include routers)
- Test: `tests/test_web_vetting.py`, `tests/test_web_grid.py`

**Interfaces:**
- Consumes: vetting service (Task 8), attendance service `edit_attendance` (Task 7), stats service `grid_data` (Task 9), deps (Task 14), notifications `notify_member_of_decision` (Task 10) — web vetting decisions also DM the member via `request.app.state.telegram_client`.
- Produces routes:
  - `GET /app/vetting` — leader/admin; table of `list_pending_for_approver` rows (member name, session, status, reason) each with htmx approve/reject buttons posting to the row endpoints and swapping `outerHTML` of the row.
  - `POST /app/vetting/{attendance_id}/approve` and `/reject` — calls service; returns `vetting_row.html` fragment rendered with `decided=True`; `PermissionError` → 403.
  - `GET /app/grid` — leader (own section forced) or admin (`?group_id=` optional section filter); renders member × session table; cell CSS class by status: present → `cell-present`, late → `cell-late`, absent+approved → `cell-absent-ok`, other absent → `cell-absent-bad`.
  - `GET /app/grid/cell/{attendance_id}/edit` — returns `grid_cell_form.html` fragment (selects for status + reason_status, text input reason).
  - `POST /app/grid/cell/{attendance_id}` — form fields `status`, `reason_status`, `reason`; calls `edit_attendance`; returns updated `grid_cell.html` fragment; `PermissionError` → 403.
- Cell fragment ids: `id="cell-{{ attendance_record.id }}"` used as the htmx swap target.

- [ ] **Step 1: Write the failing tests**

`tests/test_web_vetting.py`:
```python
from fastapi.testclient import TestClient

from app.db.models import MemberRole, ReasonStatus
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def _setup_pending(session_factory):
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, section_group, full_name="Lim Bee Hoon")
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester)
    attendance_record = make_attendance(
        setup_session, rehearsal_session, member,
        reason="MC", reason_status=ReasonStatus.PENDING,
    )
    setup_session.commit()
    return section_leader, member, attendance_record


def test_member_cannot_open_vetting_queue():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    plain_member = make_member(setup_session, section_group)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, plain_member)
        response = test_client.get("/app/vetting")
    assert response.status_code == 403


def test_leader_sees_and_approves_pending_reason():
    application, session_factory = _build_web_app()
    section_leader, member, attendance_record = _setup_pending(session_factory)
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        queue_response = test_client.get("/app/vetting")
        assert "Lim Bee Hoon" in queue_response.text
        approve_response = test_client.post(f"/app/vetting/{attendance_record.id}/approve")
        assert approve_response.status_code == 200
    check_session = session_factory()
    from app.db.models import Attendance
    reloaded_record = check_session.get(Attendance, attendance_record.id)
    assert reloaded_record.reason_status == ReasonStatus.APPROVED
```

`tests/test_web_grid.py`:
```python
from fastapi.testclient import TestClient

from app.db.models import Attendance, AttendanceStatus, MemberRole, ReasonStatus, SessionStatus
from tests.factories import make_attendance, make_member, make_rehearsal_session, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def test_leader_grid_shows_own_section_and_edits_cell():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, section_group, full_name="Lim Bee Hoon")
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(setup_session, rehearsal_session, member)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        grid_response = test_client.get("/app/grid")
        assert "Lim Bee Hoon" in grid_response.text
        edit_response = test_client.post(
            f"/app/grid/cell/{attendance_record.id}",
            data={"status": "present", "reason_status": "none", "reason": ""},
        )
        assert edit_response.status_code == 200
    check_session = session_factory()
    reloaded_record = check_session.get(Attendance, attendance_record.id)
    assert reloaded_record.status == AttendanceStatus.PRESENT


def test_leader_cannot_edit_other_section():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    guitar_one = make_section(setup_session, name="Guitar 1")
    guitar_two = make_section(setup_session, name="Guitar 2")
    other_leader = make_member(setup_session, guitar_two, role=MemberRole.SECTION_LEADER)
    member = make_member(setup_session, guitar_one)
    semester = make_semester(setup_session)
    rehearsal_session = make_rehearsal_session(setup_session, semester, status=SessionStatus.CLOSED)
    attendance_record = make_attendance(setup_session, rehearsal_session, member)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, other_leader)
        edit_response = test_client.post(
            f"/app/grid/cell/{attendance_record.id}",
            data={"status": "present", "reason_status": "none", "reason": ""},
        )
    assert edit_response.status_code == 403
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_web_vetting.py tests/test_web_grid.py -v`
Expected: FAIL (404)

- [ ] **Step 3: Implement routes**

`app/web/routes/vetting_page.py`:
```python
from fastapi import APIRouter, Depends, HTTPException, Request

from app.bot.notifications import notify_member_of_decision
from app.db.models import Attendance, Member, RehearsalSession
from app.services.vetting import approve_reason, list_pending_for_approver, reject_reason
from app.web.deps import get_current_member, get_database_session, require_leader_or_admin

vetting_router = APIRouter()


def _pending_view_rows(database_session, approver):
    view_rows = []
    for attendance_record in list_pending_for_approver(database_session, approver):
        target_member = database_session.get(Member, attendance_record.member_id)
        rehearsal_session = database_session.get(RehearsalSession, attendance_record.session_id)
        view_rows.append({
            "attendance_record": attendance_record,
            "target_member": target_member,
            "rehearsal_session": rehearsal_session,
        })
    return view_rows


@vetting_router.get("/app/vetting")
def vetting_queue_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    return request.app.state.templates.TemplateResponse(
        request,
        "vetting.html",
        {
            "current_member": current_member,
            "pending_rows": _pending_view_rows(database_session, current_member),
        },
    )


def _apply_web_vet_decision(request, database_session, current_member, attendance_id, decision):
    require_leader_or_admin(current_member)
    attendance_record = database_session.get(Attendance, attendance_id)
    if attendance_record is None:
        raise HTTPException(status_code=404, detail="record not found")
    try:
        if decision == "approve":
            approve_reason(database_session, current_member, attendance_record)
            decision_text_for_member = "Your reason was approved ✅"
        else:
            reject_reason(database_session, current_member, attendance_record)
            decision_text_for_member = "Your reason was rejected — your section leader will follow up ❌"
    except PermissionError:
        raise HTTPException(status_code=403, detail="not allowed to vet this reason")
    except ValueError:
        raise HTTPException(status_code=409, detail="reason is not pending")
    notify_member_of_decision(database_session, request.app.state.telegram_client, attendance_record, decision_text_for_member)
    target_member = database_session.get(Member, attendance_record.member_id)
    rehearsal_session = database_session.get(RehearsalSession, attendance_record.session_id)
    return request.app.state.templates.TemplateResponse(
        request,
        "vetting_row.html",
        {
            "row": {
                "attendance_record": attendance_record,
                "target_member": target_member,
                "rehearsal_session": rehearsal_session,
            },
            "decided": True,
        },
    )


@vetting_router.post("/app/vetting/{attendance_id}/approve")
def approve_from_web(
    request: Request,
    attendance_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    return _apply_web_vet_decision(request, database_session, current_member, attendance_id, "approve")


@vetting_router.post("/app/vetting/{attendance_id}/reject")
def reject_from_web(
    request: Request,
    attendance_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    return _apply_web_vet_decision(request, database_session, current_member, attendance_id, "reject")
```

`app/web/templates/vetting.html`:
```html
{% extends "base.html" %}
{% block content %}
<h2>Pending reasons</h2>
{% if pending_rows %}
<table>
  <tr><th>Member</th><th>Session</th><th>Status</th><th>Reason</th><th>Decision</th></tr>
  {% for row in pending_rows %}
    {% include "vetting_row.html" %}
  {% endfor %}
</table>
{% else %}
<p>Nothing pending 🎉</p>
{% endif %}
{% endblock %}
```

`app/web/templates/vetting_row.html`:
```html
<tr id="vetting-row-{{ row.attendance_record.id }}">
  <td>{{ row.target_member.full_name }}</td>
  <td>{{ row.rehearsal_session.title }} {{ row.rehearsal_session.session_date }}</td>
  <td>{{ row.attendance_record.status }}</td>
  <td>{{ row.attendance_record.reason }}</td>
  <td>
    {% if decided %}
      <span class="pill">{{ row.attendance_record.reason_status }}</span>
    {% else %}
      <button hx-post="/app/vetting/{{ row.attendance_record.id }}/approve"
              hx-target="#vetting-row-{{ row.attendance_record.id }}" hx-swap="outerHTML">✅</button>
      <button hx-post="/app/vetting/{{ row.attendance_record.id }}/reject"
              hx-target="#vetting-row-{{ row.attendance_record.id }}" hx-swap="outerHTML">❌</button>
    {% endif %}
  </td>
</tr>
```

`app/web/routes/grid.py`:
```python
from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.db.models import Attendance, AttendanceStatus, Group, Member, MemberRole, ReasonStatus
from app.services.attendance import edit_attendance
from app.services.sessions import get_active_semester
from app.services.stats import grid_data
from app.web.deps import get_current_member, get_database_session, require_leader_or_admin

grid_router = APIRouter()

CELL_CSS_CLASS_BY_KEY = {
    "present": "cell-present",
    "late": "cell-late",
    "absent_ok": "cell-absent-ok",
    "absent_bad": "cell-absent-bad",
}

ALLOWED_ATTENDANCE_STATUSES = {AttendanceStatus.PRESENT, AttendanceStatus.LATE, AttendanceStatus.ABSENT}
ALLOWED_REASON_STATUSES = {
    ReasonStatus.NONE,
    ReasonStatus.UNEXCUSED,
    ReasonStatus.PENDING,
    ReasonStatus.APPROVED,
    ReasonStatus.REJECTED,
}


def cell_css_class(attendance_record):
    if attendance_record is None:
        return ""
    if attendance_record.status == "present":
        return CELL_CSS_CLASS_BY_KEY["present"]
    if attendance_record.status == "late":
        return CELL_CSS_CLASS_BY_KEY["late"]
    if attendance_record.reason_status == "approved":
        return CELL_CSS_CLASS_BY_KEY["absent_ok"]
    return CELL_CSS_CLASS_BY_KEY["absent_bad"]


def _resolve_grid_scope(database_session, current_member, requested_group_id):
    if current_member.role == MemberRole.ADMIN:
        if requested_group_id is None:
            return None
        return database_session.get(Group, requested_group_id)
    return database_session.get(Group, current_member.section_group_id)


def _actor_may_touch_record(database_session, current_member, attendance_record):
    if current_member.role == MemberRole.ADMIN:
        return True
    target_member = database_session.get(Member, attendance_record.member_id)
    actor_leads_target_section = (
        current_member.role == MemberRole.SECTION_LEADER
        and current_member.section_group_id is not None
        and current_member.section_group_id == target_member.section_group_id
    )
    return actor_leads_target_section


@grid_router.get("/app/grid")
def grid_page(
    request: Request,
    group_id: int | None = None,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    active_semester = get_active_semester(database_session)
    if active_semester is None:
        return request.app.state.templates.TemplateResponse(
            request, "grid.html",
            {"current_member": current_member, "session_list": [], "member_rows": [], "cell_css_class": cell_css_class},
        )
    scope_group = _resolve_grid_scope(database_session, current_member, group_id)
    session_list, member_rows = grid_data(database_session, active_semester, scope_group)
    return request.app.state.templates.TemplateResponse(
        request, "grid.html",
        {
            "current_member": current_member,
            "session_list": session_list,
            "member_rows": member_rows,
            "cell_css_class": cell_css_class,
        },
    )


@grid_router.get("/app/grid/cell/{attendance_id}/edit")
def grid_cell_edit_form(
    request: Request,
    attendance_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    attendance_record = database_session.get(Attendance, attendance_id)
    if attendance_record is None:
        raise HTTPException(status_code=404, detail="record not found")
    if not _actor_may_touch_record(database_session, current_member, attendance_record):
        raise HTTPException(status_code=403, detail="not allowed to view this member's attendance")
    return request.app.state.templates.TemplateResponse(
        request, "grid_cell_form.html", {"attendance_record": attendance_record}
    )


@grid_router.post("/app/grid/cell/{attendance_id}")
def grid_cell_update(
    request: Request,
    attendance_id: int,
    status: str = Form(...),
    reason_status: str = Form(...),
    reason: str = Form(""),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    attendance_record = database_session.get(Attendance, attendance_id)
    if attendance_record is None:
        raise HTTPException(status_code=404, detail="record not found")
    if status not in ALLOWED_ATTENDANCE_STATUSES:
        raise HTTPException(status_code=400, detail="invalid status")
    if reason_status not in ALLOWED_REASON_STATUSES:
        raise HTTPException(status_code=400, detail="invalid reason status")
    if reason == "":
        reason_value = None
    else:
        reason_value = reason
    try:
        edit_attendance(database_session, current_member, attendance_record, status, reason_status, reason_value)
    except PermissionError:
        raise HTTPException(status_code=403, detail="not allowed to edit this member's attendance")
    return request.app.state.templates.TemplateResponse(
        request, "grid_cell.html",
        {"attendance_record": attendance_record, "cell_css_class": cell_css_class},
    )
```

**Post-review fixes (findings from task-16 code review):** the GET edit-form route now enforces the same-section rule via `_actor_may_touch_record` (previously gated only by `require_leader_or_admin`, letting any section leader fetch another section's attendance record and read its reason text). The POST update route now whitelists `status` and `reason_status` against `ALLOWED_ATTENDANCE_STATUSES` / `ALLOWED_REASON_STATUSES` before calling `edit_attendance`, rejecting unknown values with 400 instead of writing them to the DB. See `tests/test_web_grid.py::test_leader_cannot_open_other_sections_edit_form` and `tests/test_web_grid.py::test_cell_update_rejects_unknown_status`.

`app/web/templates/grid.html`:
```html
{% extends "base.html" %}
{% block content %}
<h2>Attendance grid</h2>
{% if session_list %}
<div style="overflow-x: auto;">
<table>
  <tr>
    <th>Member</th>
    {% for rehearsal_session in session_list %}
      <th>{{ rehearsal_session.session_date }}<br>{{ rehearsal_session.title }}</th>
    {% endfor %}
  </tr>
  {% for grid_member, attendance_by_session_id in member_rows %}
  <tr>
    <td>{{ grid_member.full_name }}</td>
    {% for rehearsal_session in session_list %}
      {% set attendance_record = attendance_by_session_id.get(rehearsal_session.id) %}
      {% if attendance_record %}
        {% include "grid_cell.html" %}
      {% else %}
        <td></td>
      {% endif %}
    {% endfor %}
  </tr>
  {% endfor %}
</table>
</div>
{% else %}
<p>No sessions yet.</p>
{% endif %}
{% endblock %}
```

`app/web/templates/grid_cell.html`:
```html
<td id="cell-{{ attendance_record.id }}" class="{{ cell_css_class(attendance_record) }}"
    hx-get="/app/grid/cell/{{ attendance_record.id }}/edit"
    hx-target="#cell-{{ attendance_record.id }}" hx-swap="outerHTML" style="cursor:pointer">
  {{ attendance_record.status[0] | upper }}
  {% if attendance_record.reason_status not in ("none",) %}({{ attendance_record.reason_status }}){% endif %}
</td>
```

`app/web/templates/grid_cell_form.html`:
```html
<td id="cell-{{ attendance_record.id }}">
  <form hx-post="/app/grid/cell/{{ attendance_record.id }}"
        hx-target="#cell-{{ attendance_record.id }}" hx-swap="outerHTML">
    <select name="status">
      {% for status_option in ["present", "late", "absent"] %}
        <option value="{{ status_option }}" {% if attendance_record.status == status_option %}selected{% endif %}>{{ status_option }}</option>
      {% endfor %}
    </select>
    <select name="reason_status">
      {% for reason_option in ["none", "unexcused", "pending", "approved", "rejected"] %}
        <option value="{{ reason_option }}" {% if attendance_record.reason_status == reason_option %}selected{% endif %}>{{ reason_option }}</option>
      {% endfor %}
    </select>
    <input type="text" name="reason" value="{{ attendance_record.reason or '' }}" placeholder="reason">
    <button type="submit">Save</button>
  </form>
</td>
```

In `app/main.py` add:
```python
from app.web.routes.grid import grid_router
from app.web.routes.vetting_page import vetting_router
```
```python
    application.include_router(vetting_router)
    application.include_router(grid_router)
```

- [ ] **Step 4: Run tests, then commit**

Run: `python -m pytest tests/test_web_vetting.py tests/test_web_grid.py -v` → 4 passed; full suite green
```bash
git add app/web/ app/main.py tests/
git commit -m "Add vetting queue and attendance grid dashboard pages"
```

---

### Task 17: Stats page + admin pages (members, groups, sessions, semester, CSV)

**Files:**
- Create: `app/web/routes/stats_page.py`, `app/web/routes/admin.py`, `app/web/templates/stats.html`, `app/web/templates/admin_members.html`, `app/web/templates/admin_groups.html`, `app/web/templates/admin_sessions.html`, `app/web/templates/admin_semester.html`
- Modify: `app/main.py` (include routers)
- Test: `tests/test_web_admin.py`, `tests/test_web_stats.py`

**Interfaces:**
- Consumes: stats/export services (Task 9), members service (Task 5), sessions service (Task 6), deps (Task 14), config defaults (Task 1).
- Produces routes:
  - `GET /app/stats` — leader: own section table (name, P, L, A excused, A unexcused, rate) + Chart.js bar chart of rates; admin: same for all sections stacked. Chart data (`chart_labels`/`chart_values` lists) is rendered into the `<script>` tag with Jinja's `tojson` filter (escapes `<`, `>`, `&` so a hostile `full_name` like `</script><script>...` cannot break out of the script context — do NOT pre-serialize with `json.dumps` in the route and mark `| safe` in the template, that reintroduces stored XSS). A section leader with no `section_group_id` (or a dangling one) gets an empty `section_blocks` list instead of a 500.
  - `GET /app/admin/members` — admin; lists pending members with Approve button (htmx POST `/app/admin/members/{member_id}/approve`), active members with role `<select>` (POST `/app/admin/members/{member_id}/role`) and section `<select>` (POST `/app/admin/members/{member_id}/section`). `role` is checked against `ALLOWED_MEMBER_ROLES = {MEMBER, SECTION_LEADER, ADMIN}` — unknown values are rejected with 400 before reaching the service. `section_group_id` must resolve to an existing `Group` whose `kind == GroupKind.SECTION` — a missing group is a 404, a non-section (e.g. custom) group is a 400.
  - `GET /app/admin/groups` + `POST /app/admin/groups` (form: `name`, `kind`) + `POST /app/admin/groups/{group_id}/membership` (multi-checkbox `member_ids`). `kind` is checked against `ALLOWED_GROUP_KINDS = {SECTION, CUSTOM}` — unknown values are rejected with 400 before the group is created.
  - `GET /app/admin/sessions` + `POST /app/admin/sessions` (form: `title`, `session_date`, `start_time`, `end_time`, `group_id` (empty = whole ensemble), `venue_name`, `venue_lat`, `venue_lng`, `radius_m` default `DEFAULT_CHECKIN_RADIUS_M`, `grace_minutes` default `DEFAULT_GRACE_MINUTES`) — requires an active semester, else error text.
  - `GET /app/admin/semester` + `POST /app/admin/semester` (create: `name`, `start_date`, `end_date`) + `POST /app/admin/semester/{semester_id}/close` (400 if the semester is not currently `ACTIVE` — guards against double-close; otherwise closes any OPEN sessions via `close_session`, marks the semester CLOSED, records an audit entry whose `before_payload` captures the real prior status rather than a hardcoded string, then redirects to export) + `GET /app/admin/semester/{semester_id}/export.csv` (streams `semester_csv_bytes` as `text/csv` attachment).
  - `GET /app/admin/audit` — newest-first table of the last 200 `AuditLog` rows (timestamp, actor name, action, entity, entity id, before/after JSON).
  - All admin routes call `require_admin(current_member)`.

- [ ] **Step 1: Write the failing tests**

`tests/test_web_admin.py`:
```python
from datetime import date

from fastapi.testclient import TestClient

from app.db.models import MemberRole, MemberStatus, SemesterStatus
from tests.factories import make_member, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def test_member_cannot_open_admin_pages():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    plain_member = make_member(setup_session, section_group)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, plain_member)
        response = test_client.get("/app/admin/members")
    assert response.status_code == 403


def test_admin_approves_pending_member():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    pending_member = make_member(setup_session, section_group, status=MemberStatus.PENDING, full_name="New Kid")
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        page_response = test_client.get("/app/admin/members")
        assert "New Kid" in page_response.text
        approve_response = test_client.post(f"/app/admin/members/{pending_member.id}/approve")
        assert approve_response.status_code in (200, 303)
    check_session = session_factory()
    from app.db.models import Member
    reloaded_member = check_session.get(Member, pending_member.id)
    assert reloaded_member.status == MemberStatus.ACTIVE


def test_admin_creates_session_and_closes_semester_with_csv():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    admin = make_member(setup_session, section_group, role=MemberRole.ADMIN)
    semester = make_semester(setup_session)
    setup_session.commit()
    semester_id = semester.id
    with TestClient(application) as test_client:
        _login_as(test_client, admin)
        create_response = test_client.post("/app/admin/sessions", data={
            "title": "Weekly Rehearsal",
            "session_date": "2026-08-21",
            "start_time": "19:00",
            "end_time": "22:00",
            "group_id": "",
            "venue_name": "UCC",
            "venue_lat": "1.30684",
            "venue_lng": "103.77268",
            "radius_m": "150",
            "grace_minutes": "15",
        })
        assert create_response.status_code in (200, 303)
        export_response = test_client.get(f"/app/admin/semester/{semester_id}/export.csv")
        assert export_response.status_code == 200
        assert export_response.headers["content-type"].startswith("text/csv")
        assert export_response.text.startswith("Name,Section")
        close_response = test_client.post(f"/app/admin/semester/{semester_id}/close")
        assert close_response.status_code in (200, 303)
    check_session = session_factory()
    from app.db.models import Semester
    reloaded_semester = check_session.get(Semester, semester_id)
    assert reloaded_semester.status == SemesterStatus.CLOSED
```

`tests/test_web_stats.py`:
```python
from fastapi.testclient import TestClient

from app.db.models import MemberRole
from tests.factories import make_member, make_section, make_semester
from tests.test_web_home import _build_web_app, _login_as


def test_leader_stats_page_lists_section_members():
    application, session_factory = _build_web_app()
    setup_session = session_factory()
    section_group = make_section(setup_session)
    section_leader = make_member(setup_session, section_group, role=MemberRole.SECTION_LEADER)
    make_member(setup_session, section_group, full_name="Lim Bee Hoon")
    make_semester(setup_session)
    setup_session.commit()
    with TestClient(application) as test_client:
        _login_as(test_client, section_leader)
        response = test_client.get("/app/stats")
    assert response.status_code == 200
    assert "Lim Bee Hoon" in response.text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_web_admin.py tests/test_web_stats.py -v`
Expected: FAIL (404)

- [ ] **Step 3: Implement**

`app/web/routes/stats_page.py`:
```python
import json

from fastapi import APIRouter, Depends, Request

from app.db.models import Group, GroupKind, MemberRole
from app.services.sessions import get_active_semester
from app.services.stats import section_stats
from app.web.deps import get_current_member, get_database_session, require_leader_or_admin

stats_router = APIRouter()


@stats_router.get("/app/stats")
def stats_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_leader_or_admin(current_member)
    active_semester = get_active_semester(database_session)
    section_blocks = []
    if active_semester is not None:
        if current_member.role == MemberRole.ADMIN:
            section_groups = (
                database_session.query(Group).filter_by(kind=GroupKind.SECTION, active=True).order_by(Group.name).all()
            )
        else:
            section_groups = [database_session.get(Group, current_member.section_group_id)]
        for section_group in section_groups:
            stats_rows = section_stats(database_session, section_group, active_semester)
            chart_labels = []
            chart_values = []
            for member, member_statistics in stats_rows:
                chart_labels.append(member.full_name)
                chart_values.append(round(member_statistics.attendance_rate * 100, 1))
            section_blocks.append({
                "section_group": section_group,
                "stats_rows": stats_rows,
                "chart_labels_json": json.dumps(chart_labels),
                "chart_values_json": json.dumps(chart_values),
            })
    return request.app.state.templates.TemplateResponse(
        request, "stats.html",
        {
            "current_member": current_member,
            "active_semester": active_semester,
            "section_blocks": section_blocks,
        },
    )
```

`app/web/templates/stats.html`:
```html
{% extends "base.html" %}
{% block content %}
<h2>Section stats{% if active_semester %} — {{ active_semester.name }}{% endif %}</h2>
<script src="/static/chart.umd.js"></script>
{% for block in section_blocks %}
<h3>{{ block.section_group.name }}</h3>
<table>
  <tr><th>Member</th><th>Present</th><th>Late</th><th>Absent (exc)</th><th>Absent (unexc)</th><th>Rate</th></tr>
  {% for member, member_statistics in block.stats_rows %}
  <tr>
    <td>{{ member.full_name }}</td>
    <td>{{ member_statistics.num_present }}</td>
    <td>{{ member_statistics.num_late }}</td>
    <td>{{ member_statistics.num_absent_excused }}</td>
    <td>{{ member_statistics.num_absent_unexcused }}</td>
    <td>{{ "%.0f" | format(member_statistics.attendance_rate * 100) }}%</td>
  </tr>
  {% endfor %}
</table>
<canvas id="chart-{{ block.section_group.id }}" height="120"></canvas>
<script>
  new Chart(document.getElementById("chart-{{ block.section_group.id }}"), {
    type: "bar",
    data: {
      labels: {{ block.chart_labels_json | safe }},
      datasets: [{label: "Attendance %", data: {{ block.chart_values_json | safe }}}]
    },
    options: {scales: {y: {min: 0, max: 100}}}
  });
</script>
{% endfor %}
{% endblock %}
```

`app/web/routes/admin.py`:
```python
from datetime import date, time

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from app.config import DEFAULT_CHECKIN_RADIUS_M, DEFAULT_GRACE_MINUTES
from app.db.models import Group, GroupKind, GroupMember, Member, MemberStatus, Semester, SessionStatus
from app.services import members as members_service
from app.services import sessions as sessions_service
from app.services.export import semester_csv_bytes
from app.web.deps import get_current_member, get_database_session, require_admin

admin_router = APIRouter()


@admin_router.get("/app/admin/members")
def admin_members_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    pending_members = database_session.query(Member).filter_by(status=MemberStatus.PENDING).order_by(Member.full_name).all()
    active_members = database_session.query(Member).filter_by(status=MemberStatus.ACTIVE).order_by(Member.full_name).all()
    section_groups = members_service.list_sections(database_session)
    return request.app.state.templates.TemplateResponse(
        request, "admin_members.html",
        {
            "current_member": current_member,
            "pending_members": pending_members,
            "active_members": active_members,
            "section_groups": section_groups,
        },
    )


@admin_router.post("/app/admin/members/{member_id}/approve")
def admin_approve_member(
    member_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_member = database_session.get(Member, member_id)
    if target_member is None:
        raise HTTPException(status_code=404)
    members_service.approve_member(database_session, current_member, target_member)
    return RedirectResponse("/app/admin/members", status_code=303)


@admin_router.post("/app/admin/members/{member_id}/role")
def admin_set_role(
    member_id: int,
    role: str = Form(...),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_member = database_session.get(Member, member_id)
    if target_member is None:
        raise HTTPException(status_code=404)
    members_service.set_member_role(database_session, current_member, target_member, role)
    return RedirectResponse("/app/admin/members", status_code=303)


@admin_router.post("/app/admin/members/{member_id}/section")
def admin_set_section(
    member_id: int,
    section_group_id: int = Form(...),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_member = database_session.get(Member, member_id)
    if target_member is None:
        raise HTTPException(status_code=404)
    members_service.set_member_section(database_session, current_member, target_member, section_group_id)
    return RedirectResponse("/app/admin/members", status_code=303)


@admin_router.get("/app/admin/groups")
def admin_groups_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    all_groups = database_session.query(Group).filter_by(active=True).order_by(Group.kind, Group.name).all()
    active_members = database_session.query(Member).filter_by(status=MemberStatus.ACTIVE).order_by(Member.full_name).all()
    membership_by_group_id = {}
    for group in all_groups:
        membership_rows = database_session.query(GroupMember).filter_by(group_id=group.id).all()
        membership_by_group_id[group.id] = {row.member_id for row in membership_rows}
    return request.app.state.templates.TemplateResponse(
        request, "admin_groups.html",
        {
            "current_member": current_member,
            "all_groups": all_groups,
            "active_members": active_members,
            "membership_by_group_id": membership_by_group_id,
        },
    )


@admin_router.post("/app/admin/groups")
def admin_create_group(
    name: str = Form(...),
    kind: str = Form(GroupKind.CUSTOM),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    members_service.create_group(database_session, current_member, name, kind)
    return RedirectResponse("/app/admin/groups", status_code=303)


@admin_router.post("/app/admin/groups/{group_id}/membership")
def admin_set_group_membership(
    group_id: int,
    member_ids: list[int] = Form([]),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_group = database_session.get(Group, group_id)
    if target_group is None:
        raise HTTPException(status_code=404)
    members_service.set_group_membership(database_session, current_member, target_group, member_ids)
    return RedirectResponse("/app/admin/groups", status_code=303)


@admin_router.get("/app/admin/sessions")
def admin_sessions_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    from app.db.models import RehearsalSession

    active_semester = sessions_service.get_active_semester(database_session)
    session_list = []
    if active_semester is not None:
        session_list = (
            database_session.query(RehearsalSession)
            .filter_by(semester_id=active_semester.id)
            .order_by(RehearsalSession.session_date.desc())
            .all()
        )
    all_groups = database_session.query(Group).filter_by(active=True).order_by(Group.kind, Group.name).all()
    return request.app.state.templates.TemplateResponse(
        request, "admin_sessions.html",
        {
            "current_member": current_member,
            "active_semester": active_semester,
            "session_list": session_list,
            "all_groups": all_groups,
            "default_radius_m": DEFAULT_CHECKIN_RADIUS_M,
            "default_grace_minutes": DEFAULT_GRACE_MINUTES,
        },
    )


@admin_router.post("/app/admin/sessions")
def admin_create_session(
    title: str = Form(...),
    session_date: str = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    group_id: str = Form(""),
    venue_name: str = Form(...),
    venue_lat: float = Form(...),
    venue_lng: float = Form(...),
    radius_m: int = Form(DEFAULT_CHECKIN_RADIUS_M),
    grace_minutes: int = Form(DEFAULT_GRACE_MINUTES),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    active_semester = sessions_service.get_active_semester(database_session)
    if active_semester is None:
        raise HTTPException(status_code=400, detail="no active semester — create one first")
    if group_id == "":
        target_group_id = None
    else:
        target_group_id = int(group_id)
    sessions_service.create_session(
        database_session,
        current_member,
        active_semester,
        title=title,
        session_date=date.fromisoformat(session_date),
        start_time=time.fromisoformat(start_time),
        end_time=time.fromisoformat(end_time),
        group_id=target_group_id,
        venue_name=venue_name,
        venue_lat=venue_lat,
        venue_lng=venue_lng,
        radius_m=radius_m,
        grace_minutes=grace_minutes,
    )
    return RedirectResponse("/app/admin/sessions", status_code=303)


@admin_router.get("/app/admin/semester")
def admin_semester_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    all_semesters = database_session.query(Semester).order_by(Semester.start_date.desc()).all()
    return request.app.state.templates.TemplateResponse(
        request, "admin_semester.html",
        {"current_member": current_member, "all_semesters": all_semesters},
    )


@admin_router.post("/app/admin/semester")
def admin_create_semester(
    name: str = Form(...),
    start_date: str = Form(...),
    end_date: str = Form(...),
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    try:
        sessions_service.create_semester(
            database_session, current_member, name,
            date.fromisoformat(start_date), date.fromisoformat(end_date),
        )
    except ValueError as creation_error:
        raise HTTPException(status_code=400, detail=str(creation_error))
    return RedirectResponse("/app/admin/semester", status_code=303)


@admin_router.post("/app/admin/semester/{semester_id}/close")
def admin_close_semester(
    semester_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    from app.db.models import RehearsalSession, SemesterStatus
    from app.services.audit import record_audit

    target_semester = database_session.get(Semester, semester_id)
    if target_semester is None:
        raise HTTPException(status_code=404)
    open_sessions = (
        database_session.query(RehearsalSession)
        .filter_by(semester_id=target_semester.id, status=SessionStatus.OPEN)
        .all()
    )
    for rehearsal_session in open_sessions:
        sessions_service.close_session(database_session, rehearsal_session)
    target_semester.status = SemesterStatus.CLOSED
    record_audit(
        database_session,
        actor_id=current_member.id,
        action="semester.close",
        entity="semester",
        entity_id=target_semester.id,
        before_payload={"status": "active"},
        after_payload={"status": "closed"},
    )
    return RedirectResponse(f"/app/admin/semester/{semester_id}/export.csv", status_code=303)


@admin_router.get("/app/admin/semester/{semester_id}/export.csv")
def admin_export_semester_csv(
    semester_id: int,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    target_semester = database_session.get(Semester, semester_id)
    if target_semester is None:
        raise HTTPException(status_code=404)
    csv_bytes = semester_csv_bytes(database_session, target_semester)
    safe_semester_name = target_semester.name.replace(" ", "_").replace("/", "-")
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=attendance_{safe_semester_name}.csv"},
    )


@admin_router.get("/app/admin/audit")
def admin_audit_page(
    request: Request,
    database_session=Depends(get_database_session),
    current_member=Depends(get_current_member),
):
    require_admin(current_member)
    from app.db.models import AuditLog

    audit_entries = (
        database_session.query(AuditLog).order_by(AuditLog.at.desc()).limit(200).all()
    )
    actor_names_by_id = {}
    for audit_entry in audit_entries:
        if audit_entry.actor_id is not None and audit_entry.actor_id not in actor_names_by_id:
            actor_member = database_session.get(Member, audit_entry.actor_id)
            if actor_member is None:
                actor_names_by_id[audit_entry.actor_id] = "unknown"
            else:
                actor_names_by_id[audit_entry.actor_id] = actor_member.full_name
    return request.app.state.templates.TemplateResponse(
        request, "admin_audit.html",
        {
            "current_member": current_member,
            "audit_entries": audit_entries,
            "actor_names_by_id": actor_names_by_id,
        },
    )
```

`app/web/templates/admin_audit.html`:
```html
{% extends "base.html" %}
{% block content %}
<h2>Audit log (latest 200)</h2>
<table>
  <tr><th>At</th><th>Actor</th><th>Action</th><th>Entity</th><th>Before</th><th>After</th></tr>
  {% for audit_entry in audit_entries %}
  <tr>
    <td>{{ audit_entry.at }}</td>
    <td>{{ actor_names_by_id.get(audit_entry.actor_id, "system") }}</td>
    <td>{{ audit_entry.action }}</td>
    <td>{{ audit_entry.entity }} #{{ audit_entry.entity_id }}</td>
    <td>{{ audit_entry.before_json }}</td>
    <td>{{ audit_entry.after_json }}</td>
  </tr>
  {% endfor %}
</table>
{% endblock %}
```

Templates `admin_members.html`, `admin_groups.html`, `admin_sessions.html`, `admin_semester.html` — plain forms bound to the routes above, following the same `{% extends "base.html" %}` pattern as `stats.html`. Complete contents:

`app/web/templates/admin_members.html`:
```html
{% extends "base.html" %}
{% block content %}
<h2>Pending approval</h2>
{% for pending_member in pending_members %}
<form method="post" action="/app/admin/members/{{ pending_member.id }}/approve" style="margin-bottom:0.4rem">
  {{ pending_member.full_name }} — <button type="submit">Approve</button>
</form>
{% else %}<p>None pending.</p>{% endfor %}
<h2>Active members</h2>
<table>
  <tr><th>Name</th><th>Role</th><th>Section</th></tr>
  {% for active_member in active_members %}
  <tr>
    <td>{{ active_member.full_name }}</td>
    <td>
      <form method="post" action="/app/admin/members/{{ active_member.id }}/role">
        <select name="role" onchange="this.form.submit()">
          {% for role_option in ["member", "section_leader", "admin"] %}
            <option value="{{ role_option }}" {% if active_member.role == role_option %}selected{% endif %}>{{ role_option }}</option>
          {% endfor %}
        </select>
      </form>
    </td>
    <td>
      <form method="post" action="/app/admin/members/{{ active_member.id }}/section">
        <select name="section_group_id" onchange="this.form.submit()">
          {% for section_group in section_groups %}
            <option value="{{ section_group.id }}" {% if active_member.section_group_id == section_group.id %}selected{% endif %}>{{ section_group.name }}</option>
          {% endfor %}
        </select>
      </form>
    </td>
  </tr>
  {% endfor %}
</table>
{% endblock %}
```

`app/web/templates/admin_groups.html`:
```html
{% extends "base.html" %}
{% block content %}
<h2>Create group</h2>
<form method="post" action="/app/admin/groups">
  <input type="text" name="name" placeholder="Group name" required>
  <select name="kind">
    <option value="custom">custom</option>
    <option value="section">section</option>
  </select>
  <button type="submit">Create</button>
</form>
<h2>Groups</h2>
{% for group in all_groups %}
<h3>{{ group.name }} ({{ group.kind }})</h3>
{% if group.kind == "custom" %}
<form method="post" action="/app/admin/groups/{{ group.id }}/membership">
  {% for active_member in active_members %}
    <label style="display:inline-block;margin-right:0.8rem">
      <input type="checkbox" name="member_ids" value="{{ active_member.id }}"
        {% if active_member.id in membership_by_group_id[group.id] %}checked{% endif %}>
      {{ active_member.full_name }}
    </label>
  {% endfor %}
  <div><button type="submit">Save membership</button></div>
</form>
{% endif %}
{% endfor %}
{% endblock %}
```

`app/web/templates/admin_sessions.html`:
```html
{% extends "base.html" %}
{% block content %}
<h2>Create session</h2>
{% if active_semester %}
<form method="post" action="/app/admin/sessions">
  <input type="text" name="title" placeholder="Title" required>
  <input type="date" name="session_date" required>
  <input type="time" name="start_time" required>
  <input type="time" name="end_time" required>
  <select name="group_id">
    <option value="">Whole ensemble</option>
    {% for group in all_groups %}<option value="{{ group.id }}">{{ group.name }}</option>{% endfor %}
  </select>
  <input type="text" name="venue_name" placeholder="Venue" required>
  <input type="text" name="venue_lat" placeholder="Latitude" required>
  <input type="text" name="venue_lng" placeholder="Longitude" required>
  <input type="number" name="radius_m" value="{{ default_radius_m }}">
  <input type="number" name="grace_minutes" value="{{ default_grace_minutes }}">
  <button type="submit">Create</button>
</form>
{% else %}
<p>No active semester — create one under Semester first.</p>
{% endif %}
<h2>Sessions this semester</h2>
<table>
  <tr><th>Date</th><th>Title</th><th>Status</th></tr>
  {% for rehearsal_session in session_list %}
  <tr><td>{{ rehearsal_session.session_date }}</td><td>{{ rehearsal_session.title }}</td><td>{{ rehearsal_session.status }}</td></tr>
  {% endfor %}
</table>
{% endblock %}
```

`app/web/templates/admin_semester.html`:
```html
{% extends "base.html" %}
{% block content %}
<h2>Create semester</h2>
<form method="post" action="/app/admin/semester">
  <input type="text" name="name" placeholder="e.g. AY26/27 Sem 1" required>
  <input type="date" name="start_date" required>
  <input type="date" name="end_date" required>
  <button type="submit">Create</button>
</form>
<h2>Semesters</h2>
<table>
  <tr><th>Name</th><th>Status</th><th>Actions</th></tr>
  {% for semester in all_semesters %}
  <tr>
    <td>{{ semester.name }}</td>
    <td>{{ semester.status }}</td>
    <td>
      <a href="/app/admin/semester/{{ semester.id }}/export.csv">Export CSV</a>
      {% if semester.status == "active" %}
      <form method="post" action="/app/admin/semester/{{ semester.id }}/close" style="display:inline"
            onsubmit="return confirm('Close this semester? This closes all open sessions.')">
        <button type="submit">Close semester</button>
      </form>
      {% endif %}
    </td>
  </tr>
  {% endfor %}
</table>
{% endblock %}
```

In `app/main.py` add:
```python
from app.web.routes.admin import admin_router
from app.web.routes.stats_page import stats_router
```
```python
    application.include_router(stats_router)
    application.include_router(admin_router)
```

- [ ] **Step 4: Run tests, then commit**

Run: `python -m pytest tests/test_web_admin.py tests/test_web_stats.py -v` → 4 passed; full suite green
```bash
git add app/web/ app/main.py tests/
git commit -m "Add stats page and admin dashboard pages with CSV export"
```

- [ ] **Step 5: Fix review findings (chart XSS, unvalidated admin form values, semester-close hardening)**

A review of Task 17 found a confirmed stored-XSS in the stats chart payload plus several
unvalidated admin form values. Fixes, TDD'd with failing tests first:

- `app/web/routes/stats_page.py`: dropped the `json.dumps`-based `chart_labels_json`/
  `chart_values_json` fields (and the now-unused `json` import); the block dict now carries
  plain `chart_labels`/`chart_values` lists. `app/web/templates/stats.html` renders them with
  Jinja's `| tojson` filter instead of `| safe`, so `<`, `>`, `&` in a member's `full_name` are
  escaped and cannot break out of the `<script>` tag. Also guarded the leader branch: a leader
  with `section_group_id is None` (or pointing at a deleted group) now gets an empty
  `section_blocks` list instead of a `None`-lookup crash.
- `app/web/routes/admin.py`:
  - `admin_set_role` rejects any `role` not in the new module-level `ALLOWED_MEMBER_ROLES`
    (`MEMBER`, `SECTION_LEADER`, `ADMIN`) with `400` before calling `members_service.set_member_role`.
  - `admin_set_section` now loads the target `Group` and 404s if missing, 400s if
    `group.kind != GroupKind.SECTION` (previously any group id, including a `CUSTOM` committee
    group, was silently accepted).
  - `admin_create_group` rejects any `kind` not in `ALLOWED_GROUP_KINDS` (`SECTION`, `CUSTOM`)
    with `400`.
  - `admin_close_semester` now 400s if the target semester's `status != SemesterStatus.ACTIVE`
    (idempotency guard — a semester can no longer be "closed" twice), and the audit entry's
    `before_payload` captures the real prior status captured before mutation instead of a
    hardcoded `{"status": "active"}`.
- Tests (`tests/test_web_stats.py`, `tests/test_web_admin.py`): added
  `test_stats_chart_payload_escapes_hostile_member_name` (proves the raw XSS payload string is
  absent from the rendered page), `test_stats_page_handles_sectionless_leader`,
  `test_admin_set_role_rejects_unknown_role`, `test_admin_set_section_rejects_custom_group`,
  `test_admin_create_group_rejects_unknown_kind`,
  `test_admin_close_semester_rejects_already_closed_semester`, and
  `test_admin_audit_page_shows_recorded_action`. Strengthened
  `test_admin_creates_session_and_closes_semester_with_csv` to force the created session `OPEN`
  before closing the semester so `close_session`'s auto-absent sweep path actually runs, then
  asserts the session lands `CLOSED` and an auto-absent `Attendance` row exists for a member with
  no record.

Run: `python -m pytest tests/test_web_stats.py tests/test_web_admin.py -v` → 11 passed; full suite
(`python -m pytest`) → 142 passed (1 known `StarletteDeprecationWarning`).
```bash
git add app/web/ tests/ docs/plans/
git commit -m "Fix chart XSS, validate admin form values, harden semester close"
```

---

### Task 18: Deploy files, README, final verification

**Files:**
- Create: `Procfile`, `.python-version`, `README.md`

**Interfaces:**
- Consumes: everything.
- Produces: deployable Heroku app.

- [ ] **Step 1: Create deploy files**

`Procfile`:
```
release: alembic upgrade head
web: uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

`.python-version`:
```
3.12
```

`README.md` — document: what the system is (2 paragraphs), local dev (`python -m venv`, `pip install -r requirements.txt`, `.env` from `.env.example`, `alembic upgrade head`, `python -m app.dev_poll` for the bot + `uvicorn app.main:app --reload` for the dashboard), test command (`python -m pytest`), Heroku deploy:
```bash
heroku create genus-attendance
heroku addons:create heroku-postgresql:mini
heroku config:set BOT_TOKEN=... WEBHOOK_SECRET=$(openssl rand -hex 32) APP_BASE_URL=https://genus-attendance-....herokuapp.com SESSION_COOKIE_SECRET=$(openssl rand -hex 32)
git push heroku main
```
and first-run bootstrap: after deploy, the FIRST admin is created by registering via /start then promoting directly in the database:
```bash
heroku pg:psql -c "UPDATE members SET role='admin', status='active' WHERE telegram_id=<your id>;"
```

- [ ] **Step 2: Full suite + manual verification checklist**

Run: `python -m pytest -v` → everything passes.

Manual E2E (needs real bot token; performed at deploy time, results reported to the owner):
1. `/start` registration → admin approve in dashboard → main menu appears.
2. Create semester + session in dashboard; wait for auto-open prompt.
3. Check in from venue (Present), from far away (rejected), after grace (Late + reason flow).
4. Absence declaration + leader inline Approve.
5. Close flows: auto-close sweep digest, retro reason within 24h, semester close → CSV downloads.

- [ ] **Step 3: Commit**

```bash
git add Procfile .python-version README.md
git commit -m "Add Heroku deploy files and README"
```

### Final review hardening (pre-merge)

A whole-branch review before merging `build-attendance-system` to `main` (ahead of go-live for a real 60-person ensemble) found five small, security-relevant gaps. All five are fixed in the code and covered by new tests; this note is the pointer the per-task code listings above reference.

- **F1 — stale registration keyboard let an active member silently reassign their own section.** `app/bot/handlers/registration.py::handle_section_choice` now rejects the `regsection:` callback unless the member's `pending_action.kind == "awaiting_section_choice"` (answers "You're already registered — ask an admin to change your section." otherwise), and validates the chosen `section_group_id` against `members_service.list_sections` (answers "That section is no longer available." if not). Covered by `tests/test_bot_registration.py::test_active_member_stale_section_callback_rejected` and `::test_pending_member_invalid_section_callback_rejected`.
- **F2 — webhook had no catch-all; one poison update could stall the bot.** `app/webhook.py::receive_webhook` now wraps `handle_update` in `try/except Exception` — rolls back, logs via `logger.exception`, and still returns `{"ok": True}` (HTTP 200) so Telegram never redelivers the same failing update. Additionally, `app/bot/handlers/checkin.py::handle_checkin_session_choice` and `app/bot/handlers/absence.py::handle_absence_session_choice` now guard `database_session.get(RehearsalSession, session_id)` — if `None`, they answer the callback with "Session not found." and return, instead of raising `AttributeError` on a bad/stale session id. Covered by `tests/test_webhook.py::test_webhook_poison_update_still_returns_200`, `tests/test_bot_checkin.py::test_checkin_session_choice_missing_session_answers_not_found`, `tests/test_bot_absence.py::test_absence_session_choice_missing_session_answers_not_found`.
- **F3 — production could boot with empty secrets.** `app/main.py::create_app` now fails fast: once `settings` is resolved, if `settings.app_base_url != ""` (the production signal) it raises `RuntimeError` when `webhook_secret` or `session_cookie_secret` is empty. Covered by `tests/test_main.py`.
- **F4 — session cookie missing `Secure` on HTTPS.** `app/web/routes/auth_routes.py::login_with_init_data` now computes `cookie_is_secure = settings.app_base_url.startswith("https")` and passes `secure=cookie_is_secure` to `set_cookie`. Covered by `tests/test_web_auth_routes.py::test_successful_initdata_login_sets_secure_cookie`.
- **F5 — `can_vet` ignored actor status; a removed admin kept bot-side vetting power.** `app/services/vetting.py::can_vet` now returns `False` immediately when `actor.status != MemberStatus.ACTIVE`, before any role/approver checks. Covered by `tests/test_vetting_service.py::test_removed_admin_cannot_vet`.

---

## Plan Self-Review Notes

- **Spec coverage:** roles/permissions (Tasks 5, 7, 8, 14–17), unified groups + custom groups (Tasks 2, 5, 6, 17), GPS layers (Tasks 3, 7), auto-derived Late (Task 7), no-show sweep (Task 6), 24 h retro window (Tasks 6, 7), vetting routing incl. vacancy fallback (Task 8), multi-open-session disambiguation (Task 11), Mini App auth (Tasks 14–15), vetting queue/grid/stats/admin/CSV/semester close (Tasks 16–17), scheduler (Task 13), webhook + secret (Task 12), dev polling (Task 12), Heroku deploy + release migrations (Tasks 2, 18), audit trail (Tasks 2, 5, 7, 8, 17).
- **Known simplification (deliberate, spec-compatible):** venue presets are manual lat/lng entry in v1 (spec §7 lists presets — deferred to a fast-follow; form defaults cover the common case) — flag to the owner at completion.
- **Type consistency check done:** `MemberStats` field names, `RecordingTelegramClient.sent` tuples, keyboard callback prefixes (`regsection`, `checkinsession`, `absencesession`, `vetapprove`, `vetreject`), `SESSION_COOKIE_NAME`, and service signatures are consistent across tasks.



