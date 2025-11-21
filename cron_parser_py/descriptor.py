# =============================================================================
# Author: Vladyslav Zaiets | https://sarmkadan.com
# CTO & Software Architect
# =============================================================================

"""Generate human-readable English descriptions of parsed cron expressions."""

from __future__ import annotations

import re
from typing import List, Optional

from .fields import (
    DOW_NAMES_LONG,
    DOW_NAMES_SHORT,
    MONTH_NAMES_LONG,
    MONTH_NAMES_SHORT,
    OCCURRENCE_NAMES,
    ORDINALS,
    FieldType,
    ParsedField,
)
from .parser import CronExpression


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _fmt12(hour: int, minute: int) -> str:
    """Format hour + minute as 12-hour time string."""
    if hour == 0 and minute == 0:
        return "midnight"
    if hour == 12 and minute == 0:
        return "noon"
    period = "AM" if hour < 12 else "PM"
    h = hour % 12 or 12
    return f"{h}:{minute:02d} {period}"


def _only_zero(field: ParsedField) -> bool:
    """True when the field's only concrete value is 0."""
    return bool(field.values) and field.values == {0}


def _join_list(items: List[str]) -> str:
    """Join with Oxford comma."""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def _is_contiguous_range(values: set) -> Optional[tuple]:
    """Return (min, max) if values form a contiguous range, else None."""
    if len(values) < 2:
        return None
    lo, hi = min(values), max(values)
    if hi - lo + 1 == len(values):
        return lo, hi
    return None


def _detect_step(field: ParsedField) -> Optional[int]:
    """Return the step if expression is */N or a-b/N pattern."""
    if field.step is not None:
        return field.step
    expr = field.expression
    m = re.fullmatch(r"\*/(\d+)", expr)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"\d+-\d+/(\d+)", expr)
    if m:
        return int(m.group(1))
    return None


# ---------------------------------------------------------------------------
# Time component (minute + hour)
# ---------------------------------------------------------------------------

def _describe_time(minutes: ParsedField, hours: ParsedField) -> str:
    min_wc = minutes.is_wildcard
    hr_wc = hours.is_wildcard

    # --- both wildcard: every minute ---
    if min_wc and hr_wc:
        return "every minute"

    min_step = _detect_step(minutes)
    hr_step = _detect_step(hours)

    # --- */N on minutes, wildcard hours → "every N minutes" ---
    if min_step is not None and hr_wc:
        return "every minute" if min_step == 1 else f"every {min_step} minutes"

    # --- 0 on minutes, wildcard hours → "every hour" ---
    if _only_zero(minutes) and hr_wc:
        return "every hour"

    # --- 0 on minutes, step on hours → "every N hours" ---
    if _only_zero(minutes) and hr_step is not None:
        return "every hour" if hr_step == 1 else f"every {hr_step} hours"

    # --- minute wildcard, specific hours → "every minute between H:00 and H:59" ---
    if min_wc and not hr_wc:
        hrs = sorted(hours.all_values)
        cr = _is_contiguous_range(set(hrs))
        if cr:
            lo, hi = cr
            return f"every minute, from {_fmt12(lo, 0)} to {_fmt12(hi, 59)}"
        hour_strs = [_fmt12(h, 0) for h in hrs]
        return f"every minute, at hours {_join_list(hour_strs)}"

    # --- step on minutes, specific hours → "every N minutes, between ..." ---
    if min_step is not None and not hr_wc:
        lbl = "every minute" if min_step == 1 else f"every {min_step} minutes"
        hrs = sorted(hours.all_values)
        cr = _is_contiguous_range(set(hrs))
        if cr:
            lo, hi = cr
            return f"{lbl}, from {_fmt12(lo, 0)} to {_fmt12(hi, 0)}"
        hour_strs = [_fmt12(h, 0) for h in hrs]
        return f"{lbl}, at {_join_list(hour_strs)}"

    # --- specific minute(s) and specific hour(s) ---
    if not min_wc and not hr_wc:
        mins = sorted(minutes.all_values)
        hrs = sorted(hours.all_values)

        # Single time
        if len(mins) == 1 and len(hrs) == 1:
            return f"at {_fmt12(hrs[0], mins[0])}"

        # Single minute, multiple hours
        if len(mins) == 1:
            m = mins[0]
            times = [_fmt12(h, m) for h in hrs]
            return f"at {_join_list(times)}"

        # Multiple minutes, single hour
        if len(hrs) == 1:
            h = hrs[0]
            times = [_fmt12(h, m) for m in mins]
            return f"at {_join_list(times)}"

        # Multiple of both — describe range
        cr_h = _is_contiguous_range(set(hrs))
        if cr_h and len(mins) == 1:
            lo, hi = cr_h
            return f"at minute :{mins[0]:02d}, from {_fmt12(lo, 0)} to {_fmt12(hi, 0)}"

        hour_strs = [_fmt12(h, 0) for h in hrs]
        min_strs = [f":{m:02d}" for m in mins]
        return f"at {_join_list(min_strs)} past {_join_list(hour_strs)}"

    return f"at {minutes.expression} past hour {hours.expression}"


# ---------------------------------------------------------------------------
# Day-of-month component
# ---------------------------------------------------------------------------

