# UAE–Pakistan Remittance Cost Tracker

An educational Python project that measures what a transfer from the UAE to Pakistan costs once the exchange-rate markup is counted as well as the fee.

![World Bank survey, third quarter of 2025: fee and markup for each service](docs/screenshots/compare-survey-desktop.png)

*Genuine historical survey, August 2025. Not current prices. Source: The World Bank, Remittance Prices Worldwide, available at http://remittanceprices.worldbank.org, CC BY 4.0, with changes.*

It is informational and historical. It does not move money, collect personal information, recommend providers or show live prices.

## Why

A family sees the transfer fee. The markup hidden in the exchange rate is harder to see, so a "zero fee" transfer can be the expensive one.

**Hypothetical example.** On AED 2,000 a month, a total cost of 1.1% is AED 22 and a total cost of 4.7% is AED 94. The difference is AED 72 a month, or **AED 864 a year**. The [worked example](docs/MATHEMATICS.md#e5-why-11-against-47-is-about-aed-860-a-year) shows how a zero-fee transfer can be the one at 4.7%.

## Findings from genuine data

From 1,255 World Bank survey quotes for this corridor, by 14 providers, between 2016 and 2025. Six fail a plausibility check, which leaves 1,249:

- **No fee rarely meant no cost.** 618 quotes had no fee. In 505 of them (82%) the exchange rate was still worse than the interbank rate.
- **Where a fee was charged, it was usually the larger part.** The markup exceeded the fee in 102 of 631 such quotes (16%).
- **Small transfers cost proportionally more.** In all 397 pairs with a fee at AED 735, the same service cost a smaller percentage at AED 1,835.
- **The spread was wide.** In the third quarter of 2025, 17 services from 11 providers cost from −0.49% to 11.90% of AED 735, and from −0.49% to 6.76% of AED 1,835. A negative cost means the rate was better than the interbank rate recorded with it.

These describe the surveyed quotes only. They are not current prices, and they do not show which provider is cheapest today. A test reproduces every count.

## Run it

You need [uv](https://docs.astral.sh/uv/), which installs Python if necessary. From this folder:

```bash
uv sync --locked --extra dev
```

```bash
uv run remitcost init && uv run remitcost demo && uv run remitcost import data/worldbank_uae_pakistan.csv
```

Start the API and leave it running. Its documentation is at <http://127.0.0.1:8000/docs>:

```bash
uv run remitcost api
```

In a second terminal, start the dashboard and open <http://127.0.0.1:8501>:

```bash
uv run remitcost dashboard
```

Both can be reached only from your own computer. Press Ctrl+C to stop them.

## Dashboard

| Page | Shows |
|---|---|
| Compare ([synthetic](docs/screenshots/compare-synthetic-desktop.png), [World Bank](docs/screenshots/compare-survey-desktop.png)) | Fee and markup for the same transfer on one date or in one quarter |
| Trends ([synthetic](docs/screenshots/trends-synthetic-desktop.png), [World Bank](docs/screenshots/trends-survey-desktop.png)) | Costs and exchange rates over time, with gaps where data is missing |
| [Annual cost](docs/screenshots/annual-cost-desktop.png) | What a difference in cost adds up to in a year. Hypothetical |
| Data and method ([synthetic](docs/screenshots/data-synthetic-desktop.png), [World Bank](docs/screenshots/data-survey-desktop.png)) | Coverage, problems found, sources and limits |

Mobile versions are in [docs/screenshots](docs/screenshots).

## Method

For a principal *C*, the amount converted, a fee *F*, a quoted rate *q* and a reference rate *m*:

- Markup = *C* × (*m* − *q*) / *m*
- Total cost = *F* + markup

The cost is given as a percentage of the principal and, separately, of everything the sender pays. They differ because a fee can be deducted from the budget or added to it.

- Quotes are compared only at exactly the same amount. Fees are never carried from one amount to another.
- Reference rates older than 24 hours are shown with a warning, apart from the main comparison. Those older than 96 hours are not used.
- If quotes were measured against different reference rates, services are listed alphabetically and not ranked.
- Missing values stay missing.

The formulas reproduce the World Bank's own published margin and total for all 1,255 quotes, to within rounding. Details and hand-worked examples are in [Mathematics](docs/MATHEMATICS.md).

## Data

| Dataset | What it is |
|---|---|
| Synthetic demonstration | **Invented** daily quotes for 12 fictional providers, January to June 2026. Generated on your computer from a fixed seed |
| World Bank survey | 1,255 genuine quotes, one snapshot a quarter, second quarter of 2016 to third quarter of 2025 |
| Own records | Empty. For quotes you record by hand from public pages |

They are never combined, and the database refuses a synthetic quote for a real company.

## Architecture

```text
CSV + provenance file -> import and checks -> SQLite -> analytics -> FastAPI -> Streamlit
```

The API is read-only. The dashboard gets every figure from it over local HTTP and calculates nothing itself. See [Architecture](docs/ARCHITECTURE.md) for the schema and endpoints.

## Limitations

- **There is no genuine daily data.** No open source of daily quotes by provider was found, so the daily views use synthetic data, which says nothing about real providers.
- The survey is a snapshot of a few days each quarter, at two amounts. It has no second quarter of 2025 for this corridor.
- An interbank rate is a benchmark. People cannot necessarily trade at it, and a different benchmark changes every markup.
- Charges by the receiving bank, speed, access and reliability are not measured.

More are in [Data provenance](docs/DATA_PROVENANCE.md#7-limitations).

## Tests

```bash
uv run pytest
```

The tests run offline on Python 3.11 and 3.12. They include hand calculations, the World Bank's published figures, malformed files, and dashboard values checked against separate API calls.

## Documents

[Specification](docs/SPECIFICATION.md) · [Mathematics](docs/MATHEMATICS.md) · [Architecture and API](docs/ARCHITECTURE.md) · [Data provenance](docs/DATA_PROVENANCE.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Review handoff](REVIEW_HANDOFF.md)

## AI assistance

Anthropic's Claude, through Claude Code, wrote the code, tests and documents. The owner set the requirements, made the design decisions and approved each milestone.

## Licence

The code is under the [MIT licence](LICENSE). The World Bank extract is under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The World Bank does not endorse this project, and neither does any provider named in it.
