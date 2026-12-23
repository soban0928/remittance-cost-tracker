"""Synthetic demonstration data for fictional providers.

Every number here is invented. The reference rate moves around a round 80.00 so that it cannot
be mistaken for the actual rate, and prices are assigned without regard to provider category.
"""

import csv
import io
from datetime import date, timedelta
from pathlib import Path
from random import Random

from remitcost.ingest import COLUMNS, ImportFileError

SEED = 20260101
FIRST_DAY = date(2026, 1, 1)
LAST_DAY = date(2026, 6, 30)
SOURCE = "Synthetic reference rate"
PROVIDERS = tuple(
    f"demo_{kind}_{letter}" for kind in ("bank", "exchange", "app") for letter in "abcd"
)
# (fee for AED 500, fee for AED 2,000, typical markup in basis points)
PROFILES = (
    (0, 0, 60),
    (0, 0, 250),
    (0, 0, 420),
    (5, 5, 40),
    (10, 10, 90),
    (10, 15, 150),
    (15, 15, 20),
    (15, 20, 310),
    (20, 20, 110),
    (20, 25, -10),
    (25, 25, 200),
    (4, 16, 70),
)
# Deliberate faults, so that the quality checks have something real to find.
REFERENCE_OUTAGE = (date(2026, 3, 16), date(2026, 3, 20))
NO_REFERENCE = ("demo_bank_c", date(2026, 5, 4), date(2026, 5, 8))
SLIPPED_DECIMAL = (("demo_exchange_b", date(2026, 2, 10)), ("demo_app_d", date(2026, 4, 22)))
MISSING_DAY_RATE = 0.02
BLANK_FEE_RATE = 0.01

META = """\
# Every number in the matching CSV is invented. The providers do not exist.
data_kind = "synthetic"
source_name = "remitcost demonstration generator"
source_url = ""
licence = "MIT, as part of this project"
retrieved_on = 2026-06-30
notes = "Synthetic data for fictional providers. Not real quotations. Seed {seed}."
"""


def generate_csv(seed: int = SEED) -> str:
    """Return the demonstration CSV. The same seed always gives the same text."""
    rng = Random(seed)
    profiles = list(PROFILES)
    rng.shuffle(profiles)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)

    level = 80.0
    reference, as_of = "", ""
    for offset in range((LAST_DAY - FIRST_DAY).days + 1):
        day = FIRST_DAY + timedelta(days=offset)
        level += 0.03 * (80.0 - level) + rng.uniform(-0.12, 0.12)
        in_outage = REFERENCE_OUTAGE[0] <= day <= REFERENCE_OUTAGE[1]
        # Published on weekdays only, so weekend quotes carry Friday's rate and are stale.
        if not reference or (day.weekday() < 5 and not in_outage):
            reference, as_of = f"{level:.4f}", f"{day}T09:00:00+04:00"
        for provider, (small_fee, large_fee, markup) in zip(PROVIDERS, profiles, strict=True):
            noise = rng.uniform(-15, 15)
            for amount, fee in ((500, small_fee), (2000, large_fee)):
                skip, blank = rng.random() < MISSING_DAY_RATE, rng.random() < BLANK_FEE_RATE
                if skip:
                    continue
                quoted = float(reference) * (1 - (markup + noise) / 10_000)
                if (provider, day) in SLIPPED_DECIMAL:
                    quoted /= 10
                has_reference = not (
                    provider == NO_REFERENCE[0] and NO_REFERENCE[1] <= day <= NO_REFERENCE[2]
                )
                writer.writerow(
                    (
                        provider,
                        f"{day}T10:00:00+04:00",
                        amount,
                        "" if blank else f"{fee}.00",
                        "deducted",
                        f"{quoted:.4f}",
                        *((reference, SOURCE, as_of) if has_reference else ("", "", "")),
                        "bank_account",
                        "bank_deposit",
                        "",
                    )
                )
    return out.getvalue()


def write_demo(folder: Path) -> Path:
    """Write the CSV and its provenance file. Return the path of the CSV.

    A file with other content is never overwritten, because the user may have put it there.
    """
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "synthetic_demo.csv"
    contents = {path: generate_csv(), path.with_suffix(".meta.toml"): META.format(seed=SEED)}
    for target, text in contents.items():
        if target.exists() and target.read_bytes() != text.encode():
            raise ImportFileError(f"{target} has other content. It was not changed: move it first")
    for target, text in contents.items():
        target.write_text(text, encoding="utf-8", newline="")
    return path
