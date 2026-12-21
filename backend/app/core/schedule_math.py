"""Portable IANA timezone schedule calculations with explicit DST behavior."""
import calendar
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from backend.app.core.time import as_utc
from backend.app.models.enums import ScheduleKind


def _parts(local_time):
    hour, minute = local_time.split(':')
    return int(hour), int(minute)


def _local_to_utc(day, local_time, zone):
    hour, minute = _parts(local_time)
    naive = datetime.combine(day, time(hour, minute))
    candidate = naive.replace(tzinfo=zone, fold=0)
    result = candidate.astimezone(UTC)
    if result.astimezone(zone).replace(tzinfo=None) == naive:
        return result
    for offset in range(1, 181):
        shifted = naive + timedelta(minutes=offset)
        shifted_candidate = shifted.replace(tzinfo=zone, fold=0)
        shifted_result = shifted_candidate.astimezone(UTC)
        if shifted_result.astimezone(zone).replace(tzinfo=None) == shifted:
            return shifted_result
    return result


def next_run(kind, timezone_name, local_time, weekday, day_of_month, interval_minutes, after):
    after = as_utc(after)
    if kind is ScheduleKind.MANUAL:
        return None
    if kind is ScheduleKind.INTERVAL:
        return after + timedelta(minutes=interval_minutes)
    zone = ZoneInfo(timezone_name)
    local_after = after.astimezone(zone)
    if kind is ScheduleKind.DAILY:
        candidate_day = local_after.date()
        candidate = _local_to_utc(candidate_day, local_time, zone)
        if candidate <= after:
            candidate = _local_to_utc(candidate_day + timedelta(days=1), local_time, zone)
        return candidate
    if kind is ScheduleKind.WEEKLY:
        days_ahead = (weekday - local_after.weekday()) % 7
        candidate_day = local_after.date() + timedelta(days=days_ahead)
        candidate = _local_to_utc(candidate_day, local_time, zone)
        if candidate <= after:
            candidate = _local_to_utc(candidate_day + timedelta(days=7), local_time, zone)
        return candidate
    candidate_day = local_after.date().replace(day=min(day_of_month, calendar.monthrange(local_after.year, local_after.month)[1]))
    candidate = _local_to_utc(candidate_day, local_time, zone)
    if candidate <= after:
        if local_after.month == 12:
            year, month = local_after.year + 1, 1
        else:
            year, month = local_after.year, local_after.month + 1
        candidate_day = date(year, month, min(day_of_month, calendar.monthrange(year, month)[1]))
        candidate = _local_to_utc(candidate_day, local_time, zone)
    return candidate


def next_for_schedule(schedule, after):
    return next_run(
        schedule.kind,
        schedule.timezone,
        schedule.local_time,
        schedule.weekday,
        schedule.day_of_month,
        schedule.interval_minutes,
        after,
    )


def preview(definition, after, count):
    runs = []
    cursor = as_utc(after)
    for _ in range(count):
        cursor = next_run(
            definition.kind,
            definition.timezone,
            definition.local_time,
            definition.weekday,
            definition.day_of_month,
            definition.interval_minutes,
            cursor,
        )
        if cursor is None:
            break
        runs.append(cursor)
    return runs
