"""Comparisons, trends and quality counts, with expected values worked out by hand."""

import pandas as pd
import pytest

from remitcost import db
from remitcost.analysis import (
    add_costs,
    comparable_amounts,
    compare,
    compare_on,
    period_of,
    quality_counts,
    quarter_bounds,
    summarise_trend,
    trend,
)
from remitcost.ingest import import_csv

DAY = "2026-01-05"
CASH = ("wise", "cash", "cash_pickup")


@pytest.fixture
def costed(conn, write_csv):
    """Import rows and return them with costs."""

    def load(*rows, kind="manual"):
        result = import_csv(conn, write_csv(*rows, kind=kind))
        assert result.rejected == 0, result.issues
        return add_costs(db.fetch_observations(conn, kind))

    return load


def at(day, hour=10):
    """Observation and reference times on one day."""
    return {
        "observed_at": f"{day}T{hour:02}:00:00+04:00",
        "reference_as_of": f"{day}T09:00:00+04:00",
    }


def reasons(excluded):
    return dict(zip(excluded["provider_id"], excluded["reason"], strict=True))


def test_costs_match_the_hand_calculation(costed):
    row = costed({}).iloc[0]  # example E2
    assert row["total_cost"] == pytest.approx(29.80)
    assert row["cost_to_outlay"] == pytest.approx(0.0298)
    assert row["recipient_amount"] == pytest.approx(77_616)
    assert (row["principal_fils"], row["outlay_fils"]) == (98_000, 100_000)
    assert (row["blocked_by"], row["warnings"]) == ("", ())


def test_ranking_at_a_fixed_budget(costed):
    frame = costed(
        {"provider_id": "wise", "fee_aed": "0", "quoted_rate": "76.24"},  # 47.00
        {"provider_id": "ubl", "fee_aed": "11", "quoted_rate": "80"},  # 11.00
        {"provider_id": "lari", "fee_aed": "0", "quoted_rate": "80.40"},  # -5.00
        {"provider_id": "remitly", "fee_aed": "11", "quoted_rate": "80"},  # 11.00, a tie
    )
    ranked, _, excluded = compare(frame, 1000, "outlay", DAY, DAY)
    assert ranked["provider_id"].tolist() == ["lari", "remitly", "ubl", "wise"]
    assert ranked["rank"].tolist() == [1, 2, 2, 4]
    assert ranked["total_cost"].tolist() == pytest.approx([-5, 11, 11, 47])
    assert ranked["recipient_amount"].is_monotonic_decreasing
    assert excluded.empty


def test_fees_are_never_carried_to_another_amount_or_convention(costed):
    """'1,000 plus a fee of 20' is an outlay of 1,020, and is compared only as that."""
    frame = costed({}, {"provider_id": "ubl", "fee_mode": "added"})
    ranked, _, excluded = compare(frame, 1000, "outlay", DAY, DAY)
    assert ranked["provider_id"].tolist() == ["wise"]
    assert reasons(excluded) == {"ubl": "different_amount_basis"}

    ranked, _, excluded = compare(frame, 1000, "principal", DAY, DAY)
    assert ranked["provider_id"].tolist() == ["ubl"]
    assert reasons(excluded) == {"wise": "different_amount_basis"}

    ranked, _, _ = compare(frame, 1020, "outlay", DAY, DAY)
    assert ranked["provider_id"].tolist() == ["ubl"]
    assert comparable_amounts(frame, "outlay") == [1000, 1020]
    assert comparable_amounts(frame, "principal") == [980, 1000]


def test_unusable_quotes_are_listed_with_the_reason(costed):
    no_reference = dict.fromkeys(("reference_rate", "reference_source", "reference_as_of"), "")
    frame = costed(
        {"provider_id": "wise"},
        {"provider_id": "ubl", "fee_aed": ""},
        {"provider_id": "lari", **no_reference},
        {"provider_id": "remitly", "reference_as_of": "2026-01-01T09:00:00+04:00"},
        {"provider_id": "moneygram", "quoted_rate": "7.92"},
        {"provider_id": "al_ansari", **at("2025-12-01")},
    )
    ranked, _, excluded = compare_on(frame, 1000, "outlay", DAY)
    assert ranked["provider_id"].tolist() == ["wise"]
    assert reasons(excluded) == {
        "ubl": "missing_fee",
        "lari": "missing_reference",
        "remitly": "expired_reference",
        "moneygram": "implausible_rate",
        "al_ansari": "no_observation",
    }


