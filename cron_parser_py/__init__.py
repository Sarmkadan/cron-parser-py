# =============================================================================
# Author: Vladyslav Zaiets | https://sarmkadan.com
# CTO & Software Architect
# =============================================================================

"""
cron-parser-py
==============

Parse cron expressions, describe them in plain English, and calculate
next / previous run times — all with zero external dependencies.

Quick start::

    from cron_parser_py import CronParser

    expr = CronParser.parse("0 9 * * MON-FRI")
    print(expr.description())          # At 9:00 AM, Monday through Friday
    print(expr.next_run())             # next datetime object
    print(expr.next_runs(3))           # list of next 3 datetimes

    # Module-level convenience wrappers
    from cron_parser_py import describe, next_run, is_valid

    describe("*/15 * * * *")           # "Every 15 minutes"
    next_run("0 0 1 * *")              # next 1st of the month at midnight
    is_valid("not a cron")             # False
"""

from .descriptor import CronDescriptor
from .exceptions import (
    CronFieldError,
    CronParseError,
    CronScheduleError,
    CronValidationError,
)
from .fields import (
    DOW_NAMES_LONG,
    DOW_NAMES_SHORT,
    MONTH_NAMES_LONG,
    MONTH_NAMES_SHORT,
    ORDINALS,
    FieldType,
    ParsedField,
)
from .parser import CronExpression, CronParser
from .scheduler import CronScheduler
from .validator import CronValidator

__version__ = "1.0.0"
__author__ = "Vladyslav Zaiets"
__email__ = "rutova2@gmail.com"
__url__ = "https://sarmkadan.com"

__all__ = [
    # Core classes
    "CronParser",
    "CronExpression",
    "CronDescriptor",
    "CronScheduler",
    "CronValidator",
    # Field types
    "FieldType",
    "ParsedField",
    # Exceptions
    "CronParseError",
    "CronValidationError",
    "CronFieldError",
    "CronScheduleError",
    # Convenience functions
    "parse",
    "describe",
    "next_run",
    "next_runs",
    "previous_run",
    "is_valid",
    "is_due",
    # Constants
    "MONTH_NAMES_SHORT",
    "MONTH_NAMES_LONG",
    "DOW_NAMES_SHORT",
    "DOW_NAMES_LONG",
    "ORDINALS",
    "__version__",
]


# ---------------------------------------------------------------------------
# Module-level convenience wrappers
# ---------------------------------------------------------------------------

def parse(expression: str) -> CronExpression:
    """Parse a cron expression string and return a :class:`CronExpression`.

    :raises CronParseError: if the expression is syntactically invalid.
    """
    return CronParser.parse(expression)


def describe(expression: str) -> str:
    """Return a human-readable English description of *expression*.

    :raises CronParseError: if the expression is syntactically invalid.
    """
    return CronParser.parse(expression).description()


def next_run(expression: str, from_time=None):
    """Return the next scheduled :class:`~datetime.datetime` for *expression*.

    :param expression: cron expression string
    :param from_time: reference datetime (default: now)
    :raises CronParseError: if the expression is invalid.
    :raises CronScheduleError: if no run time is found within 5 years.
    """
    return CronParser.parse(expression).next_run(from_time)


def next_runs(expression: str, count: int = 5, from_time=None):
    """Return the next *count* scheduled run times for *expression*.

    :param expression: cron expression string
    :param count: number of future run times to return
    :param from_time: reference datetime (default: now)
    """
    return CronParser.parse(expression).next_runs(count, from_time)


def previous_run(expression: str, from_time=None):
    """Return the most recent run time before *from_time*.

    :param expression: cron expression string
    :param from_time: reference datetime (default: now)
    """
    return CronParser.parse(expression).previous_run(from_time)


def is_valid(expression: str) -> bool:
    """Return True if *expression* is a syntactically valid cron string."""
    return CronParser.is_valid(expression)


def is_due(expression: str, at_time=None, tolerance_seconds: int = 0) -> bool:
    """Return True if *expression* would fire at *at_time* (default: now).

    :param expression: cron expression string
    :param at_time: moment to test (default: now)
    :param tolerance_seconds: allow this many seconds of clock drift
    """
    return CronParser.parse(expression).is_due(at_time, tolerance_seconds)
