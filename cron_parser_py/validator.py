# =============================================================================
# Author: Vladyslav Zaiets | https://sarmkadan.com
# CTO & Software Architect
# =============================================================================

"""Deep validation of parsed CronExpression objects."""

from __future__ import annotations

from typing import List, Optional, Tuple

from .exceptions import CronValidationError
from .fields import FIELD_DEFINITIONS, FieldType, ParsedField
from .parser import CronExpression


# ---------------------------------------------------------------------------
# Individual field validators
# ---------------------------------------------------------------------------

def _validate_field_values(field: ParsedField) -> List[str]:
    """Return a list of error messages for out-of-range values in *field*."""
    errors: List[str] = []
    defn = FIELD_DEFINITIONS[field.field_type]

    if field.values:
        for v in field.values:
            if v < defn.min_value or v > defn.max_value:
                errors.append(
                    f"{field.field_type.value}: value {v} is outside "
                    f"[{defn.min_value}–{defn.max_value}]"
                )
    return errors


def _validate_dom_field(field: ParsedField) -> List[str]:
    """Validate day-of-month field including special modifiers."""
    errors: List[str] = []

    if field.nearest_weekday is not None:
        if field.nearest_weekday < 1 or field.nearest_weekday > 31:
            errors.append(
                f"day_of_month: nearest-weekday target {field.nearest_weekday} "
                f"is outside [1–31]"
            )

    errors.extend(_validate_field_values(field))
    return errors


def _validate_dow_field(field: ParsedField) -> List[str]:
    """Validate day-of-week field including # and L modifiers."""
    errors: List[str] = []

    if field.last_nth_weekday is not None:
        if field.last_nth_weekday < 0 or field.last_nth_weekday > 6:
            errors.append(
                f"day_of_week: last-weekday value {field.last_nth_weekday} "
                f"is outside [0–6]"
            )

    if field.nth_weekday is not None:
        dow_val, occurrence = field.nth_weekday
        if dow_val < 0 or dow_val > 6:
            errors.append(
                f"day_of_week: weekday {dow_val} in '#' expression is outside [0–6]"
            )
        if occurrence < 1 or occurrence > 5:
            errors.append(
                f"day_of_week: occurrence {occurrence} in '#' expression "
                f"must be between 1 and 5"
            )

    errors.extend(_validate_field_values(field))
    return errors


def _validate_step(field: ParsedField) -> List[str]:
    """Check that the step value makes sense for the field's range."""
    errors: List[str] = []
    if field.step is not None:
        defn = FIELD_DEFINITIONS[field.field_type]
        range_size = defn.max_value - defn.min_value + 1
        if field.step > range_size:
            errors.append(
                f"{field.field_type.value}: step {field.step} exceeds the "
                f"field range ({range_size})"
            )
    return errors


# ---------------------------------------------------------------------------
# Cross-field validators
# ---------------------------------------------------------------------------

def _validate_dom_dow_exclusivity(expr: CronExpression) -> List[str]:
    """
    Warn when both day-of-month and day-of-week carry non-wildcard, non-? values.
    This is valid (OR semantics), but worth surfacing as an info-level note.
    Kept as a no-op in strict mode to avoid false positives.
    """
    return []


def _validate_reachable_dates(expr: CronExpression) -> List[str]:
    """Detect month/day combinations that can never occur (e.g. Feb 30)."""
    errors: List[str] = []

    if expr.months.is_wildcard or expr.day_of_month.is_wildcard:
        return errors
    if expr.day_of_month.last_day or expr.day_of_month.last_weekday:
        return errors
    if expr.day_of_month.nearest_weekday is not None:
        return errors

    import calendar as cal

    months = sorted(expr.months.values or set())
    days = sorted(expr.day_of_month.values or set())

    if not months or not days:
        return errors

    # Check that at least one (month, day) pair can actually exist
    valid_pair_exists = False
    for m in months:
        max_day = cal.monthrange(2000, m)[1]  # use a non-leap year for conservatism
        for d in days:
            if d <= max_day:
                valid_pair_exists = True
                break
        if valid_pair_exists:
            break

    if not valid_pair_exists:
        errors.append(
            "The combination of month(s) and day(s) can never produce a valid date "
            f"(months={months}, days={days})"
        )

    return errors


# ---------------------------------------------------------------------------
# Public validator
# ---------------------------------------------------------------------------

class CronValidator:
    """Validate a parsed :class:`CronExpression` and collect diagnostic messages."""

    @staticmethod
    def validate(expr: CronExpression, strict: bool = False) -> List[str]:
        """
        Validate *expr* and return a list of error / warning strings.

        When *strict* is True, unreachable date combinations also raise an error.
        Returns an empty list if everything is valid.
        """
        errors: List[str] = []

        field_validators = [
            (expr.minutes,      _validate_field_values),
            (expr.hours,        _validate_field_values),
            (expr.day_of_month, _validate_dom_field),
            (expr.months,       _validate_field_values),
            (expr.day_of_week,  _validate_dow_field),
        ]

        for f, validator in field_validators:
            errors.extend(validator(f))
            errors.extend(_validate_step(f))

        if expr.seconds:
            errors.extend(_validate_field_values(expr.seconds))
        if expr.years:
            errors.extend(_validate_field_values(expr.years))

        if strict:
            errors.extend(_validate_reachable_dates(expr))

        return errors

    @staticmethod
    def assert_valid(expr: CronExpression, strict: bool = False) -> None:
        """
        Raise :class:`CronValidationError` if any errors are found.

        :param expr: parsed expression to validate
        :param strict: when True, also detect unreachable date combinations
        :raises CronValidationError: containing all collected error messages
        """
        errors = CronValidator.validate(expr, strict=strict)
        if errors:
            raise CronValidationError(
                "Cron expression validation failed:\n  " + "\n  ".join(errors),
                expression=expr.expression,
            )

    @staticmethod
    def get_warnings(expr: CronExpression) -> List[str]:
        """Return advisory warnings that do not constitute hard errors."""
        warnings: List[str] = []

        dom = expr.day_of_month
        dow = expr.day_of_week
        dom_specified = not (dom.is_wildcard or dom.is_any)
        dow_specified = not (dow.is_wildcard or dow.is_any)

        if dom_specified and dow_specified:
            warnings.append(
                "Both day-of-month and day-of-week are specified; "
                "a date matches if either condition is satisfied (OR semantics)."
            )

        return warnings
