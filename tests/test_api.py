"""The API over real local HTTP, against hand calculations and the analytics functions."""

import hashlib
from contextlib import closing

import httpx
import pytest

from conftest import fetch, serve
from remitcost import db
from remitcost.analysis import add_costs, compare_on, summarise_trend, trend
from remitcost.ingest import import_csv

NO_REFERENCE = dict.fromkeys(("reference_rate", "reference_source", "reference_as_of"), "")


def error(response, status, code, field=None):
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "field"}
    assert (body["error"]["code"], body["error"]["field"]) == (code, field)
    return body["error"]["message"]


@pytest.fixture
def manual(conn, write_csv, tmp_path):
    """Serve a small hand-made dataset. Quotes default to example E2 of MATHEMATICS."""
    result = import_csv(
        conn,
        write_csv(
            {"provider_id": "wise"},
            {"provider_id": "ubl", "fee_aed": ""},
            {"provider_id": "lari", **NO_REFERENCE},
            {"provider_id": "moneygram", "quoted_rate": "7.92"},
            {"provider_id": "remitly", "reference_as_of": "2026-01-03T09:00:00+04:00"},
            {"provider_id": "al_ansari", "fee_mode": "added"},
            {"provider_id": "wise", "observed_at": "bad"},
        ),
    )
    assert (result.inserted, result.rejected) == (6, 1)
    with serve(tmp_path / "test.db") as url:
        yield lambda path, **params: fetch(url, path, **params)


def test_comparison_matches_the_hand_calculation(manual):
    body = manual("comparisons", dataset="manual", amount=1000).json()
    assert (body["date"], body["basis"], body["frequency"]) == ("2026-01-05", "outlay", "irregular")
    (quote,) = body["headline"]
    expected = {
        "provider_id": "wise",
        "provider_name": "Wise",
        "rank": 1,
        "observed_at": "2026-01-05T06:00:00Z",
        "stated_amount": 1000,
        "fee": 20,
        "outlay": 1000,
        "principal": 980,
        "problem": None,
        "warnings": [],
        "reference_age_hours": 1,
        "reported_cost_to_principal": None,
    }
    assert {name: quote[name] for name in expected} == expected
    assert quote["markup_rate"] == pytest.approx(0.01)
    assert quote["markup_cost"] == pytest.approx(9.80)
    assert quote["total_cost"] == pytest.approx(29.80)
    assert quote["cost_to_outlay"] == pytest.approx(0.0298)
    assert quote["cost_to_principal"] == pytest.approx(29.80 / 980)
    assert quote["recipient_amount"] == pytest.approx(77_616)


def test_stale_and_excluded_quotes_are_apart_from_the_headline(manual):
    body = manual("comparisons", dataset="manual", amount=1000).json()
    assert [q["provider_id"] for q in body["stale"]] == ["remitly"]
    assert body["stale"][0]["warnings"] == ["stale_reference"]
    assert "rank" not in body["stale"][0]
    assert {q["provider_id"]: q["reason"] for q in body["excluded"]} == {
        "al_ansari": "different_amount_basis",
        "lari": "missing_reference",
        "moneygram": "implausible_rate",
        "ubl": "missing_fee",
    }


def test_missing_values_are_null_with_a_reason(manual):
    rows = manual("observations", dataset="manual").json()["observations"]
    quotes = {row["provider_id"]: row for row in rows}
    assert quotes["ubl"]["problem"] == "missing_fee"
    for name in ("fee", "total_cost", "recipient_amount", "cost_to_outlay"):
        assert quotes["ubl"][name] is None
    assert quotes["ubl"]["markup_rate"] == pytest.approx(0.01)  # known without the fee
    assert quotes["lari"]["problem"] == "missing_reference"
    assert quotes["lari"]["reference_rate"] is None
    assert quotes["lari"]["recipient_amount"] == pytest.approx(77_616)


