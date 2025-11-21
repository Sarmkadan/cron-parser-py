# =============================================================================
# Author: Vladyslav Zaiets | https://sarmkadan.com
# CTO & Software Architect
# =============================================================================

"""Next-run and previous-run time calculation for parsed cron expressions."""

from __future__ import annotations

import calendar
from datetime import datetime, timedelta
from typing import List, Optional

from .exceptions import CronScheduleError
from .fields import ParsedField, FieldType
from .parser import CronExpression


# ---------------------------------------------------------------------------
# Day-matching helpers
# ---------------------------------------------------------------------------

def _cron_dow(dt: datetime) -> int:
    """Convert a datetime to cron day-of-week (0=Sunday … 6=Saturday)."""
    # Python weekday(): 0=Monday … 6=Sunday
    return (dt.weekday() + 1) % 7


def _nearest_weekday(year: int, month: int, target_day: int) -> int:
    """Return the calendar day that is the nearest weekday to *target_day*."""
    last = calendar.monthrange(year, month)[1]
    day = min(target_day, last)
    wd = datetime(year, month, day).weekday()  # 0=Mon … 6=Sun

    if wd < 5:  # already a weekday
        return day
    if wd == 5:  # Saturday → Friday, unless day 1 (→ Monday)
        return (day - 1) if day > 1 else (day + 2)
    # Sunday → Monday, unless last day of month (→ Friday)
    return (day + 1) if day < last else (day - 2)


def _last_weekday_of_month(year: int, month: int) -> int:
    """Return the last weekday (Mon–Fri) in *month*."""
    last = calendar.monthrange(year, month)[1]
    dt = datetime(year, month, last)
    wd = dt.weekday()
    if wd == 5:
        return last - 1
    if wd == 6:
        return last - 2
    return last


def _last_nth_weekday_of_month(year: int, month: int, cron_dow: int) -> int:
    """Return the last occurrence of cron *cron_dow* in *month*."""
    python_dow = (cron_dow - 1) % 7  # cron 0=Sun → python 6=Sun
    last = calendar.monthrange(year, month)[1]
    for day in range(last, 0, -1):
        if datetime(year, month, day).weekday() == python_dow:
            return day
    raise ValueError(f"No weekday {cron_dow} in {year}/{month}")


def _nth_weekday_of_month(year: int, month: int, cron_dow: int, occurrence: int) -> Optional[int]:
    """Return the *occurrence*-th instance of *cron_dow* in *month*, or None."""
    python_dow = (cron_dow - 1) % 7
    last = calendar.monthrange(year, month)[1]
    count = 0
    for day in range(1, last + 1):
        if datetime(year, month, day).weekday() == python_dow:
            count += 1
            if count == occurrence:
                return day
    return None


def _day_matches(dt: datetime, expr: CronExpression) -> bool:
    """Return True if *dt* satisfies the day-of-month AND day-of-week constraints."""
    dom = expr.day_of_month
    dow = expr.day_of_week

    # --- day-of-month ---
    if dom.last_day:
        last = calendar.monthrange(dt.year, dt.month)[1]
        dom_match = dt.day == last
    elif dom.last_weekday:
        dom_match = dt.day == _last_weekday_of_month(dt.year, dt.month)
    elif dom.nearest_weekday is not None:
        dom_match = dt.day == _nearest_weekday(dt.year, dt.month, dom.nearest_weekday)
    elif dom.is_wildcard or dom.is_any:
        dom_match = True
    else:
        dom_match = dt.day in (dom.values or set())

    # --- day-of-week ---
    cron_wd = _cron_dow(dt)

    if dow.last_nth_weekday is not None:
        dow_match = dt.day == _last_nth_weekday_of_month(dt.year, dt.month, dow.last_nth_weekday)
    elif dow.nth_weekday is not None:
        cron_d, occ = dow.nth_weekday
        nth = _nth_weekday_of_month(dt.year, dt.month, cron_d, occ)
        dow_match = nth is not None and dt.day == nth
    elif dow.is_wildcard or dow.is_any:
        dow_match = True
    else:
        dow_match = cron_wd in (dow.values or set())

    # OR semantics when both are constrained
    dom_constrained = not (dom.is_wildcard or dom.is_any)
    dow_constrained = not (dow.is_wildcard or dow.is_any)

    if dom_constrained and dow_constrained:
        return dom_match or dow_match
    return dom_match and dow_match


