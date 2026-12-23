# Review handoff: Milestone 4, release preparation

- **Date:** 2026-12-23
- **State:** ready for independent review. **Not published.** The repository is local, on branch `main`, with no remote.
- **To run it:** see the [README](README.md#run-it).

## 1. The three final adjustments

| Adjustment | What was done | Tested by |
|---|---|---|
| Alphabetical order for different benchmarks | Services measured against different reference rates are listed by provider name, without ranks, in the API, table and chart. This also applies to the stale table. Quotes that share one rate are still ranked by cost | `test_different_benchmarks_are_alphabetical_and_not_ranked`, `test_survey_comparison_says_it_is_not_like_for_like` |
| World Bank start date | Kept at the second quarter of 2016, with the reason in [DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md), section 2 | |
| Outdated databases | The code never deleted a database, but its message did not say what to do with one that holds your own data. Every command now refuses it, leaves it unchanged and explains how to continue with a new file | `test_outdated_database_is_kept_with_the_data_in_it` |

**A related fault was found and fixed.** `remitcost demo` overwrote any file already named `synthetic_demo.csv`. It now refuses if the content is not its own.

## 2. Verification

| Check | Result |
|---|---|
| Fresh clone, new locked environment, Python 3.12.16 and 3.11.18 | 258 tests passed on each; Ruff lint and format clean |
| Coverage, lines and branches | 99% |
| Installed package, both versions, outside the project folder | Database created, both datasets imported, repeat imports changed nothing |
| API from the installed package | All seven endpoints answered; a write attempt returned 405 |
| Dashboard from the installed package, in Chrome | All four pages and both datasets shown; no console errors; the browser contacted only this computer |
| README findings | Every count reproduced by `test_findings_in_the_readme` |

**Found this way:** the dashboard's colours and privacy settings came from a file in the project folder, so an installed copy ignored them. The `dashboard` command now passes them itself.

GitHub Actions has not run, because the repository is not published. The same steps were run locally on macOS, not on Linux.

## 3. Privacy audit

Every version of every file in the Git history, the commit messages and the author details were searched for names, email addresses, home-folder paths, private keys and common credential formats.

- Nothing private was found. The only personal identifier is the GitHub user name with its no-reply address.
- The images hold no embedded text or metadata.
- Databases, downloads, generated data and hand-collected quotes are ignored by Git and have never been committed.

A pattern search cannot prove that nothing private exists. It is worth a quick read before publishing.

## 4. Licences

- **World Bank data:** CC BY 4.0, confirmed again in its Data Catalog on 2026-12-23. Redistribution is allowed with credit and a note of changes, and both are given in the README, the dashboard, the provenance file and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Software:** the licences declared by all installed packages were checked. All are permissive except certifi (MPL-2.0). No third-party code is redistributed.
- This is a reading of the published terms, not legal advice.

## 5. Known limits

- There is no genuine daily data. Every daily view is synthetic.
- Three Al Fardan surveys show rates about 21% below the interbank rate, possibly errors in the source. They are kept unchanged, flagged and left out of comparisons.
- Survey medians in Trends are calculated by this project from the stored fees and rates. They match the reported costs to within 0.01 percentage points, but each quote keeps its own benchmark.
- The provider categories are this project's own.
- Page styling relies on Streamlit's internal element names. The lockfile fixes the version, and an upgrade needs a visual check.
- FastAPI's `/docs` page loads its viewer from a public CDN. Nothing else needs a network after installation.
- Not tested with a screen reader. Light theme only.

## 6. Questions for the reviewer

1. Do the README findings claim more than the data supports?
2. Is the World Bank selection rule fair, including its start date?
3. Does any wording read as a recommendation of a provider?

## 7. AI assistance

Anthropic's Claude, through Claude Code, wrote the code, tests and documents, and ran the checks above. The owner set the requirements, made the design decisions and approved each milestone. No independent review by a third party is recorded here.

## 8. Before publishing

Publishing needs the owner's separate approval. After that: create the GitHub repository, push `main`, and confirm that GitHub Actions passes on both Python versions.
