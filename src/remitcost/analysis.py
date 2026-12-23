"""Comparisons, trends and data quality, built from stored observations.

Every function takes the frame returned by ``db.fetch_observations``, which holds one dataset.
Nothing here reads the database, fills a gap or converts a quote to another amount.
"""

from calendar import monthrange
from collections.abc import Iterable
from datetime import date, timedelta
from typing import NamedTuple

import pandas as pd

from remitcost.costs import Cost, transfer_cost
from remitcost.quality import STALE_QUOTE_DAYS, is_implausible, reference_age

FREQUENCY = {"synthetic": "daily", "survey": "quarterly", "manual": "irregular"}
BASES = ("outlay", "principal")
SERVICE = ["provider_id", "payment_method", "delivery_method"]
COST_COLUMNS = list(Cost.__dataclass_fields__)

# Reasons that prevent a quote from being ranked or used in a trend, most basic first.
BLOCKING = ("missing_fee", "missing_reference", "expired_reference", "implausible_rate")
# Warnings that travel with a usable quote.
WARNINGS = ("stale_reference", "date_only_reference", "stale_quote")
STALE = frozenset({"stale_reference", "stale_quote"})  # shown, but never in a headline


def add_costs(observations: pd.DataFrame) -> pd.DataFrame:
    """Add costs, comparable amounts, a blocking reason and warnings to each observation."""
    records = [_evaluate(row) for row in observations.itertuples(index=False)]
    names = [*COST_COLUMNS, "principal_fils", "outlay_fils", "reference_status"]
    names += ["reference_age_hours", "blocked_by", "warnings"]
    added = pd.DataFrame(records, columns=names, index=observations.index)
    for name in ("principal_fils", "outlay_fils"):
        added[name] = added[name].astype("Int64")
    for name in (*COST_COLUMNS, "reference_age_hours"):
        added[name] = added[name].astype("float64")
    return pd.concat([observations, added], axis=1)


def _evaluate(row) -> tuple:
    fee_fils = None if pd.isna(row.fee_fils) else int(row.fee_fils)
    reference = None if pd.isna(row.reference_rate_e6) else row.reference_rate_e6 / 1e6
    quoted = row.quoted_rate_e6 / 1e6
    added = row.fee_mode == "added"

    reasons, warnings = [], []
    status, hours = "missing", None
    if fee_fils is None:
        reasons.append("missing_fee")
    if reference is None:
        reasons.append("missing_reference")
    else:
        age = reference_age(row.observed_at, row.reference_as_of)
        status, hours = age.status, age.hours
        if status == "future":
            raise ValueError(f"observation {row.observation_id} has a future reference rate")
        if status == "expired":
            reasons.append("expired_reference")
            reference = None
        elif is_implausible(quoted, reference):
            reasons.append("implausible_rate")
        if status == "stale":
            warnings.append("stale_reference")
        if hours is None and status != "expired":
            warnings.append("date_only_reference")

    fee = None if fee_fils is None else fee_fils / 100
    cost = transfer_cost(row.amount_fils / 100, fee, row.fee_mode, quoted, reference)
    signed_fee = None if fee_fils is None else (fee_fils if added else -fee_fils)
    other = None if signed_fee is None else row.amount_fils + signed_fee
    principal, outlay = (row.amount_fils, other) if added else (other, row.amount_fils)
    values = [getattr(cost, name) for name in COST_COLUMNS]
    blocked_by = next((reason for reason in BLOCKING if reason in reasons), "")
    return (*values, principal, outlay, status, hours, blocked_by, tuple(warnings))


def stated_amounts(costed: pd.DataFrame) -> pd.DataFrame:
    """The amounts quotes were given for, each with the basis that its fee convention implies."""
    basis = costed["fee_mode"].map({"added": "principal", "deducted": "outlay"})
    keys = pd.DataFrame({"basis": basis, "amount": costed["amount_fils"] / 100})
    return (
        keys.value_counts(sort=False)
        .rename("observations")
        .reset_index()
        .sort_values(["basis", "amount"], ignore_index=True)
    )


def usability(costed: pd.DataFrame) -> dict[str, int]:
    """Split a dataset by what its quotes can be used for. The last three add up to the first."""
    usable = costed["blocked_by"] == ""
    fresh = usable & (costed["reference_status"] == "fresh")
    return {
        "observations": len(costed),
        "fresh": int(fresh.sum()),
        "stale": int((usable & ~fresh).sum()),
        "unusable": int((~usable).sum()),
    }