def test_quality_lists_problems_and_refused_rows(manual):
    body = manual("quality", dataset="manual").json()
    assert body["usability"] == {"observations": 6, "fresh": 2, "stale": 1, "unusable": 3}
    found = {(p["stage"], p["problem"], p["provider_name"]): p["count"] for p in body["problems"]}
    assert found == {
        ("import", "invalid_timestamp", None): 1,
        ("observation", "implausible_rate", "MoneyGram"): 1,
        ("observation", "missing_fee", "UBL (Tezraftaar)"): 1,
        ("observation", "missing_reference", "Lari Exchange"): 1,
        ("observation", "stale_reference", "Remitly"): 1,
    }
    (row,) = body["refused_rows"]
    assert (row["row_number"], row["code"], row["field"]) == (8, "invalid_timestamp", "observed_at")


@pytest.mark.parametrize(
    ("dataset", "amount", "basis", "day"),
    [("synthetic", 2000, "outlay", "2026-06-30"), ("survey", 735, "principal", "2025-08-22")],
)
def test_api_adds_nothing_to_the_analytics(api, shared_db, dataset, amount, basis, day):
    with closing(db.connect(shared_db, read_only=True)) as conn:
        costed = add_costs(db.fetch_observations(conn, dataset))
    body = api("comparisons", dataset=dataset, amount=amount, basis=basis).json()
    assert body["date"] == day
    result = compare_on(costed, amount, basis, day)
    for name in ("headline", "stale"):
        frame = getattr(result, name)
        assert [q["observation_id"] for q in body[name]] == frame["observation_id"].tolist()
        assert [q["total_cost"] for q in body[name]] == frame["total_cost"].tolist()
    assert len(body["excluded"]) == len(result.excluded)

    body = api("trends", dataset=dataset, amount=amount, basis=basis).json()
    points = trend(costed, amount, basis, body["first_date"], body["last_date"])
    assert len(body["points"]) == len(points)
    field = f"cost_to_{basis}"
    assert [p[field] for p in body["points"]] == [None if x != x else x for x in points[field]]
    medians = summarise_trend(points, basis)["median_cost"].tolist()
    assert [s["median_cost"] for s in body["summary"]] == medians


def test_survey_keeps_reported_costs_and_is_not_ranked(api):
    body = api("comparisons", dataset="survey", amount=735, basis="principal").json()
    assert (body["period"], body["frequency"]) == ("2025-Q3", "quarterly")
    assert (body["is_synthetic"], body["like_for_like"]) == (False, False)
    assert len(body["benchmarks"]) > 1
    assert sum(b["quotes"] for b in body["benchmarks"]) == len(body["headline"])
    assert {q["rank"] for q in body["headline"]} == {None}
    assert all("date_only_reference" in q["warnings"] for q in body["headline"])
    assert all(q["reference_age_hours"] is None for q in body["headline"])
    # Published on the World Bank corridor page; see example E6.
    reported = {
        (q["provider_id"], q["payment_method"]): q["reported_cost_to_principal"]
        for q in body["headline"]
    }
    assert reported["al_ansari", "cash"] == -0.0049
    assert reported["dubai_islamic", "cash"] == 0.1190


def test_weekend_has_no_headline_but_shows_stale_costs(api):
    body = api("comparisons", dataset="synthetic", amount=2000, date="2026-06-28").json()
    assert body["headline"] == body["benchmarks"] == []
    assert len(body["stale"]) == 12


def test_datasets_describe_each_source_apart(api):
    body = {d["dataset"]: d for d in api("datasets").json()["datasets"]}
    assert list(body) == ["synthetic", "survey", "manual"]
    synthetic, survey, manual = body.values()
    assert (synthetic["is_synthetic"], survey["is_synthetic"]) == (True, False)
    assert [(a["basis"], a["amount"]) for a in synthetic["amounts"]] == [
        ("outlay", 500),
        ("outlay", 2000),
    ]
    assert [(a["basis"], a["amount"]) for a in survey["amounts"]] == [
        ("principal", 735),
        ("principal", 1835),
    ]
    assert (len(synthetic["periods"]), len(survey["periods"])) == (181, 37)
    assert survey["sources"][0]["licence"] == "CC BY 4.0"
    assert (manual["observations"], manual["first_date"], manual["sources"]) == (0, None, [])


