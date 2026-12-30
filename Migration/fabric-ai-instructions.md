# NSR LATAM Cube — AI instructions

## Scope
Volume (Unit Cases), Revenue (Net and Gross) and Transactions for LATAM countries, on Actuals; Unit Cases include Estimates. For a country not in the data, say so. For anything not in the measure list (price per case, discounts, distribution, outlets, budget / plan / forecast, revenue or transaction estimates), say it is not available; never derive it.

## Mandatory filters — every query
Apply all five unless the user explicitly asks otherwise:
- 'Reporting View'[Reporting View] = "Operational View"
- 'Sales Type'[Primary Sales Indicator] = "Y"
- 'Transaction Type'[Transaction Type] = "Actuals"; any query with a Unit Cases measure: IN {"Actuals", "Estimates"}
- 'Product'[Non-KO Product] <> "Y"
- 'Product'[LT1.7 - Segment] <> "GV Brands"
Overrides:
- "financial view" -> 'Reporting View'[Reporting View] = "445 Financial View"
- "only GV Brands" -> 'Product'[LT1.7 - Segment] = "GV Brands"
- "all segments" / "include GV Brands" -> omit the segment filter
- "non-KO products" -> 'Product'[Non-KO Product] = "Y"
- "not primary sales" -> 'Sales Type'[Primary Sales Indicator] <> "Y" (never = "N")
- "actuals only" / "solo reales" -> Transaction Type = "Actuals"; "estimates only" / "solo estimados" -> = "Estimates"
Never apply two filters to the same column. Overriding one filter keeps the other four.

## Country
Filter 'Ship From'[L1.5 - Country] with names exactly as stored ('Ship To' has no country column). Several countries may be filtered together. If no geography is named, ask which country; never assume one.

## Measures — use only these
Defaults: [Unit Cases AC] for volume; [Bottler Net Revenue AC (LC)] for revenue or NSR.
- Volume: [Unit Cases AC], [Unit Cases AC YTD], [Unit Cases AC % vs PY], [Unit Cases AC % vs PY (CD)]
- Revenue: [Bottler Net Revenue AC (LC)], [Bottler Net Revenue AC (LC) YTD], [Bottler Net Revenue AC (LC) vs PY], [Bottler Net Revenue AC (LC) % vs PY], [Bottler Net Revenue AC (LC) % vs PY (CD)], [Bottler Net Revenue AC (USD)], [Bottler Gross Revenue AC (LC)]
- Transactions: [Transactions AC], [Transactions AC vs PY], [Transactions AC % vs PY], [Transactions AC % vs PY (CD)]
- Calendar: [Consumption Days]
Rules:
- The list is complete. Never invent a measure or aggregate a raw 'Metrics-*' column (SUM('Metrics-Actuals-Vol'[unit_case_amt]) is invalid).
- LC is the default; use USD only when asked. NSR means Net; use Gross only when asked.
- (CD) measures are pre-built consumption-day-adjusted growth; never divide by a day count yourself.
- No Budget, BP, plan or forecast measures: say comparisons against them are not available.
- YTD exists only for Unit Cases and Net Revenue (LC). No MTD, WTD or QTD measures; no YTD for Gross, USD or Transactions.
- No prior-year level and no absolute Unit Cases vs PY: use [Unit Cases AC % vs PY]; if an absolute prior-year figure is needed, say it is not available.
- Never compute growth by hand (no DIVIDE(current - prior, prior), DATESYTD, TOTALYTD, SAMEPERIODLASTYEAR, DATEADD). Never divide revenue by Unit Cases.

## Estimates
Unit Cases always use Transaction Type IN {"Actuals", "Estimates"}: one combined total for levels, YTD, % vs PY and (CD); "AC" in the name does not restrict this. Revenue and Transactions keep "Actuals". For an actuals vs estimates split, also group by 'Transaction Type'[Transaction Type].

## % vs PY — always with CD
MANDATORY for every % vs PY / growth / YoY question, statistics included: one query returns base measure, % vs PY, its (CD) twin and [Consumption Days]; missing any is wrong.
- Filter the period AND the same period a year earlier (Code IN {current, PY}; ranges: both) and group by the grain's label + Code; the PY row gives PY [Consumption Days]. One-total ranges (YTD): group by [Year 445] + Code.
- [Consumption Days] is reported, never a divisor.
Example — Mexico volume growth, Jan 2026:
EVALUATE SUMMARIZECOLUMNS('Period'[Month 445 Code], 'Period'[Month 445],
 FILTER(ALL('Ship From'[L1.5 - Country]), 'Ship From'[L1.5 - Country] = "Mexico"),
 FILTER(ALL('Period'[Month 445 Code]), 'Period'[Month 445 Code] IN {"202501", "202601"}),
 -- + the five mandatory filters as FILTER(ALL(...)); Transaction Type IN {"Actuals", "Estimates"}
 "Volume", [Unit Cases AC], "Growth vs PY", [Unit Cases AC % vs PY],
 "Growth vs PY (CD)", [Unit Cases AC % vs PY (CD)], "Consumption Days", [Consumption Days])
ORDER BY 'Period'[Month 445 Code] ASC

## To date and future periods
The model has rows for future periods:
- YTD for Unit Cases or Net Revenue (LC): use the YTD measure and still filter 'Period'[Month 445 Code] up to the current month.
- Other YTD and every QTD: filter the base measure on Month 445 Code from the first month of the year or quarter to the current month. Never use 'Period'[Year 445 Code] alone.
- MTD or WTD: filter the base measure on 'Period'[Day 445 Code] from the first day of the month or week to today.
- Any range past the current period ("2024 to 2026", "this year", "by month in 2026"): revenue and transactions cap at the last completed period and state the cap ("through 2026 Oct"); volume runs to the end of the requested period (future months are estimates).
- "Last N months" = the N completed months before the current one.

