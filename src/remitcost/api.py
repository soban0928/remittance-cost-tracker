"""Read-only HTTP API (docs/ARCHITECTURE.md, section 5).

Routes validate parameters, call ``analysis`` and name the results. They contain no SQL and no
formulas. Shares such as ``cost_to_outlay`` are fractions: 0.011 is 1.1%.
"""

import logging
import sqlite3
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

import pandas as pd
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from remitcost import analysis, costs, db

PREFIX = "/api/v1"
Dataset = Literal["synthetic", "survey", "manual"]
Basis = Literal["outlay", "principal"]
Category = Literal["bank", "exchange_house", "money_transfer_operator", "app"]
Payment = Literal["cash", "bank_account", "debit_card", "credit_card", "multiple", "unknown"]
Delivery = Literal["bank_deposit", "cash_pickup", "mobile_wallet"]
Amount = Annotated[Decimal, Field(gt=0, le=1_000_000, decimal_places=2, description="AED")]

log = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.field = status, code, message, field


# Parameters. Unknown ones are refused, so a misspelt filter cannot be silently ignored.


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class DatasetParams(Params):
    dataset: Dataset = Field(description="Datasets are never combined, so one must be named")


class ProviderParams(DatasetParams):
    category: Category | None = None


class PeriodParams(DatasetParams):
    start: date | None = Field(None, alias="from", description="First date, inclusive")
    end: date | None = Field(None, alias="to", description="Last date, inclusive")


class ObservationParams(PeriodParams):
    provider_id: str | None = None
    amount: Amount | None = Field(None, description="AED, as stated in the quote")
    limit: int = Field(100, ge=1, le=1000)
    offset: int = Field(0, ge=0, le=10_000_000)


class ServiceParams(Params):
    amount: Amount
    basis: Basis = Field("outlay", description="outlay: all the sender pays; principal: converted")
    payment_method: Payment | None = None
    delivery_method: Delivery | None = None


class ComparisonParams(ServiceParams, DatasetParams):
    day: date | None = Field(
        None, alias="date", description="Default: the dataset's latest observation date"
    )


class TrendParams(ServiceParams, PeriodParams):
    provider_id: str | None = None


class AnnualParams(Params):
    monthly_amount: Amount
    first_cost: float = Field(ge=-1, le=1, allow_inf_nan=False, description="0.011 is 1.1%")
    second_cost: float = Field(ge=-1, le=1, allow_inf_nan=False)


# Responses


class DatasetResponse(BaseModel):
    dataset: Dataset
    is_synthetic: bool
    frequency: Literal["daily", "quarterly", "irregular"]


class Provider(BaseModel):
    provider_id: str
    name: str
    category: Category
    observations: int


class Providers(DatasetResponse):
    providers: list[Provider]


class StatedAmount(BaseModel):
    basis: Basis
    amount: float
    observations: int


class Period(BaseModel):
    label: str
    last_observed_on: str


class Source(BaseModel):
    file_name: str
    source_name: str
    source_url: str
    licence: str
    attribution: str
    notes: str
    retrieved_on: str
    rows_read: int
    rows_inserted: int
    rows_duplicate: int
    rows_rejected: int


class DatasetSummary(DatasetResponse):
    observations: int
    providers: int
    first_date: str | None
    last_date: str | None
    amounts: list[StatedAmount]
    periods: list[Period]
    sources: list[Source]


class Datasets(BaseModel):
    datasets: list[DatasetSummary]


class Service(BaseModel):
    provider_id: str
    provider_name: str
    payment_method: Payment
    delivery_method: Delivery


class Quote(Service):
    observation_id: int
    source_ref: str
    observed_at: str = Field(description="A date if the source gives no time, otherwise UTC")
    observed_on: str = Field(description="Date in Dubai")
    stated_amount: float
    fee_mode: Literal["added", "deducted"]
    fee: float | None
    quoted_rate: float
    reference_rate: float | None
    reference_source: str | None
    reference_as_of: str | None
    reference_status: Literal["fresh", "stale", "expired", "missing"]
    reference_age_hours: float | None = Field(description="null if either side has no time")
    principal: float | None
    outlay: float | None
    markup_rate: float | None
    markup_cost: float | None
    total_cost: float | None
    cost_to_principal: float | None
    cost_to_outlay: float | None
    effective_rate: float | None
    recipient_amount: float | None
    reported_markup_rate: float | None = Field(description="As published by the source")
    reported_cost_to_principal: float | None = Field(description="As published by the source")
    problem: str | None = Field(description="Why the quote cannot be compared, if it cannot")
    warnings: list[str]