def comparable_amounts(costed: pd.DataFrame, basis: str) -> list[float]:
    """AED amounts for which this basis has at least one quote."""
    fils = costed[_basis_column(basis)].dropna().unique()
    return [int(value) / 100 for value in sorted(fils)]


class Comparison(NamedTuple):
    """Services at one amount in one period. Every table names its reason for being apart.

    Costs that share one reference rate are in order of cost. Others are in alphabetical order,
    because an order by cost would suggest a ranking.
    """

    headline: pd.DataFrame  # fresh; ``rank`` is empty unless like for like
    stale: pd.DataFrame  # usable, but the quote or its reference rate is old: never ranked
    excluded: pd.DataFrame  # no usable cost, or not comparable

    @property
    def benchmarks(self) -> pd.DataFrame:
        """The reference rates behind the headline costs, and how many costs use each."""
        keys = ["reference_source", "reference_rate_e6"]
        counts = self.headline.groupby(keys, sort=True).size()
        return counts.rename("quotes").reset_index()

    @property
    def like_for_like(self) -> bool:
        """Costs share one yardstick only if they share one reference rate."""
        return _one_benchmark(self.headline)


def _one_benchmark(quotes: pd.DataFrame) -> bool:
    return len(quotes[["reference_source", "reference_rate_e6"]].drop_duplicates()) <= 1


def _in_order(quotes: pd.DataFrame) -> pd.DataFrame:
    first = "rounded" if _one_benchmark(quotes) else "provider_name"
    return quotes.sort_values([first, *SERVICE], kind="stable", ignore_index=True)


def compare(
    costed: pd.DataFrame,
    amount: float,
    basis: str,
    start: str,
    end: str,
    *,
    current_from: str | None = None,
    payment_method: str | None = None,
    delivery_method: str | None = None,
) -> Comparison:
    """Compare services by cost at one comparable amount within a period (dates inclusive).

    Uses each service's last usable quote. A quote stated at this amount on the other basis is
    left out, because converting it would assume a fee that was not observed. Quotes observed
    before ``current_from`` count as stale.
    """
    column = _basis_column(basis)
    fils = _to_fils(amount)
    _check_period(start, end)
    chosen = costed
    if payment_method is not None:
        chosen = chosen[chosen["payment_method"] == payment_method]
    if delivery_method is not None:
        chosen = chosen[chosen["delivery_method"] == delivery_method]

    # A quote with an unknown fee has only one known amount: the one stated.
    matches = (chosen[column] == fils).fillna(False).astype(bool)
    stated = chosen["amount_fils"] == fils
    in_period = chosen["observed_on"].between(start, end)

    usable = chosen[matches & in_period & (chosen["blocked_by"] == "")]
    latest = (
        usable.sort_values(["observed_at", "observation_id"], kind="stable")
        .groupby(SERVICE, sort=False)
        .tail(1)
        .copy()
    )
    old = latest["observed_on"] < (current_from or start)
    latest["warnings"] = [
        (*warnings, "stale_quote") if is_old else warnings
        for warnings, is_old in zip(latest["warnings"], old, strict=True)
    ]
    # Costs equal to a millionth of a dirham share a rank.
    latest["rounded"] = latest["total_cost"].round(6)
    is_stale = latest["warnings"].map(lambda names: not STALE.isdisjoint(names)).astype(bool)
    headline = _in_order(latest[~is_stale])
    stale = _in_order(latest[is_stale]).drop(columns="rounded")
    headline["rank"] = headline.pop("rounded").rank(method="min").astype("Int64")
    result = Comparison(headline, stale, _left_out(chosen, latest, matches, stated, in_period))
    if not result.like_for_like:
        headline["rank"] = pd.NA
    return result


def _left_out(
    chosen: pd.DataFrame,
    latest: pd.DataFrame,
    matches: pd.Series,
    stated: pd.Series,
    in_period: pd.Series,
) -> pd.DataFrame:
    """List each unusable or incomparable quote, and each service with no quote, with a reason."""
    left_out = chosen[in_period & (matches | stated)]
    left_out = left_out[(left_out["blocked_by"] != "") | ~matches[left_out.index]].copy()
    # An older unusable quote no longer matters once the service has a newer usable one.
    used_at = latest.set_index(SERVICE)["observed_at"].to_dict()
    services = left_out[SERVICE].itertuples(index=False, name=None)
    current = [
        when >= used_at.get(service, "")
        for service, when in zip(services, left_out["observed_at"], strict=True)
    ]
    left_out = left_out[pd.Series(current, index=left_out.index, dtype=bool)].copy()
    left_out["reason"] = left_out["blocked_by"].where(
        left_out["blocked_by"] != "", "different_amount_basis"
    )
    columns = [*SERVICE, "provider_name", "observed_at", "observed_on", "reason"]
    known = chosen[matches | stated].drop_duplicates(SERVICE)
    present = pd.MultiIndex.from_frame(chosen[in_period & (matches | stated)][SERVICE])
    absent = known[~pd.MultiIndex.from_frame(known[SERVICE]).isin(present)].copy()
    absent["observed_at"] = absent["observed_on"] = None
    absent["reason"] = "no_observation"
    excluded = pd.DataFrame(
        [*left_out[columns].itertuples(index=False), *absent[columns].itertuples(index=False)],
        columns=columns,
    )
    return excluded.sort_values(["reason", *SERVICE], ignore_index=True)