def test_expired_reference_is_not_used_for_a_cost(costed):
    row = costed({"reference_as_of": "2026-01-01T09:00:00+04:00"}).iloc[0]
    assert pd.isna(row["markup_rate"])
    assert pd.isna(row["total_cost"])
    assert row["recipient_amount"] == pytest.approx(77_616)


def test_stale_reference_is_used_with_a_warning(costed):
    row = costed({"reference_as_of": "2026-01-02T09:00:00+04:00"}).iloc[0]
    assert row["total_cost"] == pytest.approx(29.80)
    assert row["warnings"] == ("stale_reference",)
    assert row["reference_age_hours"] == 73


def test_date_only_reference_is_marked(costed):
    row = costed({"observed_at": DAY, "reference_as_of": DAY}).iloc[0]
    assert row["warnings"] == ("date_only_reference",)
    assert pd.isna(row["reference_age_hours"])


def test_future_reference_in_a_damaged_database_stops_the_analysis(conn, costed):
    costed({})
    conn.execute("UPDATE reference_rates SET as_of = '2026-02-01'")
    with pytest.raises(ValueError, match="future reference"):
        add_costs(db.fetch_observations(conn, "manual"))


def test_last_usable_quote_of_the_period_is_ranked(costed):
    frame = costed(
        {**at(DAY, 9), "fee_aed": "30"},
        {**at(DAY, 12), "fee_aed": "10"},
        {**at(DAY, 15), "fee_aed": ""},
    )
    ranked, _, excluded = compare(frame, 1000, "outlay", DAY, DAY)
    assert ranked["fee"].tolist() == [10]
    assert excluded["reason"].tolist() == ["missing_fee"]  # the newer, unusable quote is shown


def test_superseded_faulty_quote_is_not_listed(costed):
    frame = costed({**at(DAY, 9), "fee_aed": ""}, at(DAY, 12))
    ranked, _, excluded = compare(frame, 1000, "outlay", DAY, DAY)
    assert len(ranked) == 1
    assert excluded.empty


@pytest.mark.parametrize(
    ("day", "count", "warned"), [(DAY, 1, False), ("2026-01-08", 1, True), ("2026-01-09", 0, False)]
)
def test_old_quotes_are_marked_then_dropped(costed, day, count, warned):
    ranked, stale, excluded = compare_on(costed({}), 1000, "outlay", day)
    assert len(ranked) + len(stale) == count
    assert len(stale) == warned
    assert all("stale_quote" in warnings for warnings in stale["warnings"])
    assert len(excluded) == 1 - count


def test_stale_reference_is_visible_but_never_ranked(costed):
    frame = costed(
        {"provider_id": "wise", "fee_aed": "0", "reference_as_of": "2026-01-02T09:00:00+04:00"},
        {"provider_id": "ubl", "fee_aed": "30"},
    )
    ranked, stale, excluded = compare_on(frame, 1000, "outlay", DAY)
    assert (ranked["provider_id"].tolist(), ranked["rank"].tolist()) == (["ubl"], [1])
    assert stale["provider_id"].tolist() == ["wise"]  # cheaper, but not in the headline
    assert stale["warnings"].tolist() == [("stale_reference",)]
    assert stale["total_cost"].tolist() == pytest.approx([10])
    assert "rank" not in stale
    assert excluded.empty


