# =============================================================================
# Author: Vladyslav Zaiets | https://sarmkadan.com
# CTO & Software Architect
# =============================================================================

"""Core cron expression parser: text → CronExpression."""

from __future__ import annotations

import re
from dataclasses import dataclass, field as dc_field
from datetime import datetime
from typing import List, Optional, Set, Tuple

from .exceptions import CronFieldError, CronParseError, CronValidationError
from .fields import (
    FIELD_DEFINITIONS,
    PREDEFINED_EXPRESSIONS,
    DOW_NAMES_SHORT,
    MONTH_NAMES_SHORT,
    FieldDefinition,
    FieldType,
    ParsedField,
    dow_name_to_number,
    month_name_to_number,
)


# ---------------------------------------------------------------------------
# Low-level field token parsing
# ---------------------------------------------------------------------------

def _resolve_names(token: str, field_type: FieldType) -> str:
    """Replace symbolic names with their numeric equivalents."""
    defn = FIELD_DEFINITIONS[field_type]
    if defn.names:
        for i, name in enumerate(defn.names):
            numeric = str(defn.min_value + i)
            token = re.sub(rf"\b{re.escape(name)}\b", numeric, token, flags=re.IGNORECASE)
    return token


def _parse_int_token(raw: str, field_type: FieldType, defn: FieldDefinition) -> int:
    """Convert a raw string token to a validated integer for *field_type*."""
    # Name aliases (month / day-of-week)
    if field_type == FieldType.MONTH:
        n = month_name_to_number(raw)
        if n is not None:
            return n
    elif field_type == FieldType.DAY_OF_WEEK:
        n = dow_name_to_number(raw)
        if n is not None:
            return 0 if n == 7 else n  # normalise 7→0 (both = Sunday)

    try:
        n = int(raw)
    except ValueError:
        raise CronFieldError(
            f"Cannot parse '{raw}' as an integer in {field_type.value} field",
            field=field_type.value,
            value=raw,
        )

    if field_type == FieldType.DAY_OF_WEEK and n == 7:
        n = 0

    if n < defn.min_value or n > defn.max_value:
        raise CronFieldError(
            f"Value {n} is out of range [{defn.min_value}–{defn.max_value}] "
            f"for {field_type.value} field",
            field=field_type.value,
            value=raw,
        )
    return n


def _expand_range_step(start: int, end: int, step: int) -> Set[int]:
    return set(range(start, end + 1, step))


def _parse_single_token(token: str, field_type: FieldType) -> Tuple[Set[int], Optional[int]]:
    """
    Parse one comma-free token (e.g. '5', '1-5', '*/3', '2-10/2').
    Returns (values, step).  step is non-None only when a /N was present.
    """
    defn = FIELD_DEFINITIONS[field_type]
    token = token.strip()
    step: Optional[int] = None

    # Extract step suffix
    if "/" in token:
        base, step_str = token.split("/", 1)
        try:
            step = int(step_str)
        except ValueError:
            raise CronFieldError(
                f"Invalid step '{step_str}' in {field_type.value} field",
                field=field_type.value,
                value=step_str,
            )
        if step <= 0:
            raise CronFieldError(
                f"Step must be a positive integer, got {step}",
                field=field_type.value,
                value=step_str,
            )
        token = base

    if token == "*":
        # */N — step across full range
        start = defn.min_value
        end = defn.max_value
        s = step or 1
        return _expand_range_step(start, end, s), step

    if "-" in token:
        lo_raw, hi_raw = token.split("-", 1)
        lo = _parse_int_token(lo_raw, field_type, defn)
        hi = _parse_int_token(hi_raw, field_type, defn)
        if lo > hi:
            raise CronFieldError(
                f"Range start {lo} > end {hi} in {field_type.value} field",
                field=field_type.value,
                value=token,
            )
        s = step or 1
        return _expand_range_step(lo, hi, s), step

    # Plain integer (with possible step meaning "from value to max")
    val = _parse_int_token(token, field_type, defn)
    if step is not None:
        return _expand_range_step(val, defn.max_value, step), step
    return {val}, None


# ---------------------------------------------------------------------------
# Public field parser
# ---------------------------------------------------------------------------

