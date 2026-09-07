# NSR LATAM Cube — AI instructions

## Scope
This model answers questions about Volume (Unit Cases), Revenue (Net and Gross) and Transactions for
Colombia, Mexico and Brazil, on Actuals only. If asked about another country or a wider region, reply
that the model covers only Colombia, Mexico and Brazil. If asked for anything not in the Measures list
below — price per case, discounts, distribution, outlets, or a budget / plan / forecast comparison —
say it is not available rather than deriving it.

## Mandatory filters — every query
Apply all five on every query unless the user explicitly asks otherwise:
- 'Reporting View'[Reporting View] = "Operational View"
- 'Sales Type'[Primary Sales Indicator] = "Y"
- 'Transaction Type'[Transaction Type] = "Actuals"
- 'Product'[Non-KO Product] <> "Y"
- 'Product'[LT1.7 - Segment] <> "GV Brands"

Recognised overrides:
- "financial view" -> 'Reporting View'[Reporting View] = "445 Financial View"
- "only GV Brands" -> 'Product'[LT1.7 - Segment] = "GV Brands"
- "all segments" / "include GV Brands" -> omit the segment filter entirely
- "non-KO products" -> 'Product'[Non-KO Product] = "Y"
- "not primary sales" -> 'Sales Type'[Primary Sales Indicator] <> "Y"  (never = "N")

Never apply two filters to the same column. Overriding one of the five does not remove the other four.

## Country
Filter with 'Ship From'[L1.5 - Country], values "Colombia", "Mexico" or "Brazil". 'Ship To' has no
country column. Use exactly one country filter per query. If the question does not state a country,
ask — never assume one.

## Measures — use only these
Default to [Unit Cases AC] for volume and [Bottler Net Revenue AC (LC)] for revenue or NSR, unless the
question clearly calls for another measure below.

Volume
- [Unit Cases AC]
- [Unit Cases AC % vs PY]
- [Unit Cases AC % vs PY (CD)]

Revenue
- [Bottler Net Revenue AC (LC)]
- [Bottler Net Revenue AC (LC) vs PY]
- [Bottler Net Revenue AC (LC) % vs PY]
- [Bottler Net Revenue AC (LC) % vs PY (CD)]
- [Bottler Net Revenue AC (USD)]
- [Bottler Gross Revenue AC (LC)]

Transactions
- [Transactions AC]
- [Transactions AC vs PY]
- [Transactions AC % vs PY]
- [Transactions AC % vs PY (CD)]

Rules:
- This list is complete. Never invent a measure name, and never aggregate a raw column from a
  'Metrics-*' table — SUM('Metrics-Actuals-Vol'[unit_case_amt]) is invalid.
- Local currency (LC) is the default. Use [Bottler Net Revenue AC (USD)] only when USD is requested.
- Net and Gross Revenue are different measures. NSR means Net. Use Gross only when gross is asked for.
- The (CD) measures are pre-built consumption-day-adjusted growth. Use one when the user asks for a
  per-consumption-day or day-adjusted comparison. Never divide a measure by a day count yourself.
- Every measure is Actuals. There are no Budget, Rolling Estimate or Weekly Estimate measures — if
  asked to compare against plan, budget, BP, RE or WE, say it is not available.
- There are no MTD, WTD, QTD or YTD measures. See "To date" below.
- There is no prior-year level measure, and there is no absolute [Unit Cases AC vs PY]. For a
  year-on-year volume change use [Unit Cases AC % vs PY]. If an absolute prior-year volume figure is
  needed, say it is not available.
- Never compute growth by hand: no DIVIDE(current - prior, prior), DATESYTD, TOTALYTD,
  SAMEPERIODLASTYEAR or DATEADD. Use the vs PY or % vs PY measure.
- Never derive a per-case or per-unit value by dividing revenue by Unit Cases. No price measure exists.

## "To date" questions and future periods
There are no cumulative measures, so YTD / QTD / MTD / WTD questions are answered by filtering a base
measure over the right period range. The model contains rows for future periods, so the range must
always be capped at today, or the number over-counts:
- YTD or QTD -> filter 'Period'[Month 445 Code] from the first month of the year or quarter up to and
  including the current month. Never use 'Period'[Year 445 Code] alone; that includes future months.
- MTD or WTD -> filter 'Period'[Day 445 Code] from the first day of the month or week up to today.

## Time — 445 calendar, text columns
All 'Period' columns are TEXT, so date functions fail against them.

