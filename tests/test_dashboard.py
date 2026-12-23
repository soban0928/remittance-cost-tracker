"""Every dashboard page against a running API. Expected values come from separate API calls."""

import re
from html import unescape
from html.parser import HTMLParser

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from conftest import serve
from remitcost import charts, cli, dashboard
from remitcost.ingest import import_csv

SYNTHETIC = "Synthetic data. Fictional providers. Not real quotations."
SURVEY = "Genuine historical survey of real providers."


class Tables(HTMLParser):
    """Collect each table as rows of cell text, keyed by its caption."""

    def __init__(self, html):
        super().__init__()
        self.found, self.rows, self.text = {}, [], None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.rows = []
        elif tag == "tr":
            self.rows.append([])
        elif tag in ("th", "td", "caption"):
            self.text = ""
        elif tag == "small":
            self.text += " | "

    def handle_data(self, data):
        if self.text is not None:
            self.text += data

    def handle_endtag(self, tag):
        if tag == "caption":
            self.caption = self.text
        elif tag in ("th", "td"):
            self.rows[-1].append(self.text)
        elif tag == "table":
            header, *rows = self.rows
            self.found[self.caption] = [dict(zip(header, row, strict=True)) for row in rows]


@pytest.fixture
def show(api_url, monkeypatch):
    def run(page="Compare", dataset=None, url=api_url):
        monkeypatch.setenv("REMITCOST_API", url)
        app = AppTest.from_file(str(cli.DASHBOARD), default_timeout=30).run()
        if page != "Compare":
            app.radio(key="page").set_value(page).run()
        if dataset:
            app.radio(key="dataset").set_value(dataset).run()
        assert not app.exception
        return app

    return run


def html(app):
    return "".join(block.proto.body for block in app.get("html"))


def text(app):
    return unescape(re.sub(r"<style>.*?</style>|<[^>]+>", " ", html(app), flags=re.S))


def tables(app):
    return Tables(html(app)).found


def money(value, decimals=2):
    return f"{value:,.{decimals}f}".replace("-", "\N{MINUS SIGN}")


@pytest.mark.parametrize("page", ["Compare", "Trends", "Data and method"])
def test_every_page_names_its_dataset(show, page):
    synthetic = text(show(page, "synthetic"))
    assert SYNTHETIC in synthetic
    assert "Observed 1 January 2026 to 30 June 2026." in synthetic
    survey = text(show(page, "survey"))
    assert SURVEY in survey
    assert SYNTHETIC not in survey
    assert "Observed 12 May 2016 to 22 August 2025." in survey
    assert "The World Bank, Remittance Prices Worldwide, available at" in survey


@pytest.mark.parametrize("page", ["Compare", "Trends"])
def test_real_and_fictional_providers_never_share_a_page(show, page):
    assert "Wise" not in html(show(page, "synthetic"))
    assert "Demo " not in html(show(page, "survey"))


@pytest.mark.parametrize(
    ("dataset", "amount", "basis", "cost", "heading"),
    [
        ("synthetic", 2000, "outlay", "cost_to_outlay", "Cost"),
        ("survey", 1835, "principal", "reported_cost_to_principal", "Reported cost"),
    ],
)
def test_comparison_table_shows_the_api_values(show, api, dataset, amount, basis, cost, heading):
    quotes = api("comparisons", dataset=dataset, amount=amount, basis=basis).json()["headline"]
    rows = tables(show("Compare", dataset))["Headline comparison"]
    assert len(rows) == len(quotes) > 10
    for row, quote in zip(rows, quotes, strict=True):
        assert row["Provider"].split(" | ")[0] == quote["provider_name"]
        assert row["Fee, AED"] == money(quote["fee"])
        assert row["Markup, AED"] == money(quote["markup_cost"])
        assert row["Total, AED"] == money(quote["total_cost"])
        assert row[heading] == money(quote[cost] * 100) + "%"
        assert row["Recipient gets, PKR"] == money(quote["recipient_amount"], 0)
        assert row["Quoted rate"] == money(quote["quoted_rate"], 4)
        assert row["Reference rate"] == money(quote["reference_rate"], 4)
        assert row.get("Rank") == (None if quote["rank"] is None else str(quote["rank"]))


def test_survey_comparison_says_it_is_not_like_for_like(show):
    app = show("Compare", "survey")
    names = [row["Provider"] for row in tables(app)["Headline comparison"]]
    assert [n.split(" | ")[0] for n in names] == sorted(n.split(" | ")[0] for n in names)
    assert "Costs run from \N{MINUS SIGN}0.49% to 6.76% of the amount converted." in text(app)
    assert "so they are not strictly like for like." in text(app)
    assert "listed alphabetically and not ranked" in text(app)
    assert "Costs are as reported by the World Bank." in text(app)
    assert "Reference date, no time" in tables(app)["Headline comparison"][0]
    assert app.selectbox[1].options[-1] == "Q2 2016"
    app.selectbox[1].select_index(36).run()
    assert "All are measured against one reference rate, 28.5200" in text(app)
    assert "Rank" in tables(app)["Headline comparison"][0]


