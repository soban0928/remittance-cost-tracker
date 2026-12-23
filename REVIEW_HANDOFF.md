# Review handoff: release

- **Date:** 2026-12-23
- **State:** independent review is complete and its one defect is fixed. **Not published.** The repository is local, on branch `main`, with no remote, and waits for the owner's approval to push.
- **To run it:** see the [README](README.md#run-it).

## 1. Independent review

The owner reports that an independent source review reproduced the major README findings, the database imports, repeat imports and normal responses from all seven endpoints. It found one defect.

**Defect:** `/comparisons` returned HTTP 500 for dates at the ends of the calendar, such as `0001-01-01` and `9999-12-31`.

- **Cause:** pandas 2.2.3 timestamps cover only about 1677 to 2262, so every survey date outside that range failed, not only the extremes. Separately, looking back three days from the first days of year 1 left the calendar. That failed with the locked pandas version too.
- **Fix:** these dates are now worked out with Python's own calendar. A date without data gives a normal, empty comparison, as other dates without data already did.
- **Regression tests:** eight API cases and two direct ones. Before the fix, 12 of 550 boundary requests to the comparison, trend, quality and observation endpoints failed with pandas 2.2.3, and 2 with the locked version. Now none do with either.
- **Ordinary behaviour:** the quarter dates match the old code for all 73,414 days from 1900 to 2100, and 216 comparisons across both datasets are identical.

## 2. The three final adjustments

| Adjustment | What was done | Tested by |
|---|---|---|
| Alphabetical order for different benchmarks | Services measured against different reference rates are listed by provider name, without ranks, in the API, table and chart. This also applies to the stale table. Quotes that share one rate are still ranked by cost | `test_different_benchmarks_are_alphabetical_and_not_ranked`, `test_survey_comparison_says_it_is_not_like_for_like` |
| World Bank start date | Kept at the second quarter of 2016, with the reason in [DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md), section 2 | |
| Outdated databases | The code never deleted a database, but its message did not say what to do with one that holds your own data. Every command now refuses it, leaves it unchanged and explains how to continue with a new file | `test_outdated_database_is_kept_with_the_data_in_it` |

**A related fault was found and fixed.** `remitcost demo` overwrote any file already named `synthetic_demo.csv`. It now refuses if the content is not its own.

## 3. Verification

| Check | Result |
|---|---|
| Fresh clone, new locked environment, Python 3.12.16 and 3.11.18 | 266 tests passed on each; Ruff lint and format clean |
| Oldest direct dependencies allowed, including pandas 2.2.3 | 266 tests passed |
| Coverage, lines and branches | 99% |
| Installed package, both versions, outside the project folder | Database created, both datasets imported, repeat imports changed nothing |
| API from the installed package | All seven endpoints and the three reported boundary requests answered; a write attempt returned 405 |
| Dashboard from the installed package, in Chrome | All four pages and both datasets shown; no console errors; the browser contacted only this computer |
| README findings | Every count reproduced by `test_findings_in_the_readme` |

**Found this way:** the dashboard's colours and privacy settings came from a file in the project folder, so an installed copy ignored them. The `dashboard` command now passes them itself.

GitHub Actions has not run, because the repository is not published. The same steps were run locally on macOS, not on Linux.

## 4. Privacy audit

Every version of every file in the Git history, the commit messages and the author details were searched for names, email addresses, home-folder paths, private keys and common credential formats.

- Nothing private was found. The only personal identifier is the GitHub user name with its no-reply address.
- The images hold no embedded text or metadata.
- Databases, downloads, generated data and hand-collected quotes are ignored by Git and have never been committed.

A pattern search cannot prove that nothing private exists. It is worth a quick read before publishing.

## 5. Licences

- **World Bank data:** CC BY 4.0, confirmed again in its Data Catalog on 2026-12-23. Redistribution is allowed with credit and a note of changes, and both are given in the README, the dashboard, the provenance file and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Software:** the licences declared by all installed packages were checked. All are permissive except certifi (MPL-2.0). No third-party code is redistributed.
- This is a reading of the published terms, not legal advice.

## 6. Known limits

- There is no genuine daily data. Every daily view is synthetic.
- Three Al Fardan surveys show rates about 21% below the interbank rate, possibly errors in the source. They are kept unchanged, flagged and left out of comparisons.
- Survey medians in Trends are calculated by this project from the stored fees and rates. They match the reported costs to within 0.01 percentage points, but each quote keeps its own benchmark.
- The provider categories are this project's own.
- Page styling relies on Streamlit's internal element names. The lockfile fixes the version, and an upgrade needs a visual check.
- FastAPI's `/docs` page loads its viewer from a public CDN. Nothing else needs a network after installation.
- Not tested with a screen reader. Light theme only.

## 7. AI assistance

Anthropic's Claude, through Claude Code, wrote the code, tests and documents, and ran the checks above. The owner set the requirements, made the design decisions and approved each milestone. The independent review in section 1 is recorded as the owner reported it.

## 8. Before publishing

Publishing needs the owner's separate approval. After that: create an empty GitHub repository named `remittance-cost-tracker`, push `main`, and confirm that GitHub Actions passes on both Python versions.