def test_different_benchmarks_are_alphabetical_and_not_ranked(costed):
    other = {"reference_rate": "79.6", "reference_source": "B"}
    frame = costed(
        {"provider_id": "wise", "fee_aed": "0", **other},  # 0.4 / 79.6 = 0.50%
        {"provider_id": "ubl", "fee_aed": "0"},  # 0.8 / 80 = 1.00%
        {"provider_id": "emirates_nbd", "fee_aed": "0", "quoted_rate": "78.4"},  # 2.00%
    )
    result = compare_on(frame, 1000, "outlay", DAY)
    names = ["Emirates NBD (DirectRemit)", "UBL (Tezraftaar)", "Wise"]
    assert result.headline["provider_name"].tolist() == names  # by cost, it would be reversed
    # The last two pay out the same, which is why an order by cost would mislead.
    assert result.headline["recipient_amount"].tolist()[1:] == pytest.approx([79_200, 79_200])
    assert not result.like_for_like
    assert result.headline["rank"].isna().all()
    assert result.benchmarks["reference_rate_e6"].tolist() == [79_600_000, 80_000_000]


def test_stale_quotes_with_different_benchmarks_are_alphabetical(costed):
    old = {"reference_as_of": "2026-01-02T09:00:00+04:00", "fee_aed": "0"}
    frame = costed(
        {"provider_id": "wise", **old, "reference_rate": "79.6", "reference_source": "B"},
        {"provider_id": "ubl", **old},
    )
    assert compare_on(frame, 1000, "outlay", DAY).stale["provider_id"].tolist() == ["ubl", "wise"]


def test_filters_by_method(costed):
    frame = costed({}, {"payment_method": "debit_card", "delivery_method": "bank_deposit"})
    for filters in ({"payment_method": "cash"}, {"delivery_method": "cash_pickup"}):
        ranked, _, excluded = compare(frame, 1000, "outlay", DAY, DAY, **filters)
        assert ranked["payment_method"].tolist() == ["cash"]
        assert excluded.empty


def daily(day, **changes):
    return {"provider_id": "demo_app_a", **at(day), **changes}


def test_daily_trend_keeps_gaps(costed):
    frame = costed(
        daily("2026-01-05", fee_aed="0"),  # 1.00%
        daily("2026-01-06", fee_aed="20"),  # 2.98%
        daily("2026-01-08", fee_aed=""),
        daily("2026-01-09", fee_aed="10"),  # 1.99%
        daily("2026-01-10", fee_aed="50", reference_as_of="2026-01-09T09:00:00+04:00"),
        kind="synthetic",
    )
    points = trend(frame, 1000, "outlay", "2026-01-01", "2026-12-31")
    assert points["period"].tolist() == [f"2026-01-{day:02}" for day in range(5, 11)]
    assert points["status"].tolist() == [
        "observed",
        "observed",
        "missing",
        "excluded",
        "observed",
        "observed",
    ]
    costs = points["cost_to_outlay"]
    assert costs.isna().tolist() == [False, False, True, True, False, False]
    assert costs.dropna().tolist() == pytest.approx([0.01, 0.0298, 0.0199, 0.0595])

    summary = summarise_trend(points, "outlay").iloc[0]
    assert summary["median_cost"] == pytest.approx(0.0199)  # the stale 5.95% does not count
    counts = summary[["used", "stale", "excluded", "missing", "expected"]].tolist()
    assert counts == [3, 1, 1, 1, 6]


def test_daily_provider_that_stops_is_missing_to_the_end(costed):
    frame = costed(
        daily("2026-01-05"),
        daily("2026-01-05", provider_id="demo_app_b"),
        daily("2026-01-07", provider_id="demo_app_b"),
        kind="synthetic",
    )
    points = trend(frame, 1000, "outlay", "2026-01-05", "2026-01-07")
    first = points[points["provider_id"] == "demo_app_a"]
    assert first["status"].tolist() == ["observed", "missing", "missing"]


def survey(day, **changes):
    return {"observed_at": day, "reference_as_of": day, "fee_mode": "added", **changes}


def test_survey_stays_quarterly(costed):
    frame = costed(
        survey("2025-02-20"),
        survey("2025-08-20"),
        survey("2025-08-15", provider_id="ubl"),
        kind="survey",
    )
    points = trend(frame, 1000, "principal", "2025-01-01", "2025-12-31")
    wise = points[points["provider_id"] == "wise"]
    assert wise["period"].tolist() == ["2025-Q1", "2025-Q2", "2025-Q3"]
    assert wise["status"].tolist() == ["observed", "missing", "observed"]
    assert len(points[points["provider_id"] == "ubl"]) == 1  # not "missing" before it joined

    # Different collection days in one quarter are compared, each with its own date.
    ranked, _, _ = compare_on(frame, 1000, "principal", "2025-09-30")
    assert set(ranked["observed_on"]) == {"2025-08-20", "2025-08-15"}
    assert ranked["cost_to_principal"].tolist() == pytest.approx([0.03, 0.03])


