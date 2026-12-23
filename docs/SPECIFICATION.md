# Specification

**Status:** approved on 2026-12-22 with amendments to D5, D7, D8 and D10, which are included here. Three further clarifications were made on 2026-12-23, when M1 and M2 were approved: stale costs stay out of headline comparisons, reported survey costs are kept with their own benchmarks, and the genuine data has no limit on the number of providers. When M3 was approved, alphabetical order replaced order by cost for quotes with different benchmarks.

Related documents: [MATHEMATICS.md](MATHEMATICS.md) (formulas and worked examples), [ARCHITECTURE.md](ARCHITECTURE.md) (schema, modules, API, dashboard), [DATA_PROVENANCE.md](DATA_PROVENANCE.md) (sources, CSV format, quality rules). Decisions cited as D1, D2 and so on are in section 9.

## 1. Purpose

A family sending money from the UAE to Pakistan sees a fee and an exchange rate. The fee is visible. The markup hidden in the exchange rate usually is not, so a "zero fee" transfer can be the expensive one.

The project answers: **what does a transfer really cost once the exchange-rate markup is counted, and how does that cost compare between providers and over time?**

It is an educational, informational tool. It is historical. It does not recommend a provider, personalise results, forecast exchange rates, give financial advice or connect to any payment service.

## 2. Scope

**In scope:** a provider registry, CSV import with provenance, SQLite storage, cost analytics, data-quality reporting, a read-only API, a local dashboard and offline tests.

**Out of scope:**

- initiating transfers, payments, accounts, sign-in, or collecting any personal or financial information
- scraping provider websites, or live quotes
- currencies other than AED to PKR
- forecasts, alerts and recommendations
- transfer speed, provider reliability and regulatory status
- deployment

## 3. Honest-data rules

These take priority over every feature.

1. **Synthetic quotes belong only to fictional providers.** No invented number is ever attached to a real company. The database enforces this.
2. Every observation traces to an imported file with a recorded source, licence and retrieval date.
3. Synthetic and genuine data are never combined in one result, chart or average.
4. Missing values stay missing. Nothing is interpolated, carried forward or defaulted to zero.
5. An empty genuine dataset is shown as empty.
6. Survey data keeps its quarterly frequency. It is never presented as daily coverage.
7. A fee observed at one amount is never applied to another amount.

## 4. Functional requirements

- **F1. Registry.** 12 fictional providers for the demonstration, and every real provider that the genuine data needs: 15 today, across banks, exchange houses, money transfer operators and apps.
- **F2. Import.** Load a CSV and its provenance file in one transaction. Report rows inserted, duplicated and rejected, with a reason for each rejection. Importing the same file again changes nothing.
- **F3. Demonstration data.** One command generates 181 days (1 January to 30 June 2026) for 12 fictional providers at two amounts, from a fixed seed: 4,258 quotes, after deliberate gaps.
- **F4. Costs.** For each observation: fee, FX markup, total cost, cost as a percentage of the principal and of the sender's total expenditure, effective rate and recipient amount.
- **F5. Comparison.** Compare services on a date (daily data) or in a quarter (survey data), for one dataset and one comparable amount. Order them by cost, with ranks, only if every cost uses the same reference rate. Otherwise list them alphabetically. Show stale costs apart, with a warning. List what was left out and why.
- **F6. Trends.** Cost per service at the dataset's own frequency, with gaps visible, and medians with the number of observations behind them.
- **F6a. World Bank extract.** Genuine quarterly survey rows for this corridor, kept as a separate dataset with the costs the World Bank reported.
- **F7. Annual difference.** Convert a difference in cost percentage into AED per year for a monthly amount. The AED 2,000 example is labelled hypothetical.
- **F8. Quality.** Count missing, stale, inconsistent and invalid observations, by provider and reason.
- **F9. API.** Read-only endpoints for F1 and F4 to F8.
- **F10. Dashboard.** Four pages, below.

## 5. Dashboard

