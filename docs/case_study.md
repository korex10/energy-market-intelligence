# Case study: Energy Market Intelligence Pipeline

*Built by Korede, assisted with AI. Draft for review; not published.*

## The problem
An analyst who tracks oil and gas prices every week repeats the same steps: download data, check it,
update a workbook or dashboard, and write a few lines on what changed. It is slow, easy to get wrong,
and hard to audit when a number is questioned.

## What I built
An end-to-end pipeline that does this unattended and shows its working:
1. **Ingests** daily WTI, Brent and Henry Hub spot prices from the EIA API, with retries and a
   documented fallback chain (API → public mirror → checksummed sample).
2. **Validates** every series with up to 12 data-quality checks and blocks the run if any fail.
3. **Loads** a SQL star schema with repeatable, idempotent ETL and a full audit trail.
4. **Analyses** with saved SQL queries, Python metrics and Power BI DAX measures that all use one definition
   and are reconciled against each other.
5. **Explains** the data in plain English. Every insight is generated from computed facts, and an optional
   AI writer is only trusted when an automatic check confirms each number it uses.

## Results (data through 24 Nov 2026, live EIA API on Windows)
- 9,018 rows loaded from the EIA API for 2015–2026; a second run inserts 0 rows (idempotent).
- 35 checks passed, 3 warnings, 0 failures. The warnings are real and documented: WTI's −$36.98 close
  on 20 Apr 2020, one blank Henry Hub day, and a Brent–WTI spread up to $37.62 in the last 90 days
  (above the $25 band I assumed for normal markets).
- Reconciliation: Python and SQL agree to 1e-9 on last price, weekly/monthly/yearly change, 52-week
  high/low and range position for all three series (automated test), and the Power BI DAX measures match SQL
  exactly (differences of 0, shown live on the report's reconciliation table).
- Example insight: *"Oil and gas are moving in opposite directions over the year: WTI +39.1%, Henry Hub −20.5%."*
- Example flag: Brent −14.2% on 4 Nov 2026 (z = −3.9). News reports the same day describe a sharp
  fall in Brent futures; futures and spot are different instruments, so the size differs.

## Engineering choices worth noting
- **Secrets:** EIA only accepts the key in the URL, so all URLs, errors and stored rows are redacted;
  a test runs a full refresh with a fake key and scans every output for it.
- **Trustworthy AI:** the language model can only reword facts. Invented numbers, causal claims
  ("due to…") and forecasts are rejected automatically and the rule-based text is used instead.
- **Bug caught by the dashboard:** the "runs OK" card showed 50% because run history was exported before the run
  was finalised; fixed and covered by a test.
- **Testing:** 44 automated tests, including network failure simulation, pagination, quarantine of bad
  data, EIA revisions and SQL↔Python reconciliation.

## What I would do next
Schedule the refresh, add more series (e.g. electricity, inventories) through config only, move to
PostgreSQL for multi-user access, and publish the Power BI report to the service with scheduled refresh.

## My role and tools
Built by me, Korede, assisted with AI. I set the scope, requirements and acceptance checks, ran the live
verification on my machine and reviewed every result; AI (Claude) assisted with the code, DAX, report build and
documentation. Every figure is reconciled across Python, SQL and Power BI. Data: U.S. EIA (public domain).

> Licence: MIT.
