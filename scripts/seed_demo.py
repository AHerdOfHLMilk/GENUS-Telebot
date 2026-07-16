"""Seed a local demo database for the GENUS attendance dashboard.

Usage (from the repo root, venv assumed at .venv):

    .venv/bin/python scripts/seed_demo.py
    DATABASE_URL="sqlite:///genus_demo.db" SESSION_COOKIE_SECRET="demosecret" \
        SCHEDULER_ENABLED="false" BOT_TOKEN="" APP_BASE_URL="" WEBHOOK_SECRET="" \
        .venv/bin/uvicorn app.main:app --port 8000

Then open http://localhost:8000/app, press F12 -> Console, and paste one of
the cookie lines this script prints to log in as that persona.

Creates genus_demo.db with sections, members, sessions, attendance,
pending reasons, and audit entries, then prints login cookies for
three personas (admin / section leader / member). Safe to re-run:
deletes and reseeds the demo database each time. Never touches the
real database (uses its own sqlite file).
"""
import os
import sys
from datetime import date, datetime, time, timedelta

sys.path.insert(0, os.getcwd())

from app.db.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    Base,
    Group,
    GroupKind,
    GroupMember,
    Member,
    MemberRole,
    MemberStatus,
    RehearsalSession,
    Semester,
    SemesterStatus,
    SessionStatus,
)
from app.db.session import build_session_factory, create_database_engine
from app.services.audit import record_audit
from app.web.auth import create_session_cookie_value

DEMO_DB_PATH = "genus_demo.db"
DEMO_COOKIE_SECRET = "demosecret"

if os.path.exists(DEMO_DB_PATH):
    os.remove(DEMO_DB_PATH)

engine = create_database_engine(f"sqlite:///{DEMO_DB_PATH}")
Base.metadata.create_all(engine)
session_factory = build_session_factory(engine)
db = session_factory()

# --- groups ---
guitar_one = Group(name="Guitar 1", kind=GroupKind.SECTION, active=True)
guitar_two = Group(name="Guitar 2", kind=GroupKind.SECTION, active=True)
bass = Group(name="Bass", kind=GroupKind.SECTION, active=True)
chamber = Group(name="Chamber Ensemble", kind=GroupKind.CUSTOM, active=True)
db.add_all([guitar_one, guitar_two, bass, chamber])
db.flush()

# --- members ---
def make_member(name, telegram_id, section, role=MemberRole.MEMBER, status=MemberStatus.ACTIVE):
    member = Member(
        telegram_id=telegram_id,
        full_name=name,
        role=role,
        section_group_id=section.id,
        status=status,
    )
    db.add(member)
    return member

admin = make_member("Tan Hong Liang", 1001, guitar_one, role=MemberRole.ADMIN)
leader_g1 = make_member("Lim Bee Hoon", 1002, guitar_one, role=MemberRole.SECTION_LEADER)
leader_g2 = make_member("Marcus Chen", 1003, guitar_two, role=MemberRole.SECTION_LEADER)
leader_bass = make_member("Priya Nair", 1004, bass, role=MemberRole.SECTION_LEADER)
member_a = make_member("Aisyah Rahman", 1005, guitar_one)
member_b = make_member("Jonathan Koh", 1006, guitar_one)
member_c = make_member("Wei Ting Ong", 1007, guitar_two)
member_d = make_member("Daniel Goh", 1008, guitar_two)
member_e = make_member("Sarah Loh", 1009, bass)
member_f = make_member("Ryan Teo", 1010, bass)
pending_member = make_member("New Applicant", 1011, guitar_two, status=MemberStatus.PENDING)
db.flush()

db.add_all([
    GroupMember(group_id=chamber.id, member_id=leader_g1.id),
    GroupMember(group_id=chamber.id, member_id=member_c.id),
    GroupMember(group_id=chamber.id, member_id=member_e.id),
])

# --- semester ---
semester = Semester(
    name="AY26/27 Sem 1",
    start_date=date.today() - timedelta(days=45),
    end_date=date.today() + timedelta(days=75),
    status=SemesterStatus.ACTIVE,
)
db.add(semester)
db.flush()

UCC_LAT = 1.30684
UCC_LNG = 103.77268

def make_session(days_offset, status, title="Weekly Rehearsal", group_id=None, start_hour=19):
    session_row = RehearsalSession(
        semester_id=semester.id,
        title=title,
        session_date=date.today() + timedelta(days=days_offset),
        start_time=time(start_hour, 0),
        end_time=time(min(start_hour + 3, 23), 0),
        group_id=group_id,
        venue_name="UCC Rehearsal Room",
        venue_lat=UCC_LAT,
        venue_lng=UCC_LNG,
        radius_m=150,
        grace_minutes=15,
        status=status,
    )
    db.add(session_row)
    return session_row