| Page | Question it answers | Main content |
|---|---|---|
| Compare | What did the same transfer cost at each provider on this date, or in this quarter? | Bar of fee and markup; table with recipient amount; stale costs apart; quotes left out |
| Trends | How did cost and exchange rates move? | Cost by service; quoted rates against the reference; breaks where data is missing; medians with their counts |
| Annual cost | What does a cost difference add up to? | Monthly amount and two cost percentages; AED 2,000 at 1.1% and 4.7% by default |
| Data and method | Can I trust this? | Coverage, rejected rows and reasons, source and licence, formulas, limitations |

**Annual cost** uses no dataset and is labelled hypothetical. **Every other page** shows the dataset, the observation dates, the attribution for the survey and, for the demonstration, the line "Synthetic data. Fictional providers. Not real quotations."

**Design rules.** The layout is closer to a printed research note than a web app: one typeface, a left-aligned column, thin rules rather than boxes, right-aligned tabular figures. One accent colour highlights the selected provider and the others are grey. Fee and markup use two colour-blind-safe hues, always with text labels. Text contrast is at least 4.5:1. There are no gradients, badges, icons, emoji or metric cards. Each chart has a table with its exact values, for readers who cannot use the chart.

**Markup can be negative**, so the breakdown is a bar around a zero line. It is never a pie chart or a "share of cost".

## 6. Quality requirements

- Python 3.11 and 3.12, with the tests passing on both. Ruff lint and format clean. Locked with uv.
- No network access in the application or the tests, beyond this computer. The one exception is the API's `/docs` page, whose viewer FastAPI loads from a public CDN.
- Runtime dependencies: pandas, FastAPI, Uvicorn, Streamlit and HTTPX. Charts use Altair, which Streamlit already installs. SQLite comes from the standard library.
- Streamlit usage statistics are switched off by the `dashboard` command.

## 7. Test plan

| Group | Covers |
|---|---|
| A. Hand calculations | Examples E1 to E5 of MATHEMATICS, typed in as literal expected values |
| B. External check | Every row of the World Bank extract against its published margin and total, which this project did not calculate |
| C. Properties | Fee plus markup equals total; at a fixed budget, lowest cost means highest recipient amount; no-cost and negative-markup cases |
| D. Database | Every constraint refuses bad data; a failed import leaves nothing behind |
| E. Import | Same file twice; overlapping files; conflicting values; malformed files; each rejection reason |
| F. Missing data | Blank fee, blank reference, stale reference, missing days: never filled |
| G. API | Over real local HTTP: hand-calculated costs; agreement with the analytics; valid and invalid parameters; error format; writes impossible |
| H. Dashboard | Each page runs under Streamlit's test tool against a running API, shows its dataset label, and shows the values of separate API calls; empty, faulty and unavailable cases |

A test fixture blocks every connection except to this computer, so "offline" is enforced.

## 8. Milestones

Each ends with an updated REVIEW_HANDOFF.md and a stop for review.

| Milestone | Delivers | Accepted when |
|---|---|---|
| **M0** Specification | These documents | The owner answers the open decisions |
| **M1** Data | Package, lockfile, CI file, database, import, quality rules, synthetic generator | Groups D and E pass, and the import part of F; importing twice changes no data row; the generator gives an identical file on 3.11 and 3.12 |
| **M2** Analytics | Costs, comparison, trends, annual difference | Groups A, B, C and F pass; every documented example is reproduced |
| **M3** Interfaces | API and dashboard | Groups G and H pass; pages checked in a browser at desktop and narrow widths |
| **M4** Release preparation | README, limitations, licence, privacy audit | A clean checkout installs and passes on both versions; every README figure is reproducible; nothing is published without separate approval |

## 9. Decisions

The owner's decisions that the documents cite:

| # | Decision |
|---|---|
| D1 | Synthetic quotes belong only to fictional providers |
| D2 | A genuine World Bank extract is included as a separate quarterly dataset |
| D3 | The default comparison is a fixed budget with the fee deducted |
| D4 | Money transfer operators are a fourth provider category |
| D5 | Cost to principal and cost to total expenditure are separate figures. Only equal amounts are compared, and fees are never assumed constant |
| D6 | The payment method is recorded |
| D7 | The dashboard reads the API over local HTTP |
| D8 | Reference rates are stale after 24 hours and unused after 96. Later ones are never used, and no times are invented |
| D10 | Identical imports change nothing. Conflicts are reported, never overwritten |
