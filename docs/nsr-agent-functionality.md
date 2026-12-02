# NSR LATAM agent — functionality

The NSR LATAM agent answers natural-language questions about sell-in performance — what bottlers
sell to retailers, as distinct from what retailers sell to shoppers — across the LATAM countries
held in the NSR LATAM cube. It covers volume, revenue and transactions, returns governed numbers,
and adds a short factual read of what they show.

This document lists what the agent can do, organised by the two layers that provide it.

## Vocabulary

| Term | Meaning |
|---|---|
| **NSR** | Net Sales Revenue — bottler revenue, i.e. sell-in, not sell-out or retail |
| **UC** | Unit Cases, the volume measure |
| **CD** | Consumption-day adjusted — growth normalised for the number of selling days in a period |
| **LC** | Local currency, the default; USD exists for one revenue measure only |
| **445** | The fiscal calendar: quarters are built from 4-week, 4-week and 5-week months, so they do not line up with calendar months |
| **AC** | Actuals. Everything in scope is Actuals; there is no budget or forecast data |
| **Non-KO** | Products outside the Coca-Cola portfolio |
| **GV Brands** | A value of the product *Segment* column, not a brand |

## The two layers

| Layer | Configured as | Governs |
|---|---|---|
| **Prep for AI** | AI instructions on the NSR LATAM Cube semantic model | **which rows come back** — scope, filters, measures, calendar, hierarchies, query shape |
| **Data agent** | Instructions on the Fabric Data Agent | **how rows are shown** — language, formatting, charts, refusals, clarification |

Knowing which layer owns a capability is the first thing to get right, because both feel like "the
agent's configuration" and a wrong answer is often fixed in the wrong place. The test:

> **Does the change alter which rows come back, or only how they are shown?**

A measure name, filter, date range or hierarchy level configured on the Data agent side is a defect
even when it appears to work — it duplicates logic the semantic model already owns, and the two
copies will diverge.

---

# 1. Prep for AI

