"""Time helpers. All persisted administrative timestamps are UTC."""
from datetime import UTC, datetime


def utcnow():
    return datetime.now(UTC)


def as_utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
