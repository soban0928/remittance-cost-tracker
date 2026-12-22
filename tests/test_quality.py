"""Age of reference rates and plausibility limits, at and around each boundary."""

import pytest

from remitcost.quality import is_implausible, reference_age


@pytest.mark.parametrize(
    ("observed_at", "as_of", "status", "hours"),
    [
        ("2026-01-05T06:00:00Z", "2026-01-05T06:00:00Z", "fresh", 0),
        ("2026-01-06T06:00:00Z", "2026-01-05T06:00:00Z", "fresh", 24),
        ("2026-01-06T06:00:01Z", "2026-01-05T06:00:00Z", "stale", 24 + 1 / 3600),
        ("2026-01-09T06:00:00Z", "2026-01-05T06:00:00Z", "stale", 96),
        ("2026-01-09T06:00:01Z", "2026-01-05T06:00:00Z", "expired", 96 + 1 / 3600),
        ("2026-01-05T06:00:00Z", "2026-01-05T06:00:01Z", "future", -1 / 3600),
    ],
)
def test_limits_with_times(observed_at, as_of, status, hours):
    age = reference_age(observed_at, as_of)
    assert age.status == status
    assert age.hours == pytest.approx(hours)


@pytest.mark.parametrize(
    ("observed_at", "as_of", "status"),
    [
        ("2026-01-05", "2026-01-05", "fresh"),
        ("2026-01-05", "2026-01-04", "stale"),
        ("2026-01-05", "2026-01-02", "stale"),  # Friday to Monday
        ("2026-01-05", "2026-01-01", "expired"),
        ("2026-01-05", "2026-01-06", "future"),
        ("2026-01-05T06:00:00Z", "2026-01-05", "fresh"),
        ("2026-01-05T19:59:59Z", "2026-01-05", "fresh"),  # one second to midnight in Dubai
        ("2026-01-05T20:00:00Z", "2026-01-05", "stale"),  # already the 6th in Dubai
        ("2026-01-05", "2026-01-05T20:00:00Z", "future"),
    ],
)
def test_limits_without_times_never_invent_hours(observed_at, as_of, status):
    age = reference_age(observed_at, as_of)
    assert age.status == status
    assert age.hours is None


@pytest.mark.parametrize(
    ("quoted", "implausible"), [(88, False), (88.01, True), (72, False), (71.99, True), (8, True)]
)
def test_implausible_is_more_than_ten_percent(quoted, implausible):
    assert is_implausible(quoted, 80) is implausible