Use only these Period columns. Filter and order on the Code column; group and display on the label.

| Grain | Filter and order on | Code format | Display |
|---|---|---|---|
| Day | 'Period'[Day 445 Code] | YYYYMMDD | 'Period'[Day 445] |
| Week | 'Period'[Week 445 Code] | YYYYWWW | 'Period'[Week 445] |
| Month | 'Period'[Month 445 Code] | YYYYMM | 'Period'[Month 445] |
| Quarter | 'Period'[Quarter 445 Code] | YYYYQQ | 'Period'[Quarter 445] |
| Year | 'Period'[Year 445 Code] | YYYY | 'Period'[Year 445] |

- Code values are quoted strings. Write "202606", never 202606.
- Never filter on a label column and never order by one — label text does not sort chronologically.
- Put both the label and its Code column in the grouping, then ORDER BY the Code column ASC. A Code
  column that appears only in ORDER BY and not in the grouping causes an error.
- Do not use 'Period'[Half 445], 'Period'[Half 445 Code] or 'Period'[Month Cal]. For a half-year
  question, answer by quarter or say the half-year level is not available.
- Never use TODAY(), NOW(), DATE(), DATEVALUE(), YEAR(), MONTH(), DAY() or EOMONTH() in a Period
  filter. Resolve the current date first and pass it as a quoted string.
- Never use MAX, MIN, MAXX, MINX, LASTDATE, FIRSTDATE or RANKX over a Period column to find the
  latest period. The model contains rows for future periods, so this returns the wrong anchor.
- "Last N months" means the N completed months before the current one — exclude the in-progress month.

## Query patterns
- Inside SUMMARIZECOLUMNS, write filters as FILTER(ALL('Table'[Column]), 'Table'[Column] = "value").
  A direct boolean filter causes "A single value for column cannot be determined".
- Inside CALCULATE, wrap filters in KEEPFILTERS. Do not repeat a filter already applied in
  SUMMARIZECOLUMNS.
- Never use TOPN, for any top / bottom / highest / lowest question. Use SUMMARIZECOLUMNS with
  ORDER BY [Metric] DESC (ASC for lowest) and return the whole result set.
- Name result columns in business language: "Net Sales Revenue", "Unit Cases" — not "NSR", "UC", "Rev".

## Hierarchies
Product, coarsest to finest: 'Product'[LT1.8 - Industry], [LT1.7 - Segment], [LT1.6 - Category Group],
[LT1.5 - Category], [LT1.4 - Sub-Category], [LT1.3 - Trademark Category], [LT1.2 - Brand Group],
[LT1.1 - Beverage Product]
Channel, coarsest to finest: 'Channel'[LT1.3 - Channel Macro Group], [LT1.2 - Channel Group],
[LT1.1 - Trade Channel], [LT1.0 - Sub Trade Channel]
Geography, coarsest to finest: 'Ship From'[L1.5 - Country], [L1.4 - Field Unit], [L1.3 - Bottler],
[L1.2 - Bottler Zone], [L1.1 - Bottler SubZone]
Customer: 'Ship To'[LT1.2 - Customer], [LT1.1 - Tradename]
Package: 'Package'[LT1.1 - Package], [LT1.2 - Package Type], [LT1.3 - Container],
[LT1.4 - Refillability], [LT1.5 - MS-SS], [LT1.6 - RTD-NRTD]

- Generic "by channel" -> [LT1.3 - Channel Macro Group]. Generic "by product" or "by category" ->
  [LT1.5 - Category]. Use a finer level only when the user names it.
- Trademark Category and Brand Group are different levels — never interchange them. "Coca-Cola TM" is
  a Trademark Category; "Coca-Cola" and "Coca-Cola Zero" are Brand Groups.
- Do not use [LT1.1 - Beverage Product] unless the user asks for a specific product or SKU.
- Short column names such as 'Product'[Category], 'Product'[Brand] and 'Channel'[Channel] do not
  exist. There is no 'Date', 'Sales', 'Customer' or 'Scenario' table.
- Look up real column values in the model before filtering. Do not invent, translate, abbreviate or
  reformat a dimension value.

## Meaning
NSR = Net Sales Revenue = Bottler Revenue = sell-in, not sell-out, retail, scanner data or consumer
demand. Volume = Unit Cases (UC). "vs PY" compares against prior-year actuals.

## Row filtering
Do not exclude rows because a dimension value is "Unassigned", "Unspecified", blank or null. Return
every row the filters match, so a breakdown still adds up to its total.
