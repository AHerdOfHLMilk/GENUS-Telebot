from datetime import date, datetime, time

from app.config import SINGAPORE_TZ


def now_singapore() -> datetime:
    return datetime.now(SINGAPORE_TZ).replace(tzinfo=None)


def combine_session_datetime(session_date: date, session_time: time) -> datetime:
    return datetime.combine(session_date, session_time)
