# Data provenance and conventions

**Status:** implemented in M1.

## 1. The central problem

**No open source of genuine daily AED to PKR quotes by provider was found.** This was a short search, not an exhaustive one. Six months of daily genuine data therefore cannot be shown today, and the project will not pretend otherwise.

| Dataset | Content | Frequency | Status |
|---|---|---|---|
| `synthetic` | Generated quotes for 12 fictional providers | Daily, 181 days | 4,258 quotes, generated on request |
| `survey` | World Bank survey of this corridor, real providers | Quarterly | 1,116 quotes, in the repository |
| `manual` | Quotes the owner records by hand from public pages | As collected | Supported, empty |

## 2. World Bank extract

**Source:** The World Bank, Remittance Prices Worldwide, available at http://remittanceprices.worldbank.org

| Item | Detail |
|---|---|
| File | `rpw_dataset_2011_2025_q3.xlsx`, 48.4 MB, from the [Data Catalog](https://datacatalog.worldbank.org/search/dataset/0037898/remittance-prices-worldwide), retrieved 2026-12-22 |
| SHA-256 | `f1d7265b1856d61812c158d3d03fae686dbff58735deabe016a6bfe23482d2a8` |
| Licence | [CC BY 4.0](https://datacatalog.worldbank.org/public-licenses?fragment=cc). Copying, changing and redistributing are allowed with credit and a note of changes |
| Other terms | The workbook prescribes the attribution above and forbids implying endorsement or using World Bank logos. It points to a list of restricted data. [That page](https://data.worldbank.org/restricted-data) now says any restrictions are in each dataset's metadata, and this dataset's metadata lists none |
| Extract | 1,116 quotes from 37 quarters, second quarter of 2016 to third quarter of 2025, at AED 735 and AED 1,835 |

**What was read from each column:** `cc1` and `cc2` amount, fee and exchange rate; `inter lcu bank fx` as the reference rate; `date`; payment instrument; pickup method; and the row `id`, kept as `source_ref`. The workbook describes `date` as the day the information was collected. It gives no times, so none are stored.

**Fees are recorded as added to the principal.** The workbook does not say this in words. It follows from the published totals, which equal fee / amount + margin in every row.

**Changes made:**

- Only UAE to Pakistan, and only the 12 registry providers. This leaves out 150 of 1,266 entries: UAE Exchange 96, WorldRemit 44 and Ezremit 10. Nothing from the 12 providers was left out.
- Transferwise is stored as Wise, the renaming the workbook itself notes.
- Combined payment options such as "Bank account transfer,Debit/credit card" become `multiple`.
- Interbank rates are rounded to 6 decimals.

**Limits of this data:**

- It is a snapshot of a few days each quarter. **It is not daily data and does not provide six months of daily coverage.**
- The source has no second quarter of 2025 for this corridor.
- Because providers were left out, averages from the extract are not the World Bank's published averages.
- The survey notes that some low or negative costs may come from promotions.
- Three Al Fardan cash surveys (third quarter of 2021 to first quarter of 2022) show rates about 21% below the interbank rate. They may be errors in the source. They are stored unchanged, flagged as implausible and kept out of rankings and medians.

`scripts/extract_worldbank.py` rebuilds the extract. `tests/worldbank_published.csv` holds the published margins and totals under the same licence, for testing only.

**Other source considered.** The State Bank of Pakistan publishes daily AED rates, but its sheets and reuse terms could not be read automatically. It is not used. A person should check the terms before using it for manual quotes.

## 3. Provider registry

**Real providers.** The first 11 appear on the World Bank corridor page above. Remitly has its own UAE to Pakistan page. Listing is not endorsement, and Remitly has no observations, because the survey does not cover it in this corridor.

| Category | Providers |
|---|---|
| Bank (3) | Emirates NBD (DirectRemit), Dubai Islamic Bank, UBL (Tezraftaar) |
| Exchange house (5) | Al Ansari Exchange, Al Fardan Exchange, Wall Street Exchange, GCC Exchange, Lari Exchange |
| Money transfer operator (2) | Western Union, MoneyGram |
| App (2) | Wise, Remitly |

Money transfer operators are a fourth category because Western Union and MoneyGram are none of the three requested types (D4).

**Fictional providers.** "Demo Bank A" to "D", "Demo Exchange A" to "D" and "Demo App A" to "D".

## 4. Synthetic data

- Fixed seed and Python's standard random generator. The file name, provenance file and provider names all say synthetic or demo.
- The reference rate moves around a deliberately round 80.00, so it is not mistaken for the actual rate.
- Fees and markups are assigned **independently of category**. The demonstration must not suggest that apps are cheaper than banks, or the reverse.
- Amounts are AED 500 and AED 2,000, which shows the effect of flat fees.
- The reference rate is published on weekdays only, so weekend quotes carry Friday's rate and are marked stale.
- It contains deliberate faults for the quality page to find: about 2% missing days, about 1% blank fees, a reference outage from 16 to 20 March, one provider without references from 4 to 8 May, and two slipped decimal points.
- The same seed gives the same file on every supported Python version. A test checks its hash.
- Times of 10:00 for quotes and 09:00 for references are part of the invention.

Conclusions about actual providers cannot be drawn from it.

## 5. CSV format

UTF-8, comma-separated, with exactly these headers in any order. Blank lines are ignored:

| Column | Rule |
|---|---|
| `provider_id` | Must exist in the registry |
| `observed_at` | `2026-01-05T10:00:00+04:00` with a UTC offset, or **only the date** if the time is unknown. Not after `retrieved_on` |
| `send_amount_aed` | Greater than 0, at most 2 decimals |
| `fee_aed` | Total fee including VAT, at most 2 decimals. **Blank means unknown; write 0 for no fee** |
| `fee_mode` | `added` or `deducted`, as quoted |
| `quoted_rate` | PKR per AED, greater than 0, at most 6 decimals |
| `reference_rate` | PKR per AED, same rule, or blank |
| `reference_source`, `reference_as_of` | Required if a reference rate is given, otherwise blank. `reference_as_of` follows the rule for `observed_at` and must not be later than it |
| `payment_method` | `cash`, `bank_account`, `debit_card`, `credit_card`, `multiple` or `unknown` |
| `delivery_method` | `bank_deposit`, `cash_pickup` or `mobile_wallet` |
| `source_ref` | Row identifier in the original source, or blank |

`payment_method` is an addition to the brief. In the World Bank data Wise appears twice at different fees (AED 36.60 and 39.34), and without a payment column such rows can look like conflicting duplicates (D6).

Beside `quotes.csv` sits `quotes.meta.toml`, with `data_kind`, `source_name`, `source_url`, `licence` and `retrieved_on`, and optionally `attribution` and `notes`. An import without it is refused.

**Recording rules for manual quotes:** standard price only, no first-transfer promotions; no names, accounts or screenshots; check that the site's terms allow it.

## 6. Quality rules

**At import.** The whole file is refused, with nothing written, if it is not UTF-8, is empty, has missing, unknown or repeated headers, or lacks a valid provenance file.

Otherwise valid rows are kept and each bad row is recorded in `quality_issues` with its row number, field and reason:

`malformed_row`, `unknown_provider`, `provenance_mismatch`, `invalid_number`, `out_of_range`, `too_many_decimals`, `invalid_timestamp`, `invalid_choice`, `incomplete_reference`, `future_reference`, `conflict`

**At query time.** Stored observations are flagged, never changed:

| Flag | Meaning | Effect |
|---|---|---|
| `missing_fee` | Fee unknown | No total cost; not ranked |
| `missing_reference` | No reference rate | No markup or total cost; not ranked |
| `expired_reference` | Reference too old (below) | No markup or total cost; not ranked |
| `implausible_rate` | Quoted rate more than 10% from the reference | Cost shown, but not ranked and not in medians |
| `stale_reference` | Reference older than 24 hours but still within the carry limit | Ranked and charted with a warning; not in medians |
| `date_only_reference` | The quote or the reference has a date but no time | Shown with a warning, because the order within the day is unknown |
| `stale_quote` | A daily comparison uses a quote from 1 to 3 days before the chosen date | Ranked with a warning; older quotes count as missing |
| `different_amount_basis` | Stated at the chosen amount, but on the other basis | Not ranked (MATHEMATICS section 4) |

**Age of a reference rate (D8):**

| | Fresh | Stale | Expired |
|---|---|---|---|
| Both times known | up to 24 hours | over 24, up to 96 hours | over 96 hours |
| Either time unknown | same date | 1 to 3 days earlier | 4 or more days earlier |

Three days is the most that is certain to stay within 96 hours when times are unknown. It covers Friday to Monday. A reference later than the quote is refused at import, and the analysis stops if it ever finds one. With dates only, a reference from later on the *same* day cannot be detected, which is what `date_only_reference` warns about.

**Missing periods.** For daily data, every day of the dataset is expected from every service. For the survey, a service is expected from its first to its last surveyed quarter, because surveys add and drop services. Manual quotes have no expected periods.

## 7. Limitations

- A reference rate is a benchmark. No individual can necessarily trade at it, and a different benchmark changes every markup.
- Quotes may differ by customer, channel, time of day and promotion.
- Fees charged by the receiving bank in Pakistan are not captured.
- Fees are assumed to include VAT, and the project cannot verify that they do.
- Cost is not the only consideration. Speed, access and reliability are not measured.
- The 10% and 3-day limits are judgement calls.

## 8. Never committed

Databases, downloaded files, manually collected quotes, `.env` files, screenshots of accounts, personal details and private learning material. M1 adds matching `.gitignore` rules, and M4 audits the files and the Git history.
