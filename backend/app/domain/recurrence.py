"""Tính hạn kế tiếp của việc lặp lại; luôn trả về một ngày sau `today`."""
import calendar
from datetime import date, timedelta

REPEATS = ("none", "daily", "weekly", "biweekly", "monthly")
MAX_DUE = date(2100, 1, 1)  # Also keeps the date arithmetic far from year 9999.


def _add_month(value: date, day: int) -> date:
    year, month = (value.year + 1, 1) if value.month == 12 else (value.year, value.month + 1)
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def step(value: date, repeat: str, day: int | None = None) -> date:
    if repeat == "daily":
        return value + timedelta(days=1)
    if repeat == "weekly":
        return value + timedelta(weeks=1)
    if repeat == "biweekly":
        return value + timedelta(weeks=2)
    if repeat == "monthly":
        return _add_month(value, day or value.day)
    raise ValueError(f"Không lặp: {repeat}")


def next_due(due: date, repeat: str, today: date, repeat_day: int | None = None) -> date:
    if due > MAX_DUE:  # Stored before the limit existed: leave it where it is.
        return due
    day = repeat_day or due.day  # Kept across short months.
    following = step(due, repeat, day)
    while following <= today:
        following = step(following, repeat, day)
    return following