class Observations(DatasetResponse):
    total: int
    limit: int
    offset: int
    observations: list[Quote]


class HeadlineQuote(Quote):
    rank: int | None = Field(description="null when the costs use different reference rates")


class Excluded(Service):
    observed_on: str | None
    reason: str


class Benchmark(BaseModel):
    reference_source: str
    reference_rate: float
    quotes: int


class ComparisonResponse(DatasetResponse):
    amount: float
    basis: Basis
    date: str
    period: str
    period_start: str
    period_end: str
    like_for_like: bool = Field(description="Every headline cost uses the same reference rate")
    benchmarks: list[Benchmark]
    headline: list[HeadlineQuote]
    stale: list[Quote] = Field(description="Usable but old. Not part of the headline")
    excluded: list[Excluded]


class TrendPoint(Service):
    period: str
    period_start: str
    status: Literal["observed", "excluded", "missing"]
    reason: str | None
    observed_on: str | None
    reference_status: str | None
    quoted_rate: float | None
    reference_rate: float | None
    total_cost: float | None
    cost_to_principal: float | None
    cost_to_outlay: float | None
    reported_cost_to_principal: float | None


class TrendSummary(Service):
    median_cost: float | None = Field(description="Fresh reference rates only, on this basis")
    used: int
    stale: int
    excluded: int
    missing: int
    expected: int


class Trends(DatasetResponse):
    amount: float
    basis: Basis
    first_date: str
    last_date: str
    summary: list[TrendSummary]
    points: list[TrendPoint]


class Problem(BaseModel):
    stage: Literal["observation", "import"]
    problem: str
    provider_id: str | None
    provider_name: str | None
    count: int


class RefusedRow(BaseModel):
    file_name: str
    row_number: int
    code: str
    field: str
    detail: str


class Usability(BaseModel):
    observations: int
    fresh: int
    stale: int
    unusable: int


class Quality(DatasetResponse):
    usability: Usability
    problems: list[Problem]
    refused_rows: list[RefusedRow]


class AnnualDifference(BaseModel):
    hypothetical: Literal[True] = True
    monthly_amount: float
    transfers_per_year: Literal[12] = 12
    first_cost: float
    second_cost: float
    first_annual_cost: float
    second_annual_cost: float
    annual_difference: float = Field(description="Second minus first, AED")


class ErrorDetail(BaseModel):
    code: Literal[
        "invalid_parameter",
        "not_found",
        "method_not_allowed",
        "database_unavailable",
        "internal_error",
    ]
    message: str
    field: str | None


class ErrorResponse(BaseModel):
    error: ErrorDetail


