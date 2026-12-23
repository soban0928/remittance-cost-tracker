"""SQLite access. All SQL lives here and in schema.sql."""

import csv
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

import pandas as pd

SCHEMA_VERSION = 2
DATA_KINDS = ("synthetic", "survey", "manual")


class DatabaseError(Exception):
    """The database is missing, incompatible or inconsistent with the registry."""


def connect(path: Path | str, *, read_only: bool = False) -> sqlite3.Connection:
    """Open a database with foreign keys enforced. Transactions are always explicit."""
    if sqlite3.sqlite_version_info < (3, 37):
        raise DatabaseError(f"SQLite 3.37 or later is required, found {sqlite3.sqlite_version}")
    if read_only:
        if not Path(path).is_file():
            raise DatabaseError(f"database not found: {path}")
        uri = f"{Path(path).resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, isolation_level=None)
    else:
        conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """Commit everything in the block, or nothing."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


def initialise(conn: sqlite3.Connection) -> None:
    """Create the schema and load the provider registry. Safe to repeat."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        if conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
            raise DatabaseError("the file is a SQLite database that this project did not create")
        schema = files("remitcost").joinpath("schema.sql").read_text(encoding="utf-8")
        try:
            conn.executescript(
                f"BEGIN IMMEDIATE;\n{schema}\nPRAGMA user_version = {SCHEMA_VERSION};\nCOMMIT;"
            )
        except BaseException:
            conn.rollback()
            raise
    check_version(conn)
    _load_registry(conn)


def check_version(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:
        raise DatabaseError(
            f"this database has schema version {version}, and {SCHEMA_VERSION} is needed. It was "
            "not changed. Keep it if it holds data you added. To continue, choose a new file with "
            "--db, run 'remitcost init' and import your CSV files again"
        )


def _load_registry(conn: sqlite3.Connection) -> None:
    text = files("remitcost").joinpath("providers.csv").read_text(encoding="utf-8")
    with transaction(conn):
        for row in csv.DictReader(text.splitlines()):
            wanted = (row["name"], row["category"], int(row["is_synthetic"]))
            stored = conn.execute(
                "SELECT name, category, is_synthetic FROM providers WHERE provider_id = ?",
                (row["provider_id"],),
            ).fetchone()
            if stored is None:
                conn.execute(
                    "INSERT INTO providers (provider_id, name, category, is_synthetic) "
                    "VALUES (?, ?, ?, ?)",
                    (row["provider_id"], *wanted),
                )
            elif tuple(stored) != wanted:
                raise DatabaseError(f"stored provider {row['provider_id']} differs from registry")


def provider_flags(conn: sqlite3.Connection) -> dict[str, bool]:
    """Map each provider id to whether the provider is fictional."""
    rows = conn.execute("SELECT provider_id, is_synthetic FROM providers")
    return {row["provider_id"]: bool(row["is_synthetic"]) for row in rows}


def find_batch(conn: sqlite3.Connection, file_sha256: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM import_batches WHERE file_sha256 = ?", (file_sha256,)
    ).fetchone()


def insert(conn: sqlite3.Connection, table: str, values: dict[str, object]) -> int:
    """Insert one row. Table and column names come from this package, never from input."""
    columns = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    cursor = conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())
    )
    return int(cursor.lastrowid or 0)


def set_batch_counts(
    conn: sqlite3.Connection, batch_id: int, inserted: int, duplicate: int, rejected: int
) -> None:
    conn.execute(
        "UPDATE import_batches SET rows_read = ?, rows_inserted = ?, rows_duplicate = ?, "
        "rows_rejected = ? WHERE batch_id = ?",
        (inserted + duplicate + rejected, inserted, duplicate, rejected, batch_id),
    )


def find_references(conn: sqlite3.Connection, source_name: str, as_of: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM reference_rates WHERE source_name = ? AND as_of = ?", (source_name, as_of)
    ).fetchall()


def find_observation(conn: sqlite3.Connection, key: dict[str, object]) -> sqlite3.Row | None:
    """Find a stored observation by its natural key, with its reference and source."""
    where = " AND ".join(f"o.{column} = ?" for column in key)
    return conn.execute(
        "SELECT o.fee_fils, o.quoted_rate_e6, o.source_ref, o.reported_markup_bp, "
        "o.reported_cost_bp, r.rate_e6 AS reference_rate_e6, "
        "r.source_name AS reference_source, r.as_of AS reference_as_of, b.data_kind, "
        "b.source_name FROM observations o JOIN import_batches b USING (batch_id) "
        f"LEFT JOIN reference_rates r USING (reference_id) WHERE {where}",
        tuple(key.values()),
    ).fetchone()


def fetch_observations(conn: sqlite3.Connection, data_kind: str) -> pd.DataFrame:
    """Return every observation of one dataset. Datasets are never combined."""
    if data_kind not in DATA_KINDS:
        raise ValueError(f"unknown dataset: {data_kind!r}")
    frame = _frame(
        conn,
        "SELECT o.observation_id, o.provider_id, p.name AS provider_name, p.category, "
        "o.observed_at, o.observed_on, o.amount_fils, o.fee_fils, o.fee_mode, o.quoted_rate_e6, "
        "o.payment_method, o.delivery_method, o.source_ref, o.reported_markup_bp, "
        "o.reported_cost_bp, r.rate_e6 AS reference_rate_e6, "
        "r.source_name AS reference_source, r.as_of AS reference_as_of, b.batch_id, b.data_kind, "
        "b.source_name, o.is_synthetic "
        "FROM observations o JOIN providers p USING (provider_id) "
        "JOIN import_batches b USING (batch_id) LEFT JOIN reference_rates r USING (reference_id) "
        "WHERE b.data_kind = ? ORDER BY o.observed_at, o.observation_id",
        (data_kind,),
    )
    for column in ("fee_fils", "reference_rate_e6", "reported_markup_bp", "reported_cost_bp"):
        frame[column] = frame[column].astype("Int64")
    return frame


def fetch_providers(conn: sqlite3.Connection) -> pd.DataFrame:
    return _frame(conn, "SELECT * FROM providers ORDER BY is_synthetic, category, name", ())


def fetch_batches(conn: sqlite3.Connection, data_kind: str) -> pd.DataFrame:
    return _frame(
        conn, "SELECT * FROM import_batches WHERE data_kind = ? ORDER BY batch_id", (data_kind,)
    )


def fetch_issues(conn: sqlite3.Connection, data_kind: str) -> pd.DataFrame:
    """Return the rows refused at import, with the file they came from."""
    return _frame(
        conn,
        "SELECT q.*, b.file_name FROM quality_issues q JOIN import_batches b USING (batch_id) "
        "WHERE b.data_kind = ? ORDER BY q.issue_id",
        (data_kind,),
    )


def _frame(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> pd.DataFrame:
    cursor = conn.execute(sql, params)
    columns = [item[0] for item in cursor.description]
    return pd.DataFrame([tuple(row) for row in cursor], columns=columns)
