from datetime import date, time, datetime

from app.timeutil import now_singapore, combine_session_datetime


def test_now_singapore_returns_naive_datetime():
    current_time = now_singapore()
    assert current_time.tzinfo is None


def test_combine_session_datetime():
    combined = combine_session_datetime(date(2026, 8, 14), time(19, 0))
    assert combined == datetime(2026, 8, 14, 19, 0)
