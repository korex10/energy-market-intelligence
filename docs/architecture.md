# Architecture

```mermaid
flowchart LR
    subgraph Extract
        A[EIA API v2<br/>paginated, retries] -->|fail / no key| B[Public mirror<br/>of EIA files]
        B -->|fail| C[Sample snapshot<br/>sha256-checked]
    end
    A & B & C --> R[(data/raw<br/>immutable copy + sha256)]
    R --> V{Validate<br/>up to 12 checks/series<br/>+ cross-checks}
    V -->|FAIL| Q[Quarantine series<br/>status BLOCKED_BY_DQ]
    V -->|PASS / WARN| L[(SQLite star schema<br/>idempotent upsert)]
    L --> S[SQL views + saved queries]
    L --> P[Power BI CSV export]
    P --> PBI[Power BI report<br/>DAX + reconciliation page]
    L --> M[Python metrics]
    S -. reconciled .- M
    PBI -. reconciled .- S
    M --> F[Fact sheet]
    F --> RI[Rule-based insights]
    F --> LLM[Optional LLM prose] --> G{Grounding check<br/>numbers + no causes/forecasts}
    G -->|reject| RI
    RI & G --> H[HTML report]
    L --> AUD[(etl_run · source_extract · dq_check<br/>fact_price_revision)]
```

## Design decisions
| Decision | Why |
|---|---|
| Three-tier source fallback, each recorded per series | The report always builds, and the provenance badge shows whether data was live (API/mirror) or the frozen sample. |
| Retry only 429/5xx/network; fail fast on other 4xx | A wrong key or route is a configuration error; retrying it only hides the problem and risks a key suspension. |
| Redaction at every boundary | EIA v2 accepts the key only in the query string, so URLs are treated as secret-bearing. |
| Quarantine instead of partial load | A bad series never reaches the database, dashboard or insights; the run is visibly blocked. |
| Idempotent upsert + revision table | Re-running is safe; EIA occasionally revises history, and those changes are auditable. |
| One definition, three implementations (Python, SQL, DAX) | Tests reconcile Python↔SQL to 1e-9; the Power BI reconciliation page checks DAX↔SQL. |
| Power BI reads CSV exports of SQL tables | No ODBC driver install; the same tables feed SQL and Power BI. |
| Rules first, LLM optional and verified | Insights must be reproducible and traceable to numbers; the LLM can improve wording but cannot add facts. |

## Data model
`fact_price (series_id, date_key, value, source, loaded_run)` → `dim_series`, `dim_date` (many-to-one).
Audit: `etl_run` (one row per refresh), `source_extract` (per series: source, file, sha256, rows, attempts),
`dq_check` (every check result), `fact_price_revision` (old/new value per revised day).
Views: `v_price_daily`, `v_daily_change` (window LAG), `v_monthly`, `v_brent_wti_spread`.

## Metric definitions (shared)
- *N days ago*: last close on or before (last date − N calendar days); N = 7, 30, 365.
- *52-week range*: dates strictly after (last date − 365 days). Position = (last − low) / (high − low).
- *Volatility*: stdev of daily log returns × √252, over 20 trading days and over 252.
- *Unusual move*: daily log return with |z| ≥ 2.5 against the preceding ~250 trading days, last 21 days; reported as a simple % change.