# ---------------------------------------------------------------------------
# Core forward-search algorithm
# ---------------------------------------------------------------------------

def _advance_to_next_minute(t: datetime) -> datetime:
    """Return *t* rounded up to the next whole minute."""
    return (t + timedelta(minutes=1)).replace(second=0, microsecond=0)


def _next_run_impl(expr: CronExpression, start: datetime) -> datetime:
    t = _advance_to_next_minute(start)

    months_sorted = sorted(expr.months.all_values)
    hours_sorted = sorted(expr.hours.all_values)
    minutes_sorted = sorted(expr.minutes.all_values)

    limit = t.replace(year=t.year + 5)

    while t <= limit:
        # 1. Month
        if t.month not in expr.months.all_values:
            next_m = next((m for m in months_sorted if m > t.month), None)
            if next_m is None:
                t = datetime(t.year + 1, months_sorted[0], 1, 0, 0)
            else:
                t = datetime(t.year, next_m, 1, 0, 0)
            continue

        # 2. Day
        if not _day_matches(t, expr):
            t = (t + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            continue

        # 3. Hour
        if t.hour not in expr.hours.all_values:
            next_h = next((h for h in hours_sorted if h > t.hour), None)
            if next_h is None:
                t = (t + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            else:
                t = t.replace(hour=next_h, minute=0, second=0, microsecond=0)
            continue

        # 4. Minute
        if t.minute not in expr.minutes.all_values:
            next_min = next((m for m in minutes_sorted if m > t.minute), None)
            if next_min is None:
                next_h = next((h for h in hours_sorted if h > t.hour), None)
                if next_h is None:
                    t = (t + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                else:
                    t = t.replace(hour=next_h, minute=minutes_sorted[0], second=0, microsecond=0)
            else:
                t = t.replace(minute=next_min, second=0, microsecond=0)
            continue

        return t.replace(second=0, microsecond=0)

    raise CronScheduleError(
        f"No next run time found within 5 years for '{expr.expression}'",
        expression=expr.expression,
    )


# ---------------------------------------------------------------------------
# Core backward-search algorithm
# ---------------------------------------------------------------------------

def _prev_run_impl(expr: CronExpression, start: datetime) -> datetime:
    """Search backwards for the most recent run time before *start*."""
    # Truncate to the minute boundary just before start
    t = start.replace(second=0, microsecond=0) - timedelta(minutes=1)

    months_sorted = sorted(expr.months.all_values, reverse=True)
    hours_sorted = sorted(expr.hours.all_values, reverse=True)
    minutes_sorted = sorted(expr.minutes.all_values, reverse=True)

    limit = t.replace(year=t.year - 5)

    while t >= limit:
        # 1. Month
        if t.month not in expr.months.all_values:
            prev_m = next((m for m in months_sorted if m < t.month), None)
            if prev_m is None:
                last_day_of_dec = 31
                t = datetime(t.year - 1, months_sorted[0], last_day_of_dec, 23, 59)
            else:
                last_day = calendar.monthrange(t.year, prev_m)[1]
                t = datetime(t.year, prev_m, last_day, 23, 59)
            continue

        # 2. Day
        if not _day_matches(t, expr):
            t = (t - timedelta(days=1)).replace(hour=23, minute=59, second=0, microsecond=0)
            continue

        # 3. Hour
        if t.hour not in expr.hours.all_values:
            prev_h = next((h for h in hours_sorted if h < t.hour), None)
            if prev_h is None:
                t = (t - timedelta(days=1)).replace(hour=23, minute=59, second=0, microsecond=0)
            else:
                t = t.replace(hour=prev_h, minute=minutes_sorted[0], second=0, microsecond=0)
            continue

        # 4. Minute
        if t.minute not in expr.minutes.all_values:
            prev_min = next((m for m in minutes_sorted if m < t.minute), None)
            if prev_min is None:
                prev_h = next((h for h in hours_sorted if h < t.hour), None)
                if prev_h is None:
                    t = (t - timedelta(days=1)).replace(hour=23, minute=59, second=0, microsecond=0)
                else:
                    t = t.replace(hour=prev_h, minute=minutes_sorted[0], second=0, microsecond=0)
            else:
                t = t.replace(minute=prev_min, second=0, microsecond=0)
            continue

        return t.replace(second=0, microsecond=0)

    raise CronScheduleError(
        f"No previous run time found within 5 years for '{expr.expression}'",
        expression=expr.expression,
    )


# ---------------------------------------------------------------------------
# Public scheduler
# ---------------------------------------------------------------------------

class CronScheduler:
    """Calculate next / previous run times for a :class:`CronExpression`."""

    @staticmethod
    def next_run(
        expr: CronExpression,
        from_time: Optional[datetime] = None,
    ) -> datetime:
        """
        Return the first run time that occurs strictly after *from_time*.

        :param expr: parsed cron expression
        :param from_time: reference point (default: current local time)
        :raises CronScheduleError: if no run time is found within 5 years
        :raises CronScheduleError: for @reboot expressions (no wall-clock time)
        """
        if expr.is_reboot:
            raise CronScheduleError(
                "@reboot expressions do not have a calculable next-run time",
                expression=expr.expression,
            )
        start = from_time if from_time is not None else datetime.now()
        return _next_run_impl(expr, start)

    @staticmethod
    def next_runs(
        expr: CronExpression,
        count: int = 5,
        from_time: Optional[datetime] = None,
    ) -> List[datetime]:
        """
        Return the next *count* run times after *from_time*.

        :param expr: parsed cron expression
        :param count: how many future run times to return (must be > 0)
        :param from_time: reference point (default: current local time)
        """
        if count <= 0:
            raise ValueError(f"count must be > 0, got {count}")
        start = from_time if from_time is not None else datetime.now()
        results: List[datetime] = []
        current = start
        for _ in range(count):
            nxt = CronScheduler.next_run(expr, current)
            results.append(nxt)
            current = nxt
        return results

    @staticmethod
    def previous_run(
        expr: CronExpression,
        from_time: Optional[datetime] = None,
    ) -> datetime:
        """
        Return the most recent run time that occurred strictly before *from_time*.

        :param expr: parsed cron expression
        :param from_time: reference point (default: current local time)
        :raises CronScheduleError: for @reboot expressions
        """
        if expr.is_reboot:
            raise CronScheduleError(
                "@reboot expressions do not have a calculable previous-run time",
                expression=expr.expression,
            )
        start = from_time if from_time is not None else datetime.now()
        return _prev_run_impl(expr, start)

    @staticmethod
    def is_due(
        expr: CronExpression,
        at_time: Optional[datetime] = None,
        tolerance_seconds: int = 0,
    ) -> bool:
        """
        Return True if *expr* would fire at (or within *tolerance_seconds* of) *at_time*.

        :param expr: parsed cron expression
        :param at_time: the moment to test (default: current local time)
        :param tolerance_seconds: allow firing this many seconds either side of a
            scheduled minute boundary (useful for slight clock drift)
        """
        if expr.is_reboot:
            return False

        t = at_time if at_time is not None else datetime.now()

        if tolerance_seconds > 0:
            # Check if any scheduled minute falls within the tolerance window
            window_start = t - timedelta(seconds=tolerance_seconds)
            window_end = t + timedelta(seconds=tolerance_seconds)
            check = window_start.replace(second=0, microsecond=0)
            while check <= window_end:
                if (
                    expr.months.matches(check.month)
                    and _day_matches(check, expr)
                    and expr.hours.matches(check.hour)
                    and expr.minutes.matches(check.minute)
                ):
                    return True
                check += timedelta(minutes=1)
            return False

        return (
            expr.months.matches(t.month)
            and _day_matches(t, expr)
            and expr.hours.matches(t.hour)
            and expr.minutes.matches(t.minute)
        )

    @staticmethod
    def time_until_next_run(
        expr: CronExpression,
        from_time: Optional[datetime] = None,
    ) -> timedelta:
        """Return the :class:`~datetime.timedelta` until the next scheduled run."""
        start = from_time if from_time is not None else datetime.now()
        nxt = CronScheduler.next_run(expr, start)
        return nxt - start
