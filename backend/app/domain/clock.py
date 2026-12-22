"""Device clocks can be wrong; times further ahead than this are not believed."""
from datetime import datetime, timedelta, timezone

FUTURE_TOLERANCE = timedelta(seconds=120)


def latest_believable(now: datetime | None = None) -> datetime:
    return (now or datetime.now(timezone.utc)) + FUTURE_TOLERANCE
