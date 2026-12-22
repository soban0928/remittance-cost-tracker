"""Shared helpers. The whole suite runs without a network connection."""

import csv
import socket
from pathlib import Path

import pytest

from remitcost import db
from remitcost.ingest import COLUMNS

ROOT = Path(__file__).parents[1]
WORLD_BANK = ROOT / "data" / "worldbank_uae_pakistan.csv"

QUOTE = {
    "provider_id": "wise",
    "observed_at": "2026-01-05T10:00:00+04:00",
    "send_amount_aed": "1000",
    "fee_aed": "20",
    "fee_mode": "deducted",
    "quoted_rate": "79.2",
    "reference_rate": "80",
    "reference_source": "Test rate",
    "reference_as_of": "2026-01-05T09:00:00+04:00",
    "payment_method": "cash",
    "delivery_method": "cash_pickup",
    "source_ref": "",
}
META = """\
data_kind = "{kind}"
source_name = "Test source"
source_url = ""
licence = "Test only"
retrieved_on = 2026-12-22
"""


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "test.db")
    db.initialise(connection)
    yield connection
    connection.close()


@pytest.fixture
def write_csv(tmp_path):
    """Write quotes that differ from QUOTE in the given cells, with a provenance file."""

    def write(*rows, name="quotes.csv", kind="manual", meta=META):
        path = tmp_path / name
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, COLUMNS)
            writer.writeheader()
            writer.writerows({**QUOTE, **row} for row in rows)
        path.with_suffix(".meta.toml").write_text(meta.format(kind=kind), encoding="utf-8")
        return path

    return write
