# Review handoff: Milestones 1 and 2

- **Date:** 2026-12-22
- **State:** the database, import pipeline, quality rules and analytics are complete and tested. The API and dashboard (M3) have not been started.
- **Repository:** local only, branch `main`, no remote. Commits use the GitHub no-reply address. Nothing has been published or pushed.

## 1. How to check it

```bash
uv sync --extra dev
```

```bash
uv run pytest
```

```bash
uv run remitcost init && uv run remitcost demo && uv run remitcost import data/worldbank_uae_pakistan.csv
```

Repeat the last two imports to see "already imported, nothing changed".

## 2. Your amendments

| # | What was done | Where |
|---|---|---|
| D5 | Two separately named percentages: **cost to principal** and **cost to outlay**. A comparison uses only quotes whose outlay, or principal, is exactly the chosen amount. Nothing is converted between conventions or scaled between amounts. Quotes left out are listed as `different_amount_basis` | MATHEMATICS 3 and 4, `costs.py`, `analysis.py` |
| D7 | The dashboard will use the API over local HTTP. The analytics take and return plain tables, so they are tested without a server | ARCHITECTURE 1 and 5 |
| D8 | Over 24 hours is stale: shown with a warning and kept out of medians. Over 96 hours is not used. Later references are refused. Dates without times stay dates | `quality.py`, DATA_PROVENANCE 6 |
| D10 | Identical imports change nothing. Conflicts keep the stored value, are recorded, are printed with both values and give exit code 2 | `ingest.py` |

**One consequence of D5.** The World Bank fees are added to the principal, so survey providers can be compared only at the same principal. Fee-free quotes appear on both bases.

**One consequence of D8.** The survey gives only dates. Its reference rates are treated as same-day and marked `date_only_reference`, because the order within the day is unknown.

## 3. World Bank data

The columns and terms were checked before the data was used. The licence is CC BY 4.0, and the attribution, changes and limits are in [DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md) section 2.

- It contains quoted and interbank rates for every row, so **both the markup and the total can be checked independently**.
- The extract holds 1,116 quotes over 37 quarters. It is quarterly, dated, stored apart from the synthetic data and never described as daily.
- It supports your D5 amendment. In August 2025 Wise charged AED 36.60 on 735 and AED 78.61 on 1,835.

## 4. Test results

| Check | Result |
|---|---|
| Full suite, Python 3.12 and 3.11 | 179 passed on each |
| Full suite with pandas 2.2, the oldest version allowed | 179 passed |
| Coverage, lines and branches | 99% |
| Ruff lint and format | Clean |
| Hand-calculated examples E1 to E5 | Reproduced; expected values are typed in |
| World Bank margins and totals | All 1,116 reproduced: margins within 0.0052 and totals within 0.0101 percentage points, which is their rounding |
| Deliberate faults put into the code | 16 of 17 caught at first. The last, a wrong Dubai offset near midnight, led to a new test |
| World Bank extract rebuilt from the workbook | Identical files |
| Network | Every test runs with connections blocked |

GitHub Actions has not run, because the repository is not published. Its steps were run locally from a clean clone on both Python versions.

**Bugs found by the tests and fixed:** a comparison failed when nothing was left out; a rate exactly 10% from the reference was flagged through rounding error; a trend outside the data range failed.

## 5. Choices to review

1. **Stale costs are ranked with a warning, but excluded from medians.** On weekends a comparison would otherwise be empty.
2. **When dates have no times, the limit is 3 days, not 4.** Four calendar days could exceed 96 hours.
3. **A row with a later reference is refused whole**, rather than stored without its reference. The reason is recorded so the CSV can be corrected.
4. **Suspicious survey rows are kept.** Three Al Fardan surveys show rates about 21% below interbank. They are flagged and not ranked, but not altered.
5. **Three providers are left out of the extract** (UAE Exchange, WorldRemit, Ezremit) to keep the registry at 12.
6. **`source_ref` was added** to trace each quote to its World Bank row.

## 6. Known limits

- The synthetic data is the only daily data. It says nothing about real providers.
- Nobody has recorded manual quotes, so that dataset is empty.
- Remitly is in the registry but has no observations.
- Uncovered lines are two guards: an old SQLite version and a failed schema creation.

## 7. Questions for an independent reviewer

1. Is ranking by total cost right when providers have slightly different reference rates on the same date, as in the survey?
2. Is it clear that "outlay" and "principal" comparisons answer different questions?
3. Does anything in `analysis.py` do more than the project needs?

## 8. AI assistance

Anthropic's Claude, through Claude Code, drafted the documents and wrote the code and tests. The owner set the requirements, decided D1 to D12 and approved the design. Independent review has not yet taken place.

## 9. Next step

M3 adds the API and dashboard. It starts only after this review.
