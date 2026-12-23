"""Import: idempotency, conflicts, malformed files and every reason for refusing a row."""

import pytest

from conftest import META
from remitcost import db
from remitcost.ingest import COLUMNS, ImportFileError, import_csv

TABLES = ("import_batches", "observations", "reference_rates", "quality_issues")


def contents(conn):
    return {name: [tuple(r) for r in conn.execute(f"SELECT * FROM {name}")] for name in TABLES}


def test_values_are_stored_exactly(conn, write_csv):
    result = import_csv(conn, write_csv({"fee_aed": "15.75", "quoted_rate": "79.123456"}))
    assert (result.inserted, result.duplicate, result.rejected) == (1, 0, 0)
    row = db.fetch_observations(conn, "manual").iloc[0]
    assert row["amount_fils"] == 100_000
    assert row["fee_fils"] == 1_575
    assert row["quoted_rate_e6"] == 79_123_456
    assert row["reference_rate_e6"] == 80_000_000
    assert row["observed_at"] == "2026-01-05T06:00:00Z"
    assert row["reference_as_of"] == "2026-01-05T05:00:00Z"


def test_date_only_source_stays_date_only(conn, write_csv):
    import_csv(conn, write_csv({"observed_at": "2026-01-05", "reference_as_of": "2026-01-05"}))
    row = db.fetch_observations(conn, "manual").iloc[0]
    assert row["observed_at"] == row["reference_as_of"] == "2026-01-05"


def test_blank_fee_and_reference_stay_unknown(conn, write_csv):
    blank = dict.fromkeys(("fee_aed", "reference_rate", "reference_source", "reference_as_of"), "")
    assert import_csv(conn, write_csv(blank)).inserted == 1
    row = conn.execute("SELECT fee_fils, reference_id FROM observations").fetchone()
    assert tuple(row) == (None, None)


def test_same_file_twice_changes_nothing(conn, write_csv):
    path = write_csv({}, {"fee_aed": "oops"})
    import_csv(conn, path)
    before = contents(conn)
    assert import_csv(conn, path).already_imported
    assert contents(conn) == before


def test_same_content_under_another_name_changes_nothing(conn, write_csv):
    import_csv(conn, write_csv({}))
    before = contents(conn)
    assert import_csv(conn, write_csv({}, name="copy.csv")).already_imported
    assert contents(conn) == before


def test_same_file_with_changed_provenance_is_reported(conn, write_csv):
    import_csv(conn, write_csv({}))
    before = contents(conn)
    path = write_csv({}, meta=META.replace("Test only", "Other licence"))
    with pytest.raises(ImportFileError, match="licence"):
        import_csv(conn, path)
    assert contents(conn) == before


def test_overlapping_file_adds_only_new_rows(conn, write_csv):
    import_csv(conn, write_csv({}))
    result = import_csv(conn, write_csv({}, {"send_amount_aed": "500"}, name="more.csv"))
    assert (result.inserted, result.duplicate, result.rejected) == (1, 1, 0)


def test_the_same_instant_in_another_offset_is_a_duplicate(conn, write_csv):
    import_csv(conn, write_csv({}))
    path = write_csv({"observed_at": "2026-01-05T06:00:00Z"}, name="utc.csv")
    assert import_csv(conn, path).duplicate == 1


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"fee_aed": "21"}, "fee_fils"),
        ({"fee_aed": ""}, "fee_fils"),
        ({"quoted_rate": "79.3"}, "quoted_rate_e6"),
        ({"reference_as_of": "2026-01-05T08:00:00+04:00"}, "reference_as_of"),
        ({"source_ref": "other"}, "source_ref"),
    ],
)
def test_conflict_is_reported_and_keeps_the_stored_value(conn, write_csv, change, field):
    import_csv(conn, write_csv({}))
    before = contents(conn)["observations"]
    result = import_csv(conn, write_csv(change, name="changed.csv"))
    assert (result.inserted, result.duplicate, result.rejected) == (0, 0, 1)
    assert (result.issues[0].code, result.issues[0].field) == ("conflict", field)
    assert "stored" in result.issues[0].detail
    assert contents(conn)["observations"] == before
    assert db.fetch_issues(conn, "manual")["code"].tolist() == ["conflict"]