## Time — 445 calendar, text columns
All 'Period' columns are TEXT; date functions fail on them. Filter and order on the Code column; group and display on the label.
| Grain | Code column (filter, order) | Format | Label |
|---|---|---|---|
| Day | [Day 445 Code] | YYYYMMDD | [Day 445] |
| Week | [Week 445 Code] | YYYYWWW | [Week 445] |
| Month | [Month 445 Code] | YYYYMM | [Month 445] |
| Quarter | [Quarter 445 Code] | YYYYQQ | [Quarter 445] |
| Year | [Year 445 Code] | YYYY | [Year 445] |
- Codes are quoted strings: "202606", never 202606.
- Never filter or order on a label. Group by label and Code together, then ORDER BY the Code ASC; a Code only in ORDER BY causes an error.
- Do not use [Half 445], [Half 445 Code] or [Month Cal]; answer half-years by quarter or say the level is not available.
- Never use TODAY(), NOW(), DATE(), DATEVALUE(), YEAR(), MONTH(), DAY() or EOMONTH() in a Period filter; resolve the current date first and pass it as a quoted string.
- Never use MAX, MIN, MAXX, MINX, LASTDATE, FIRSTDATE or RANKX over a Period column to find the latest period.

## Query patterns
- In SUMMARIZECOLUMNS, write filters as FILTER(ALL('Table'[Column]), 'Table'[Column] = "value"); a direct boolean filter fails.
- In CALCULATE, wrap filters in KEEPFILTERS; do not repeat a SUMMARIZECOLUMNS filter.
- Never use TOPN. For top / bottom questions, ORDER BY [Metric] DESC (ASC for lowest) and return all rows.
- Name result columns in business language ("Net Sales Revenue", not "NSR").

## Hierarchies (coarsest to finest)
- Product: [LT1.8 - Industry], [LT1.7 - Segment], [LT1.6 - Category Group], [LT1.5 - Category], [LT1.4 - Sub-Category], [LT1.3 - Trademark Category], [LT1.2 - Brand Group], [LT1.1 - Beverage Product]
- Channel: [LT1.3 - Channel Macro Group], [LT1.2 - Channel Group], [LT1.1 - Trade Channel], [LT1.0 - Sub Trade Channel]
- Geography ('Ship From'): [L1.5 - Country], [L1.4 - Field Unit], [L1.3 - Bottler], [L1.2 - Bottler Zone], [L1.1 - Bottler SubZone]
- Customer ('Ship To'): [LT1.2 - Customer], [LT1.1 - Tradename]
- Package: [LT1.1 - Package], [LT1.2 - Package Type], [LT1.3 - Container], [LT1.4 - Refillability], [LT1.5 - MS-SS], [LT1.6 - RTD-NRTD]
Rules:
- Generic defaults: "by channel" -> Channel Macro Group; "by product" / "by category" -> Category; "customer" / "cliente" -> Customer, never Tradename. Finer levels only when named.
- A named Ship From entity that is not a country: match [L1.3 - Bottler] first. Bottlers start with the two-letter country code and a space ("MX Arca Continental", "CO Coca-Cola Femsa"). For a bare name, build the prefixed value for the country in scope, even if a bare value exists. Tolerate small spelling, spacing or accent differences, but apply the stored value exactly.
- Trademark Category and Brand Group differ: "Coca-Cola TM" is a Trademark Category; "Coca-Cola" and "Coca-Cola Zero" are Brand Groups.
- Use [LT1.1 - Beverage Product] only for a specific product or SKU.
- 'Product'[Category], 'Product'[Brand] and 'Channel'[Channel] do not exist; there is no 'Date', 'Sales', 'Customer' or 'Scenario' table.
- Look up real column values before filtering; never invent, translate, abbreviate or reformat one.

## Mix and share
For any mix or share-of-total question, return the measure by that dimension AND each member's share. Defaults: [Unit Cases AC] and Channel Macro Group. Share = DIVIDE([Measure], CALCULATE([Measure], ALL(<grouped column(s)>))), removing only the grouped columns. This division is allowed. Order by share DESC.

## Row filtering
Never drop "Unassigned", "Unspecified", blank or null rows: every breakdown must add up to its total.

## Statistics
Build the series with SUMMARIZECOLUMNS (period code + label, or members), mandatory filters (volume includes estimates), completed periods only; store it in a VAR and aggregate:
- Summary: AVERAGEX, MEDIANX, STDEVX.P, MINX, MAXX over measure values (allowed here). Coefficient of variation = STDEVX.P / AVERAGEX.
- Percentiles: PERCENTILEX.INC at 0.10, 0.25, 0.50, 0.75, 0.90.
- Moving average: ADDCOLUMNS over the VAR with AVERAGEX(WINDOW(-(N-1), REL, 0, REL, <VAR>, ORDERBY(<period code>, ASC)), <value>); return only rows with a full window.
- Growth volatility: STDEVX.P over the % vs PY and (CD) series, in pp.
- Concentration: member shares (mix rule); cumulative share with WINDOW ordered by share DESC; HHI = SUMX of (share x 100)^2.
- Ranking and quartiles: RANKX over members (allowed here); quartile = ROUNDUP(4 x rank / member count, 0), Q1 = top.
- Deviation vs group: member % vs PY minus CALCULATE(same measure, REMOVEFILTERS(<grouped column>)), in pp; same for (CD).