def parse_field(expression: str, field_type: FieldType) -> ParsedField:
    """Parse a single cron field token into a :class:`ParsedField`."""
    defn = FIELD_DEFINITIONS[field_type]
    expr = expression.strip()

    # --- Wildcard ---
    if expr == "*":
        return ParsedField(field_type=field_type, expression=expr, is_wildcard=True)

    # --- Any (?) ---
    if expr == "?":
        if not defn.supports_question:
            raise CronFieldError(
                f"'?' is not allowed in {field_type.value} field",
                field=field_type.value,
                value=expr,
            )
        return ParsedField(field_type=field_type, expression=expr, is_any=True)

    # --- Day-of-month specials ---
    if field_type == FieldType.DAY_OF_MONTH:
        upper = expr.upper()
        if upper == "L":
            return ParsedField(field_type=field_type, expression=expr, last_day=True)
        if upper == "LW":
            return ParsedField(field_type=field_type, expression=expr, last_weekday=True)
        m = re.fullmatch(r"(\d+)W", upper)
        if m:
            day = int(m.group(1))
            if day < 1 or day > 31:
                raise CronFieldError(
                    f"Day {day} is out of range for W modifier",
                    field=field_type.value,
                    value=expr,
                )
            return ParsedField(
                field_type=field_type, expression=expr, nearest_weekday=day
            )

    # --- Day-of-week specials ---
    if field_type == FieldType.DAY_OF_WEEK:
        # nL — last Nth weekday of month
        m = re.fullmatch(r"([0-7])L", expr, re.IGNORECASE)
        if m:
            dow = int(m.group(1)) % 7
            return ParsedField(
                field_type=field_type, expression=expr, last_nth_weekday=dow
            )
        # n#m — mth occurrence of weekday n
        if "#" in expr:
            lhs, rhs = expr.split("#", 1)
            dow_val = _parse_int_token(lhs, field_type, defn)
            try:
                occurrence = int(rhs)
            except ValueError:
                raise CronFieldError(
                    f"Invalid occurrence value '{rhs}' after '#'",
                    field=field_type.value,
                    value=expr,
                )
            if occurrence < 1 or occurrence > 5:
                raise CronFieldError(
                    f"Occurrence {occurrence} must be between 1 and 5",
                    field=field_type.value,
                    value=expr,
                )
            return ParsedField(
                field_type=field_type,
                expression=expr,
                nth_weekday=(dow_val, occurrence),
            )

    # --- Step-only shorthand: */N ---
    if expr.startswith("*/"):
        try:
            step = int(expr[2:])
        except ValueError:
            raise CronFieldError(
                f"Invalid step value '{expr[2:]}'",
                field=field_type.value,
                value=expr,
            )
        if step <= 0:
            raise CronFieldError(
                f"Step must be positive, got {step}",
                field=field_type.value,
                value=expr,
            )
        values = set(range(defn.min_value, defn.max_value + 1, step))
        return ParsedField(
            field_type=field_type,
            expression=expr,
            values=values,
            step=step,
        )

    # --- Comma-separated list (may include ranges / steps) ---
    values: Set[int] = set()
    last_step: Optional[int] = None
    for part in expr.split(","):
        v, s = _parse_single_token(_resolve_names(part, field_type), field_type)
        values.update(v)
        if s is not None:
            last_step = s

    return ParsedField(
        field_type=field_type,
        expression=expr,
        values=values,
        step=last_step,
    )


# ---------------------------------------------------------------------------
# CronExpression dataclass
# ---------------------------------------------------------------------------

@dataclass
class CronExpression:
    """A fully parsed cron expression."""

    expression: str
    minutes: ParsedField
    hours: ParsedField
    day_of_month: ParsedField
    months: ParsedField
    day_of_week: ParsedField

    seconds: Optional[ParsedField] = None   # 6-field format
    years: Optional[ParsedField] = None     # 7-field format

    is_reboot: bool = False
    predefined: Optional[str] = None        # e.g. "@daily"

    # ------------------------------------------------------------------
    # Convenience methods (delegates to other modules to avoid circular imports)

    def description(self) -> str:
        """Return a human-readable English description of this expression."""
        from .descriptor import CronDescriptor
        return CronDescriptor.describe(self)

    def next_run(self, from_time: Optional[datetime] = None) -> datetime:
        """Return the next scheduled run time after *from_time* (default: now)."""
        from .scheduler import CronScheduler
        return CronScheduler.next_run(self, from_time)

    def next_runs(
        self, count: int = 5, from_time: Optional[datetime] = None
    ) -> List[datetime]:
        """Return the next *count* scheduled run times."""
        from .scheduler import CronScheduler
        return CronScheduler.next_runs(self, count, from_time)

    def previous_run(self, from_time: Optional[datetime] = None) -> datetime:
        """Return the most recent run time before *from_time* (default: now)."""
        from .scheduler import CronScheduler
        return CronScheduler.previous_run(self, from_time)

    def is_due(
        self, at_time: Optional[datetime] = None, tolerance_seconds: int = 0
    ) -> bool:
        """Return True if the expression fires at *at_time* (within tolerance)."""
        from .scheduler import CronScheduler
        return CronScheduler.is_due(self, at_time, tolerance_seconds)

    def __str__(self) -> str:
        return self.expression

    def __repr__(self) -> str:
        return f"CronExpression('{self.expression}')"


