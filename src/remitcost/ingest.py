"""CSV import with provenance (docs/DATA_PROVENANCE.md, sections 5 and 6)."""

import csv
import hashlib
import io
import re
import sqlite3
import tomllib
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from remitcost import db
from remitcost.quality import dubai_date, reference_age

COLUMNS = (
    "provider_id",
    "observed_at",
    "send_amount_aed",
    "fee_aed",
    "fee_mode",
    "quoted_rate",
    "reference_rate",
    "reference_source",
    "reference_as_of",
    "payment_method",
    "delivery_method",
    "source_ref",
)
# What the source itself says the cost is, as a percentage of the principal. Kept unchanged.
OPTIONAL_COLUMNS = ("reported_markup_pct", "reported_cost_pct")
FEE_MODES = ("added", "deducted")
PAYMENT_METHODS = ("cash", "bank_account", "debit_card", "credit_card", "multiple", "unknown")
DELIVERY_METHODS = ("bank_deposit", "cash_pickup", "mobile_wallet")
META_REQUIRED = ("data_kind", "source_name", "source_url", "licence", "retrieved_on")
META_OPTIONAL = ("attribution", "notes")

MAX_AMOUNT_FILS = 1_000_000 * 100
MAX_RATE_E6 = 10_000 * 1_000_000
MAX_REPORTED_BP = 100 * 100

_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_INSTANT = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+-][0-9]{2}:[0-9]{2})"
)


class ImportFileError(Exception):
    """The whole file is refused. Nothing was written."""


