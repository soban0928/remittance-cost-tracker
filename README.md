# UAE–Pakistan Remittance Cost Tracker

An educational project that measures what a transfer from the UAE to Pakistan costs once the exchange-rate markup is counted as well as the fee.

It is informational and historical. It does not move money, recommend providers or show live prices.

![Comparison page with synthetic data for fictional providers](docs/screenshots/compare-synthetic-desktop.png)

*Synthetic data. Fictional providers. Not real quotations.*

**In development.** The data pipeline, analytics, API and dashboard work. Release preparation is still to come.

## Run it

You need [uv](https://docs.astral.sh/uv/). From this folder:

```bash
uv sync --extra dev
```

```bash
uv run remitcost init && uv run remitcost demo && uv run remitcost import data/worldbank_uae_pakistan.csv
```

Start the API, and leave it running:

```bash
uv run remitcost api
```

In a second terminal, start the dashboard and open <http://127.0.0.1:8501>:

```bash
uv run remitcost dashboard
```

Run the tests, which need no network:

```bash
uv run pytest
```

## Data

| Dataset | What it is |
|---|---|
| Synthetic demonstration | Invented daily quotes for 12 fictional providers, January to June 2026 |
| World Bank survey | 1,255 genuine quarterly quotes, 2016 to 2025. Source: The World Bank, Remittance Prices Worldwide, available at http://remittanceprices.worldbank.org, CC BY 4.0, with changes |
| Own records | Empty. For quotes recorded by hand |

They are never combined. No open source of genuine daily quotes by provider was found.

## Documents

[Specification](docs/SPECIFICATION.md) · [Mathematics](docs/MATHEMATICS.md) · [Architecture and API](docs/ARCHITECTURE.md) · [Data provenance and limitations](docs/DATA_PROVENANCE.md) · [Review handoff](REVIEW_HANDOFF.md)

Built with substantial assistance from Anthropic's Claude; see the review handoff. MIT licence for the code.
