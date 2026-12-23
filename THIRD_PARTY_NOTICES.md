# Third-party notices

## Data

`data/worldbank_uae_pakistan.csv`, and the screenshots and tables that show it, contain data from:

> The World Bank, Remittance Prices Worldwide, available at http://remittanceprices.worldbank.org

- **Licence:** [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/), as stated in the [World Bank Data Catalog](https://datacatalog.worldbank.org/search/dataset/0037898/remittance-prices-worldwide). Checked on 2026-12-23. The catalogue's [licence page](https://datacatalog.worldbank.org/public-licenses?fragment=cc) adds terms on settling disputes.
- **Changes:** one corridor, selected rows, rounding and renamed categories. The full list is in [DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md), section 2.
- **No endorsement:** the World Bank does not endorse this project. Its logos are not used.

If you redistribute the extract, keep this attribution and the note of changes. The MIT licence covers the code, not this data.

## Software

This repository contains no third-party source code, fonts or images. `uv sync` downloads the packages listed in `uv.lock` from PyPI, each under its own licence. The direct dependencies are:

| Package | Licence |
|---|---|
| FastAPI | MIT |
| HTTPX | BSD-3-Clause |
| pandas | BSD-3-Clause |
| Streamlit | Apache-2.0 |
| Uvicorn | BSD-3-Clause |
| pytest, pytest-cov, Ruff (development only) | MIT |

Altair (BSD-3-Clause), which draws the charts, is installed by Streamlit. The indirect packages declare permissive licences, apart from certifi, which is under MPL-2.0. None of them is redistributed here.

## Names

Provider names belong to their owners. They identify the companies surveyed by the World Bank and imply no connection or endorsement.