def test_irregular_data_has_no_missing_periods(costed):
    points = trend(costed({}, at("2026-01-20")), 1000, "outlay", "2026-01-01", "2026-01-31")
    assert points["status"].tolist() == ["observed", "observed"]


def test_trend_outside_the_data_is_empty(costed):
    points = trend(costed(daily(DAY), kind="synthetic"), 1000, "outlay", "2027-01-01", "2027-02-01")
    assert points.empty
    assert summarise_trend(points, "outlay").empty


def test_trend_with_only_unusable_quotes_has_no_median(costed):
    frame = costed(daily(DAY, quoted_rate="7.9"), kind="synthetic")
    summary = summarise_trend(trend(frame, 1000, "outlay", DAY, DAY), "outlay").iloc[0]
    assert pd.isna(summary["median_cost"])
    assert summary["excluded"] == 1


def test_empty_dataset_gives_empty_results(conn):
    frame = add_costs(db.fetch_observations(conn, "manual"))
    ranked, _, excluded = compare_on(frame, 1000, "outlay", DAY)
    assert ranked.empty
    assert excluded.empty
    assert compare_on(frame, 1000, "outlay", DAY).like_for_like
    assert trend(frame, 1000, "outlay", DAY, DAY).empty
    assert comparable_amounts(frame, "outlay") == []
    assert quality_counts(frame, db.fetch_issues(conn, "manual")).empty


def test_quality_counts_every_problem(conn, write_csv):
    import_csv(
        conn,
        write_csv(
            {"fee_aed": "", "quoted_rate": "7.9"},
            {"send_amount_aed": "500", "reference_as_of": "2026-01-01T09:00:00+04:00"},
            {"send_amount_aed": "oops"},
        ),
    )
    counts = quality_counts(
        add_costs(db.fetch_observations(conn, "manual")), db.fetch_issues(conn, "manual")
    )
    assert counts.to_numpy().tolist() == [
        ["import", "invalid_number", "", 1],
        ["observation", "expired_reference", "wise", 1],
        ["observation", "implausible_rate", "wise", 1],
        ["observation", "missing_fee", "wise", 1],
    ]


def test_datasets_cannot_be_combined(costed, conn, write_csv):
    first = costed({})
    import_csv(
        conn, write_csv(daily(DAY, reference_source="Demo"), name="demo.csv", kind="synthetic")
    )
    both = pd.concat([first, add_costs(db.fetch_observations(conn, "synthetic"))])
    with pytest.raises(ValueError, match="must not be combined"):
        compare_on(both, 1000, "outlay", DAY)


def test_invalid_arguments(costed):
    frame = costed({})
    for amount in (0, -1, 10.001):
        with pytest.raises(ValueError, match="amount"):
            compare(frame, amount, "outlay", DAY, DAY)
    with pytest.raises(ValueError, match="basis"):
        compare(frame, 1000, "total", DAY, DAY)
    with pytest.raises(ValueError, match="after end"):
        trend(frame, 1000, "outlay", "2026-02-01", "2026-01-01")


def test_periods():
    assert period_of("2025-08-20", "daily") == "2025-08-20"
    assert [period_of(f"2025-{m:02}-01", "quarterly")[-2:] for m in (1, 3, 4, 9, 10, 12)] == [
        *("Q1", "Q1", "Q2", "Q3", "Q4", "Q4")
    ]
    assert quarter_bounds("2024-02-29") == ("2024-01-01", "2024-03-31")
    assert quarter_bounds("2025-05-31") == ("2025-04-01", "2025-06-30")
    assert quarter_bounds("2025-08-20") == ("2025-07-01", "2025-09-30")
    assert quarter_bounds("0001-01-01") == ("0001-01-01", "0001-03-31")
    assert quarter_bounds("9999-12-31") == ("9999-10-01", "9999-12-31")
