# =============================================================================
# Author: Vladyslav Zaiets | https://sarmkadan.com
# CTO & Software Architect
# =============================================================================

"""Custom exceptions raised by cron-parser-py."""


class CronParseError(Exception):
    """Base class for all cron parsing errors."""

    def __init__(self, message: str, expression: str = "") -> None:
        self.expression = expression
        super().__init__(message)

    def __str__(self) -> str:
        if self.expression:
            return f"{super().__str__()} (expression: '{self.expression}')"
        return super().__str__()


class CronValidationError(CronParseError):
    """Raised when a cron expression fails structural or semantic validation."""

    def __init__(
        self,
        message: str,
        expression: str = "",
        field: str = "",
    ) -> None:
        self.field = field
        super().__init__(message, expression)

    def __str__(self) -> str:
        base = super().__str__()
        if self.field:
            return f"{base} [field: {self.field}]"
        return base


class CronFieldError(CronValidationError):
    """Raised when a specific field inside a cron expression contains an invalid value."""

    def __init__(
        self,
        message: str,
        field: str = "",
        value: str = "",
        expression: str = "",
    ) -> None:
        self.value = value
        super().__init__(message, expression, field)

    def __str__(self) -> str:
        base = CronParseError.__str__(self)
        parts = []
        if self.field:
            parts.append(f"field: {self.field}")
        if self.value:
            parts.append(f"value: '{self.value}'")
        if parts:
            return f"{base} [{', '.join(parts)}]"
        return base


class CronScheduleError(CronParseError):
    """Raised when a next-run or previous-run time cannot be determined."""

    pass