def test_datasets_never_mix(api):
    for dataset, synthetic in (("synthetic", True), ("survey", False)):
        providers = api("providers", dataset=dataset).json()["providers"]
        assert all(p["name"].startswith("Demo ") is synthetic for p in providers)
        page = api("observations", dataset=dataset, limit=1000).json()["observations"]
        assert all(q["provider_name"].startswith("Demo ") is synthetic for q in page)
    apps = api("providers", dataset="survey", category="app").json()["providers"]
    assert {p["name"]: p["observations"] > 0 for p in apps} == {
        "Remitly": False,
        "Wise": True,
        "WorldRemit": True,
    }


def test_observation_filters_and_pages(api):
    query = {"dataset": "synthetic", "provider_id": "demo_app_a", "amount": 500}
    query |= {"from": "2026-02-01", "to": "2026-02-28"}
    whole = api("observations", **query).json()
    assert whole["total"] == len(whole["observations"]) <= 28
    assert {q["stated_amount"] for q in whole["observations"]} == {500}
    parts = [api("observations", **query, limit=10, offset=n).json() for n in (0, 10, 20)]
    assert [q for part in parts for q in part["observations"]] == whole["observations"]
    beyond = api("observations", dataset="synthetic", from_="2030-01-01")
    assert beyond.json()["observations"] == []


def test_trend_filters_and_gaps(api):
    query = {"dataset": "synthetic", "amount": 2000, "provider_id": "demo_bank_a"}
    body = api("trends", **query, from_="2026-03-14", to="2026-03-24").json()
    assert len(body["points"]) == 11
    status = {
        p["period"]: (p["status"], p["reason"], p["reference_status"]) for p in body["points"]
    }
    assert status["2026-03-14"] == ("observed", None, "stale")
    assert status["2026-03-18"] == ("excluded", "expired_reference", "expired")
    (summary,) = body["summary"]
    counted = sum(summary[name] for name in ("used", "stale", "excluded", "missing"))
    assert counted == summary["expected"] == 11
    survey = {"dataset": "survey", "amount": 735, "basis": "principal"}
    body = api("trends", **survey, payment_method="debit_card").json()
    assert {p["provider_id"] for p in body["points"]} == {"wise"}
    gap = next(p for p in body["points"] if p["status"] == "missing")
    assert gap["cost_to_principal"] is gap["observed_on"] is None
    assert gap["period_start"][5:] in {"01-01", "04-01", "07-01", "10-01"}


def test_annual_example(api):
    query = {"monthly_amount": 2000, "first_cost": 0.011, "second_cost": 0.047}
    body = api("annual-difference", **query).json()
    assert body["hypothetical"] is True
    assert body["first_annual_cost"] == pytest.approx(264)
    assert body["second_annual_cost"] == pytest.approx(1128)
    assert body["annual_difference"] == pytest.approx(864)


@pytest.mark.parametrize(
    ("path", "params", "field"),
    [
        ("comparisons", {"amount": 2000}, "dataset"),
        ("comparisons", {"dataset": "all", "amount": 2000}, "dataset"),
        ("comparisons", {"dataset": "synthetic"}, "amount"),
        ("comparisons", {"dataset": "synthetic", "amount": 0}, "amount"),
        ("comparisons", {"dataset": "synthetic", "amount": "nan"}, "amount"),
        ("comparisons", {"dataset": "synthetic", "amount": "1e400"}, "amount"),
        ("comparisons", {"dataset": "synthetic", "amount": 10.001}, "amount"),
        ("comparisons", {"dataset": "synthetic", "amount": 1000}, "amount"),
        ("comparisons", {"dataset": "synthetic", "amount": 2000, "basis": "x"}, "basis"),
        ("comparisons", {"dataset": "synthetic", "amount": 2000, "date": "2026-02-30"}, "date"),
        ("comparisons", {"dataset": "synthetic", "amount": 2000, "payment": "cash"}, "payment"),
        ("observations", {"dataset": "synthetic", "limit": 1001}, "limit"),
        ("observations", {"dataset": "synthetic", "offset": -1}, "offset"),
        ("trends", {"dataset": "synthetic", "amount": 500, "from": "2026-02", "to": ""}, "from"),
        (
            "quality",
            {"dataset": "synthetic", "from": "2026-03-01", "to": "2026-02-01"},
            "from",
        ),
        ("annual-difference", {"monthly_amount": 1, "first_cost": "inf", "second_cost": 0}, None),
        ("datasets", {"x": 1}, "x"),
    ],
)
def test_invalid_parameters(api, path, params, field):
    message = error(api(path, **params), 422, "invalid_parameter", field or "first_cost")
    assert message


