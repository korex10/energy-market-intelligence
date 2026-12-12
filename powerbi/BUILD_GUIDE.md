# Power BI build guide (how the report was built, and how to rebuild it)

**Status (28 Nov 2026):** `EnergyMarketIntelligence.pbix` was built on Korede's PC with AI assistance
(Claude operated Power BI Desktop via computer use): queries pasted into the formula bar, the model applied with `model_script.tmdl` in TMDL view,
visuals placed via the Format pane. Reconciliation checked with a DAX query (all differences 0). Note for
future remote sessions: Power BI's WebView dialogs ignore mouse clicks on buttons but accept Enter/Space.
The steps below rebuild it by hand (useful as PL-300 practice).

## 0. Refresh the data first
```
cd <path to the repository>
python -m emi refresh
```
This writes `output\powerbi\*.csv` from the SQLite database. Re-run it whenever you want fresh
data, then click **Refresh** in Power BI.

## 1. Load (Power Query)
1. Open Power BI Desktop (one window only). **Home → Transform data**.
2. **Manage Parameters → New**: `FolderPath`, Text, value
   `<path to the repository>\output\powerbi\`
   (keep the trailing `\`).
3. For each of the six blocks in `PowerQuery.m`: **New Source → Blank Query → Advanced Editor**,
   paste, **Done**, then rename the query to the name in its comment
   (`fact_price`, `dim_series`, `dim_date`, `reconciliation_targets`, `dq_check_latest`, `run_history`).
4. **Close & Apply**. Expected row counts after a mirror/API refresh: `dim_series` 3,
   `reconciliation_targets` 3, `fact_price` about 9,000 (from 2015), `dim_date` about 4,350.

## 2. Model
- **Model view**, delete any auto-detected relationships, then create (many-to-one, single direction):
  - `fact_price[date]` → `dim_date[date]`
  - `fact_price[series_id]` → `dim_series[series_id]`
  - `reconciliation_targets[series_id]` → `dim_series[series_id]`
  - `dq_check_latest[series_id]`: no relationship (it holds "brent-wti" rows too)
- Select `dim_date` → **Mark as date table** → `date`. Sort `month_name` by `month`.
- Hide `fact_price[series_id]`, `fact_price[date]` from report view (use the dimensions).
- Measures: open **TMDL view**, paste `model_script.tmdl`, **Apply**. It adds all 24 measures (with formats) to
  `fact_price` in a `Measures` display folder, plus the date relationship. (`measures.dax` lists the same DAX.)

## 3. Pages (page size 1920 × 1080; positions in Format → General → Properties)
**Page 1: Market overview**
| Visual | Fields | x, y, w, h |
|---|---|---|
| Slicer (Tile, single select) | `dim_series[name]` | 30, 30, 420, 180 |
| Card (new) | `Price (Last)`, `WoW %`, `MoM %`, `YoY %`, `Position in 52w Range %` | 480, 30, 1410, 180 |
| Line chart, title "Monthly average spot price, 2015 to latest (selected series)" | X `dim_date[month_start]` (the field, not "Date Hierarchy"), Y `Price (Avg)` | 30, 240, 1860, 470 |
| Card (new) | `52w High`, `52w Low`, `Last Date` | 30, 740, 900, 200 |
| Card (new) | `Recon Status`, `DQ Fails`, `DQ Warns` | 960, 740, 930, 200 |

**Page 2: Cross-market & reconciliation**
| Visual | Fields | x, y, w, h |
|---|---|---|
| Line chart, title "Monthly average spot price by series…" | X `dim_date[month_start]`, Y `Price (Avg)`, Legend `dim_series[name]` | 30, 30, 1860, 520 |
| Matrix (row subtotals off, global font 20) | Rows `dim_series[name]`; values `Price (Last)`, `WoW %`, `YoY %`, `52w High`, `52w Low`, `Recon Status` | 30, 580, 1860, 300 |

**Page 3: Data quality**
| Visual | Fields | x, y, w, h |
|---|---|---|
| Table (font 16) | `dq_check_latest`: series_id, check_name, status, detail | 30, 30, 1240, 1020 |
| Card (new) | `DQ Fails`, `DQ Warns`, `Runs OK %` | 1300, 30, 590, 220 |
| Table (font 16) | `run_history`: run_id, mode, rows_inserted, checks_fail, duration_s | 1300, 280, 590, 770 |

Why `month_start`: a text month axis (`year_month`) needs at least 20 px per month, so 140+ months overflow
into a scrollbar. A real date column gives a continuous axis that always fits.

## 4. Reconcile before calling it done
On page 2 the `Recon Status` column must read "✓ matches SQL" for all three series (it compares
last price, w/w %, y/y %, 52-week high and low with `reconciliation_targets`). Spot-check page 1 against these values from the 24 Nov 2026 data
(also pinned in `tests/test_pipeline_db.py`):

| Series | Price (Last) | WoW % | YoY % | 52w High | 52w Low | Position |
|---|---|---|---|---|---|---|
| WTI | 82.24 | −8.1% | +39.1% | 114.58 | 55.44 | 45.3% |
| Brent | 91.80 | −1.2% | +41.6% | 138.21 | 59.93 | 40.7% |
| Henry Hub | 3.30 | +6.5% | −20.5% | 30.72 | 2.42 | 3.1% |

If you refreshed after 24 Nov the live numbers will differ; the Recon Status column is then the check.
A mismatch means a DAX or SQL bug: note the series and measure in the Instruction Queue.

## 5. Save and capture
- Save as `powerbi\EnergyMarketIntelligence.pbix`.
- Screenshots of the three pages (Win+Shift+S) into `docs\screenshots\` as
  `pbi_overview.png`, `pbi_cross_market.png`, `pbi_quality.png`. The README already links them.
- Optional: **File → Save as → Power BI project (.pbip)** for a text-based, diff-friendly version in Git.
