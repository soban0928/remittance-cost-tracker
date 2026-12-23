"""The schema refuses bad data even if the import code were wrong."""

import sqlite3

import pytest

from remitcost import cli, db
from remitcost.ingest import import_csv

GOOD = {
    "provider_id": "demo_app_a",
    "batch_id": 1,
    "reference_id": 1,
    "is_synthetic": 1,
    "observed_at": "2026-01-05T06:00:00Z",
    "amount_fils": 200_000,
    "fee_fils": 2_200,
    "fee_mode": "deducted",
    "quoted_rate_e6": 80_000_000,
    "payment_method": "cash",
    "delivery_method": "cash_pickup",
}


@pytest.fixture
def seeded(conn):
    """Batch and reference 1 are synthetic; batch and reference 2 are genuine."""
    for number, kind in ((1, "synthetic"), (2, "survey")):
        flag = int(kind == "synthetic")
        batch = {"batch_id": number, "file_sha256": str(number), "data_kind": kind}
        text = ("file_name", "source_name", "source_url", "licence", "attribution", "notes")
        batch |= dict.fromkeys((*text, "retrieved_on", "imported_at"), "x")
        db.insert(conn, "import_batches", {**batch, "is_synthetic": flag})
        reference = {"reference_id": number, "source_name": kind, "as_of": "2026-01-05"}
        db.insert(
            conn, "reference_rates", {**reference, "rate_e6": 80_000_000, "is_synthetic": flag}
        )
    return conn


def add(conn, **changes):
    db.insert(conn, "observations", {**GOOD, **changes})


def test_a_valid_observation_is_stored(seeded):
    add(seeded)
    add(seeded, provider_id="wise", batch_id=2, reference_id=None, is_synthetic=0, fee_fils=None)


@pytest.mark.parametrize(
    "changes",
    [
        {},  # exact duplicate of the first row
        {"observed_at": "2026-01-06", "provider_id": "wise"},
        {"observed_at": "2026-01-06", "provider_id": "wise", "is_synthetic": 0},
        {"observed_at": "2026-01-06", "batch_id": 2},
        {"observed_at": "2026-01-06", "batch_id": 2, "reference_id": None},
        {"observed_at": "2026-01-06", "reference_id": 2},
        {"observed_at": "2026-01-06", "provider_id": "nobody"},
        {"observed_at": "2026-01-06", "fee_fils": -1},
        {"observed_at": "2026-01-06", "fee_fils": 200_000},
        {"observed_at": "2026-01-06", "amount_fils": 0, "fee_mode": "added"},
        {"observed_at": "2026-01-06", "amount_fils": 1999.5},
        {"observed_at": "2026-01-06", "quoted_rate_e6": 0},
        {"observed_at": "2026-01-06", "fee_mode": "both"},
        {"observed_at": "2026-01-06", "payment_method": "gold"},
        {"observed_at": "2026-01-06", "delivery_method": "pigeon"},
        {"observed_at": "January"},
    ],
)
def test_bad_observations_are_refused(seeded, changes):
    add(seeded)
    with pytest.raises(sqlite3.IntegrityError):
        add(seeded, **changes)


def test_one_source_cannot_have_two_rates_at_one_instant(seeded):
    row = {"source_name": "s", "as_of": "2026-01-05T06:00:00Z", "is_synthetic": 0}
    db.insert(seeded, "reference_rates", {**row, "rate_e6": 1})
    with pytest.raises(sqlite3.IntegrityError):
        db.insert(seeded, "reference_rates", {**row, "rate_e6": 2})
    # A date alone may cover several readings, as it does in the World Bank survey.
    for rate in (1, 2):
        db.insert(seeded, "reference_rates", {**row, "as_of": "2026-01-05", "rate_e6": rate})


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ("2026-01-05T19:59:59Z", "2026-01-05"),
        ("2026-01-05T20:00:00Z", "2026-01-06"),
        ("2026-01-05", "2026-01-05"),
    ],
)
def test_observation_date_follows_dubai(seeded, stored, expected):
    add(seeded, observed_at=stored)
    assert seeded.execute("SELECT observed_on FROM observations").fetchone()[0] == expected


def test_registry_has_twelve_fictional_providers_and_every_real_one(conn):
    providers = db.fetch_providers(conn)
    assert providers["is_synthetic"].value_counts().to_dict() == {0: 15, 1: 12}
    fictional = providers[providers["is_synthetic"] == 1]
    assert fictional["name"].str.startswith("Demo ").all()
    assert set(providers["category"]) == {
        "bank",
        "exchange_house",
        "money_transfer_operator",
        "app",
    }


def test_initialise_can_be_repeated(conn):
    db.initialise(conn)
    assert len(db.fetch_providers(conn)) == 27


def test_changed_registry_entry_is_reported(conn):
    conn.execute("UPDATE providers SET name = 'Other' WHERE provider_id = 'wise'")
    with pytest.raises(db.DatabaseError, match="wise"):
        db.initialise(conn)


def test_foreign_or_outdated_databases_are_refused(tmp_path):
    other = db.connect(tmp_path / "other.db")
    other.execute("CREATE TABLE unrelated (x)")
    with pytest.raises(db.DatabaseError, match="did not create"):
        db.initialise(other)
    other.execute("PRAGMA user_version = 99")
    with pytest.raises(db.DatabaseError, match="version 99"):
        db.initialise(other)
    other.close()


def test_read_only_connection_cannot_write(conn, tmp_path):
    reader = db.connect(tmp_path / "test.db", read_only=True)
    assert len(db.fetch_providers(reader)) == 27
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        reader.execute("DELETE FROM providers")
    reader.close()
    with pytest.raises(db.DatabaseError, match="not found"):
        db.connect(tmp_path / "absent.db", read_only=True)


def test_transaction_undoes_everything_on_error(conn):
    with pytest.raises(RuntimeError), db.transaction(conn):
        conn.execute("DELETE FROM providers")
        raise RuntimeError
    assert len(db.fetch_providers(conn)) == 27


def test_unknown_dataset_is_refused(conn):
    with pytest.raises(ValueError, match="unknown dataset"):
        db.fetch_observations(conn, "all")


def test_outdated_database_is_kept_with_the_data_in_it(conn, write_csv, tmp_path, capsys):
    """Every command refuses an older database and leaves the user's own quotes untouched."""
    own = write_csv({})
    assert import_csv(conn, own).inserted == 1
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION - 1}")
    conn.close()
    path = tmp_path / "test.db"
    before = path.read_bytes()
    for command in (["init"], ["demo"], ["import", str(own)]):
        assert cli.main(["--db", str(path), *command]) == 1
        assert "It was not changed. Keep it" in capsys.readouterr().err
        assert path.read_bytes() == before