def _describe_dom(dom: ParsedField) -> str:
    if dom.last_day:
        return "on the last day of the month"
    if dom.last_weekday:
        return "on the last weekday of the month"
    if dom.nearest_weekday is not None:
        day_ord = ORDINALS.get(dom.nearest_weekday, str(dom.nearest_weekday))
        return f"on the nearest weekday to the {day_ord}"

    days = sorted(dom.all_values)
    if not days:
        return ""

    if len(days) == 1:
        return f"on the {ORDINALS.get(days[0], str(days[0]))}"

    cr = _is_contiguous_range(set(days))
    if cr:
        lo, hi = cr
        return (
            f"on days {ORDINALS.get(lo, str(lo))} through {ORDINALS.get(hi, str(hi))}"
        )

    day_strs = [ORDINALS.get(d, str(d)) for d in days]
    return f"on the {_join_list(day_strs)}"


# ---------------------------------------------------------------------------
# Day-of-week component
# ---------------------------------------------------------------------------

def _describe_dow(dow: ParsedField) -> str:
    if dow.last_nth_weekday is not None:
        name = DOW_NAMES_LONG[dow.last_nth_weekday]
        return f"on the last {name} of the month"

    if dow.nth_weekday is not None:
        cron_dow, occ = dow.nth_weekday
        name = DOW_NAMES_LONG[cron_dow]
        occ_str = OCCURRENCE_NAMES.get(occ, str(occ))
        return f"on the {occ_str} {name} of the month"

    days = sorted(dow.all_values)
    if not days:
        return ""

    # Common named sets
    if set(days) == {1, 2, 3, 4, 5}:
        return "Monday through Friday"
    if set(days) == {0, 6}:
        return "on weekends"
    if set(days) == {1, 2, 3, 4, 5, 0, 6}:
        return "every day"

    cr = _is_contiguous_range(set(days))
    if cr:
        lo, hi = cr
        return f"{DOW_NAMES_LONG[lo]} through {DOW_NAMES_LONG[hi]}"

    if len(days) == 1:
        name = DOW_NAMES_LONG[days[0]]
        return f"on {name}s"

    names = [DOW_NAMES_LONG[d] for d in days]
    return f"on {_join_list(names)}"


# ---------------------------------------------------------------------------
# Combined day component
# ---------------------------------------------------------------------------

def _describe_day(dom: ParsedField, dow: ParsedField) -> str:
    dom_any = dom.is_wildcard or dom.is_any
    dow_any = dow.is_wildcard or dow.is_any

    if dom_any and dow_any:
        return ""

    if dom_any:
        return _describe_dow(dow)
    if dow_any:
        return _describe_dom(dom)

    # Both specified → OR semantics
    dom_part = _describe_dom(dom)
    dow_part = _describe_dow(dow)
    return f"{dom_part} or {dow_part}"


# ---------------------------------------------------------------------------
# Month component
# ---------------------------------------------------------------------------

def _describe_month(months: ParsedField) -> str:
    if months.is_wildcard or months.is_any:
        return ""

    month_list = sorted(months.all_values)
    if not month_list:
        return ""

    if len(month_list) == 1:
        return f"in {MONTH_NAMES_LONG[month_list[0] - 1]}"

    cr = _is_contiguous_range(set(month_list))
    if cr:
        lo, hi = cr
        return f"from {MONTH_NAMES_LONG[lo - 1]} through {MONTH_NAMES_LONG[hi - 1]}"

    names = [MONTH_NAMES_LONG[m - 1] for m in month_list]
    return f"in {_join_list(names)}"


# ---------------------------------------------------------------------------
# Public descriptor
# ---------------------------------------------------------------------------

_PREDEFINED_DESCS = {
    "@yearly":   "Yearly, at midnight on January 1st",
    "@annually": "Yearly, at midnight on January 1st",
    "@monthly":  "Monthly, at midnight on the 1st",
    "@weekly":   "Weekly, at midnight on Sunday",
    "@daily":    "Daily, at midnight",
    "@midnight": "Daily, at midnight",
    "@hourly":   "Every hour",
}


class CronDescriptor:
    """Build a human-readable description for a :class:`CronExpression`."""

    @staticmethod
    def describe(expr: CronExpression) -> str:
        """Return an English sentence describing when the expression fires."""
        if expr.is_reboot:
            return "At system startup"

        if expr.predefined and expr.predefined in _PREDEFINED_DESCS:
            return _PREDEFINED_DESCS[expr.predefined]

        time_part = _describe_time(expr.minutes, expr.hours)
        day_part = _describe_day(expr.day_of_month, expr.day_of_week)
        month_part = _describe_month(expr.months)

        # --- Combine parts ---
        result: str

        if not day_part and not month_part:
            result = time_part

        elif not month_part:
            # Has day constraint
            if time_part in ("every minute", "every hour"):
                result = f"{time_part}, {day_part}"
            else:
                result = f"{time_part}, {day_part}"

        elif not day_part:
            # Has month constraint only
            result = f"{time_part}, {month_part}"

        else:
            # Has both
            result = f"{time_part}, {day_part}, {month_part}"

        if not result:
            result = "every minute"

        return result[0].upper() + result[1:]

    @staticmethod
    def describe_field(field: ParsedField) -> str:
        """Return a short English description of a single parsed field."""
        ft = field.field_type

        if field.is_wildcard:
            return f"every {ft.value.replace('_', ' ')}"
        if field.is_any:
            return f"any {ft.value.replace('_', ' ')}"

        if ft == FieldType.MINUTE:
            return _describe_time(field, ParsedField(FieldType.HOUR, "*", is_wildcard=True))
        if ft == FieldType.HOUR:
            return _describe_time(ParsedField(FieldType.MINUTE, "0", values={0}), field)
        if ft == FieldType.DAY_OF_MONTH:
            return _describe_dom(field)
        if ft == FieldType.MONTH:
            return _describe_month(field)
        if ft == FieldType.DAY_OF_WEEK:
            return _describe_dow(field)

        values = sorted(field.all_values)
        return ", ".join(str(v) for v in values)
