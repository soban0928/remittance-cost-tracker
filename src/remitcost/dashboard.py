"""Streamlit dashboard. Every figure comes from the API over HTTP; none is calculated here."""

import os
from collections.abc import Callable, Iterable
from datetime import date
from html import escape
from typing import Any

import httpx
import streamlit as st

from remitcost import charts
from remitcost.charts import number

API = os.environ.get("REMITCOST_API", "http://127.0.0.1:8000")
Row = dict[str, Any]

DATASETS = {
    "synthetic": "Synthetic demonstration",
    "survey": "World Bank survey",
    "manual": "Own records",
}
NOTICES = {
    "synthetic": "Synthetic data. Fictional providers. Not real quotations.",
    "survey": "Genuine historical survey of real providers. One snapshot a quarter. "
    "Not current prices.",
    "manual": "Quotes recorded by hand from public pages.",
}
PAYMENT = {
    "cash": "cash",
    "bank_account": "bank account",
    "debit_card": "debit card",
    "credit_card": "credit card",
    "multiple": "bank or card",
    "unknown": "unknown payment",
}
DELIVERY = {
    "bank_deposit": "bank deposit",
    "cash_pickup": "cash pickup",
    "mobile_wallet": "mobile wallet",
}
REASONS = {
    "missing_fee": "Fee not recorded",
    "missing_reference": "No reference rate recorded",
    "expired_reference": "Reference rate too old to use",
    "implausible_rate": "Quoted rate more than 10% from the reference",
    "stale_reference": "Reference rate more than 24 hours old",
    "date_only_reference": "Reference rate has a date but no time",
    "stale_quote": "Quote from an earlier day",
    "different_amount_basis": "Quoted on the other fee convention",
}
BASIS = {"outlay": "everything the sender pays", "principal": "the amount converted"}

STYLE = """<style>
.block-container {max-width: 1060px; padding-top: 2.2rem; padding-bottom: 4rem;}
header[data-testid="stHeader"] {background: transparent;}
h1 {font-size: 1.7rem !important; font-weight: 600 !important; letter-spacing: -0.01em;
  border-top: 3px solid #1b2430; padding: 0.9rem 0 0 !important;}
h2 {font-size: 1.2rem !important; font-weight: 600 !important; padding: 1.6rem 0 0 !important;}
h3 {font-size: 1rem !important; font-weight: 600 !important; padding: 1.2rem 0 0 !important;}
.note {color: #586270; margin: 0; max-width: 46rem; line-height: 1.5;}
.notice {border-left: 3px solid #8a1c4a; padding: 0.1rem 0 0.1rem 0.8rem; margin: 0.2rem 0;
  font-weight: 600; line-height: 1.5;}
.notice span {display: block; color: #586270; font-weight: 400;}
.key {margin-top: 0.4rem; display: flex; flex-wrap: wrap; gap: 0.3rem 1.4rem;
  font-size: 0.9rem; color: #1b2430;}
.key i {display: inline-block; vertical-align: middle; margin-right: 0.45rem; width: 14px;
  height: 10px;}
.key i.line {height: 2px;}
.key i.tick {width: 2px; height: 14px;}
.key i.hollow {width: 9px; height: 9px; border: 1.5px solid; border-radius: 50%;}
.scroll {overflow-x: auto;}
table.data {border-collapse: collapse; width: 100%; font-size: 0.92rem;
  font-variant-numeric: tabular-nums; border-bottom: 1px solid #1b2430;}
table.data caption {text-align: left; color: #586270; padding-bottom: 0.4rem;}
table.data th {text-align: left; font-weight: 600; color: #586270; vertical-align: bottom;
  border-bottom: 1px solid #1b2430; padding: 0.35rem 0.9rem 0.35rem 0; line-height: 1.25;}
table.data td {border-bottom: 1px solid #dfe3e8; padding: 0.4rem 0.9rem 0.4rem 0;
  vertical-align: top;}
table.data .n {text-align: right;}
table.data td.n {white-space: nowrap;}
table.data td:not(.n) {min-width: 5.6rem;}
table.data tbody th {color: #1b2430; border-bottom: 1px solid #dfe3e8; font-weight: 400;
  padding: 0.4rem 0.9rem 0.4rem 0; line-height: inherit; vertical-align: top;
  min-width: 8rem; position: sticky; left: 0; background: #fff;}
table.data small {display: block; color: #586270; font-size: 0.85rem;}
@media (max-width: 700px) {table.wide caption::after {content: ". Scroll for more columns";}}
.st-key-page, .st-key-dataset {width: 100% !important;}
.st-key-page {border-bottom: 1px solid #dfe3e8;}
[data-testid="stRadioGroup"] {gap: 0.2rem 1.6rem;}
[data-testid="stRadioOption"] {padding: 0.25rem 0; margin: 0;
  border-bottom: 2px solid transparent;}
[data-testid="stRadioOption"] > div > div:first-child {display: none;}
[data-testid="stRadioOption"][data-selected] {border-bottom-color: #8a1c4a;}
[data-testid="stRadioOption"][data-selected] p {font-weight: 600;}
[data-testid="stRadioOption"][data-focus-visible] {outline: 2px solid #8a1c4a;
  outline-offset: 3px;}
</style>"""


