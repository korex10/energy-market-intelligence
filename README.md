# Energy Market Intelligence Pipeline

*Built by Korede, assisted with AI.*

An automated pipeline that pulls daily U.S. energy spot prices from the EIA API, checks the data,
loads it into a SQL star schema and produces a Power BI-ready model, a self-contained HTML report,
and plain-English insights that are machine-checked against the numbers.

**Stack:** Python (pandas, stdlib HTTP), SQLite / SQL, Power BI (Power Query M + DAX), optional LLM.
**Series:** WTI crude (RWTC), Brent crude (RBRTE), Henry Hub natural gas (RNGWHHD), daily, 2015 onwards.

![Report screenshot](docs/screenshots/report_light.png)

## What it does
| Stage | Detail |
|---|---|
| Extract | EIA API v2 with pagination, retries (429/5xx with backoff and `Retry-After`), fail-fast on 4xx. Falls back to a public mirror of the EIA files, then to a checksummed sample snapshot so the project always runs. Every raw extract is saved with its SHA-256. |
| Validate | Up to 12 checks per series (schema, non-empty, dates, nulls, duplicates, future dates, plausible range, negatives, freshness, gaps, history, units, sample use) plus Brent–WTI cross-checks. A series that fails is quarantined and the run is marked `BLOCKED_BY_DQ`. |
| Load | SQLite star schema (`fact_price`, `dim_date`, `dim_series`) with idempotent upserts; EIA revisions are applied and logged; full audit trail (`etl_run`, `source_extract`, `dq_check`). |
| Analyse | 7 saved SQL queries (latest snapshot, monthly averages, YoY, spread, largest moves, freshness, run history) and the same metrics in Python and DAX, which are reconciled against each other. |
| Insights | Deterministic, rule-based insights by default. Optional LLM prose is accepted only if every number it states exists in the computed facts and it makes no causal claims, forecasts or advice; otherwise it falls back to the rules. |
| Present | HTML report (light/dark, hover values, table view, provenance) and a 3-page Power BI report (overview, cross-market, data quality + reconciliation). |

## Quick start (Windows PowerShell)
```powershell
cd energy-market-intelligence-pipeline
python -m pip install -r requirements.txt
copy .env.example .env          # then put your free EIA key in .env (optional)
python -m pytest -q             # 44 tests, no network needed
# or on Windows, double-click scripts\refresh_and_test.cmd (logs to output\)
python -m emi refresh           # API if a key is set, else mirror, else sample
python -m emi query latest_snapshot
```
Other commands: `python -m emi refresh --source sample` (fully offline), `--source api` (no fallback),
`python -m emi discover` (checks the EIA routes/facets for your key), `python -m emi query --list`.
Exit codes: 0 OK / OK with warnings, 1 blocked by data quality, 2 error.

Outputs (git-ignored, regenerated on every run): `output/energy.db`, `output/energy_market_report_<date>.html`,
`output/latest_metrics.json`, `output/validation_report.json`, `output/powerbi/*.csv`.

## Power BI
`powerbi/EnergyMarketIntelligence.pbix`: 3 pages (Market overview, Cross-market & reconciliation, Data quality),
7 Power Query queries driven by a `FolderPath` parameter, 3 relationships and 24 DAX measures
(`powerbi/model_script.tmdl`, also listed in `powerbi/measures.dax`). The report reads CSVs exported from the SQL
database (no ODBC driver needed). A DAX query run in Power BI Desktop returned a difference of 0 against SQL on
last price, weekly and yearly change and 52-week high/low for all three series ("✓ matches SQL").
To refresh: run `python -m emi refresh`, then **Refresh** in Power BI.

![Power BI market overview](docs/screenshots/pbi_overview.png)
![Power BI cross-market and reconciliation](docs/screenshots/pbi_cross_market.png)
![Power BI data quality](docs/screenshots/pbi_quality.png)

## Security
- API keys live only in environment variables or a local `.env` (git-ignored); `.env.example` has no values.
- The EIA v2 API only accepts the key in the URL, so every URL, error, log line, database row and report passes
  through a redaction step; a test runs a full refresh with a fake key and scans every output file and table for it.
- The optional LLM receives only the aggregated fact sheet (about 3 KB), never raw data or keys.

## Project layout
```
emi/            settings · http (retries) · ingest · validate · db · metrics · insights · report · pipeline · CLI
sql/            schema.sql (tables + views) · queries/*.sql
powerbi/        EnergyMarketIntelligence.pbix · model_script.tmdl · PowerQuery.m · measures.dax · BUILD_GUIDE.md
scripts/        Windows one-click checks: check_setup · verify_api · refresh_and_test
config/         series.json (EIA routes, plausible ranges, staleness limits)
data/sample/    checksummed snapshot to 24 Nov 2026 (offline fallback + test fixture)
tests/          44 pytest tests: HTTP retries, EIA pagination, fallbacks, validation, ETL idempotency,
                revisions, quarantine, SQL↔Python reconciliation, insight grounding, secret leakage
docs/           architecture.md · case_study.md · screenshots/
```

## Limitations
- The live EIA API path was verified on 28 Nov 2026 on Windows (Python 3.14): `discover` OK for all routes;
  `refresh --source api` loaded 9,018 rows from the API with fallback disabled (35 pass / 3 warn / 0 fail); a rerun
  inserted 0 rows; 44/44 tests passed. Data through 24 Nov 2026.
- The trend charts plot monthly averages on a continuous date axis (`dim_date[month_start]`), so the full
  2015–2026 range is always visible at any zoom.
- **LLM insight path** is tested with stubbed responses only; no live model call has been made.
- Descriptive analytics only: no causes, forecasts or trading advice. Spot prices differ from futures prices in the news.
- If `refresh` reports `sqlite3.OperationalError: disk I/O error`, the database is on a synced or network folder
  that blocks SQLite file locks (seen in a sandbox mount of OneDrive). Point it at a local folder, e.g.
  `EMI_DB_PATH=C:\Users\<you>\AppData\Local\emi\energy.db` in `.env`; reports and Power BI CSVs stay in `output/`.
- SQLite suits a single-user portfolio project; the schema ports to PostgreSQL / SQL Server with minor type changes.

## Data and credits
Data: U.S. Energy Information Administration (public domain). Mirror: github.com/datasets (oil-prices, natural-gas).
Built by Korede (Microsoft Certified: Power BI Data Analyst, PL-300), assisted with AI (Claude).

## Licence
MIT (see `LICENSE`). Data: U.S. EIA, public domain.
