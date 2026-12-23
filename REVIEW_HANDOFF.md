# Review handoff: Milestone 3

- **Date:** 2026-12-23
- **State:** the API and dashboard are complete and tested, and your three clarifications to M1 and M2 are applied. M4, release preparation, has not been started.
- **Repository:** local only, branch `main`, no remote. Commits use the GitHub no-reply address. Nothing has been published or pushed.

## 1. How to check it

The commands are in the [README](README.md#run-it). **A database made before this milestone must be deleted and rebuilt**, because the schema changed. `remitcost init` says so if it finds an old one.

## 2. Your clarifications

| # | What was done | Where |
|---|---|---|
| 1. Stale references | Shown in their own table with a warning. Never in a headline comparison, a rank or a median. In charts they are hollow points | `compare` in `analysis.py` |
| 2. Different benchmarks | The World Bank's own margin and total are now stored with each quote and shown as "Reported cost". If a comparison uses several reference rates, it is ordered but **not ranked**, and the page says it is not strictly like for like. Date-only references are labelled in tables and charts | MATHEMATICS 4, `schema.sql` |
| 3. No provider limit | UAE Exchange, WorldRemit and Ezremit are back. The extract has 1,255 quotes from 14 providers, chosen by a written rule. All 1,116 earlier quotes are unchanged. The demonstration still has 12 fictional providers | DATA_PROVENANCE 2 |

Of 74 possible survey comparisons, 38 share one benchmark and are ranked; 36 do not and are not.

## 3. API

Seven `GET` endpoints, described in [ARCHITECTURE.md](docs/ARCHITECTURE.md) section 5. Two were not in the approved plan: `/datasets`, so the dashboard offers only observed dates and amounts, and `/annual-difference`, so the dashboard calculates nothing itself.

## 4. Dashboard

Every figure is fetched from the API over HTTP. The dataset is chosen first, and nothing on a page mixes datasets, apart from a coverage table that lists each on its own row.

| Page | Desktop | Mobile |
|---|---|---|
| Compare, synthetic | [view](docs/screenshots/compare-synthetic-desktop.png) | [view](docs/screenshots/compare-synthetic-mobile.png) |
| Compare, World Bank | [view](docs/screenshots/compare-survey-desktop.png) | [view](docs/screenshots/compare-survey-mobile.png) |
| Compare, stale references (a Sunday) | [view](docs/screenshots/compare-stale-desktop.png) | [view](docs/screenshots/compare-stale-mobile.png) |
| Trends, synthetic | [view](docs/screenshots/trends-synthetic-desktop.png) | [view](docs/screenshots/trends-synthetic-mobile.png) |
| Trends, World Bank | [view](docs/screenshots/trends-survey-desktop.png) | [view](docs/screenshots/trends-survey-mobile.png) |
| Annual cost | [view](docs/screenshots/annual-cost-desktop.png) | [view](docs/screenshots/annual-cost-mobile.png) |
| Data and method, synthetic | [view](docs/screenshots/data-synthetic-desktop.png) | [view](docs/screenshots/data-synthetic-mobile.png) |
| Data and method, World Bank | [view](docs/screenshots/data-survey-desktop.png) | [view](docs/screenshots/data-survey-mobile.png) |
| Empty dataset | [view](docs/screenshots/compare-empty-desktop.png) | [view](docs/screenshots/compare-empty-mobile.png) |
| API not running | [view](docs/screenshots/backend-unavailable-desktop.png) | [view](docs/screenshots/backend-unavailable-mobile.png) |

Taken in Chrome at 1,280 and 390 pixels wide, from the running application.

## 5. Test results

| Check | Result |
|---|---|
| Full suite, Python 3.12 and 3.11 | 254 passed on each |
| Full suite with the oldest direct dependencies allowed, Python 3.11 | 254 passed |
| Coverage, lines and branches | 99% |
| Ruff lint and format | Clean |
| API | Tested over real local HTTP, against hand calculations and against the analytics functions |
| Dashboard against API | Every amount, rate, cost and rank in both headline tables, and the medians and counts of both trend tables, compared with separate API calls |
| World Bank margins and totals | All 1,255 reproduced to within their rounding |
| World Bank extract rebuilt from the workbook | Identical file |
| Deliberate faults put into the code | 13 of 14 caught at first. The last, opening the database in a writable mode, led to a new check that catches it |
| Browser | No console errors and no sideways page scrolling at either width. Wide tables scroll inside their own frame |

GitHub Actions has not run, because the repository is not published. Its steps were run locally from a clean clone on both Python versions.

**Found and fixed on the way:**

- Every chart failed in the browser while all server-side checks passed, because Streamlit rejects one form of a chart setting.
- Three suspicious Al Fardan readings stretched the survey chart to 25%. Quotes that fail a check are now gaps in charts, and are counted as unusable beside them.
- The oldest FastAPI and pandas versions the project claimed to support did not work, so the minimums were raised.

## 6. Choices to review

1. **A quote from an earlier day is treated like a stale reference.** It is shown apart and not ranked, because it was measured against an earlier rate. You asked for this only for stale references.
2. **Weekends have no headline comparison in the synthetic data**, since its reference rate is published on weekdays only. The page says so and shows the stale costs.
3. **The survey still starts in the second quarter of 2016.** An older World Bank sheet has 229 more entries from 2011, but does not record payment and pickup methods separately. Including them would need a judgement on how to match services.
4. **Survey medians are calculated, not reported.** They use this project's costs, which match the reported ones to within 0.01 percentage points. Each quote keeps its own benchmark.
5. **The provider categories are this project's own.** The World Bank uses only "Bank" and "Money Transfer Operator".

## 7. Known limits

- The synthetic data is the only daily data and says nothing about real providers.
- Own records are empty, and Remitly has no observations.
- The dashboard has a light theme only.
- Page styling relies on Streamlit's internal element names, so a Streamlit upgrade may need a visual check. The lockfile fixes the version.
- FastAPI's `/docs` page loads its viewer from a public CDN. The API itself needs no network.
- Not tested with a screen reader. Tables use header cells and captions, and charts have descriptions.

## 8. Questions for an independent reviewer

1. Is an ordered but unranked list clear enough about different benchmarks, or does the order still suggest a ranking?
2. Is the selection rule for the World Bank data fair, including its start date?
3. Does any wording read as a recommendation?

## 9. AI assistance

Anthropic's Claude, through Claude Code, drafted the documents and wrote the code and tests. The owner set the requirements, made the design decisions and approved each milestone. No independent review by a third party is recorded here.

## 10. Next step

M4: final tests, a privacy audit of the files and Git history, the full README and release preparation. Publishing needs separate approval.