class ApiFailure(Exception):
    """The API gave no usable answer. The message can be shown to the reader."""


def fetch(path: str, **params: Any) -> Row:
    """Call one endpoint of the API and return its response unchanged."""
    given = {name.rstrip("_"): value for name, value in params.items() if value is not None}
    try:
        response = httpx.get(f"{API}/api/v1/{path}", params=given, timeout=20, trust_env=False)
        body = response.json()
    except httpx.HTTPError as error:
        raise ApiFailure(
            f"The API at {API} is not responding. Start it with `remitcost api`, then reload."
        ) from error
    except ValueError as error:
        raise ApiFailure(f"The server at {API} is not this project's API.") from error
    if response.status_code != 200:
        detail = body.get("error", {}) if isinstance(body, dict) else {}
        raise ApiFailure(detail.get("message", f"The API answered {response.status_code}."))
    return body


# Formatting


def percent(value: float | None, decimals: int = 2) -> str:
    return "\N{EN DASH}" if value is None else f"{number(value * 100, decimals)}%"


def figure(value: float | None, decimals: int = 2) -> str:
    return "\N{EN DASH}" if value is None else number(value, decimals)


def long_date(day: str) -> str:
    value = date.fromisoformat(day)
    return f"{value.day} {value:%B %Y}"


def period_name(period: str) -> str:
    """'2025-Q3' as 'Q3 2025', and a date in words."""
    return f"{period[5:]} {period[:4]}" if "Q" in period else long_date(period)


def method(row: Row) -> str:
    return f"{PAYMENT[row['payment_method']]} to {DELIVERY[row['delivery_method']]}"


def with_service(rows: list[Row]) -> list[Row]:
    """Name each service. The method is shown only where the dataset has more than one."""
    several = len({method(row) for row in rows}) > 1
    return [
        {**row, "service": row["provider_name"] + (f" | {method(row)}" if several else "")}
        for row in rows
    ]


def spoken(service: str) -> str:
    """'Wise | cash to cash pickup' as 'Wise, cash to cash pickup'."""
    return service.replace(" | ", ", ")


