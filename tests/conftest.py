"""Shared helpers. The whole suite runs offline: only this computer can be reached."""

import csv
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn

from remitcost import db
from remitcost.api import create_app
from remitcost.ingest import COLUMNS, OPTIONAL_COLUMNS, import_csv
from remitcost.synthetic import write_demo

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


LOOPBACK = "127.0.0.1"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    connect, resolve = socket.socket.connect, socket.getaddrinfo

    def local_connect(self, address):
        assert address[0] == LOOPBACK, "a test tried to use the network"
        return connect(self, address)

    def local_resolve(host, *args, **kwargs):
        assert host == LOOPBACK, "a test tried to use the network"
        return resolve(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", local_connect)
    monkeypatch.setattr(socket, "getaddrinfo", local_resolve)


@contextmanager
def serve(database):
    """Run the real API for a database on a free local port, and give its address."""
    with socket.socket() as listener:
        listener.bind((LOOPBACK, 0))
        config = uvicorn.Config(create_app(database), log_level="critical", ws="none")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        while not server.started:
            assert thread.is_alive()
            time.sleep(0.01)
        yield f"http://{LOOPBACK}:{listener.getsockname()[1]}"
        server.should_exit = True
        thread.join()


@pytest.fixture(scope="session")
def shared_db(tmp_path_factory):
    """Synthetic and World Bank data. Own records are empty. Do not write to it."""
    folder = tmp_path_factory.mktemp("shared")
    connection = db.connect(folder / "shared.db")
    db.initialise(connection)
    import_csv(connection, write_demo(folder))
    import_csv(connection, WORLD_BANK)
    connection.close()
    return folder / "shared.db"


@pytest.fixture(scope="session")
def api_url(shared_db):
    with serve(shared_db) as url:
        yield url


def fetch(url, path, **params):
    """Call the API independently of the dashboard."""
    names = {name.rstrip("_"): value for name, value in params.items()}
    return httpx.get(f"{url}/api/v1/{path}", params=names, trust_env=False, timeout=20)


@pytest.fixture
def api(api_url):
    return lambda path, **params: fetch(api_url, path, **params)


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
            extra = [name for name in OPTIONAL_COLUMNS if any(name in row for row in rows)]
            writer = csv.DictWriter(handle, [*COLUMNS, *extra], restval="")
            writer.writeheader()
            writer.writerows({**QUOTE, **row} for row in rows)
        path.with_suffix(".meta.toml").write_text(meta.format(kind=kind), encoding="utf-8")
        return path

    return write