def test_unavailable_amount_lists_the_available_ones(api):
    message = error(
        api("comparisons", dataset="synthetic", amount=1000), 422, "invalid_parameter", "amount"
    )
    assert "Available: 500, 2000" in message
    many = api("comparisons", dataset="survey", amount=700).json()["error"]["message"]
    assert " more" in many


def test_not_found(api):
    error(api("nothing"), 404, "not_found")
    error(api("comparisons", dataset="manual", amount=1000), 404, "not_found", "dataset")
    unknown = api("observations", dataset="survey", provider_id="demo_app_a")
    error(unknown, 404, "not_found", "provider_id")


def test_empty_dataset_is_empty_not_an_error(api):
    assert api("observations", dataset="manual").json()["observations"] == []
    body = api("quality", dataset="manual").json()
    assert (body["problems"], body["usability"]["observations"]) == ([], 0)


@pytest.mark.parametrize(
    ("dataset", "amount", "basis", "day", "start", "end"),
    [
        ("synthetic", 2000, "outlay", "0001-01-01", "0001-01-01", "0001-01-01"),
        ("synthetic", 2000, "outlay", "0001-01-03", "0001-01-01", "0001-01-03"),
        ("synthetic", 2000, "outlay", "0001-01-04", "0001-01-01", "0001-01-04"),
        ("synthetic", 2000, "outlay", "9999-12-31", "9999-12-28", "9999-12-31"),
        ("survey", 735, "principal", "0001-01-01", "0001-01-01", "0001-03-31"),
        ("survey", 735, "principal", "1677-09-21", "1677-07-01", "1677-09-30"),
        ("survey", 735, "principal", "2262-04-12", "2262-04-01", "2262-06-30"),
        ("survey", 735, "principal", "9999-12-31", "9999-10-01", "9999-12-31"),
    ],
)
def test_comparison_at_the_ends_of_the_calendar_is_empty(
    api, dataset, amount, basis, day, start, end
):
    response = api("comparisons", dataset=dataset, amount=amount, basis=basis, date=day)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["period_start"], body["period_end"]) == (start, end)
    assert (body["headline"], body["stale"], body["benchmarks"]) == ([], [], [])


def test_nothing_can_be_written(api, api_url, shared_db):
    before = hashlib.sha256(shared_db.read_bytes()).hexdigest()
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        response = httpx.request(method, f"{api_url}/api/v1/observations", trust_env=False)
        error(response, 405, "method_not_allowed")
    injected = api("observations", dataset="survey", provider_id="x'; DROP TABLE observations;--")
    error(injected, 404, "not_found", "provider_id")
    assert hashlib.sha256(shared_db.read_bytes()).hexdigest() == before


def test_documentation_lists_only_get(api_url):
    schema = httpx.get(f"{api_url}/openapi.json", trust_env=False).json()
    assert len(schema["paths"]) == 7
    assert all(list(methods) == ["get"] for methods in schema["paths"].values())
    assert httpx.get(f"{api_url}/docs", trust_env=False).status_code == 200


@pytest.mark.parametrize("content", [None, b"not a database" * 99], ids=["missing", "damaged"])
def test_unusable_database(tmp_path, content):
    path = tmp_path / "private-folder.db"
    if content:
        path.write_bytes(content)
    with serve(path) as url:
        message = error(fetch(url, "datasets"), 503, "database_unavailable")
    assert "private-folder" not in message
    assert path.exists() is bool(content)  # a writable connection would have created it


def test_unexpected_error_hides_details(conn, write_csv, tmp_path):
    import_csv(conn, write_csv({}))
    conn.execute("UPDATE reference_rates SET as_of = '2026-02-01'")  # damaged: in the future
    with serve(tmp_path / "test.db") as url:
        message = error(fetch(url, "observations", dataset="manual"), 500, "internal_error")
    assert "reference" not in message