def table(caption: str, columns: dict[str, bool], rows: Iterable[list[str]]) -> None:
    """Show an HTML table. ``columns`` maps each heading to whether it holds numbers."""
    numeric = list(columns.values())
    head = "".join(
        f'<th scope="col"{_class(is_number)}>{escape(name)}</th>'
        for name, is_number in columns.items()
    )
    body = "".join(
        "<tr>"
        + f'<th scope="row">{_cell(first)}</th>'
        + "".join(
            f"<td{_class(is_number)}>{_cell(cell)}</td>"
            for cell, is_number in zip(rest, numeric[1:], strict=True)
        )
        + "</tr>"
        for first, *rest in rows
    )
    title, wide = escape(caption), " wide" if len(columns) > 5 else ""
    st.html(
        f'<div class="scroll" role="region" tabindex="0" aria-label="{title}">'
        f'<table class="data{wide}"><caption>{title}</caption>'
        f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def _class(is_number: bool) -> str:
    return ' class="n"' if is_number else ""


def _cell(text: str) -> str:
    """Escape a cell. Text after ' | ' goes on a smaller second line."""
    first, _, second = text.partition(" | ")
    return escape(first) + (f"<small>{escape(second)}</small>" if second else "")


def note(text: str) -> None:
    st.html(f'<p class="note">{escape(text)}</p>')


def key(*entries: tuple[str, str, str]) -> None:
    """A legend of (mark, colour, name)."""
    marks = []
    for mark, color, name in entries:
        paint = "border-color" if mark == "hollow" else "background"
        marks.append(f'<span><i class="{mark}" style="{paint}:{color}"></i>{escape(name)}</span>')
    st.html(f'<div class="key">{"".join(marks)}</div>')


def draw(chart: Any) -> None:
    st.altair_chart(chart, theme=None, width="stretch")


# Controls


def choose_amount(info: Row) -> Row:
    def label(option: Row) -> str:
        meaning = "in total, fee included" if option["basis"] == "outlay" else "plus the fee"
        return f"AED {option['amount']:,.10g} {meaning}"

    amounts = info["amounts"]
    return st.selectbox(
        "Amount",
        amounts,
        index=len(amounts) - 1,
        format_func=label,
        key=f"amount_{info['dataset']}",
    )


# Pages


def compare_page(info: Row) -> None:
    left, right = st.columns(2)
    with left:
        amount = choose_amount(info)
    with right:
        if info["frequency"] == "quarterly":
            newest_first = info["periods"][::-1]
            chosen = st.selectbox(
                "Quarter", newest_first, format_func=lambda p: period_name(p["label"])
            )["last_observed_on"]
        else:
            chosen = st.date_input(
                "Date",
                value=date.fromisoformat(info["last_date"]),
                min_value=date.fromisoformat(info["first_date"]),
                max_value=date.fromisoformat(info["last_date"]),
                format="YYYY-MM-DD",
                key=f"date_{info['dataset']}",
            ).isoformat()
    result = fetch(
        "comparisons",
        dataset=info["dataset"],
        amount=amount["amount"],
        basis=amount["basis"],
        date=chosen,
    )
    survey = info["dataset"] == "survey"
    st.header(
        f"Cost of sending AED {result['amount']:,.10g}, {period_name(result['period'])}",
        anchor=False,
    )
    headline = with_service(result["headline"])
    if headline:
        _headline(result, headline, survey)
    else:
        reason = (
            "every quote or reference rate is out of date" if result["stale"] else "none usable"
        )
        note(f"No headline comparison for this period: {reason}.")
    if result["stale"]:
        st.subheader("Out of date, not in the comparison", anchor=False)
        _cost_table("Each with its warning", result, result["stale"], survey, True)
    left_out = with_service(result["excluded"])
    if left_out:
        st.subheader("Left out", anchor=False)
    unusable = [row for row in left_out if row["observed_on"]]
    if unusable:
        table(
            "Quotes without a comparable cost",
            {"Provider": False, "Reason": False, "Observed": False},
            [[row["service"], REASONS[row["reason"]], row["observed_on"]] for row in unusable],
        )
    absent = [spoken(row["service"]) for row in left_out if not row["observed_on"]]
    if absent:
        note(f"No quote in this period: {'; '.join(absent)}.")


def _headline(result: Row, headline: list[Row], survey: bool) -> None:
    field = "reported_cost_to_principal" if survey else f"cost_to_{result['basis']}"
    rates = [entry["reference_rate"] for entry in result["benchmarks"]]
    costs = [row[field] for row in headline]
    spread = f"{percent(min(costs))} to {percent(max(costs))}"
    text = f"Costs run from {spread} of {BASIS[result['basis']]}. "
    if result["like_for_like"]:
        text += f"All are measured against one reference rate, {figure(rates[0], 4)} PKR per AED."
    else:
        text += (
            f"They are measured against {len(rates)} different reference rates, "
            f"{figure(min(rates), 4)} to {figure(max(rates), 4)} PKR per AED, so they are not "
            "strictly like for like. They are listed alphabetically and not ranked."
        )
    note(text)
    if survey:
        note(
            "Costs are as reported by the World Bank. Quotes and reference rates have dates "
            "but no times."
        )
    key(
        ("", charts.FEE, "Fee"),
        ("", charts.MARKUP, "Exchange-rate markup"),
        ("tick", charts.INK, "Total"),
    )
    draw(charts.breakdown(headline))
    _cost_table("Headline comparison", result, headline, survey, False)


def _cost_table(caption: str, result: Row, rows: list[Row], survey: bool, stale: bool) -> None:
    ranked = result["like_for_like"] and not stale
    columns = {"Provider": False}
    if ranked:
        columns["Rank"] = True
    columns |= dict.fromkeys(("Fee, AED", "Markup, AED", "Total, AED"), True)
    columns["Reported cost" if survey else "Cost"] = True
    columns |= dict.fromkeys(("Recipient gets, PKR", "Quoted rate", "Reference rate"), True)
    columns["Reference date, no time" if survey else "Reference date, UTC"] = False
    if stale:
        columns["Warning"] = False
    field = "reported_cost_to_principal" if survey else f"cost_to_{result['basis']}"
    cells = []
    for row in with_service(rows):
        cells.append(
            [
                row["service"],
                *([str(row["rank"])] if ranked else []),
                figure(row["fee"]),
                figure(row["markup_cost"]),
                figure(row["total_cost"]),
                percent(row[field]),
                figure(row["recipient_amount"], 0),
                figure(row["quoted_rate"], 4),
                figure(row["reference_rate"], 4),
                row["reference_as_of"][:10],
                *(["; ".join(REASONS[name] for name in row["warnings"])] if stale else []),
            ]
        )
    table(caption, columns, cells)


def trends_page(info: Row) -> None:
    labels = [period["label"] for period in info["periods"]]
    dates = {period["label"]: period["last_observed_on"] for period in info["periods"]}
    left, right = st.columns(2)
    with left:
        amount = choose_amount(info)
    start, end = labels[0], labels[-1]
    if len(labels) > 1:
        start, end = st.select_slider(
            "Period",
            labels,
            value=(start, end),
            format_func=period_name,
            key=f"period_{info['dataset']}",
        )
    quarterly = info["frequency"] == "quarterly"
    result = fetch(
        "trends",
        dataset=info["dataset"],
        amount=amount["amount"],
        basis=amount["basis"],
        from_=_quarter_start(start) if quarterly else dates[start],
        to=dates[end],
    )
    points, summary = with_service(result["points"]), with_service(result["summary"])
    if not points:
        note("No quotes at this amount in the chosen period.")
        return
    with right:
        selected = st.selectbox(
            "Highlighted service",
            [row["service"] for row in summary],
            format_func=spoken,
            key=f"service_{info['dataset']}",
        )

    survey = info["dataset"] == "survey"
    st.header(f"Cost as a share of {BASIS[result['basis']]}", anchor=False)
    if survey:
        note(
            "Costs as reported by the World Bank, each measured against the interbank rate "
            "recorded with it. Those rates differ between providers and dates, so lines are "
            "not strictly like for like."
        )
    shown = spoken(selected)
    entries = [("line", charts.ACCENT, shown), ("line", charts.OTHERS, "Other services")]
    if any(p["reference_status"] == "stale" and p["service"] == selected for p in points):
        entries.append(("hollow", charts.ACCENT, "Reference rate more than 24 hours old"))
    key(*entries)
    field = "reported_cost_to_principal" if survey else f"cost_to_{result['basis']}"
    draw(charts.cost_trend(points, field, selected, quarterly=quarterly))

    st.header("Exchange rates, PKR per AED", anchor=False)
    key(
        ("line", charts.ACCENT, f"Quoted by {shown}"),
        ("line", charts.REFERENCE, "Reference rate, no time given" if survey else "Reference rate"),
    )
    mine = [point for point in points if point["service"] == selected]
    draw(charts.rate_trend(mine, quarterly=quarterly))

    st.header("Median cost by service", anchor=False)
    note(
        "Medians use only fresh reference rates."
        + (" Each cost keeps its own reference rate, so medians are not a ranking." * survey)
    )
    unit = "quarters" if quarterly else "days" if info["frequency"] == "daily" else "quotes"
    table(
        f"{period_name(start)} to {period_name(end)}, number of {unit}",
        {
            "Provider": False,
            **dict.fromkeys(
                ("Median cost", "Used", "Stale", "Unusable", "Missing", "Expected"), True
            ),
        },
        [
            [
                row["service"],
                percent(row["median_cost"]),
                *(str(row[k]) for k in ("used", "stale", "excluded", "missing", "expected")),
            ]
            for row in summary
        ],
    )


def _quarter_start(label: str) -> str:
    return f"{label[:4]}-{3 * int(label[-1]) - 2:02}-01"


def annual_page() -> None:
    st.html(
        '<p class="notice">Hypothetical figures.'
        "<span>Not taken from any dataset, and not a forecast.</span></p>"
    )
    first, second, third = st.columns(3)
    monthly = first.number_input("Monthly amount, AED", 1.0, 1_000_000.0, 2000.0, 100.0)
    low = second.number_input("First total cost, %", -100.0, 100.0, 1.1, 0.1)
    high = third.number_input("Second total cost, %", -100.0, 100.0, 4.7, 0.1)
    result = fetch(
        "annual-difference",
        monthly_amount=round(monthly, 2),
        first_cost=round(low / 100, 6),
        second_cost=round(high / 100, 6),
    )
    st.header(
        f"The difference is AED {figure(abs(result['annual_difference']))} a year", anchor=False
    )
    names = [percent(result[k]) + " cost" for k in ("first_cost", "second_cost")]
    if names[0] == names[1]:
        note("Both costs are the same.")
        return
    draw(
        charts.annual(
            (names[0], result["first_annual_cost"]), (names[1], result["second_annual_cost"])
        )
    )
    note(
        f"12 transfers x AED {figure(result['monthly_amount'])} x "
        f"({percent(result['second_cost'])} \N{MINUS SIGN} {percent(result['first_cost'])}) = "
        f"AED {figure(result['annual_difference'])}. Assumes equal transfers and constant costs. "
        "Total cost is the fee plus the exchange-rate markup."
    )


def data_page(info: Row, every: list[Row]) -> None:
    st.header("Coverage", anchor=False)
    table(
        "Datasets are never combined",
        {
            "Dataset": False,
            "Quotes": True,
            "Providers": True,
            "Frequency": False,
            "First": False,
            "Last": False,
        },
        [
            [
                DATASETS[row["dataset"]],
                f"{row['observations']:,}",
                str(row["providers"]),
                row["frequency"].capitalize(),
                row["first_date"] or "\N{EN DASH}",
                row["last_date"] or "\N{EN DASH}",
            ]
            for row in every
        ],
    )
    st.header(f"Provenance: {DATASETS[info['dataset']]}", anchor=False)
    if not info["sources"]:
        note("No file has been imported.")
    for source in info["sources"]:
        details = {
            "Source": source["attribution"] or source["source_name"],
            "Address": source["source_url"],
            "Licence": source["licence"],
            "Retrieved": long_date(source["retrieved_on"]),
            "Notes": source["notes"],
            "Rows": f"{source['rows_read']:,} read, {source['rows_inserted']:,} stored, "
            f"{source['rows_duplicate']:,} duplicate, {source['rows_rejected']:,} refused",
        }
        table(
            source["file_name"],
            {"Item": False, "Detail": False},
            [[name, text] for name, text in details.items() if text],
        )

    st.header("Data quality", anchor=False)
    quality = fetch("quality", dataset=info["dataset"])
    counts = quality["usability"]
    if not counts["observations"]:
        note("There are no quotes to check.")
    else:
        note(
            f"Of {counts['observations']:,} quotes, {counts['fresh']:,} can enter a headline "
            f"comparison, {counts['stale']:,} are shown apart because the reference rate is "
            f"stale, and {counts['unusable']:,} cannot be compared. "
            "One quote can have several problems."
        )
        _problem_table(quality["problems"])
    if quality["refused_rows"]:
        st.subheader("Rows refused at import", anchor=False)
        table(
            "Each stays out of the dataset until its file is corrected",
            {"File": False, "Line": True, "Reason": False, "Detail": False},
            [
                [
                    row["file_name"],
                    str(row["row_number"]),
                    row["code"].replace("_", " "),
                    f"{row['field']}: {row['detail']}" if row["field"] else row["detail"],
                ]
                for row in quality["refused_rows"]
            ],
        )

    st.header("Method", anchor=False)
    table(
        "Cost of one transfer",
        {"Measure": False, "Definition": False},
        [
            ["Markup", "(reference rate \N{MINUS SIGN} quoted rate) / reference rate"],
            ["Total cost", "fee + amount converted x markup"],
            ["Cost, fee included in the amount", "total cost / everything the sender pays"],
            ["Cost, fee added to the amount", "total cost / amount converted"],
        ],
    )
    note(
        "A reference rate is a benchmark that individuals may not be able to trade at. A negative "
        "markup means the quoted rate beat it. Fees charged by the receiving bank, transfer speed "
        "and reliability are not measured."
    )


def _problem_table(problems: list[Row]) -> None:
    found = [row for row in problems if row["stage"] == "observation"]
    if not found:
        note("No problems were found.")
        return
    codes = [code for code in REASONS if any(row["problem"] == code for row in found)]
    counts = {(row["provider_name"], row["problem"]): row["count"] for row in found}
    providers = sorted({row["provider_name"] for row in found})
    table(
        "Quotes affected, by provider",
        {"Provider": False, **{REASONS[code]: True for code in codes}},
        [[name, *(str(counts.get((name, code), 0)) for code in codes)] for name in providers],
    )


PAGES = ("Compare", "Trends", "Annual cost", "Data and method")


def main() -> None:
    st.set_page_config(page_title="UAE to Pakistan remittance costs", layout="wide")
    st.html(STYLE)
    st.title("UAE to Pakistan remittance costs", anchor=False)
    page = st.radio("Page", PAGES, horizontal=True, label_visibility="collapsed", key="page")
    try:
        if page == "Annual cost":
            annual_page()
            return
        every = fetch("datasets")["datasets"]
        kind = st.radio(
            "Dataset",
            list(DATASETS),
            format_func=DATASETS.get,
            horizontal=True,
            label_visibility="collapsed",
            key="dataset",
        )
        info = next(row for row in every if row["dataset"] == kind)
        _show(page, info, every)
    except ApiFailure as failure:
        st.error(str(failure))


def _show(page: str, info: Row, every: list[Row]) -> None:
    dates = "No quotes recorded."
    if info["observations"]:
        dates = f"Observed {long_date(info['first_date'])} to {long_date(info['last_date'])}."
    st.html(f'<p class="notice">{escape(NOTICES[info["dataset"]])}<span>{dates}</span></p>')
    if page == "Data and method":
        data_page(info, every)
    elif not info["observations"]:
        note("This dataset is empty. Import a CSV with the command 'remitcost import' to fill it.")
    else:
        pages: dict[str, Callable[[Row], None]] = {"Compare": compare_page, "Trends": trends_page}
        pages[page](info)
    if info["dataset"] == "survey" and info["sources"]:
        note(f"Source: {info['sources'][0]['attribution']}. {info['sources'][0]['licence']}.")


if __name__ == "__main__":
    main()
