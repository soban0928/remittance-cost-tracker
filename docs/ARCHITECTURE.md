# Architecture

**Status:** approved. The database, import and analytics exist. `api.py`, `dashboard.py` and section 5 are planned for M3.

## 1. Data flow

```text
CSV + provenance file -> ingest -> SQLite -> db queries -> analysis -> FastAPI -> Streamlit
                                                           (costs, quality)      (local HTTP)
```

Only the import commands write. The database is a derived file: it can be deleted and rebuilt from the CSVs, so it is never committed.

**The dashboard gets every figure from the API over local HTTP** (D7). It calculates nothing and never opens the database. Two local processes are needed, and the dashboard says so clearly if the API is not running. The analysis functions take and return plain tables, so they are tested without either process.

## 2. Files

```text
src/remitcost/
  schema.sql       tables, constraints, indexes
  providers.csv    the 24 registry entries
  db.py            connections, transactions, all SQL queries
  ingest.py        CSV parsing, validation, import
  synthetic.py     demonstration data generator
  costs.py         formulas of MATHEMATICS sections 2, 3 and 5; no I/O
  quality.py       reference-rate age and plausibility limits; no I/O
  analysis.py      costs per quote, comparison, trends, quality counts; no I/O
  api.py           routes, parameter validation, errors
  dashboard.py     Streamlit pages
  cli.py           commands
scripts/extract_worldbank.py   rebuilds the World Bank extract from the workbook
data/worldbank_uae_pakistan.*  the extract and its provenance
tests/  docs/  .github/workflows/ci.yml
```

Rules: SQL appears only in `db.py` and `schema.sql`. Formulas appear only in `costs.py`. `api.py` and `dashboard.py` contain neither. There are no repository classes, ORM or dependency-injection layer.

## 3. Commands

Exit codes: 0 clean, 1 refused with nothing written, 2 imported but some rows refused. `--db PATH` selects another database.

| Command | Effect |
|---|---|
| `remitcost init` | Create the database and load the registry |
| `remitcost demo` | Generate the synthetic CSV and import it |
| `remitcost import FILE` | Import one CSV with its provenance file |
| `remitcost api` | M3: serve the API on 127.0.0.1 |
| `remitcost dashboard` | M3: start the dashboard on 127.0.0.1 |

## 4. Schema

The schema is [schema.sql](../src/remitcost/schema.sql), with five tables:

| Table | One row per | Natural key |
|---|---|---|
| `providers` | Company or fictional provider | `provider_id` |
| `import_batches` | Imported file, with its source, licence and row counts | SHA-256 of the file |
| `reference_rates` | Reference reading | Source, time and rate |
| `observations` | Quote | Provider, time, amount, fee convention, payment and delivery method |
| `quality_issues` | Problem found in a refused row | Batch, line, reason and field |

**How the honest-data rule is enforced.** `is_synthetic` is part of each foreign key. An observation must agree with its provider, its import batch and its reference rate, so the database refuses a synthetic quote for a real provider. Foreign keys are off by default in SQLite, so `db.py` turns them on for every connection.

**Dates and times.** A source that gives only a date is stored as a date (`2025-08-20`). One that gives a time is stored in UTC (`2026-01-05T06:00:00Z`). No time is ever made up. `observed_on` is a generated column holding the date in Dubai.

**Normalisation.** Provider, source and reference details are stored once. Costs and quality flags are calculated on request, not stored, so they cannot disagree with their inputs.

**Import transaction.** Each file is one transaction. Any unexpected error rolls back everything, including the batch record.

**Idempotency** works at two levels:

| Case | Result |
|---|---|
| Same file content again | Recognised by its SHA-256 hash; nothing is written |
| Same content, different provenance file | Refused with an error naming what changed |
| Different file, row already stored with the same values | Counted as a duplicate; not inserted |
| Different file, same key but different values | Stored value kept. The new row is refused as `conflict`, stored in `quality_issues`, printed with both values, and the command exits with code 2 |

To correct a wrong value, fix the CSV and rebuild. There is no command that edits observations.

## 5. API

All endpoints are `GET`, under `/api/v1`. The API opens the database in SQLite's read-only mode, so a write fails even if a route contained one. FastAPI generates documentation at `/docs`.

| Endpoint | Parameters | Returns |
|---|---|---|
| `/providers` | `dataset`, `category` | Registry entries |
| `/observations` | `dataset`, `provider_id`, `from`, `to`, `amount`, `limit`, `offset` | Raw observations with provenance and flags |
| `/comparisons` | `dataset`, `amount`, `basis`, `date`, `payment_method`, `delivery_method` | Ranked costs on one date or in one quarter, and what was left out with reasons |
| `/trends` | as above, with `from`, `to` and `provider_id` | Daily costs with gaps, medians and coverage |
| `/quality` | `dataset`, `from`, `to` | Counts by reason and provider |

- `dataset` is **required** and is `synthetic`, `survey` or `manual`. There is no "all".
- `date` defaults to the latest observation date in the dataset, not today, so results are reproducible.
- `basis` is `outlay` (default) or `principal`.
- `amount` must be one that was observed on that basis. Otherwise the error lists the available amounts.
- `limit` is 1 to 1,000. Unknown parameters are rejected.
- Missing results are `null` with a reason, never zero.

Every response with observations carries `dataset`, `is_synthetic` and the observation dates. Every error has one shape:

```json
{"error": {"code": "invalid_parameter", "message": "...", "field": "amount"}}
```

Codes: `invalid_parameter` (422), `not_found` (404), `database_unavailable` (503), `internal_error` (500, without internal details).

## 6. Continuous integration

GitHub Actions on Python 3.11 and 3.12: `uv sync --locked`, Ruff lint, Ruff format check, pytest, then `remitcost init` and `remitcost demo` run twice to confirm the second changes nothing. The World Bank extract is also imported twice. Actions are pinned by commit with read-only permissions, as in the owner's other projects. It cannot run until the repository is published.
