// Power Query (M) for the Energy Market Intelligence report.
// 1) Home > Transform data > Manage Parameters > New: name FolderPath, type Text,
//    value = full path to the repo's output\powerbi\ folder, WITH trailing backslash, e.g.
//    <path to the repository>\output\powerbi\
// 2) For each block below: New Source > Blank Query > Advanced Editor > paste > rename the query
//    to the name in the comment. Culture "en-US" makes ISO dates and decimals parse the same
//    on any Windows locale.

// ---- query name: fact_price
let
    Source   = Csv.Document(File.Contents(FolderPath & "fact_price.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers  = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed    = Table.TransformColumnTypes(Headers, {{"date", type date}, {"series_id", type text}, {"value", type number}, {"source", type text}}, "en-US")
in
    Typed

// ---- query name: dim_series
let
    Source   = Csv.Document(File.Contents(FolderPath & "dim_series.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers  = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed    = Table.TransformColumnTypes(Headers, {{"series_id", type text}, {"name", type text}, {"unit", type text}, {"eia_route", type text}, {"eia_series", type text}}, "en-US")
in
    Typed

// ---- query name: dim_date
let
    Source   = Csv.Document(File.Contents(FolderPath & "dim_date.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers  = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed    = Table.TransformColumnTypes(Headers, {{"date", type date}, {"year", Int64.Type}, {"quarter", Int64.Type}, {"month", Int64.Type},
                   {"month_name", type text}, {"year_month", type text}, {"iso_week", Int64.Type}, {"is_weekday", Int64.Type}}, "en-US"),
    // first day of the month: a real date, so trend charts get a continuous axis (no scrollbar)
    MonthStart = Table.AddColumn(Typed, "month_start", each Date.StartOfMonth([date]), type date)
in
    MonthStart

// ---- query name: reconciliation_targets   (values computed by sql/queries/latest_snapshot.sql)
let
    Source   = Csv.Document(File.Contents(FolderPath & "reconciliation_targets.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers  = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed    = Table.TransformColumnTypes(Headers, {{"series_id", type text}, {"name", type text}, {"unit", type text}, {"last_date", type date},
                   {"last_value", type number}, {"chg_1w_pct", type number}, {"chg_1m_pct", type number}, {"chg_1y_pct", type number},
                   {"high_52w", type number}, {"low_52w", type number}, {"pos_in_52w_range_pct", type number}}, "en-US")
in
    Typed

// ---- query name: dq_check_latest
let
    Source   = Csv.Document(File.Contents(FolderPath & "dq_check_latest.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers  = Table.PromoteHeaders(Source, [PromoteAllScalars = true])
in
    Headers

// ---- query name: run_history
let
    Source   = Csv.Document(File.Contents(FolderPath & "run_history.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers  = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed    = Table.TransformColumnTypes(Headers, {{"rows_inserted", Int64.Type}, {"rows_updated", Int64.Type}, {"checks_pass", Int64.Type},
                   {"checks_warn", Int64.Type}, {"checks_fail", Int64.Type}, {"duration_s", type number}}, "en-US")
in
    Typed