def test_stale_references_are_visible_but_not_in_the_headline(show, api):
    app = show("Compare", "synthetic")
    app.date_input[0].set_value("2026-06-28").run()
    assert "No headline comparison for this period" in text(app)
    rows = tables(app)["Each with its warning"]
    stale = api("comparisons", dataset="synthetic", amount=2000, date="2026-06-28").json()["stale"]
    assert [row["Total, AED"] for row in rows] == [money(q["total_cost"]) for q in stale]
    assert {row["Warning"] for row in rows} == {"Reference rate more than 24 hours old"}
    assert "Headline comparison" not in tables(app)


def test_reference_outage_lists_excluded_quotes(show):
    app = show("Compare", "synthetic")
    app.date_input[0].set_value("2026-03-20").run()
    left_out = tables(app)["Quotes without a comparable cost"]
    assert "Reference rate too old to use" in {row["Reason"] for row in left_out}


@pytest.mark.parametrize(
    ("dataset", "amount", "basis", "unit"),
    [("synthetic", 2000, "outlay", "days"), ("survey", 1835, "principal", "quarters")],
)
def test_trend_medians_and_counts_are_the_api_values(show, api, dataset, amount, basis, unit):
    summary = api("trends", dataset=dataset, amount=amount, basis=basis).json()["summary"]
    found = tables(show("Trends", dataset))
    (rows,) = [rows for caption, rows in found.items() if caption.endswith(f"number of {unit}")]
    assert len(rows) == len(summary)
    for row, expected in zip(rows, summary, strict=True):
        assert row["Median cost"] == money(expected["median_cost"] * 100) + "%"
        for heading, name in (("Used", "used"), ("Stale", "stale"), ("Unusable", "excluded")):
            assert row[heading] == str(expected[name])
        assert row["Missing"] == str(expected["missing"])


def test_trend_period_can_be_narrowed(show, api):
    app = show("Trends", "survey")
    app.select_slider[0].set_range("2024-Q1", "2025-Q3").run()
    assert not app.exception
    query = {"dataset": "survey", "amount": 1835, "basis": "principal"}
    expected = api("trends", **query, from_="2024-01-01", to="2025-08-22").json()["summary"]
    rows = tables(app)["Q1 2024 to Q3 2025, number of quarters"]
    assert [row["Used"] for row in rows] == [str(s["used"]) for s in expected]


def test_annual_example_is_labelled_hypothetical(show):
    app = show("Annual cost")
    assert "Hypothetical figures." in text(app)
    assert app.header[0].value == "The difference is AED 864.00 a year"
    app.number_input[2].set_value(1.1).run()
    assert "Both costs are the same." in text(app)
    app.number_input[2].set_value(0.1).run()
    assert app.header[0].value == "The difference is AED 240.00 a year"
    assert "= AED \N{MINUS SIGN}240.00" in text(app)


def test_quality_and_provenance_match_the_api(show, api):
    app = show("Data and method", "synthetic")
    counts = api("quality", dataset="synthetic").json()["usability"]
    assert f"Of {counts['observations']:,} quotes, {counts['fresh']:,} can enter" in text(app)
    problems = api("quality", dataset="synthetic").json()["problems"]
    rows = tables(app)["Quotes affected, by provider"]
    assert sum(int(row["Fee not recorded"]) for row in rows) == sum(
        p["count"] for p in problems if p["problem"] == "missing_fee"
    )
    coverage = {row["Dataset"]: row["Quotes"] for row in tables(app)["Datasets are never combined"]}
    assert coverage == {
        "Synthetic demonstration": "4,258",
        "World Bank survey": "1,255",
        "Own records": "0",
    }
    survey = tables(show("Data and method", "survey"))["worldbank_uae_pakistan.csv"]
    assert {"Item": "Licence", "Detail": "CC BY 4.0"} in survey


@pytest.mark.parametrize("page", ["Compare", "Trends"])
def test_empty_dataset_is_shown_as_empty(show, page):
    app = show(page, "manual")
    assert "No quotes recorded." in text(app)
    assert "This dataset is empty." in text(app)
    assert not tables(app)


def test_empty_dataset_quality(show):
    app = show("Data and method", "manual")
    assert "No file has been imported." in text(app)
    assert "There are no quotes to check." in text(app)


def test_faulty_records_are_explained(show, conn, write_csv, tmp_path):
    """Missing fee, a refused row whose text is hostile, and only one usable day."""
    import_csv(
        conn,
        write_csv(
            {"provider_id": "wise"},
            {"provider_id": "ubl", "fee_aed": ""},
            {"provider_id": "<script>alert(1)</script>"},
        ),
    )
    with serve(tmp_path / "test.db") as url:
        compare = show("Compare", "manual", url)
        quality = show("Data and method", "manual", url)
        trends = show("Trends", "manual", url)
    (row,) = tables(compare)["Quotes without a comparable cost"]
    assert (row["Provider"], row["Reason"]) == ("UBL (Tezraftaar)", "Fee not recorded")
    refused = tables(quality)["Each stays out of the dataset until its file is corrected"]
    assert refused[0]["Reason"] == "unknown provider"
    assert "<script>" not in html(quality)
    assert "&lt;script&gt;" in html(quality)
    assert not trends.select_slider  # one period has no range to choose