def compare_on(
    costed: pd.DataFrame, amount: float, basis: str, day: str, **filters: str | None
) -> Comparison:
    """Compare on a date (daily or irregular data) or in its calendar quarter (survey data).

    A daily comparison also shows quotes up to three days old, apart from the headline.
    """
    start, end = comparison_period(costed, day)
    current_from = start if _frequency(costed) == "quarterly" else day
    return compare(costed, amount, basis, start, end, current_from=current_from, **filters)


def comparison_period(costed: pd.DataFrame, day: str) -> tuple[str, str]:
    """The dates whose quotes a comparison on this day may show."""
    if _frequency(costed) == "quarterly":
        return quarter_bounds(day)
    chosen = date.fromisoformat(day)
    days_back = min(STALE_QUOTE_DAYS, (chosen - date.min).days)  # the calendar starts in year 1
    return (chosen - timedelta(days=days_back)).isoformat(), day


def trend(costed: pd.DataFrame, amount: float, basis: str, start: str, end: str) -> pd.DataFrame:
    """One row per service and period, at the dataset's own frequency.

    ``status`` is "observed", "excluded" (only unusable quotes) or "missing". Costs are empty
    unless it is "observed". Irregular data has no expected periods, so none can be missing.
    """
    _check_period(start, end)
    frequency = _frequency(costed)
    fils = _to_fils(amount)
    matches = (costed[_basis_column(basis)] == fils).fillna(False).astype(bool)
    # A blank fee hides whether the quote is on this basis, so keep it if stated at this amount.
    unknown = (costed["amount_fils"] == fils) & costed["fee_fils"].isna()
    # Only services with a known quote at this amount belong here; a blank fee cannot prove it.
    services = pd.MultiIndex.from_frame(costed[matches][SERVICE]).unique()
    series = costed[(matches | unknown) & costed["observed_on"].between(start, end)].copy()
    series = series[pd.MultiIndex.from_frame(series[SERVICE]).isin(services)]
    periods = [period_of(day, frequency) for day in series["observed_on"]]
    series["period"] = pd.Series(periods, index=series.index, dtype="str")
    series["usable"] = series["blocked_by"] == ""
    last = (
        series.sort_values(["usable", "observed_at", "observation_id"], kind="stable")
        .groupby([*SERVICE, "period"], sort=False)
        .tail(1)
        .copy()
    )
    last["status"] = last["usable"].map({True: "observed", False: "excluded"})
    last.loc[~last["usable"], COST_COLUMNS] = float("nan")

    if frequency != "irregular":
        expected = [
            (*service, period)
            for service in services
            for period in _expected_periods(costed, matches, service, start, end, frequency)
        ]
        grid = pd.DataFrame(expected, columns=[*SERVICE, "period"], dtype="str")
        last = grid.merge(last, how="left", on=[*SERVICE, "period"])
        last["status"] = last["status"].fillna("missing")
        last["provider_name"] = last["provider_id"].map(
            costed.drop_duplicates("provider_id").set_index("provider_id")["provider_name"]
        )
    keep = [*SERVICE, "provider_name", "period", "status", "blocked_by", "observed_on"]
    keep += ["quoted_rate_e6", "reference_rate_e6", "reference_status"]
    keep += ["reported_cost_bp", "warnings", *COST_COLUMNS]
    return last[keep].sort_values([*SERVICE, "period"], ignore_index=True)