def create_app(database: Path) -> FastAPI:
    """Build the API for one database file, which is opened read-only for each request."""
    app = FastAPI(
        title="UAE to Pakistan remittance costs",
        version="1",
        description="Historical and synthetic cost observations. Read-only and informational: "
        "it moves no money, shows no live prices and recommends no provider.",
        responses={code: {"model": ErrorResponse} for code in (404, 422, 500, 503)},
    )
    _add_error_handlers(app)

    def load(dataset: str) -> pd.DataFrame:
        with closing(_open(database)) as conn:
            return analysis.add_costs(db.fetch_observations(conn, dataset))

    @app.get(f"{PREFIX}/datasets", response_model=Datasets)
    def datasets(query: Annotated[Params, Query()]) -> dict:
        """What each dataset holds: dates, amounts, sources and licences."""
        with closing(_open(database)) as conn:
            found = [
                _describe(kind, db.fetch_observations(conn, kind), db.fetch_batches(conn, kind))
                for kind in db.DATA_KINDS
            ]
        return {"datasets": found}

    @app.get(f"{PREFIX}/providers", response_model=Providers)
    def providers(query: Annotated[ProviderParams, Query()]) -> dict:
        """Registry entries that may appear in a dataset. Listing is not endorsement."""
        with closing(_open(database)) as conn:
            registry = db.fetch_providers(conn)
            observed = db.fetch_observations(conn, query.dataset)["provider_id"].value_counts()
        chosen = registry[registry["is_synthetic"] == (query.dataset == "synthetic")]
        if query.category:
            chosen = chosen[chosen["category"] == query.category]
        counts = chosen["provider_id"].map(observed).fillna(0).astype(int)
        return {
            **_envelope(query.dataset),
            "providers": _records(chosen.assign(observations=counts)),
        }

    @app.get(f"{PREFIX}/observations", response_model=Observations)
    def observations(query: Annotated[ObservationParams, Query()]) -> dict:
        """Stored quotes in date order, with their costs, problems and warnings."""
        frame = load(query.dataset)
        _check_provider(frame, query.provider_id)
        frame = frame[frame["observed_on"].between(*_period(frame, query))]
        if query.provider_id:
            frame = frame[frame["provider_id"] == query.provider_id]
        if query.amount:
            frame = frame[frame["amount_fils"] == int(query.amount * 100)]
        page = frame.iloc[query.offset : query.offset + query.limit]
        return {
            **_envelope(query.dataset),
            "total": len(frame),
            "limit": query.limit,
            "offset": query.offset,
            "observations": _quotes(page),
        }

    @app.get(f"{PREFIX}/comparisons", response_model=ComparisonResponse)
    def comparisons(query: Annotated[ComparisonParams, Query()]) -> dict:
        """Costs of one amount on one date, or in its quarter for the survey."""
        frame = _with_amount(load(query.dataset), query)
        day = query.day.isoformat() if query.day else frame["observed_on"].max()
        start, end = analysis.comparison_period(frame, day)
        result = analysis.compare_on(
            frame,
            float(query.amount),
            query.basis,
            day,
            payment_method=query.payment_method,
            delivery_method=query.delivery_method,
        )
        benchmarks = result.benchmarks
        benchmarks["reference_rate"] = benchmarks["reference_rate_e6"] / 1e6
        return {
            **_envelope(query.dataset),
            "amount": query.amount,
            "basis": query.basis,
            "date": day,
            "period": analysis.period_of(day, analysis.FREQUENCY[query.dataset]),
            "period_start": start,
            "period_end": end,
            "like_for_like": result.like_for_like,
            "benchmarks": _records(benchmarks),
            "headline": _quotes(result.headline),
            "stale": _quotes(result.stale),
            "excluded": _records(result.excluded),
        }

    @app.get(f"{PREFIX}/trends", response_model=Trends)
    def trends(query: Annotated[TrendParams, Query()]) -> dict:
        """Cost of each service per day or quarter. Gaps are listed, never filled."""
        frame = _with_amount(load(query.dataset), query)
        _check_provider(frame, query.provider_id)
        start, end = _period(frame, query)
        points = analysis.trend(frame, float(query.amount), query.basis, start, end)
        for name in ("provider_id", "payment_method", "delivery_method"):
            if getattr(query, name):
                points = points[points[name] == getattr(query, name)]
        summary = analysis.summarise_trend(points, query.basis)
        points = _in_api_units(points).rename(columns={"blocked_by": "reason"})
        points["period_start"] = points["period"].map(analysis.period_start)
        return {
            **_envelope(query.dataset),
            "amount": query.amount,
            "basis": query.basis,
            "first_date": start,
            "last_date": end,
            "summary": _records(summary),
            "points": _records(points),
        }

    @app.get(f"{PREFIX}/quality", response_model=Quality)
    def quality(query: Annotated[PeriodParams, Query()]) -> dict:
        """Problems in stored quotes within the dates, and every row refused at import."""
        with closing(_open(database)) as conn:
            frame = analysis.add_costs(db.fetch_observations(conn, query.dataset))
            issues = db.fetch_issues(conn, query.dataset)
        names = dict(zip(frame["provider_id"], frame["provider_name"], strict=True))
        if not frame.empty:
            frame = frame[frame["observed_on"].between(*_period(frame, query))]
        problems = analysis.quality_counts(frame, issues)
        problems["provider_name"] = problems["provider_id"].map(names)
        return {
            **_envelope(query.dataset),
            "usability": analysis.usability(frame),
            "problems": _records(problems),
            "refused_rows": _records(issues, blank_is_null=False),
        }

    @app.get(f"{PREFIX}/annual-difference", response_model=AnnualDifference)
    def annual_difference(query: Annotated[AnnualParams, Query()]) -> dict:
        """Arithmetic on two cost percentages the caller supplies. Not a forecast."""
        monthly = float(query.monthly_amount)
        first, second = query.first_cost, query.second_cost
        return {
            **query.model_dump(),
            "first_annual_cost": costs.annual_cost(monthly, first),
            "second_annual_cost": costs.annual_cost(monthly, second),
            "annual_difference": costs.annual_difference(monthly, first, second),
        }

    return app