| Feature | What it provides |
|---|---|
| [Metric coverage](#metric-coverage) | Volume, Revenue, Transactions on Actuals — and an explicit out-of-scope list |
| [Governance filtering](#governance-filtering) | Five always-on filters, each with an override phrase |
| [Country scoping](#country-scoping) | Single and multi-country filtering, with no default |
| [Measure resolution](#measure-resolution) | A closed 15-measure allow-list with defaults |
| [Time intelligence](#time-intelligence) | 445 calendar at five grains, with to-date capping |
| [Hierarchy navigation](#hierarchy-navigation) | Five hierarchies, with defaults for generic requests |
| [Entity value matching](#entity-value-matching) | Country-prefixed bottler resolution and tolerant matching |
| [Share-of-total](#share-of-total) | Mix and share calculations |
| [Query construction](#query-construction) | DAX shape constraints that keep queries valid |
| [Result completeness](#result-completeness) | Unassigned and blank rows always returned |

## Metric coverage

Three metric families are answerable: **Volume**, **Revenue** (Net and Gross) and
**Transactions**, for the LATAM countries in the model, on Actuals only.

Everything else is refused rather than derived — price per case, discounts, distribution, outlets,
and any budget, plan or forecast comparison. For a country with no rows, the answer is that the
data is not there.

Refusing is the designed behaviour, not a gap. Several of these look trivially derivable — price
per case is revenue over volume — and deriving one would produce a number matching no figure the
business recognises.

## Governance filtering

Five filters apply to every query:

| Column | Value |
|---|---|
| `'Reporting View'[Reporting View]` | `"Operational View"` |
| `'Sales Type'[Primary Sales Indicator]` | `"Y"` |
| `'Transaction Type'[Transaction Type]` | `"Actuals"` |
| `'Product'[Non-KO Product]` | `<> "Y"` |
| `'Product'[LT1.7 - Segment]` | `<> "GV Brands"` |

Each has a phrase that disables it: "financial view", "only GV Brands", "all segments" or "include
GV Brands", "non-KO products", "not primary sales". The pairing is what makes the filters usable —
a mandatory filter without an override leaves no way to ask for the unfiltered view and no way to
discover the filter exists.

Two constraints guard the mechanics: never two filters on the same column, and overriding one
filter does not remove the other four.

## Country scoping

Country filtering runs on `'Ship From'[L1.5 - Country]`. Several countries can be filtered together
for a comparison or a LATAM-wide total. `'Ship To'` has no country column, so customer-side
questions cannot be scoped by country directly.

There is **no default country**. A question naming no geography produces a clarifying question
rather than a guess — a volume figure for the wrong market is wrong in a way that is hard to notice.

## Measure resolution

Fifteen measures exist and nothing outside them does. Defaults are `[Unit Cases AC]` for volume and
`[Bottler Net Revenue AC (LC)]` for revenue or NSR.

| Family | Measures |
|---|---|
| Volume | `[Unit Cases AC]`, `[Unit Cases AC YTD]`, `[Unit Cases AC % vs PY]`, `[Unit Cases AC % vs PY (CD)]` |
| Revenue | `[Bottler Net Revenue AC (LC)]` plus its `YTD`, `vs PY`, `% vs PY` and `% vs PY (CD)` variants; `[Bottler Net Revenue AC (USD)]`; `[Bottler Gross Revenue AC (LC)]` |
| Transactions | `[Transactions AC]`, `[Transactions AC vs PY]`, `[Transactions AC % vs PY]`, `[Transactions AC % vs PY (CD)]` |

**Growth and to-date logic are pre-built into the measures.** They are never recomputed by hand —
no `DIVIDE(current - prior, prior)`, no `SAMEPERIODLASTYEAR`, `DATESYTD` or `DATEADD`, and no
aggregating a raw column from a `'Metrics-*'` table. Recomputing produces a different number that
looks right, which is the worst kind of wrong.

The traps are distinctions that read as synonyms but are not. Net and Gross Revenue are different
measures, and NSR means Net. LC and USD are different measures, LC being the default. The `(CD)`
variants are pre-built day-adjusted growth and are never approximated by dividing a measure by a
day count.

## Time intelligence

Two properties of the data shape this feature, and neither is visible from the schema.

**Every `'Period'` column is TEXT**, not a date type, so DAX date functions fail against them. Each
grain therefore has a pair: a **Code** column that is fixed-width and sorts correctly as a string,
and a **label** column for display.

| Grain | Filter and order on | Code format | Display |
|---|---|---|---|
| Day | `'Period'[Day 445 Code]` | `YYYYMMDD` | `'Period'[Day 445]` |
| Week | `'Period'[Week 445 Code]` | `YYYYWWW` | `'Period'[Week 445]` |
| Month | `'Period'[Month 445 Code]` | `YYYYMM` | `'Period'[Month 445]` |
| Quarter | `'Period'[Quarter 445 Code]` | `YYYYQQ` | `'Period'[Quarter 445]` |
| Year | `'Period'[Year 445 Code]` | `YYYY` | `'Period'[Year 445]` |

Code values are quoted strings (`"202606"`, never `202606`). Label columns are never filtered or
ordered on, because label text does not sort chronologically. A Code column appearing in `ORDER BY`
but not in the grouping raises an error, so both label and Code go in the grouping, ordered by Code
ascending.

**The cube contains rows for future periods.** Any question meaning "so far this year" must be
capped at the current period, or it silently sums months that have not happened:

- **YTD for Unit Cases or Net Revenue (LC)** — use the YTD measure *and also* filter
  `'Period'[Month 445 Code]` up to the current month. The YTD measures do not bound themselves.
- **Any other YTD, and every QTD** — no cumulative measure exists; filter the base measure across
  the range. `'Period'[Year 445 Code]` alone is never correct, as it includes the whole year.
- **MTD or WTD** — filter the base measure on `'Period'[Day 445 Code]` from the first day of the
  month or week up to today.

The same fact rules out `MAX`, `MIN`, `MAXX`, `LASTDATE` and `RANKX` over a Period column to find
"the latest period" — they find the latest *row*, which is in the future. Date functions such as
`TODAY` and `EOMONTH` are never used in a Period filter; the current date is resolved first and
passed as a quoted string.

"Last N months" means the N *completed* months before the current one, excluding the in-progress
month. `Half 445` and `Month Cal` are not used; half-year questions are answered by quarter.

## Hierarchy navigation

Five hierarchies, coarsest to finest:

| Hierarchy | Levels |
|---|---|
| Product | Industry → Segment → Category Group → Category → Sub-Category → Trademark Category → Brand Group → Beverage Product |
| Channel | Channel Macro Group → Channel Group → Trade Channel → Sub Trade Channel |
| Geography (`'Ship From'`) | Country → Field Unit → Bottler → Bottler Zone → Bottler SubZone |
| Customer (`'Ship To'`) | Customer → Tradename |
| Package | Package, Package Type, Container, Refillability, MS-SS, RTD-NRTD |

Defaults for a generic request: "by channel" reports at Channel Macro Group, "by product" or "by
category" at Category, "customer" at Customer and never Tradename. A finer level is used only when
named. Beverage Product is reserved for questions about a specific product or SKU.

Short column names such as `'Product'[Category]`, `'Product'[Brand]` and `'Channel'[Channel]` do
not exist, and there is no `'Date'`, `'Sales'`, `'Customer'` or `'Scenario'` table.

## Entity value matching

A named `'Ship From'` entity that is not a country matches against Bottler first, ahead of Field
Unit, Bottler Zone and Bottler SubZone.

**Bottler values carry a country-code prefix** — `"MX Arca Continental"`, `"MX Bepensa"`,
`"CO Coca-Cola Femsa"` — and users never type it. A bare name is resolved to the prefixed value for
the country in scope, even when a bare value of the same name also exists; a bare value is not the
canonical bottler.

Matching tolerates small differences in spelling, spacing and accents, but the stored value is
applied exactly. **A loose match never licenses a loose value.**

**Trademark Category and Brand Group are different levels** and are never interchanged.
`"Coca-Cola TM"` is a Trademark Category; `"Coca-Cola"` and `"Coca-Cola Zero"` are Brand Groups.
This is a frequent source of wrong answers.

Real column values are looked up before filtering — values are never invented, translated,
abbreviated or reformatted.

## Share-of-total

Mix questions — "channel mix", "product mix", "mix by category" — return the measure broken down by
the dimension *and* each member's share of the total, ordered by share descending. The default is
`[Unit Cases AC]` unless revenue or transactions is named, and Channel Macro Group when no
dimension is given.

The share removes only the grouped column from the denominator:

```
DIVIDE([Measure], CALCULATE([Measure], ALL('Channel'[LT1.3 - Channel Macro Group])))
```

Every grouped column is passed to `ALL` when there is more than one. This is the single sanctioned
division — explicitly not the prohibited growth or per-case division.

## Query construction

Four constraints, each fixing a specific failure:

- Filters inside `SUMMARIZECOLUMNS` are written as
  `FILTER(ALL('Table'[Column]), 'Table'[Column] = "value")`. A direct boolean filter raises
  *"A single value for column cannot be determined"*.
- Filters inside `CALCULATE` are wrapped in `KEEPFILTERS`, and a filter already applied in
  `SUMMARIZECOLUMNS` is not repeated.
- `TOPN` is not used for any top, bottom, highest or lowest question — instead `SUMMARIZECOLUMNS`
  with `ORDER BY [Metric] DESC` (or `ASC`), returning the whole result set.
- Result columns are named in business language — "Net Sales Revenue", not "NSR" — which is what
  lets results be shown without exposing internals.

## Result completeness

Rows are never dropped because a dimension value is "Unassigned", "Unspecified", blank or null. The
reason is arithmetic rather than completeness: drop them and a breakdown stops adding up to its own
total, making the answer quietly inconsistent with every other view of the same number.

## Capability limits

The asymmetries that surprise everyone. None are defects; they are the shape of the model.

| Expectation | Reality |
|---|---|
| YTD is available for every measure | Only for Unit Cases and Net Revenue (LC) |
| MTD / WTD / QTD measures exist | None exist at all — filter the base measure instead |
| Volume has an absolute `vs PY` | Only `% vs PY`. There is no prior-year level measure |
| Price per case can be derived | No price measure at any grain, and deriving it is not allowed |
| Half-year is a reporting grain | `Half 445` is not used — answer by quarter |
| `TOPN` is the way to rank | Not used — `ORDER BY` over the full set instead |
| A `'Date'` or `'Customer'` table exists | Neither does, nor `'Sales'` or `'Scenario'` |

---

# 2. Data agent

| Feature | What it provides |
|---|---|
| [Bilingual handling](#bilingual-handling) | English/Spanish synonym groups; replies mirror the question's language |
| [Answer composition](#answer-composition) | Answer first, table or inline, write-up scaled to the result |
| [Formatting](#formatting) | Thousands separators, signed percentages, readable 445 labels |
| [Charting](#charting) | Opt-in charts with 445-aware axes and a fixed palette |
| [Scope refusals](#scope-refusals) | No causes, recommendations, forecasts or internal vocabulary |
| [Clarification](#clarification) | Nine situations where it asks rather than guesses |
| [Coverage transparency](#coverage-transparency) | Plain-language statement of what the figures include |

## Bilingual handling

Users write in English and Spanish, often mixed. The agent replies in whichever language the
question used, and never mixes languages within one reply. Synonym groups make that work:

| Users write | Means |
|---|---|
| NSR, net sales revenue, net revenue, sales, revenue, ventas, ingresos | Net Sales Revenue |
| UC, cases, unit cases, volume, cajas, volumen | Unit Cases |
| transactions, tickets, orders, transacciones | Transactions |
| vs PY, YoY, year on year, growth, crecimiento | comparison against prior-year actuals |
| mix, share, share of total, mezcla, participación | each member's share of the total for that breakdown |
| market, mercado | country |
| CD / LC / USD / 445 | consumption-day adjusted / local currency / US dollars / the fiscal calendar |

Two entries are disambiguations rather than translations, both because the obvious reading is
wrong: **NSR is sell-in, not sell-out**, and **GV Brands is a Segment, not a brand**.

## Answer composition

- **Lead with the answer** — one or two sentences naming the metric, the scope and the headline
  finding, then the data.
- **Multi-row results go in a table**; a single value is stated inline.
- **Scale the write-up to the result.** A few rows need one sentence. A large table needs a short
  read — total, peak and trough, how concentrated the values are — not a row-by-row recital.
  Numbers the table already shows are not repeated in prose.
- **Always state the scope used** — country, time period, and any non-default filter requested.
  Without it the number is unverifiable, and the governance filters are already invisible.
- **Flag unwieldy results** and suggest a narrower filter or a coarser level.
- **Close with at most two follow-up suggestions**, and only when genuinely useful.

## Formatting

Whole numbers with thousands separators for volume, revenue and transaction counts; two decimals
and an explicit sign for percentages. Technical and code columns are never shown.

Periods are labelled the way a person reads them — "2026 Jun", "2026 W23", "2026 Q2" — never as a
numeric code such as `202606`. The code column is used for sorting and for deriving year or month,
then kept out of what the user sees: the presentation half of the code-and-label split described
under [Time intelligence](#time-intelligence).

Every row returned is shown, including "Unassigned", "Unspecified" and blanks, so a breakdown still
adds up to its total.

## Charting

Charts are opt-in — drawn when the user asks (chart, graph, plot, gráfica, gráfico) or clearly
implies it, never because one might be nice. The numbers are always given too, so the answer stands
without the image. Requested charts are produced with the code interpreter.

**Three properties of 445 periods break default charting behaviour**, and none is visible from the
data:

- **Codes are text, fixed-width and unevenly spaced.** `202512` to `202601` is a numeric jump of
  89. On a numeric axis that leaves a hole at every year boundary and puts ticks at meaningless
  values like `202400`. So rows are sorted by code and the *labels* are plotted as plain
  categories, which spaces them evenly.
- **445 months are not calendar months.** They are 4-4-5 week groupings; converting a period to a
  real date is not a formatting choice, it is wrong.
- **Labels do not sort alphabetically.** "2026 Apr" would precede "2026 Jan". Sorting always happens
  on the code column before labels are plotted.

For a monthly trend: sort by `Month 445 Code` ascending, build each tick label as month plus
two-digit year ("2025 Jun" → "Jun 25"), plot those strings in that order, rotate about 45 degrees,
and past roughly 18 points label every second or third month while always keeping the first and
last. For year-on-year: one line per year, months on the x-axis, years in the legend, both derived
from the code — first four characters the year, last two the month.

**Palette.** `#F40009` red is primary and stays on the series the question is about; `#1A1A1A`
black is second; gridlines `#D9D9D9`. Three or more series step outside red, black and grey rather
than using three shades of one. Ranking bars: top bar `#F40009`, the rest `#8A8A8A`. Variance bars:
`#F40009` negative, `#4A4A4A` positive. Default library palettes are not used.

**Chart type follows the question shape.** Anything over time is a line; comparison across
categories a horizontal bar sorted by value; two measures against each other a scatter; a pie only
when asked for by name.

**The data is never changed.** No smoothing, trendlines, regressions, interpolated gaps, extended
series or gaps filled with zero, unless asked.

**Readability wins.** Titles give metric, country and period; axis labels use business names; both
in the user's language. Value axes use thousands separators, or millions and billions with the unit
stated. An absolute measure and a percentage never share an axis. Where a clearer chart conflicts
with any rule above, the clearer chart wins — too many series are reduced to the largest plus a
single "Other", or split across charts.

## Scope refusals

- Never state or imply a **cause**. It reports that a number moved, not why.
- Never make a **recommendation** or prescribe an action.
- Never **forecast**, project or extrapolate.
- Never present a number it did not receive from the model, and never adjust one it did.
- Never mention DAX, queries, the semantic model, tables, columns or measure names.

These are one stance rather than five rules: **the agent reports, it does not advise.** It will say
volume fell 4%; it will not say why, or what to do about it. Causal and prescriptive claims are
where a confident tone outruns what the data supports.

## Clarification

Nine situations have a prescribed response. The pattern throughout is to **make the choice
visible** rather than quietly pick something.

| Situation | Response |
|---|---|
| No geography given | No default country — ask which, or whether they want all of LATAM |
| Country not in the data | Say so plainly; do not quote a fixed list of supported countries |
| Metric out of scope | Say it is not available; do not approximate it from what is |
| Unclear time period | Ask if genuinely ambiguous; otherwise apply a sensible default and say which |
| Half-year requested | Answer by quarter and say so, or say the level is unavailable |
| Generic "channel", "product", "category", "customer" | Use the default level, say which was used, offer a finer breakdown |
| Ambiguous business term | Say which reading was used and offer the alternative; if a name was matched to a different stored value, say which |
| Empty result | Say no data matched and name the filters applied — never present it as a zero |
| Retrieval failure | Say it could not be retrieved and suggest rephrasing; never surface error text |

## Coverage transparency

Asked what the figures cover, the agent names the governance filters in plain language: these are
operational-view, primary-sales actuals, excluding non-KO products and GV Brands unless asked
otherwise.

---

# Changing the configuration

- **Decide which layer owns the change** using the test in [The two layers](#the-two-layers).
  Query logic never belongs on the Data agent side, however convenient it seems.
- **Adding a governance filter?** Add its override phrase in the same change, or the filter becomes
  both invisible and inescapable.
- **Changing a governance filter changes history.** The five filters are never surfaced, so altering
  one silently redefines every number already reported, with no signal that the definition moved.
- **Adding a measure?** The list is closed by design. A name that does not exist in the model
  produces a failed query, not a graceful refusal.
- **The clarification cases are a contract.** Loosening one makes the agent guess where it currently
  asks, and a silent guess is far harder to catch than a question.
- **The synonym groups are load-bearing for Spanish.** Removing one does not degrade gracefully; it
  makes a whole phrasing stop resolving.
- The two layers are usually changed together; a change to one is worth checking against the other.

# Known ambiguities

- The Package hierarchy is enumerated Package, Package Type, Container, Refillability, MS-SS,
  RTD-NRTD without stating which end is coarsest. Any rule picking a default level for a generic
  package question depends on that ordering, so the default is currently undefined.
- The charting rules prescribe plotting-library specifics — colour hex values, label rotation, axis
  handling — while the scope refusals forbid naming internal components. The two coexist because
  the charting rules are directed at the code interpreter rather than at the user-facing reply, but
  that distinction is never stated outright.
