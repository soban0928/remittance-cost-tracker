"""Command line. These commands are the only code that writes to the database."""

import argparse
import sys
from pathlib import Path

from remitcost import db
from remitcost.ingest import ImportFileError, ImportResult, import_csv
from remitcost.synthetic import write_demo

DEFAULT_DB = Path("data/remitcost.db")


def main(argv: list[str] | None = None) -> int:
    """Run a command. Exit code 0: clean. 1: refused. 2: imported, but some rows rejected."""
    parser = argparse.ArgumentParser(prog="remitcost", description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help=f"default: {DEFAULT_DB}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="create the database and load the provider registry")
    commands.add_parser("demo", help="generate and import the synthetic demonstration data")
    importer = commands.add_parser("import", help="import a CSV and its .meta.toml file")
    importer.add_argument("file", type=Path)
    args = parser.parse_args(argv)

    try:
        if args.command == "init":
            args.db.parent.mkdir(parents=True, exist_ok=True)
        elif not args.db.is_file():
            raise db.DatabaseError(f"database not found: {args.db}. Run 'remitcost init' first")
        conn = db.connect(args.db)
        try:
            if args.command == "init":
                db.initialise(conn)
                print(f"Ready: {args.db}")
                return 0
            path = write_demo(args.db.parent) if args.command == "demo" else args.file
            return _report(import_csv(conn, path))
        finally:
            conn.close()
    except (db.DatabaseError, ImportFileError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def _report(result: ImportResult) -> int:
    if result.already_imported:
        print(f"{result.file_name}: already imported, nothing changed")
        return 0
    print(
        f"{result.file_name}: {result.inserted} inserted, {result.duplicate} duplicate, "
        f"{result.rejected} rejected"
    )
    for issue in result.issues:
        print(f"  line {issue.row_number}: {issue.code} ({issue.field}) {issue.detail}")
    return 2 if result.issues else 0