closed_sessions = [
    make_session(-28, SessionStatus.CLOSED),
    make_session(-21, SessionStatus.CLOSED),
    make_session(-14, SessionStatus.CLOSED, title="Sectionals", group_id=guitar_one.id),
    make_session(-7, SessionStatus.CLOSED),
]
open_session = make_session(0, SessionStatus.OPEN, title="Tonight's Rehearsal")
make_session(7, SessionStatus.SCHEDULED, title="Next Week Rehearsal")
db.flush()

active_members = [admin, leader_g1, leader_g2, leader_bass, member_a, member_b, member_c, member_d, member_e, member_f]

def add_attendance(session_row, member, status, reason=None, reason_status="none", source=AttendanceSource.SELF):
    checkin_at = None
    checkin_lat = None
    checkin_lng = None
    checkin_accuracy = None
    if status in (AttendanceStatus.PRESENT, AttendanceStatus.LATE):
        checkin_at = datetime.combine(session_row.session_date, session_row.start_time) + timedelta(minutes=5)
        checkin_lat = UCC_LAT
        checkin_lng = UCC_LNG
        checkin_accuracy = 18.0
    db.add(Attendance(
        session_id=session_row.id,
        member_id=member.id,
        status=status,
        reason=reason,
        reason_status=reason_status,
        checkin_lat=checkin_lat,
        checkin_lng=checkin_lng,
        checkin_accuracy_m=checkin_accuracy,
        checkin_at=checkin_at,
        source=source,
    ))

# Session 1 (4 weeks ago): mostly present
for member in active_members:
    add_attendance(closed_sessions[0], member, AttendanceStatus.PRESENT)

# Session 2 (3 weeks ago): some late/absent
for member in [admin, leader_g1, leader_g2, leader_bass, member_a, member_c, member_e]:
    add_attendance(closed_sessions[1], member, AttendanceStatus.PRESENT)
add_attendance(closed_sessions[1], member_b, AttendanceStatus.LATE, reason="MRT delay on the EW line", reason_status="approved")
add_attendance(closed_sessions[1], member_d, AttendanceStatus.ABSENT, reason="Fever, MC from UHC", reason_status="approved")
add_attendance(closed_sessions[1], member_f, AttendanceStatus.ABSENT, reason=None, reason_status="unexcused", source=AttendanceSource.AUTO)

# Session 3 (2 weeks ago): Guitar 1 sectional only
for member in [admin, leader_g1, member_a]:
    add_attendance(closed_sessions[2], member, AttendanceStatus.PRESENT)
add_attendance(closed_sessions[2], member_b, AttendanceStatus.LATE, reason="Overslept after exams", reason_status="rejected")

# Session 4 (1 week ago): pending reasons for the vetting queue demo
for member in [admin, leader_g2, leader_bass, member_b, member_d, member_f]:
    add_attendance(closed_sessions[3], member, AttendanceStatus.PRESENT)
add_attendance(closed_sessions[3], member_a, AttendanceStatus.ABSENT, reason="Grandma's 80th birthday dinner", reason_status="pending")
add_attendance(closed_sessions[3], member_c, AttendanceStatus.LATE, reason="Lab session overran", reason_status="pending")
add_attendance(closed_sessions[3], member_e, AttendanceStatus.ABSENT, reason="Down with flu, MC attached", reason_status="pending")
add_attendance(closed_sessions[3], leader_g1, AttendanceStatus.ABSENT, reason="Family emergency", reason_status="pending")

# Tonight's open session: a few checked in already
add_attendance(open_session, admin, AttendanceStatus.PRESENT)
add_attendance(open_session, leader_g1, AttendanceStatus.PRESENT)
add_attendance(open_session, member_a, AttendanceStatus.LATE, reason=None, reason_status="unexcused")

# --- a few audit entries so the audit viewer has content ---
record_audit(db, admin.id, "member.approve", "member", member_f.id, {"status": "pending"}, {"status": "active"})
record_audit(db, admin.id, "session.create", "session", open_session.id, None, {"title": "Tonight's Rehearsal"})
record_audit(db, leader_g1.id, "vetting.approve", "attendance", 2, {"reason_status": "pending"}, {"reason_status": "approved"})

db.commit()

print("Demo database seeded: genus_demo.db")
print()
print("=== LOGIN COOKIES (paste in browser console at http://localhost:8000/app) ===")
for label, persona in [("ADMIN  (Tan Hong Liang)", admin), ("LEADER (Lim Bee Hoon, Guitar 1)", leader_g1), ("MEMBER (Aisyah Rahman)", member_a)]:
    cookie_value = create_session_cookie_value(persona.id, DEMO_COOKIE_SECRET)
    print(f"\n--- {label} ---")
    print(f'document.cookie = "genus_session={cookie_value}; path=/"; location.reload();')
db.close()