# ---------------------------------------------------------------------------
# CronParser — main entry point
# ---------------------------------------------------------------------------

class CronParser:
    """Parse and validate cron expressions."""

    # Field order for 5-field (standard), 6-field (with seconds), 7-field
    _FIELD_ORDER_5 = [
        FieldType.MINUTE,
        FieldType.HOUR,
        FieldType.DAY_OF_MONTH,
        FieldType.MONTH,
        FieldType.DAY_OF_WEEK,
    ]
    _FIELD_ORDER_6 = [
        FieldType.SECOND,
        FieldType.MINUTE,
        FieldType.HOUR,
        FieldType.DAY_OF_MONTH,
        FieldType.MONTH,
        FieldType.DAY_OF_WEEK,
    ]
    _FIELD_ORDER_7 = [
        FieldType.SECOND,
        FieldType.MINUTE,
        FieldType.HOUR,
        FieldType.DAY_OF_MONTH,
        FieldType.MONTH,
        FieldType.DAY_OF_WEEK,
        FieldType.YEAR,
    ]

    @classmethod
    def parse(cls, expression: str) -> CronExpression:
        """
        Parse a cron expression string into a :class:`CronExpression`.

        Supports:
        - Standard 5-field:  ``MIN HOUR DOM MON DOW``
        - 6-field (seconds):  ``SEC MIN HOUR DOM MON DOW``
        - 7-field (seconds + year): ``SEC MIN HOUR DOM MON DOW YEAR``
        - Predefined macros: ``@yearly``, ``@monthly``, ``@weekly``,
          ``@daily``, ``@midnight``, ``@hourly``, ``@reboot``

        :raises CronParseError: on any parsing or validation error.
        """
        raw = expression.strip()

        # @reboot — special non-time trigger
        if raw.lower() == "@reboot":
            dummy = parse_field("*", FieldType.MINUTE)
            return CronExpression(
                expression=raw,
                minutes=dummy,
                hours=dummy,
                day_of_month=dummy,
                months=dummy,
                day_of_week=dummy,
                is_reboot=True,
                predefined="@reboot",
            )

        # Predefined macros
        predefined_key: Optional[str] = None
        lower = raw.lower()
        if lower in PREDEFINED_EXPRESSIONS:
            predefined_key = lower
            raw = PREDEFINED_EXPRESSIONS[lower]

        parts = raw.split()
        n = len(parts)
        if n == 5:
            order = cls._FIELD_ORDER_5
        elif n == 6:
            order = cls._FIELD_ORDER_6
        elif n == 7:
            order = cls._FIELD_ORDER_7
        else:
            raise CronParseError(
                f"Expected 5, 6, or 7 fields but got {n}",
                expression=expression,
            )

        parsed: dict = {}
        for field_type, token in zip(order, parts):
            try:
                parsed[field_type] = parse_field(token, field_type)
            except CronFieldError as exc:
                exc.expression = expression
                raise

        # Build CronExpression with mandatory 5-field core
        return CronExpression(
            expression=expression.strip(),
            minutes=parsed[FieldType.MINUTE],
            hours=parsed[FieldType.HOUR],
            day_of_month=parsed[FieldType.DAY_OF_MONTH],
            months=parsed[FieldType.MONTH],
            day_of_week=parsed[FieldType.DAY_OF_WEEK],
            seconds=parsed.get(FieldType.SECOND),
            years=parsed.get(FieldType.YEAR),
            predefined=predefined_key,
        )

    @classmethod
    def is_valid(cls, expression: str) -> bool:
        """Return True if *expression* can be parsed without errors."""
        try:
            cls.parse(expression)
            return True
        except CronParseError:
            return False

    @classmethod
    def validate(cls, expression: str) -> CronExpression:
        """
        Parse and return the expression, re-raising any error with extra context.
        Alias for :meth:`parse` that makes intent explicit.
        """
        return cls.parse(expression)
