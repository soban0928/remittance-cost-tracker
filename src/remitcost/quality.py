"""Reference-rate age and plausibility rules (docs/DATA_PROVENANCE.md, section 6)."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

FRESH_HOURS = 24
CARRY_HOURS = 96
# Without a time of day, n calendar days can mean almost (n + 1) x 24 hours. Three days is
# the most that is certain to stay within 96 hours, and it covers Friday to Monday.
CARRY_DAYS = 3
IMPLAUSIBLE_DEVIATION = 0.10
STALE_QUOTE_DAYS = 3
DUBAI_OFFSET = timedelta(hours=4)


@dataclass(frozen=True, slots=True)
class ReferenceAge:
    """How a reference rate relates in time to a quote."""

    status: str  # "fresh", "stale", "expired" or "future"
    hours: float | None  # None when either side gives only a date
    days: int  # calendar days in Dubai


def reference_age(observed_at: str, as_of: str) -> ReferenceAge:
    """Classify a reference rate. Dates without times are compared as dates."""
    days = (dubai_date(observed_at) - dubai_date(as_of)).days
    if len(observed_at) == len(as_of) == 20:
        seconds = (_instant(observed_at) - _instant(as_of)).total_seconds()
        hours = seconds / 3600
        status = _classify(hours, FRESH_HOURS, CARRY_HOURS)
        return ReferenceAge(status, hours, days)
    return ReferenceAge(_classify(days, 0, CARRY_DAYS), None, days)


def _classify(age: float, fresh: float, carry: float) -> str:
    if age < 0:
        return "future"
    if age <= fresh:
        return "fresh"
    return "stale" if age <= carry else "expired"


def is_implausible(quoted_rate: float, reference_rate: float) -> bool:
    return abs(quoted_rate - reference_rate) > IMPLAUSIBLE_DEVIATION * reference_rate


def dubai_date(value: str) -> date:
    """The calendar date of a stored value: as given, or in Dubai if it has a time."""
    if len(value) == 10:
        return date.fromisoformat(value)
    return (_instant(value) + DUBAI_OFFSET).date()


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value)