def test_all_quotes_unusable(show, conn, write_csv, tmp_path):
    import_csv(conn, write_csv({"fee_aed": ""}))
    with serve(tmp_path / "test.db") as url:
        compare = show("Compare", "manual", url)
        trends = show("Trends", "manual", url)
    assert "No headline comparison for this period: none usable." in text(compare)
    (row,) = tables(trends)["5 January 2026 to 5 January 2026, number of quotes"]
    assert (row["Median cost"], row["Used"], row["Unusable"]) == ("\N{EN DASH}", "0", "1")


def test_clean_data_and_a_period_without_the_amount(show, conn, write_csv, tmp_path):
    later = {"observed_at": "2026-01-09T10:00:00+04:00", "send_amount_aed": "500"}
    later["reference_as_of"] = "2026-01-09T09:00:00+04:00"
    import_csv(conn, write_csv({}, later))
    with serve(tmp_path / "test.db") as url:
        assert "No problems were found." in text(show("Data and method", "manual", url))
        app = show("Trends", "manual", url)
        app.select_slider[0].set_range("2026-01-09", "2026-01-09").run()
        assert "No quotes at this amount in the chosen period." in text(app)


def test_unavailable_backend_is_explained(show, tmp_path):
    for page in ("Compare", "Annual cost"):
        app = show(page, url="http://127.0.0.1:9")
        assert "is not responding. Start it with `remitcost api`" in app.error[0].value
        assert app.title[0].value == "UAE to Pakistan remittance costs"
    with serve(tmp_path / "missing.db") as url:
        assert "Run 'remitcost init'" in show(url=url).error[0].value


def test_another_server_is_not_mistaken_for_the_api(monkeypatch):
    monkeypatch.setattr(dashboard.httpx, "get", lambda *a, **k: httpx.Response(200, text="hi"))
    with pytest.raises(dashboard.ApiFailure, match="not this project's API"):
        dashboard.fetch("datasets")


def test_dashboard_offers_no_transaction_or_personal_input(show):
    for page in ("Compare", "Trends", "Annual cost", "Data and method"):
        app = show(page)
        assert not app.button
        assert not app.text_input
        assert not app.text_area


def test_breakdown_chart_draws_the_api_values(api):
    quotes = api("comparisons", dataset="synthetic", amount=2000).json()["headline"]
    named = [{**q, "service": q["provider_name"]} for q in quotes]
    parts, _, totals, _ = charts.breakdown(named).layer
    assert parts.data["AED"].tolist() == [
        value for q in quotes for value in (q["fee"], q["markup_cost"])
    ]
    assert totals.data["total"].tolist() == [q["total_cost"] for q in quotes]


def test_trend_chart_leaves_excluded_and_missing_periods_empty(api):
    query = {"dataset": "survey", "amount": 735, "basis": "principal"}
    points = api("trends", **query, provider_id="al_fardan", payment_method="cash").json()["points"]
    named = [{**p, "service": "A"} for p in points]
    chart = charts.cost_trend(named, "reported_cost_to_principal", "A", quarterly=True)
    drawn = dict(zip((p["period"] for p in points), chart.layer[1].data["cost"], strict=True))
    empty = {period for period, cost in drawn.items() if cost != cost}
    # Three suspicious readings and the quarter the survey does not have.
    assert empty == {"2021-Q3", "2021-Q4", "2022-Q1", "2025-Q2"}


def test_charts_use_padding_that_streamlit_accepts(api):
    """Streamlit's browser code fails on a plain number, and no server-side test shows it."""
    chart = charts.annual(("a", 1.0), ("b", 2.0))
    assert isinstance(chart.to_dict()["config"]["padding"], dict)


@pytest.mark.parametrize(
    ("value", "decimals", "expected"),
    [(-0.001, 2, "0.00"), (-1234.5, 2, "\N{MINUS SIGN}1,234.50"), (0.5, 4, "0.5000")],
)
def test_numbers(value, decimals, expected):
    assert charts.number(value, decimals) == expected


def test_table_refuses_uneven_rows():
    with pytest.raises(ValueError, match="zip"):
        dashboard.table("Uneven", {"A": False, "B": True}, [["only one"]])


def test_commands_start_local_servers(monkeypatch, tmp_path):
    started = {}
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **options: started.update(options))
    assert cli.main(["--db", str(tmp_path / "x.db"), "api", "--port", "8123"]) == 0
    assert started == {"host": "127.0.0.1", "port": 8123, "ws": "none"}

    def run(command, env):
        started.update(command=command, api=env["REMITCOST_API"])
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.subprocess, "run", run)
    assert cli.main(["dashboard", "--api-url", "http://127.0.0.1:8123"]) == 0
    assert started["api"] == "http://127.0.0.1:8123"
    options = " ".join(started["command"])
    assert "--server.address 127.0.0.1" in options
    assert "--browser.gatherUsageStats false" in options
    assert "--theme.base light" in options
