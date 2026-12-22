# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl==3.1.5"]
# ///
"""Rebuild data/worldbank_uae_pakistan.csv from the World Bank workbook.

Download rpw_dataset_2011_2025_q3.xlsx from
https://datacatalog.worldbank.org/search/dataset/0037898/remittance-prices-worldwide, then run:

    uv run scripts/extract_worldbank.py PATH_TO_WORKBOOK

It takes about a minute. Nothing is downloaded. Rows left out are counted and printed.
"""

import csv
import hashlib
import sys
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import openpyxl

SHEET = "Dataset (from Q2 2016)"
WORKBOOK_SHA256 = "f1d7265b1856d61812c158d3d03fae686dbff58735deabe016a6bfe23482d2a8"
OUTPUT = Path(__file__).parents[1] / "data" / "worldbank_uae_pakistan.csv"
FIRMS = {
    "Al Ansari": "al_ansari",
    "Al Fardan Exchange": "al_fardan",
    "DirectRemit (NBD)": "emirates_nbd",
    "Dubai Islamic Bank": "dubai_islamic",
    "GCC Exchange": "gcc_exchange",
    "Lari": "lari",
    "MoneyGram": "moneygram",
    "Transferwise": "wise",  # renamed, as the workbook notes
    "UBL Tezraftaar Cash": "ubl",
    "Wall St Exchange": "wall_street",
    "Western Union": "western_union",
    "Wise": "wise",
}
PAYMENT = {
    "bank account transfer": "bank_account",
    "bank account transfer,debit/credit card": "multiple",
    "cash": "cash",
    "credit card": "credit_card",
    "debit card": "debit_card",
    "debit/credit card": "multiple",
}
DELIVERY = {
    "bank account": "bank_deposit",
    "cash": "cash_pickup",
    "mobile wallet": "mobile_wallet",
}
HEADER = [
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
    "published_margin_pct",
    "published_total_pct",
]


def main() -> None:
    workbook_path = Path(sys.argv[1])
    digest = hashlib.sha256(workbook_path.read_bytes()).hexdigest()
    if digest != WORKBOOK_SHA256:
        sys.exit(f"This is a different release of the workbook (SHA-256 {digest}). Review first.")
    sheet = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)[SHEET]
    rows = sheet.iter_rows(values_only=True)
    names = next(rows)
    source, target = names.index("source_code"), names.index("destination_code")

    left_out: Counter[str] = Counter()
    output = []
    for values in rows:
        if values[source] != "ARE" or values[target] != "PAK":
            continue
        row = dict(zip(names, values, strict=False))
        for size in ("cc1", "cc2"):
            if row["firm"] not in FIRMS:
                left_out[f"provider not in registry: {row['firm']}"] += 1
            elif str(row["transparent"]).lower() != "yes":
                left_out["exchange rate not disclosed"] += 1
            elif row[f"{size} lcu fee"] in (None, "") or row[f"{size} lcu fx rate"] in (None, ""):
                left_out["no price at this amount"] += 1
            else:
                output.append(convert(row, size))
    output.sort(key=lambda item: (item[1], item[0], item[2], item[9], item[10]))

    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(HEADER[:12])
        writer.writerows(item[:12] for item in output)
    published = OUTPUT.parents[1] / "tests" / "worldbank_published.csv"
    with published.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("source_ref", "send_amount_aed", *HEADER[12:]))
        writer.writerows((item[11], item[2], *item[12:]) for item in output)
    print(f"{len(output)} quotes written")
    for reason, count in sorted(left_out.items()):
        print(f"  left out, {reason}: {count}")


def convert(row: dict, size: str) -> tuple[str, ...]:
    day = parse_day(row["date"])
    return (
        FIRMS[row["firm"]],
        day,
        plain(row[f"{size} lcu amount"], 2),
        plain(row[f"{size} lcu fee"], 2),
        "added",
        plain(row[f"{size} lcu fx rate"], 6),
        plain(row["inter lcu bank fx"], 6),
        "World Bank RPW interbank rate",
        day,
        PAYMENT[row["payment instrument"].lower()],
        DELIVERY[row["pickup method"].lower()],
        f"RPW {row['id']}",
        plain(row[f"{size} fx margin"], 2),
        plain(row[f"{size} total cost %"], 2),
    )


def parse_day(value: object) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    return datetime.strptime(str(value), "%d/%b/%Y").date().isoformat()


def plain(value: object, decimals: int) -> str:
    """Write a number without an exponent, rounded to the decimals the database stores."""
    return f"{round(Decimal(str(value)), decimals):f}"


if __name__ == "__main__":
    main()