def test_conflicts_inside_one_file_are_reported(conn, write_csv):
    result = import_csv(conn, write_csv({}, {}, {"fee_aed": "21"}))
    assert (result.inserted, result.duplicate, result.rejected) == (1, 1, 1)


def test_same_quote_from_another_source_is_a_conflict(conn, write_csv):
    import_csv(conn, write_csv({}))
    path = write_csv(
        {}, {"send_amount_aed": "5"}, name="b.csv", meta=META.replace("Test source", "Other")
    )
    assert [issue.field for issue in import_csv(conn, path).issues] == ["source_name", "fee_aed"]


def test_two_reference_rates_at_one_instant_conflict(conn, write_csv):
    result = import_csv(conn, write_csv({}, {"send_amount_aed": "500", "reference_rate": "81"}))
    assert (result.issues[0].code, result.issues[0].field) == ("conflict", "reference_rate")


def test_both_fee_conventions_can_be_recorded(conn, write_csv):
    assert import_csv(conn, write_csv({}, {"fee_mode": "added"})).inserted == 2


@pytest.mark.parametrize(
    ("change", "code", "field"),
    [
        ({"provider_id": "nobody"}, "unknown_provider", "provider_id"),
        ({"provider_id": "demo_app_a"}, "provenance_mismatch", "provider_id"),
        ({"send_amount_aed": ""}, "invalid_number", "send_amount_aed"),
        ({"send_amount_aed": "0"}, "out_of_range", "send_amount_aed"),
        ({"send_amount_aed": "-100"}, "out_of_range", "send_amount_aed"),
        ({"send_amount_aed": "1000000.01"}, "out_of_range", "send_amount_aed"),
        ({"send_amount_aed": "9" * 30}, "out_of_range", "send_amount_aed"),
        ({"send_amount_aed": "1,000"}, "invalid_number", "send_amount_aed"),
        ({"send_amount_aed": "1e3"}, "invalid_number", "send_amount_aed"),
        ({"send_amount_aed": "\u0661\u0660"}, "invalid_number", "send_amount_aed"),
        ({"send_amount_aed": "100.001"}, "too_many_decimals", "send_amount_aed"),
        ({"fee_aed": "-1"}, "out_of_range", "fee_aed"),
        ({"fee_aed": "nan"}, "invalid_number", "fee_aed"),
        ({"fee_aed": "1000"}, "out_of_range", "fee_aed"),
        ({"fee_mode": "Added"}, "invalid_choice", "fee_mode"),
        ({"quoted_rate": ""}, "invalid_number", "quoted_rate"),
        ({"quoted_rate": "0"}, "out_of_range", "quoted_rate"),
        ({"quoted_rate": "inf"}, "invalid_number", "quoted_rate"),
        ({"quoted_rate": "79.1234567"}, "too_many_decimals", "quoted_rate"),
        ({"reference_rate": ""}, "incomplete_reference", "reference_rate"),
        ({"reference_source": ""}, "incomplete_reference", "reference_source"),
        ({"reference_as_of": ""}, "incomplete_reference", "reference_as_of"),
        ({"reference_as_of": "2026-01-05T10:00:01+04:00"}, "future_reference", "reference_as_of"),
        ({"reference_as_of": "2026-01-06"}, "future_reference", "reference_as_of"),
        ({"observed_at": "2026-01-05T10:00:00"}, "invalid_timestamp", "observed_at"),
        ({"observed_at": "05/01/2026"}, "invalid_timestamp", "observed_at"),
        ({"observed_at": "2026-02-30"}, "invalid_timestamp", "observed_at"),
        ({"observed_at": "9999-12-31T23:00:00Z"}, "invalid_timestamp", "observed_at"),
        ({"observed_at": "0001-01-01T00:00:00+04:00"}, "invalid_timestamp", "observed_at"),
        ({"observed_at": "2026-12-23"}, "out_of_range", "observed_at"),
        ({"payment_method": ""}, "invalid_choice", "payment_method"),
        ({"delivery_method": "post"}, "invalid_choice", "delivery_method"),
    ],
)
def test_bad_row_is_recorded_and_good_rows_are_kept(conn, write_csv, change, code, field):
    result = import_csv(conn, write_csv({"send_amount_aed": "500"}, change))
    assert (result.inserted, result.rejected) == (1, 1)
    stored = db.fetch_issues(conn, "manual").iloc[0]
    assert (stored["row_number"], stored["code"], stored["field"]) == (3, code, field)