def summarise_trend(points: pd.DataFrame, basis: str) -> pd.DataFrame:
    """Median cost per service, from fresh reference rates only, with the counts behind it."""
    cost = {"outlay": "cost_to_outlay", "principal": "cost_to_principal"}[_checked(basis)]
    rows = []
    for service, group in points.groupby(SERVICE, sort=True):
        observed = group["status"] == "observed"
        fresh = observed & (group["reference_status"] == "fresh")
        rows.append(
            {
                **dict(zip(SERVICE, service, strict=True)),
                "provider_name": group["provider_name"].iloc[0],
                "median_cost": group.loc[fresh, cost].median() if fresh.any() else None,
                "used": int(fresh.sum()),
                "stale": int((observed & ~fresh).sum()),
                "excluded": int((group["status"] == "excluded").sum()),
                "missing": int((group["status"] == "missing").sum()),
                "expected": len(group),
            }
        )
    columns = [*SERVICE, "provider_name", "median_cost"]
    return pd.DataFrame(
        rows, columns=[*columns, "used", "stale", "excluded", "missing", "expected"]
    )


def quality_counts(costed: pd.DataFrame, issues: pd.DataFrame) -> pd.DataFrame:
    """Count observations by problem and provider, and rows refused at import by reason.

    One observation can have several problems. Refused rows have no provider, because the
    provider cell may itself be wrong.
    """
    found: list[tuple[str, str, str]] = []
    for row in costed.itertuples(index=False):
        problems = [*row.warnings, *_problems(row)]
        found += [("observation", problem, row.provider_id) for problem in problems]
    found += [("import", code, "") for code in issues["code"]]
    columns = ["stage", "problem", "provider_id"]
    counts = pd.DataFrame(found, columns=columns).value_counts(sort=False)
    return counts.rename("count").reset_index().sort_values(columns, ignore_index=True)


def _problems(row) -> Iterable[str]:
    if pd.isna(row.fee_fils):
        yield "missing_fee"
    if row.reference_status == "missing":
        yield "missing_reference"
    elif row.reference_status == "expired":
        yield "expired_reference"
    elif is_implausible(row.quoted_rate_e6, row.reference_rate_e6):
        yield "implausible_rate"


def period_of(day: str, frequency: str) -> str:
    """'2025-08-20' for daily or irregular data, '2025-Q3' for quarterly data."""
    if frequency != "quarterly":
        return day
    return f"{day[:4]}-Q{(int(day[5:7]) + 2) // 3}"


def period_start(period: str) -> str:
    """The first date of a period named by ``period_of``."""
    if "Q" not in period:
        return period
    year, quarter = period.split("-Q")
    return f"{year}-{3 * int(quarter) - 2:02}-01"


def quarter_bounds(day: str) -> tuple[str, str]:
    """First and last date of the calendar quarter. Works for every date, unlike pandas."""
    start = period_start(period_of(day, "quarterly"))
    year, last_month = start[:4], int(start[5:7]) + 2
    return start, f"{year}-{last_month:02}-{monthrange(int(year), last_month)[1]}"


def _expected_periods(
    costed: pd.DataFrame,
    matches: pd.Series,
    service: tuple[str, ...],
    start: str,
    end: str,
    frequency: str,
) -> list[str]:
    """Periods in which a service should have a quote.

    Daily data: every day of the dataset inside the range. Survey data: from the first to the
    last quarter in which that service was surveyed, because surveys add and drop services.
    """
    days = costed["observed_on"]
    if frequency == "quarterly":
        mine = matches & (costed[SERVICE] == list(service)).all(axis=1)
        days = days[mine]
    first, last = max(days.min(), start), min(days.max(), end)
    if first > last:
        return []
    if frequency == "daily":
        return [day.date().isoformat() for day in pd.date_range(first, last, freq="D")]
    return [f"{q.year}-Q{q.quarter}" for q in pd.period_range(first, last, freq="Q")]


def _frequency(costed: pd.DataFrame) -> str:
    kinds = costed["data_kind"].unique()
    if len(kinds) > 1:
        raise ValueError(f"datasets must not be combined: {sorted(kinds)}")
    return FREQUENCY[kinds[0]] if len(kinds) else "irregular"


def _basis_column(basis: str) -> str:
    return f"{_checked(basis)}_fils"


def _checked(basis: str) -> str:
    if basis not in BASES:
        raise ValueError(f"basis must be one of {BASES}, got {basis!r}")
    return basis


def _to_fils(amount: float) -> int:
    fils = round(amount * 100)
    if fils <= 0 or abs(amount * 100 - fils) > 1e-6:
        raise ValueError(f"amount must be positive with at most 2 decimals, got {amount}")
    return fils


def _check_period(start: str, end: str) -> None:
    if date.fromisoformat(start) > date.fromisoformat(end):
        raise ValueError(f"start {start} is after end {end}")
