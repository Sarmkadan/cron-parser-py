# =============================================================================
# Author: Vladyslav Zaiets | https://sarmkadan.com
# CTO & Software Architect
# =============================================================================

"""Field type definitions, constants, and the ParsedField data structure."""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple


# ---------------------------------------------------------------------------
# Name tables
# ---------------------------------------------------------------------------

MONTH_NAMES_SHORT: List[str] = [
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
    "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
]

MONTH_NAMES_LONG: List[str] = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

# Cron convention: 0 = Sunday … 6 = Saturday (7 is also accepted as Sunday)
DOW_NAMES_SHORT: List[str] = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]

DOW_NAMES_LONG: List[str] = [
    "Sunday", "Monday", "Tuesday", "Wednesday",
    "Thursday", "Friday", "Saturday",
]

ORDINALS: Dict[int, str] = {
    1: "1st",  2: "2nd",  3: "3rd",  4: "4th",  5: "5th",
    6: "6th",  7: "7th",  8: "8th",  9: "9th",  10: "10th",
    11: "11th", 12: "12th", 13: "13th", 14: "14th", 15: "15th",
    16: "16th", 17: "17th", 18: "18th", 19: "19th", 20: "20th",
    21: "21st", 22: "22nd", 23: "23rd", 24: "24th", 25: "25th",
    26: "26th", 27: "27th", 28: "28th", 29: "29th", 30: "30th", 31: "31st",
}

OCCURRENCE_NAMES: Dict[int, str] = {
    1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth",
}


# ---------------------------------------------------------------------------
# Field type enum
# ---------------------------------------------------------------------------

class FieldType(Enum):
    SECOND = "second"
    MINUTE = "minute"
    HOUR = "hour"
    DAY_OF_MONTH = "day_of_month"
    MONTH = "month"
    DAY_OF_WEEK = "day_of_week"
    YEAR = "year"


# ---------------------------------------------------------------------------
# Field definition (static metadata per field type)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FieldDefinition:
    field_type: FieldType
    min_value: int
    max_value: int
    names: Optional[List[str]] = None
    supports_l: bool = False
    supports_w: bool = False
    supports_hash: bool = False
    supports_question: bool = False


FIELD_DEFINITIONS: Dict[FieldType, FieldDefinition] = {
    FieldType.SECOND: FieldDefinition(FieldType.SECOND, 0, 59),
    FieldType.MINUTE: FieldDefinition(FieldType.MINUTE, 0, 59),
    FieldType.HOUR: FieldDefinition(FieldType.HOUR, 0, 23),
    FieldType.DAY_OF_MONTH: FieldDefinition(
        FieldType.DAY_OF_MONTH, 1, 31,
        supports_l=True, supports_w=True, supports_question=True,
    ),
    FieldType.MONTH: FieldDefinition(
        FieldType.MONTH, 1, 12,
        names=MONTH_NAMES_SHORT,
    ),
    FieldType.DAY_OF_WEEK: FieldDefinition(
        FieldType.DAY_OF_WEEK, 0, 7,
        names=DOW_NAMES_SHORT,
        supports_l=True, supports_hash=True, supports_question=True,
    ),
    FieldType.YEAR: FieldDefinition(FieldType.YEAR, 1970, 2099),
}

# Predefined macro → equivalent 5-field expression
PREDEFINED_EXPRESSIONS: Dict[str, str] = {
    "@yearly":   "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly":  "0 0 1 * *",
    "@weekly":   "0 0 * * 0",
    "@daily":    "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly":   "0 * * * *",
}


# ---------------------------------------------------------------------------
# ParsedField — the result of parsing a single cron field
# ---------------------------------------------------------------------------

@dataclass
class ParsedField:
    """Fully parsed representation of one cron field."""

    field_type: FieldType
    expression: str                        # original token (e.g. "*/5", "MON-FRI")

    is_wildcard: bool = False              # plain '*'
    is_any: bool = False                   # '?' (day fields only)

    values: Optional[Set[int]] = None      # concrete matching integers
    step: Optional[int] = None             # step used in */N or a-b/N

    # day-of-month specials
    last_day: bool = False                 # L
    last_weekday: bool = False             # LW
    nearest_weekday: Optional[int] = None  # nW

    # day-of-week specials
    last_nth_weekday: Optional[int] = None          # nL  (last Nth weekday of month)
    nth_weekday: Optional[Tuple[int, int]] = None   # n#m (Nth occurrence of weekday)

    # ------------------------------------------------------------------
    def matches(self, value: int) -> bool:
        """Return True if this field matches *value*."""
        if self.is_wildcard or self.is_any:
            return True
        return value in (self.values or set())

    @property
    def all_values(self) -> Set[int]:
        """Return the full set of matching integers (expanding wildcards)."""
        if self.is_wildcard or self.is_any:
            defn = FIELD_DEFINITIONS[self.field_type]
            return set(range(defn.min_value, defn.max_value + 1))
        return self.values or set()

    @property
    def is_simple_wildcard(self) -> bool:
        return self.is_wildcard or self.is_any

    def __repr__(self) -> str:
        return f"ParsedField({self.field_type.value}, '{self.expression}')"


# ---------------------------------------------------------------------------
# Name → number helpers
# ---------------------------------------------------------------------------

def month_name_to_number(name: str) -> Optional[int]:
    """Convert a month name (short or long, any case) to 1-based index."""
    upper = name.upper()
    if upper in MONTH_NAMES_SHORT:
        return MONTH_NAMES_SHORT.index(upper) + 1
    for i, long in enumerate(MONTH_NAMES_LONG):
        if long.upper() == upper:
            return i + 1
    return None


def dow_name_to_number(name: str) -> Optional[int]:
    """Convert a day-of-week name to 0-based cron index (0 = Sunday)."""
    upper = name.upper()
    if upper in DOW_NAMES_SHORT:
        return DOW_NAMES_SHORT.index(upper)
    for i, long in enumerate(DOW_NAMES_LONG):
        if long.upper() == upper:
            return i
    return None