def _open(database: Path) -> sqlite3.Connection:
    conn = db.connect(database, read_only=True)
    try:
        db.check_version(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def _envelope(dataset: str) -> dict[str, Any]:
    return {
        "dataset": dataset,
        "is_synthetic": dataset == "synthetic",
        "frequency": analysis.FREQUENCY[dataset],
    }


def _describe(kind: str, observations: pd.DataFrame, batches: pd.DataFrame) -> dict[str, Any]:
    days = observations["observed_on"]
    periods = days.map(lambda day: analysis.period_of(day, analysis.FREQUENCY[kind]))
    last = days.groupby(periods).max()
    return {
        **_envelope(kind),
        "observations": len(observations),
        "providers": observations["provider_id"].nunique(),
        "first_date": days.min() if len(days) else None,
        "last_date": days.max() if len(days) else None,
        "amounts": _records(analysis.stated_amounts(observations)),
        "periods": [{"label": k, "last_observed_on": v} for k, v in last.items()],
        "sources": _records(batches, blank_is_null=False),
    }


def _with_amount(frame: pd.DataFrame, query: ServiceParams) -> pd.DataFrame:
    """Refuse an amount nobody quoted: a cost cannot be carried over from another amount."""
    if frame.empty:
        raise ApiError(404, "not_found", "This dataset has no observations", "dataset")
    available = analysis.comparable_amounts(frame, query.basis)
    if float(query.amount) not in available:
        shown = ", ".join(f"{amount:g}" for amount in available[:12])
        more = f" and {len(available) - 12} more" if len(available) > 12 else ""
        message = f"No quote has this amount on the {query.basis} basis. Available: {shown}{more}"
        raise ApiError(422, "invalid_parameter", message, "amount")
    return frame


def _check_provider(frame: pd.DataFrame, provider_id: str | None) -> None:
    if provider_id is not None and provider_id not in set(frame["provider_id"]):
        message = "This provider has no observations in the dataset"
        raise ApiError(404, "not_found", message, "provider_id")


def _period(frame: pd.DataFrame, query: PeriodParams) -> tuple[str, str]:
    """The requested dates, or the dataset's own first and last."""
    if query.start and query.end and query.start > query.end:
        raise ApiError(422, "invalid_parameter", "'from' is after 'to'", "from")
    days = frame["observed_on"]
    first, last = (days.min(), days.max()) if len(days) else ("", "")
    start = query.start.isoformat() if query.start else first
    end = query.end.isoformat() if query.end else last
    # One open end may lie beyond the data. The period is then empty, not an error.
    return (start, end) if start <= end else (start, start) if query.start else (end, end)


def _in_api_units(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result["quoted_rate"] = result["quoted_rate_e6"] / 1e6
    result["reference_rate"] = result["reference_rate_e6"] / 1e6
    result["reported_cost_to_principal"] = result["reported_cost_bp"] / 1e4
    return result


def _quotes(frame: pd.DataFrame) -> list[dict[str, Any]]:
    result = _in_api_units(frame).rename(columns={"blocked_by": "problem"})
    result["stated_amount"] = result["amount_fils"] / 100
    result["reported_markup_rate"] = result["reported_markup_bp"] / 1e4
    records = _records(result)
    for record in records:
        record["source_ref"] = record["source_ref"] or ""
    return records


def _records(frame: pd.DataFrame, *, blank_is_null: bool = True) -> list[dict[str, Any]]:
    """Rows as plain values, with every kind of missing value as None."""

    def plain(value: Any) -> Any:
        if isinstance(value, tuple):
            return list(value)
        if pd.isna(value) or (blank_is_null and value == ""):
            return None
        return value.item() if hasattr(value, "item") else value

    names = list(frame.columns)
    rows = frame.itertuples(index=False, name=None)
    return [{name: plain(v) for name, v in zip(names, row, strict=True)} for row in rows]


def _add_error_handlers(app: FastAPI) -> None:
    """Give every failure the same shape, without internal details."""

    def reply(status: int, code: str, message: str, field: str | None = None) -> JSONResponse:
        content = {"error": {"code": code, "message": message, "field": field}}
        return JSONResponse(content, status_code=status)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError) -> JSONResponse:
        return reply(error.status, error.code, error.message, error.field)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0]
        name = str(first["loc"][-1])
        message = "unknown parameter" if first["type"] == "extra_forbidden" else first["msg"]
        return reply(422, "invalid_parameter", f"{name}: {message}", name)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 405:
            return reply(405, "method_not_allowed", "This API is read-only. Use GET")
        return reply(404, "not_found", "No such page")

    @app.exception_handler(db.DatabaseError)
    @app.exception_handler(sqlite3.Error)
    async def no_database(request: Request, error: Exception) -> JSONResponse:
        log.error("database unavailable: %s", error)
        message = (
            "The database is missing, damaged or from another version. Run 'remitcost init' for "
        )
        message += "details. It never deletes a file"
        return reply(503, "database_unavailable", message)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        return reply(500, "internal_error", "Unexpected error. The server log has the details")