def test_synthetic_data_cannot_use_a_real_provider(conn, write_csv):
    result = import_csv(conn, write_csv({}, kind="synthetic"))
    assert result.issues[0].code == "provenance_mismatch"


def test_synthetic_and_genuine_reference_rates_cannot_share_a_source(conn, write_csv):
    import_csv(conn, write_csv({}))
    path = write_csv({"provider_id": "demo_app_a"}, name="demo.csv", kind="synthetic")
    issue = import_csv(conn, path).issues[0]
    assert (issue.code, issue.field) == ("provenance_mismatch", "reference_source")


def test_row_with_wrong_number_of_cells(conn, write_csv):
    path = write_csv({})
    path.write_text(path.read_text() + "wise,2026-01-05\n\n", encoding="utf-8")
    result = import_csv(conn, path)
    assert result.inserted == 1
    assert [(i.row_number, i.code) for i in result.issues] == [(3, "malformed_row")]


HEADER = ",".join(COLUMNS)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "wrong headers"),
        (HEADER.encode(), "no data rows"),
        (HEADER.replace("fee_aed,", "").encode(), "missing \\['fee_aed'\\]"),
        ((HEADER + ",extra").encode(), "unknown \\['extra'\\]"),
        ((HEADER + ",fee_aed").encode(), "repeated \\['fee_aed'\\]"),
        (b"\xff\xfe\x00", "not UTF-8"),
        ((HEADER + '\nwise,"2026').encode(), "line 2"),
    ],
)
def test_malformed_file_is_refused_whole(conn, write_csv, content, message):
    path = write_csv({})
    path.write_bytes(content)
    with pytest.raises(ImportFileError, match=message):
        import_csv(conn, path)
    assert all(not rows for rows in contents(conn).values())


@pytest.mark.parametrize(
    ("meta", "message"),
    [
        ("data_kind = ", "not a readable TOML"),
        (META.replace('licence = "Test only"\n', ""), "missing \\['licence'\\]"),
        (META + 'colour = "red"\n', "unknown \\['colour'\\]"),
        (META.replace("Test only", " "), "licence must not be blank"),
        (META.replace("{kind}", "real"), "data_kind must be"),
        (META.replace("2026-12-22", '"yesterday"'), "retrieved_on must be"),
        (META.replace("2026-12-22", "20261222"), "retrieved_on must be text"),
    ],
)
def test_bad_provenance_is_refused(conn, write_csv, meta, message):
    with pytest.raises(ImportFileError, match=message):
        import_csv(conn, write_csv({}, meta=meta))
    assert contents(conn)["import_batches"] == []


def test_missing_files_are_refused(conn, write_csv, tmp_path):
    path = write_csv({})
    path.with_suffix(".meta.toml").unlink()
    with pytest.raises(ImportFileError, match="provenance file not found"):
        import_csv(conn, path)
    with pytest.raises(ImportFileError, match="cannot read"):
        import_csv(conn, tmp_path / "absent.csv")


def test_unexpected_error_leaves_nothing_behind(conn, write_csv, monkeypatch):
    def fail(*args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(db, "set_batch_counts", fail)
    with pytest.raises(RuntimeError):
        import_csv(conn, write_csv({}, {"fee_aed": "oops"}))
    assert all(not rows for rows in contents(conn).values())


def test_figures_reported_by_the_source_are_kept_and_checked(conn, write_csv):
    reported = {"reported_markup_pct": "-0.49", "reported_cost_pct": "1.5"}
    assert import_csv(conn, write_csv({"fee_aed": "20", **reported})).inserted == 1
    row = db.fetch_observations(conn, "manual").iloc[0]
    assert (row["reported_markup_bp"], row["reported_cost_bp"]) == (-49, 150)

    changed = write_csv({"fee_aed": "20", **reported, "reported_cost_pct": "1.6"}, name="b.csv")
    issue = import_csv(conn, changed).issues[0]
    assert (issue.code, issue.field) == ("conflict", "reported_cost_bp")
    for bad in ("abc", "--1", "1.234", "101"):
        result = import_csv(conn, write_csv({"reported_cost_pct": bad}, name="c.csv"))
        assert result.issues[0].field == "reported_cost_pct"
