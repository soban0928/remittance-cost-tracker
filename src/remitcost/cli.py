"""Command line. The init, demo and import commands are the only code that writes."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

import uvicorn

from remitcost import db
from remitcost.api import create_app
from remitcost.ingest import ImportFileError, ImportResult, import_csv
from remitcost.synthetic import write_demo

DEFAULT_DB = Path("data/remitcost.db")
DASHBOARD = Path(__file__).with_name("dashboard.py")
HOST = "127.0.0.1"  # both servers are for this computer only
# Passed on the command line, so that they also apply outside the project folder.
STREAMLIT_OPTIONS = {
    "server.address": HOST,
    "server.headless": "true",
    "browser.gatherUsageStats": "false",
    "client.toolbarMode": "minimal",
    "client.showErrorDetails": "none",
    "theme.base": "light",
    "theme.font": "sans serif",
    "theme.primaryColor": "#8a1c4a",
    "theme.backgroundColor": "#ffffff",
    "theme.secondaryBackgroundColor": "#f3f5f7",
    "theme.textColor": "#1b2430",
    "theme.baseRadius": "2px",
}


def main(argv: list[str] | None = None) -> int:
    """Run a command. Exit code 0: clean. 1: refused. 2: imported, but some rows rejected."""
    parser = argparse.ArgumentParser(prog="remitcost", description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help=f"default: {DEFAULT_DB}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="create the database and load the provider registry")
    commands.add_parser("demo", help="generate and import the synthetic demonstration data")
    importer = commands.add_parser("import", help="import a CSV and its .meta.toml file")
    importer.add_argument("file", type=Path)
    api = commands.add_parser("api", help="serve the read-only API on this computer")
    api.add_argument("--port", type=int, default=8000)
    dashboard = commands.add_parser("dashboard", help="open the dashboard; needs the API running")
    dashboard.add_argument("--port", type=int, default=8501)
    dashboard.add_argument("--api-url", default=f"http://{HOST}:8000")
    args = parser.parse_args(argv)

    if args.command == "api":
        uvicorn.run(create_app(args.db), host=HOST, port=args.port, ws="none")
        return 0
    if args.command == "dashboard":
        return _run_dashboard(args.port, args.api_url)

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


def _run_dashboard(port: int, api_url: str) -> int:
    command = [sys.executable, "-m", "streamlit", "run", str(DASHBOARD)]
    for name, value in {**STREAMLIT_OPTIONS, "server.port": str(port)}.items():
        command += [f"--{name}", value]
    try:
        return subprocess.run(command, env={**os.environ, "REMITCOST_API": api_url}).returncode
    except KeyboardInterrupt:
        return 0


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