class RowError(Exception):
    """One row is refused, for a recorded reason."""

    def __init__(self, code: str, field_name: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.field = field_name
        self.detail = detail


@dataclass(frozen=True, slots=True)
class Issue:
    row_number: int
    code: str
    field: str
    detail: str


@dataclass(slots=True)
class ImportResult:
    file_name: str
    already_imported: bool = False
    inserted: int = 0
    duplicate: int = 0
    issues: list[Issue] = field(default_factory=list)

    @property
    def rejected(self) -> int:
        return len(self.issues)


@dataclass(frozen=True, slots=True)
class Row:
    """A validated CSV row in storage units."""

    key: dict[str, object]  # the natural key of an observation
    fee_fils: int | None
    quoted_rate_e6: int
    reference: tuple[str, str, int] | None  # source, as_of, rate_e6
    source_ref: str
    reported_markup_bp: int | None = None
    reported_cost_bp: int | None = None


def import_csv(conn: sqlite3.Connection, path: Path) -> ImportResult:
    """Import one file and its provenance in one transaction.

    The same content again is a no-op. A row that contradicts a stored one is refused and
    reported; the stored value stays. Any unexpected error undoes the whole file.
    """
    db.check_version(conn)
    try:
        content = path.read_bytes()
    except OSError as error:
        raise ImportFileError(f"cannot read {path}: {error.strerror}") from error
    meta = read_meta(path.with_suffix(".meta.toml"))
    digest = hashlib.sha256(content).hexdigest()

    lines = _read_rows(content, path.name)
    result = ImportResult(path.name)
    providers = db.provider_flags(conn)
    synthetic = meta["data_kind"] == "synthetic"

    with db.transaction(conn):
        previous = db.find_batch(conn, digest)
        if previous is not None:
            changed = [name for name, value in meta.items() if previous[name] != value]
            if changed:
                raise ImportFileError(
                    f"{path.name} was already imported with different provenance "
                    f"({', '.join(changed)}). Nothing was changed"
                )
            result.already_imported = True
            return result

        batch_id = db.insert(
            conn,
            "import_batches",
            {
                "file_sha256": digest,
                "file_name": path.name,
                "is_synthetic": int(synthetic),
                "imported_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                **meta,
            },
        )
        for number, cells in lines:
            try:
                row = parse_row(cells, date.fromisoformat(meta["retrieved_on"]))
                _check_provider(row, providers, synthetic)
                if _store(conn, row, batch_id, synthetic, meta):
                    result.inserted += 1
                else:
                    result.duplicate += 1
            except RowError as error:
                issue = Issue(number, error.code, error.field, error.detail)
                result.issues.append(issue)
                db.insert(
                    conn,
                    "quality_issues",
                    {
                        "batch_id": batch_id,
                        "row_number": number,
                        "code": issue.code,
                        "field": issue.field,
                        "detail": issue.detail,
                    },
                )
        db.set_batch_counts(conn, batch_id, result.inserted, result.duplicate, result.rejected)
    return result


def read_meta(path: Path) -> dict[str, str]:
    """Read and validate the provenance file that must accompany every CSV."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ImportFileError(f"provenance file not found: {path.name}") from error
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ImportFileError(f"{path.name} is not a readable TOML file: {error}") from error

    missing = [name for name in META_REQUIRED if name not in raw]
    unknown = [name for name in raw if name not in META_REQUIRED + META_OPTIONAL]
    if missing or unknown:
        raise ImportFileError(f"{path.name}: missing {missing}, unknown {unknown}")
    meta = {}
    for name in META_REQUIRED + META_OPTIONAL:
        value = raw.get(name, "")
        if isinstance(value, date) and not isinstance(value, datetime):
            value = value.isoformat()
        if not isinstance(value, str):
            raise ImportFileError(f"{path.name}: {name} must be text")
        meta[name] = value.strip()
    for name in ("source_name", "licence"):
        if not meta[name]:
            raise ImportFileError(f"{path.name}: {name} must not be blank")
    if meta["data_kind"] not in db.DATA_KINDS:
        raise ImportFileError(f"{path.name}: data_kind must be one of {db.DATA_KINDS}")
    try:
        meta["retrieved_on"] = _parse_date(meta["retrieved_on"])
    except ValueError as error:
        raise ImportFileError(f"{path.name}: retrieved_on must be YYYY-MM-DD") from error
    return meta


def _read_rows(content: bytes, name: str) -> list[tuple[int, dict[str, str] | None]]:
    """Return (line number, cells) per data row; cells is None if the row is malformed."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ImportFileError(f"{name} is not UTF-8") from error
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = [cell.strip() for cell in next(reader, [])]
        missing = sorted(set(COLUMNS) - set(header))
        unknown = sorted(set(header) - set(COLUMNS + OPTIONAL_COLUMNS))
        repeated = sorted({cell for cell in header if header.count(cell) > 1})
        if missing or unknown or repeated:
            raise ImportFileError(
                f"{name} has wrong headers: missing {missing}, unknown {unknown}, "
                f"repeated {repeated}"
            )
        rows: list[tuple[int, dict[str, str] | None]] = []
        for cells in reader:
            if not cells:  # a blank line
                continue
            matched = len(cells) == len(header)
            values = dict(zip(header, map(str.strip, cells), strict=True)) if matched else None
            rows.append((reader.line_num, values))
    except csv.Error as error:
        raise ImportFileError(f"{name}, line {reader.line_num}: {error}") from error
    if not rows:
        raise ImportFileError(f"{name} has no data rows")
    return rows


def parse_row(cells: dict[str, str] | None, retrieved_on: date) -> Row:
    """Validate one row. Nothing is corrected, rounded or filled in."""
    if cells is None:
        raise RowError("malformed_row", "", "wrong number of cells")
    observed_at = _timestamp(cells, "observed_at")
    if dubai_date(observed_at) > retrieved_on:
        raise RowError("out_of_range", "observed_at", "observed after the file was retrieved")
    amount = _number(cells, "send_amount_aed", 2, MAX_AMOUNT_FILS)
    if amount is None:
        raise RowError("invalid_number", "send_amount_aed", "blank")
    fee = _number(cells, "fee_aed", 2, MAX_AMOUNT_FILS, allow_zero=True)
    fee_mode = _choice(cells, "fee_mode", FEE_MODES)
    if fee_mode == "deducted" and fee is not None and fee >= amount:
        raise RowError("out_of_range", "fee_aed", "a deducted fee must be below the amount")
    quoted = _number(cells, "quoted_rate", 6, MAX_RATE_E6)
    if quoted is None:
        raise RowError("invalid_number", "quoted_rate", "blank")
    return Row(
        key={
            "provider_id": cells["provider_id"],
            "observed_at": observed_at,
            "amount_fils": amount,
            "fee_mode": fee_mode,
            "payment_method": _choice(cells, "payment_method", PAYMENT_METHODS),
            "delivery_method": _choice(cells, "delivery_method", DELIVERY_METHODS),
        },
        fee_fils=fee,
        quoted_rate_e6=quoted,
        reference=_reference(cells, observed_at),
        source_ref=cells["source_ref"],
        reported_markup_bp=_reported(cells, "reported_markup_pct"),
        reported_cost_bp=_reported(cells, "reported_cost_pct"),
    )


def _reference(cells: dict[str, str], observed_at: str) -> tuple[str, str, int] | None:
    names = ("reference_rate", "reference_source", "reference_as_of")
    given = [name for name in names if cells[name]]
    if not given:
        return None
    if len(given) < len(names):
        absent = next(name for name in names if name not in given)
        raise RowError("incomplete_reference", absent, "blank, but other reference cells are not")
    rate = _number(cells, "reference_rate", 6, MAX_RATE_E6)
    assert rate is not None  # not blank, checked above
    as_of = _timestamp(cells, "reference_as_of")
    if reference_age(observed_at, as_of).status == "future":
        raise RowError("future_reference", "reference_as_of", f"{as_of} is after {observed_at}")
    return cells["reference_source"], as_of, rate


def _reported(cells: dict[str, str], name: str) -> int | None:
    """Read an optional percentage, which may be negative, in hundredths of a percent."""
    text = cells.get(name, "")
    value = _number({name: text.removeprefix("-")}, name, 2, MAX_REPORTED_BP, allow_zero=True)
    return -value if value is not None and text.startswith("-") else value


def _number(
    cells: dict[str, str], name: str, decimals: int, maximum: int, *, allow_zero: bool = False
) -> int | None:
    """Parse a decimal into whole storage units. Blank gives None."""
    text = cells[name]
    if not text:
        return None
    if not _NUMBER.fullmatch(text):
        raise RowError("invalid_number", name, _shown(text))
    whole, _, fraction = text.partition(".")
    if len(fraction) > decimals:
        raise RowError("too_many_decimals", name, f"{_shown(text)}: at most {decimals}")
    if text.startswith("-") or len(whole) > 12:
        raise RowError("out_of_range", name, _shown(text))
    value = int(whole + fraction.ljust(decimals, "0"))
    if value > maximum or (value == 0 and not allow_zero):
        raise RowError("out_of_range", name, _shown(text))
    return value


def _choice(cells: dict[str, str], name: str, allowed: tuple[str, ...]) -> str:
    if cells[name] not in allowed:
        raise RowError("invalid_choice", name, _shown(cells[name]))
    return cells[name]


def _timestamp(cells: dict[str, str], name: str) -> str:
    """Return a date as a date and an instant in UTC. A time is never made up."""
    text = cells[name]
    try:
        if _DATE.fullmatch(text):
            return _parse_date(text)
        if _INSTANT.fullmatch(text):
            instant = datetime.fromisoformat(text).astimezone(UTC).replace(tzinfo=None)
            stored = f"{instant.isoformat()}Z"
            dubai_date(stored)  # overflows at the ends of the calendar
            return stored
    except (ValueError, OverflowError):
        pass
    raise RowError(
        "invalid_timestamp", name, f"{_shown(text)}: need YYYY-MM-DD, or a time with UTC offset"
    )


def _parse_date(text: str) -> str:
    if not _DATE.fullmatch(text):
        raise ValueError(text)
    return date.fromisoformat(text).isoformat()


def _shown(text: str) -> str:
    return repr(text[:40])


def _check_provider(row: Row, providers: dict[str, bool], synthetic: bool) -> None:
    provider_id = str(row.key["provider_id"])
    if provider_id not in providers:
        raise RowError("unknown_provider", "provider_id", _shown(provider_id))
    if providers[provider_id] != synthetic:
        kind = "synthetic" if synthetic else "genuine"
        raise RowError(
            "provenance_mismatch", "provider_id", f"{kind} data is not allowed for {provider_id}"
        )


def _store(
    conn: sqlite3.Connection, row: Row, batch_id: int, synthetic: bool, meta: dict[str, str]
) -> bool:
    """Insert a row. Return False for an exact duplicate; raise RowError for a conflict."""
    stored = db.find_observation(conn, row.key)
    if stored is not None:
        source, as_of, rate = row.reference or (None, None, None)
        new = {
            "fee_fils": row.fee_fils,
            "quoted_rate_e6": row.quoted_rate_e6,
            "reference_rate_e6": rate,
            "reference_source": source,
            "reference_as_of": as_of,
            "source_ref": row.source_ref,
            "reported_markup_bp": row.reported_markup_bp,
            "reported_cost_bp": row.reported_cost_bp,
            "data_kind": meta["data_kind"],
            "source_name": meta["source_name"],
        }
        changes = [name for name, value in new.items() if stored[name] != value]
        if not changes:
            return False
        detail = "; ".join(f"{name}: stored {stored[name]}, new {new[name]}" for name in changes)
        raise RowError("conflict", changes[0], detail)

    reference_id = None
    if row.reference is not None:
        reference_id = _store_reference(conn, row.reference, synthetic)
    db.insert(
        conn,
        "observations",
        {
            **row.key,
            "batch_id": batch_id,
            "reference_id": reference_id,
            "is_synthetic": int(synthetic),
            "fee_fils": row.fee_fils,
            "quoted_rate_e6": row.quoted_rate_e6,
            "source_ref": row.source_ref,
            "reported_markup_bp": row.reported_markup_bp,
            "reported_cost_bp": row.reported_cost_bp,
        },
    )
    return True


def _store_reference(
    conn: sqlite3.Connection, reference: tuple[str, str, int], synthetic: bool
) -> int:
    source, as_of, rate = reference
    for stored in db.find_references(conn, source, as_of):
        if bool(stored["is_synthetic"]) != synthetic:
            raise RowError(
                "provenance_mismatch",
                "reference_source",
                f"{_shown(source)} holds both synthetic and genuine rates",
            )
        if stored["rate_e6"] == rate:
            return int(stored["reference_id"])
        if len(as_of) == 20:  # one instant, two rates
            raise RowError(
                "conflict",
                "reference_rate",
                f"{_shown(source)} at {as_of}: stored {stored['rate_e6']}, new {rate} (x 1e6)",
            )
    return db.insert(
        conn,
        "reference_rates",
        {
            "source_name": source,
            "as_of": as_of,
            "rate_e6": rate,
            "is_synthetic": int(synthetic),
        },
    )
