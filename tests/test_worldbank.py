"""Independent check: published World Bank results that this project did not calculate."""

import pytest

from conftest import WORLD_BANK
from remitcost import db
from remitcost.analysis import add_costs, compare_on, quarter_bounds, trend
from remitcost.ingest import import_csv


@pytest.fixture
def survey(conn):
    result = import_csv(conn, WORLD_BANK)
    assert (result.inserted, result.duplicate, result.rejected) == (1255, 0, 0)
    return add_costs(db.fetch_observations(conn, "survey"))


def test_every_reported_margin_and_total_is_reproduced(survey):
    """The reported figures come from the World Bank. This project did not calculate them."""
    assert survey[["reported_markup_bp", "reported_cost_bp"]].notna().all(axis=None)
    for row in survey.itertuples():
        # Published figures are rounded to 0.01 (so 0.005 either way), and the survey's own rates
        # to about 4 decimals (up to 0.0002 more). The total adds two rounded parts.
        assert row.markup_rate * 100 == pytest.approx(row.reported_markup_bp / 100, abs=0.0052)
        assert (row.fee / row.principal + row.markup_rate) * 100 == pytest.approx(
            row.reported_cost_bp / 100, abs=0.0101
        )
        assert row.cost_to_principal == pytest.approx(row.fee / row.principal + row.markup_rate)


def test_example_e6(survey):
    """Third quarter of 2025, AED 735, as printed on the World Bank corridor page."""
    ranked, _, _ = compare_on(survey, 735, "principal", "2025-08-22")
    assert len(ranked) == 17
    totals = {
        (r.provider_id, r.payment_method): (round(100 * r.cost_to_principal, 2), r.total_cost)
        for r in ranked.itertuples()
    }
    for service, percent, dirhams in (
        (("al_ansari", "cash"), -0.49, -3.60),
        (("moneygram", "cash"), 1.99, 14.65),
        (("wise", "debit_card"), 5.12, 37.63),
        (("western_union", "cash"), 6.32, 46.46),
        (("dubai_islamic", "cash"), 11.90, 87.48),
    ):
        assert totals[service][0] == pytest.approx(percent, abs=0.001)
        # The page multiplies a rounded margin by 735, so it can differ by 0.04.
        assert totals[service][1] == pytest.approx(dirhams, abs=0.04)


def test_quarter_with_several_interbank_rates_is_not_ranked(survey):
    several = compare_on(survey, 735, "principal", "2025-08-22")
    assert not several.like_for_like
    assert len(several.benchmarks) > 1
    assert several.headline["rank"].isna().all()
    one = compare_on(survey, 735, "principal", "2016-05-12")
    assert one.like_for_like
    assert one.headline["rank"].notna().all()


def test_every_eligible_provider_is_kept(survey):
    """The selection rule has no limit on the number of providers."""
    counts = survey["provider_id"].value_counts()
    assert len(counts) == 14
    assert counts[["uae_exchange", "worldremit", "ezremit"]].tolist() == [96, 35, 8]


def test_fee_changes_with_the_amount(survey):
    """Why a fee must not be carried to another amount."""
    wise = survey[
        (survey["provider_id"] == "wise")
        & (survey["observed_on"] == "2025-08-20")
        & (survey["payment_method"] == "debit_card")
    ]
    assert dict(zip(wise["amount_fils"], wise["fee"], strict=True)) == {
        73_500: 36.60,
        183_500: 78.61,
    }


def test_survey_is_quarterly_dated_and_genuine(survey):
    assert survey["observed_at"].str.len().unique().tolist() == [10]
    assert (survey["observed_at"] == survey["reference_as_of"]).all()
    assert survey["is_synthetic"].unique().tolist() == [0]
    points = trend(survey, 735, "principal", "2016-01-01", "2025-12-31")
    assert points["period"].str.fullmatch(r"\d{4}-Q[1-4]").all()
    gap = points[(points["provider_id"] == "al_ansari") & (points["status"] == "missing")]
    assert set(gap["period"]) == {"2025-Q2"}  # the source has no such quarter


def test_suspicious_published_rows_are_flagged_not_changed(survey):
    flagged = survey[survey["blocked_by"] == "implausible_rate"]
    assert flagged["provider_id"].unique().tolist() == ["al_fardan"]
    assert flagged["source_ref"].nunique() == 3
    assert flagged["markup_rate"].between(0.20, 0.22).all()


def test_licence_and_required_attribution_are_stored(conn, survey):
    batch = db.fetch_batches(conn, "survey").iloc[0]
    assert batch["licence"] == "CC BY 4.0"
    assert batch["attribution"] == (
        "The World Bank, Remittance Prices Worldwide, "
        "available at http://remittanceprices.worldbank.org"
    )
    assert "Changed from the original" in batch["notes"]
    assert (batch["rows_read"], batch["rows_inserted"]) == (1255, 1255)


def test_findings_in_the_readme(survey):
    usable = survey[survey["blocked_by"] == ""]
    free = usable[usable["fee_fils"] == 0]
    assert (len(usable), len(free)) == (1249, 618)
    assert (free["quoted_rate_e6"] < free["reference_rate_e6"]).sum() == 505

    charged = usable[usable["fee_fils"] > 0]
    assert len(charged) == 631
    assert (charged["markup_cost"] > charged["fee"]).sum() == 102

    columns = ["source_ref", "amount_fils", "fee_fils", "reported_cost_bp"]
    small = usable.loc[usable["amount_fils"] == 73_500, columns]
    large = usable.loc[usable["amount_fils"] == 183_500, columns]
    pairs = small.merge(large, on="source_ref", suffixes=("", "_large"))
    pairs = pairs[pairs["fee_fils"] > 0]
    assert len(pairs) == 397
    assert (pairs["reported_cost_bp_large"] < pairs["reported_cost_bp"]).all()

    for amount, highest in ((735, 1190), (1835, 676)):
        latest = compare_on(survey, amount, "principal", "2025-08-22").headline
        assert (len(latest), latest["provider_id"].nunique()) == (17, 11)
        assert (latest["reported_cost_bp"].min(), latest["reported_cost_bp"].max()) == (
            -49,
            highest,
        )

    assert (usable["reported_cost_bp"] < 0).sum() == 107
    quarters = sorted({quarter_bounds(day)[0] for day in survey["observed_on"]})
    comparisons = [
        compare_on(survey, amount, "principal", day) for day in quarters for amount in (735, 1835)
    ]
    assert len(comparisons) == 74
    assert sum(comparison.like_for_like for comparison in comparisons) == 38
