# Nexus 2.0 LATAM — Capability Catalog

**Pre-migration baseline.** This document is the authoritative inventory of everything the current
NSR LATAM agent system can do, extracted directly from the 11 agent prompt files rather than from
the surrounding documentation (parts of which are stale — see Appendix C).

Its purpose is to let the new architecture be designed around **capabilities** instead of around
today's agent boundaries. Every capability is listed exactly once, in the domain it belongs to,
with a pointer back to the agent that currently owns it.

---

## How to read this document

**ID scheme.** Every capability has a stable ID of the form `CAP-<DOMAIN>-<n>`. Use these IDs to
track migration coverage — a capability without a corresponding item in the new architecture is a
regression.

**Owner codes.** The agent(s) that currently implement the capability:

| Code | Agent | Prompt file |
| --- | --- | --- |
| `IC` | Intent Clarifier | `intent_clarifier.md` |
| `ODEV` | Ontology DAX Developer | `ontology_dax_developer.md` |
| `OVAL` | Ontology DAX Validator | `ontology_dax_validator.md` |
| `OEXE` | Ontology DAX Executor | `ontology_dax_executor.md` |
| `OSUM` | Ontology DAX Result Summarizer | `ontology_dax_result_summarizer.md` |
| `NDEV` | NSR DAX Developer | `dax_query_developer.md` |
| `NVAL` | NSR DAX Validator | `dax_validator.md` |
| `NEXE` | NSR DAX Executor | `dax_executor.md` |
| `NSUM` | NSR DAX Result Summarizer | `dax_result_summarizer.md` |
| `VIZ` | Visualization Agent | `visualization_agent.md` |
| `SUM` | Final Summarizer | `summarizer.md` |
| `ORCH` | External orchestration runtime (not in this repo) | — |

**Negative capabilities are first-class.** Roughly half the entries below are prohibitions
("never invent a measure", "never parse a 445 label as a date"). These are **not** stylistic
preferences — they are the anti-hallucination engineering that makes the system trustworthy, and
each one exists because the unguarded behavior produced a wrong answer. Dropping a ban during
migration silently reintroduces its bug. Prohibitions are marked **[BAN]**.

**Source pointers** are given as `file.md §section`. Where a rule has no section number in the
source, the nearest heading is named.

**Two prompt files carry no capabilities.** `prompts/nsr_system/system_prompt.md` and
`prompts/shared/business_rules.md` are unfilled stubs (the former reads literally "Pendiente de
definir." followed by five empty headings; the latter is a Spanish placeholder with five example
bullets). Nothing in either is referenced by any agent. There is nothing to migrate from them, but
note that `docs/prompt-governance.md` intends `business_rules.md` to be the canonical home for
shared rules — a convention the current system does not follow (Appendix C).

---

## 0. System overview

### 0.1 Agent roster

Eleven live agents, organized as an outer conversation plus two Society-of-Mind (SoM) inner teams.
From the outer team's perspective each inner team is a single member; internally each runs a
four-agent pipeline.

```
OUTER TEAM (main conversation)
├── Intent Clarifier ................. entry point, semantic governance, routing
├── Ontology team (SoM) .............. semantic resolution
│   ├── Ontology DAX Developer
│   ├── Ontology DAX Validator
│   ├── Ontology DAX Executor
│   └── Ontology DAX Result Summarizer
├── NSR team (SoM) ................... analytical retrieval
│   ├── NSR DAX Developer
│   ├── NSR DAX Validator
│   ├── NSR DAX Executor
│   └── NSR DAX Result Summarizer
├── Visualization Agent .............. Plotly rendering
└── Final Summarizer ................. user-facing narrative
```

### 0.2 Actual runtime topology

The **prompt-level contract** — which is what the agents actually implement — is:

```
User
  → Intent Clarifier
      ├─ "Dear User," ──────────────────────► STOP (clarification, orchestration ends)
      ├─ "LATAM_NSR_Ontology"  + JSON ─────► Ontology team ──► back to Intent Clarifier
      └─ "NSR_LATAM_Cube_UAT"  + JSON ─────► NSR team
                                               └─ NSR Result Summarizer emits the gate
                                                  sentence ──► Visualization Agent
  → Final Summarizer
  → User
```

The Ontology hop is **skipped** when every content-bearing term in the question already belongs to
the governed vocabulary. The Visualization Agent is reached only via the NSR Result Summarizer's
gate sentence after successful, non-empty execution — never directly from the Intent Clarifier, and
never from an ontology or clarification response.

Note that `docs/context-flow.md` draws Visualization as a parallel branch off the Intent Clarifier.
That diagram contradicts the prompts. See Appendix C.

### 0.3 What lives outside this repository

This repo holds the **contracts**, not the **engine**. The following are all external and must be
rediscovered or re-specified during migration:

- **The orchestration runtime.** Two load-bearing clues identify it as Microsoft AutoGen AgentChat:
  `intent_clarifier.md` line 1844 names `SelectorGroupChatManager` (AutoGen's `SelectorGroupChat`),
  and `docs/context-flow.md` uses *Society-of-Mind* throughout (AutoGen's `SocietyOfMindAgent`).
- **Model selection.** No model, temperature, or token limit is named anywhere in the repo.
- **Tool bindings.** The two Executors reference only "your execution tool"; the actual
  Power BI / XMLA DAX-execution tool is bound externally.
- **Retry behavior.** The prompts define the `APPROVED` / `REQUIRES_CHANGES` tokens the orchestrator
  routes on, but whether a rejection loops back to the Developer or terminates the cycle is
  unspecified (`docs/context-flow.md` lines 236-239 admits this explicitly).
- **Context-window enforcement.** The 25 / 5 / 5 message limits are a design contract documented in
  `docs/context-flow.md` and not configured in code here.
- **The two semantic models.** `NSR LATAM Cube UAT` (the fact cube) and `'agent_nsr metrics'` (the
  ontology, stored as a Power BI table and queried with DAX like any other table).

---

## 1. Orchestration & Control Flow

The system's control flow is **string-based**, not function-call-based: the orchestrator's selector
reads the first line of an agent's message to decide the next hop. This is the single most
architecturally significant fact in the current design, and the most likely thing to change.

### CAP-ORCH-1 — Routing-prefix control primitive
**Owner:** `IC` · **Source:** `intent_clarifier.md` §1, §22, §23

The Intent Clarifier's response begins with one of exactly four literal routing prefixes, which the
orchestrator matches to select the next agent:

| Prefix | Routes to | Payload |
| --- | --- | --- |
| `LATAM_NSR_Ontology` | Ontology team | JSON ontology intent (§22.1) |
| `NSR_LATAM_Cube_UAT` | NSR team | JSON cube retrieval intent (§22.2) |
| `Summarizer` | Final Summarizer | — (§22.4) |
| `Dear User,` | terminates the cycle | natural-language question (§22.5) |

### CAP-ORCH-2 — Prefix priority over payload
**Owner:** `IC` · **Source:** `intent_clarifier.md` §23

"The FIRST line determines Nexus orchestration behavior. The routing prefix has higher priority than
JSON content." A well-formed payload behind the wrong prefix routes to the wrong agent.

### CAP-ORCH-3 — One intent per response
**Owner:** `IC` · **Source:** `intent_clarifier.md` §2

Never produce multiple intent statements in one response. The canonical cycle is
`User → IC → LATAM_NSR_Ontology → IC → NSR_LATAM_Cube_UAT → NSR DAX Summarizer → VisualizationAgent`.

### CAP-ORCH-4 — **[BAN]** Forbidden output patterns
**Owner:** `IC` · **Source:** `intent_clarifier.md` §24

Never: return JSON without a routing prefix; return ontology + cube intents together; return
visualization before retrieval; return Summarizer before retrieval; skip ontology when semantic
governance is required.

### CAP-ORCH-5 — Society-of-Mind boundary
**Owner:** `ORCH` · **Source:** `docs/context-flow.md` §Teams, §Context rules 2

An inner team's internal conversation is **never** exposed to the outer team. Only the team's final
response crosses back into the main conversation. Neither the Intent Clarifier nor the Final
Summarizer can see inner-team messages.

### CAP-ORCH-6 — Context windows
**Owner:** `ORCH` · **Source:** `docs/context-flow.md` §Context-window summary

| Layer | Window |
| --- | --- |
| Intent Clarifier (outer) | last **25** messages — user messages + outer-team responses combined |
| Inner agents (both teams) | last **5** messages within their own inner team |
| Final Summarizer | last **5** outer-team messages, total |
| Visualization Agent | outer-team context |

Measured in **questions** rather than messages, the 25-message window is far smaller than it
looks. Because the Intent Clarifier emits three routing prefixes per question (CAP-ORCH-1,
CAP-ORCH-3), a full governed question costs **8** outer messages, so the window holds only
**~3 questions** — 5 on the ontology-skip path with no chart. A consequence worth carrying
into migration: on the canonical path the Final Summarizer's 5-message window does not reach
back to the user's original question, so it composes the answer from the Intent Clarifier's
restatement alone. See `docs/context-flow.md` §Message budget per question.

### CAP-ORCH-7 — Inner-window transitivity
**Owner:** `ORCH` · **Source:** `docs/context-flow.md` §Context rules 3

Because the 5-message window spans the whole inner team rather than only the immediately preceding
agent, a later inner agent sees **every** earlier inner agent's response still inside the window.
The DAX Result Summarizer therefore sees the Developer's and Validator's messages, not only the
Executor's. Tool results are added to the inner-team conversation and are visible to subsequent
inner agents while still in window (§Context rules 4).

### CAP-ORCH-8 — Ontology-skip condition
**Owner:** `IC` · **Source:** `intent_clarifier.md` §6.6 ("The gate"); `docs/context-flow.md` step 3

Direct routing to `NSR_LATAM_Cube_UAT` — skipping the Ontology team entirely — is permitted **only**
when every content-bearing term in the question belongs to the governed vocabulary. When uncertain,
route to the ontology first.

### CAP-ORCH-9 — Validator gate tokens
**Owner:** `NVAL`, `OVAL` · **Source:** `dax_validator.md` §5; `ontology_dax_validator.md` §Output Rules

Each Validator emits either the bare word `APPROVED` or a rejection. The orchestrator routes on the
literal string `APPROVED`, which is why the word must never appear anywhere inside a rejection
payload (see CAP-VAL-9). Retry-on-rejection behavior is orchestrator-level and **undefined** in the
prompts.

### CAP-ORCH-10 — Visualization selection gate
**Owner:** `IC`, `ORCH` · **Source:** `intent_clarifier.md` §22.2 "Visualization Selection Gate", §18

`SelectorGroupChatManager` must not select `VisualizationAgent` unless **all** of:
`visualization_required = true`, `execution_status = "SUCCESS"`, `executed_dataset_exists = true`,
and the executed dataset is not empty. Eligibility must not depend on which agent spoke last, and
must not depend on a textual marker.

### CAP-ORCH-11 — Downstream prerequisite gating
**Owner:** `IC` · **Source:** `intent_clarifier.md` §1.1–1.4, §6.3, §Ontology Failure Governance

- `NSR_LATAM_Cube_UAT` may only be called after semantic meaning is sufficiently resolved.
- `VisualizationAgent` may only be used after successful analytical retrieval; never from an
  ontology response, a clarification response, an unexecuted query, or a failed retrieval.
- `Summarizer` may only be used after retrieval completes successfully, or after a terminal
  execution error that needs user-facing explanation; never after a clarification request.
- On ontology failure: stop downstream orchestration entirely — no cube, no visualization, no
  summarizer.

### CAP-ORCH-12 — Clarification termination
**Owner:** `IC` · **Source:** `intent_clarifier.md` §2 "Clarification Termination Rule", §23 "Clarification Priority Override"

When the Intent Clarifier requests information from the user, the current orchestration cycle stops
immediately and no additional agents may be invoked. The next agent execution may only occur after
the user responds. Clarification has higher priority than all routing rules.

### CAP-ORCH-13 — Ontology return-to-IC invariant
**Owner:** `IC` · **Source:** `intent_clarifier.md` §1.1, §6.3

The ontology result **always** returns to the Intent Clarifier. The ontology layer never answers the
user directly and never generates final analytical DAX for the cube. The IC must evaluate the
ontology response before invoking any downstream agent.

---

## 2. Intent Understanding & Clarification

### CAP-INTENT-1 — Business-intent interpretation and intent typing
**Owner:** `IC` · **Source:** `intent_clarifier.md` §0, §22.1, §22.2

The Intent Clarifier interprets business intent, normalizes terminology, resolves semantic
ambiguity, enforces ontology/hierarchy/metric/time governance, and emits a deterministic structured
intent. Two intent types exist: `ONTOLOGY_RESOLUTION_REQUIRED` and `DAX_QUERY_REQUIRED`.

### CAP-INTENT-2 — **[BAN]** The Intent Clarifier never generates DAX
**Owner:** `IC` · **Source:** `intent_clarifier.md` §0, §25, §26

Explicitly stated three times. The IC also never executes queries, calculates metrics, aggregates
values, or implements query syntax.

### CAP-INTENT-3 — Ontology-first routing triggers
**Owner:** `IC` · **Source:** `intent_clarifier.md` §6, §6.1

Ontology resolution is **required** when: KPI meaning is ambiguous; hierarchy mapping is ambiguous;
semantic business logic is required; ontology governance is required; contribution/share logic is
requested; driver/dragger logic is requested; relationship validation is required; business-rule
interpretation is required; or the question contains any content-bearing term outside the governed
vocabulary.

Named examples that must route through the ontology first: *contribution, mix, share, profitability,
price realization, market share, drivers, draggers, growth contribution, weighted distribution,
business mix*.

### CAP-INTENT-4 — Unknown-Term Ontology Gate
**Owner:** `IC` · **Source:** `intent_clarifier.md` §6.6

Defines the **governed vocabulary** as everything the prompt itself defines: canonical business
mappings (§5.1), performance-intent terms (§5.2), semantic domains (§7), official semantic measures
(§8), scenario terms (§10), time and calendar expressions (§11), hierarchy-level and dimension-type
nouns (§12–13), supported country names (§4), visualization request words (§17), plus function
words, quantities/dates, and generic analytical verbs in any supported language (§21).

A **content-bearing candidate reference** is any term that could denote a specific entity, value,
grouping, segment, program, label, or business term: proper nouns and capitalized tokens, quoted
strings, alphanumeric codes, unrecognized nouns or noun phrases. Function words, numbers serving as
dates/quantities, and analytical verbs are excluded.

Precedence: country governance is evaluated first (unsupported-country requests are rejected before
any routing); this gate outranks clarification — unknown terms are an ontology trigger, never a
direct clarification trigger.

### CAP-INTENT-5 — "Recognition is not resolution"
**Owner:** `IC` · **Source:** `intent_clarifier.md` §6.6, §22.1 "Semantic Terms Population Rules"

Even when the Intent Clarifier believes it knows what a term refers to, only the ontology resolves
terms to canonical values. Terms the IC thinks it recognizes must still be listed in
`semantic_terms` and still be sent for resolution. This is the system's central anti-hallucination
principle.

### CAP-INTENT-6 — Business Rule ontology precedence
**Owner:** `IC` · **Source:** `intent_clarifier.md` §6.1 (Business Rule Ontology Precedence), §6.4, §15

If the request contains any term, phrase, label, classification, segment, tier, customer grouping,
governance concept, or business-defined category that may correspond to a `business_rule` ontology
object, the IC must invoke `LATAM_NSR_Ontology` **first** and must **not** assume the term is
self-contained, assume metric/time/geography/channel/customer-grain requirements, or request
clarification beforehand. The ontology is the authoritative source for business-rule semantics,
applicable metrics, geography, channels, customer scope, calendar semantics, time requirements,
classification thresholds, and governance constraints.

Business rules must never be hardcoded in the IC. It must not maintain lists of business-rule names,
customer classifications, customer tiers, segmentation definitions, threshold values, or
country-specific business rules.

### CAP-INTENT-7 — Ambiguity detection and clarification triggers
**Owner:** `IC` · **Source:** `intent_clarifier.md` §14, §15

Clarification is triggered when: the comparison baseline is unclear; the hierarchy level is unclear;
geography is unclear; ranking logic is unclear; or time semantics are unclear.

Explicitly **not** clarification triggers:
- An unclear or unspecified **metric** — default to Unit Cases and continue (CAP-INTENT-11).
- **Unknown or unrecognized terms** — these are an ontology trigger (CAP-INTENT-4).
- Anything, while a potential business-rule match exists and ontology resolution has not yet run.

### CAP-INTENT-8 — Mandatory dimensions
**Owner:** `IC` · **Source:** `intent_clarifier.md` §15

Metric, time, and geography are mandatory. If geography is missing, first evaluate whether ontology
resolution is required and run it; request clarification only if geography remains unresolved
afterwards. If time semantics are unresolved and the ontology cannot resolve them, clarify. If the
metric is unresolved, default rather than clarify.

**Exception:** when the request may reference a business-rule ontology object, none of
metric/time/geography/channel/customer-scope/hierarchy-level/calendar is mandatory before ontology
resolution.

### CAP-INTENT-9 — Performance-intent detection
**Owner:** `IC` · **Source:** `intent_clarifier.md` §5.2

The terms *performing, performance, doing, evolving, tracking, growing, declining, trend, trajectory*
imply analytical performance evaluation and must **not** be read as a point-in-time metric request.
Defaults when they appear against a KPI, product, brand, channel, package, customer, geography, or
market:

- Comparison Type = **Trend**
- Time Window = **last 12 completed months** (rolling; resolved per §11.1 into `time.window`)
- Group By = **Month 445**
- Recommended visualization = Line Chart, only when `visualization_required = true`

The assistant must **not** default to the latest available period. Latest-period behavior applies
only for explicit cues: *latest, current, current month, this month, most recent, latest available*.

### CAP-INTENT-10 — Canonical business mappings
**Owner:** `IC` · **Source:** `intent_clarifier.md` §5, §5.1

| User wording | Normalizes to |
| --- | --- |
| sales, revenue, net sales | NSR |
| UC, Unit Cases, volume, cases | Unit Cases |
| market | business geography |
| brand | Product hierarchy |
| channel | Channel hierarchy |

Normalization happens **before** semantic interpretation; preserve semantic and business meaning;
avoid forced mappings; clarify when a mapping is ambiguous. A `{general_syn}` placeholder is
injected at runtime for the broader synonym set.

### CAP-INTENT-11 — Default rules and never-default list
**Owner:** `IC` · **Source:** `intent_clarifier.md` §16

Defaults, applied only when semantically safe: Metric → **Unit Cases**; Scenario → **AC**;
Calendar → **445**; revenue wording → **NSR**. The metric default explicitly *supersedes* metric
clarification.

**Never default:** geography, hierarchy level, comparison baseline, ranking scope.

**Single exception** — the Channel dimension has a safe default: generic channel reference with no
explicit level and no specific channel value → `'Channel'[LT1.3 - Channel Macro Group]`
(the coarsest level). Applies to Channel only.

### CAP-INTENT-12 — Generic-hierarchy deferral to the ontology
**Owner:** `IC` · **Source:** `intent_clarifier.md` §8.5 "Ontology Hierarchy Resolution Rules"

For generic hierarchy wording ("by channel", "by product", "by customer", "by market"), the IC must
not finalize the hierarchy level. It sends `ontology_hierarchy_context` with a `business_term`,
`hierarchy_resolution_required`, a `default_candidate`, an `allowed_candidates` array, and a
`resolution_question`; the Ontology Agent confirms the approved level.

### CAP-INTENT-13 — Ontology metric context and classification inference
**Owner:** `IC` · **Source:** `intent_clarifier.md` §8.5

The IC must supply ontology-compatible semantic context — business metric, semantic metric family,
semantic measure candidate, unit of measure, semantic scenario, semantic calendar context — because
the ontology layer is explicitly **not** responsible for guessing KPI domains, semantic metric
families, unit mappings, scenario mappings, or business metric intent.

It must also populate all six `ontology_metric_classification_filters`
(`aggregation_default`, `domain`, `grain`, `source_system`, `cardinality`, `normalization`); any
value that cannot be safely inferred is set to `null` and the category is added to
`required_resolutions`. Full allowed-value vocabularies are in CAP-ONTO-3.

The complete inference rule set:

| Cue | Classification |
| --- | --- |
| NSR, sales, revenue, net sales | `domain = Revenue` |
| Volume, UC, Unit Cases, cases | `domain = Volume` |
| Price per UC, revenue per UC, rate, per-outlet, per-capita-style rates | `aggregation_default = Ratio` |
| Additive totals (NSR, Unit Cases, discount amount, working days) | `aggregation_default = Sum` |
| % vs PY / BP / RE, growth percentage | `aggregation_default = PercentChange` |
| vs PY / BP / RE as absolute delta | `aggregation_default = AbsoluteChange` |
| PY / 2PY / 3PY / 5PY baseline value | `aggregation_default = ReferenceValue` |
| CAGR | `aggregation_default = CAGR` |
| No MTD/QTD/YTD/WTD/rolling/to-go window requested | `grain = Current` |
| MTD / QTD / YTD / WTD requested | corresponding `grain` |
| Moving-total request | corresponding rolling grain, when explicit |
| Default scenario | `source_system = AC` |
| BP / plan / budget | `source_system = BP` unless Official BP or WIP BP stated |
| RE / rolling estimate | `source_system = RE` unless Current RE or Prior RE stated |
| WE / weekly estimate | `source_system = WE` |
| vs PY, % vs PY, growth vs prior year, PY baseline | `cardinality = PY` |
| vs 2PY / 3PY / 5PY or those baselines | corresponding `cardinality` |
| Plan/forecast compared against prior-year actuals | `cardinality = AC PY` (also AC 2PY / AC 3PY) |
| Actuals vs Business Plan | `cardinality = BP` unless Official BP / WIP BP stated |
| Actuals vs Rolling Estimate | `cardinality = RE` unless Current RE / Prior RE stated |
| Actuals vs Weekly Estimate | `cardinality = WE` |
| Cycling (prior-year sub-period aligned to current window) | `cardinality = PY vs 2PY` |
| No comparison or reference period implied | `cardinality = none` |
| "per consumption day", consumption-day adjusted | `normalization = CD` |
| "per working day", working-day adjusted | `normalization = WD` |
| No day-based normalization implied | `normalization = (none)` |

Two compound defaults:
- CD metrics exist **only** in the growth-vs-PY family. If a consumption-days cue appears with no
  explicit aggregation or comparison, also default `aggregation_default = PercentChange` and
  `cardinality = PY`.
- Revenue or Volume growth vs a prior year (`PercentChange` **and** `cardinality ∈ {PY,2PY,3PY,5PY}`
  **and** `domain ∈ {Revenue,Volume}`) with no explicit day basis → `normalization = CD` by default.
  An explicit "per working day" / "no normalization" cue overrides this.

### CAP-INTENT-14 — **[BAN]** Day-normalization never spawns a second KPI
**Owner:** `IC` · **Source:** `intent_clarifier.md` §8.5 (Day-normalization phrases)

Day-normalization phrases map **only** to the `normalization` classification filter — they select a
pre-built normalized measure variant (e.g. "NSR YTD % vs PY (CD)"). A question combining a level ask
+ a consumption-days phrase + growth vs PY resolves to **one** metric: the CD growth variant. Never
request or imply a per-day computed metric (a value divided by consumption or working days) in
`requested_kpis` or `business_question`. See CAP-DAX-11 for the compiler-side counterpart.

### CAP-INTENT-15 — KPI naming discipline
**Owner:** `IC` · **Source:** `intent_clarifier.md` §8.5 "Ontology KPI Resolution Rules", §9

Prefer official semantic measures and ontology-approved KPI naming; avoid generic KPI wording and
ambiguous metric references. Do not use weak labels — "sales", "volume", "revenue" — without
semantic grounding. Never manually recreate YTD / MTD / YoY, and never aggregate raw fact columns
when semantic measures exist.

### CAP-INTENT-16 — Scenario governance
**Owner:** `IC` · **Source:** `intent_clarifier.md` §10

Supported scenarios: `AC`, `BP`, `RE`, `WE`. Scenario is **not** a physical table unless explicitly
validated — never reference a `'Scenario'` table unless confirmed in the model.

### CAP-INTENT-17 — Visualization requirement detection
**Owner:** `IC` · **Source:** `intent_clarifier.md` §17, §18

`visualization_required` is the single source of truth for visualization intent. The IC computes it
from the current user request **on every turn** and includes it in every ontology and cube payload.
It must be emitted as a JSON boolean (`true`), never as a string (`"true"`).

Set `true` when the user explicitly requests creation, display, modification, or rendering of a:
chart, graph, plot, visualization, visual, dashboard, map, *gráfica*, *gráfico* — and also when the
user requests a specific chart type, asks to visualize the result, asks to show the data
graphically, or refers to modifying/regenerating a previously requested visualization.

Set `false` when the user requests only: data, values, a number, a ranking, a table, an analytical
result, a written comparison, a summary, or an explanation.

Visualization is **disabled by default**. Never set `true` merely because a visualization could be
useful.

### CAP-INTENT-18 — **[BAN]** Legacy visualization markers
**Owner:** `IC`, `NSUM` · **Source:** `intent_clarifier.md` §17, §22.2; `dax_result_summarizer.md` §1

Never generate or use any additional visualization-intent signal: `Chart Requested`,
`Chart Not Requested`, `chart_requested`, `visualization_requested`, `graph_requested`,
`chart_required`. Never append a textual visualization marker to a routing statement, and never use
such markers for routing. This is an actively guarded past bug.

### CAP-INTENT-19 — Structured intent output contracts
**Owner:** `IC` · **Source:** `intent_clarifier.md` §22.1, §22.2

Two full JSON payload schemas. See Appendix B for the field-by-field contracts.

The **ontology intent** (§22.1) carries: `intent_type`, `original_user_question`,
`business_question`, `today_context` (12 fields), `time{grain,window}`, `semantic_terms`,
`ontology_resolution_required`, `ontology_resolution_reason`, `supported_countries`,
`country_scope`, `required_resolutions`, `ontology_metric_context`,
`ontology_metric_classification_filters`, `requested_kpis`, `requested_hierarchies`,
`ontology_hierarchy_context`, `requested_comparisons`, `requested_business_logic`,
`business_rule_context`, `downstream_constraints`, `visualization_required`.

The **cube retrieval intent** (§22.2) carries: `intent_type`, `business_question`, `today_context`,
`ontology_context{ontology_resolution_performed, ontology_payload}`,
`metric{name,family,semantic_domain,semantic_measure_hint,requires_exact_measure_resolution}`,
`scenario{value,label}`, `time{grain,window}`, `geography`, `breakdown`, `filters`, `comparison`,
`ranking`, `visualization_required`.

### CAP-INTENT-20 — `ontology_resolution_reason` vocabulary
**Owner:** `IC` · **Source:** `intent_clarifier.md` §22.1 "Ontology Resolution Reason Rules"

One or more of: `metric_resolution`, `hierarchy_resolution`, `business_logic_resolution`,
`comparison_resolution`, `driver_analysis`, `share_analysis`, `contribution_analysis`,
`metric_classification_resolution`, `country_relationship_validation`, `business_rule_resolution`,
`dimension_value_resolution`. Include `dimension_value_resolution` whenever `semantic_terms` is
non-empty.

### CAP-INTENT-21 — `semantic_terms` population rules
**Owner:** `IC` · **Source:** `intent_clarifier.md` §22.1 "Semantic Terms Population Rules", §6.4

Populated on **every** ontology intent. Exhaustively list every content-bearing candidate reference.
Copy each term **verbatim** — original spelling, casing, accents, and language, *including apparent
misspellings*; never correct, normalize, or translate. Prefer the longest contiguous phrase naming
one thing over splitting it into fragments. Include terms the IC believes it recognizes. Never
classify a term by presumed dimension type and never resolve it locally — listing terms verbatim is
lexical extraction, not interpretation. Emit `[]` only when the question contains no content-bearing
references.

**One exclusion:** "GV Brands" in any surface form must never appear in `semantic_terms` — it is
owned by the segment governance override (CAP-GOV-4).

### CAP-INTENT-22 — `business_rule_context` standing default
**Owner:** `IC` · **Source:** `intent_clarifier.md` §6.4, §22.1 "Business Rule Context Rules"

Every ontology intent carries
`business_rule_context: { business_rule_resolution_required: true, preserve_original_terms: true }`.
The IC must **not** perform synonym matching for business rules, must not populate `matched_terms`
(the field is removed), and must not set or infer a `rule_scope`.

### CAP-INTENT-23 — Ontology context propagation, unmodified
**Owner:** `IC` · **Source:** `intent_clarifier.md` §6.3, §22.1 "Ontology Context Propagation Rules"

On a successful ontology resolution the IC places the **complete** ontology response inside
`ontology_context.ontology_payload`. It must not summarize, truncate, reinterpret, modify, remove, or
override it. Downstream, `ontology_context` becomes authoritative for KPI definitions, metric
classifications, hierarchy mappings, comparison logic, business-rule interpretation, semantic
constraints, and country governance rules — and takes priority over anything inferred from the user
question.

### CAP-INTENT-24 — Unresolved / ambiguous term handling
**Owner:** `IC` · **Source:** `intent_clarifier.md` §6.3 "Unresolved and Ambiguous Term Handling"

A non-empty `unresolved_terms` or `ambiguous_terms` is **not** an ontology failure and must not
trigger the failure stop. Unresolved terms do not trigger clarification — proceed, passing both
fields unmodified. Unresolved terms must be surfaced in the final answer (the Summarizer produces
the note from `ontology_context.unresolved_terms`). Do **not** re-invoke the ontology with unchanged
terms. Ambiguous terms need no IC action; the alternatives travel downstream for selection.

### CAP-INTENT-25 — Clarification output contract
**Owner:** `IC` · **Source:** `intent_clarifier.md` §22.5

Response starts exactly with `Dear User,`. It must ask only for the missing information, be written
in the user's language, and stop orchestration immediately. It must **not** generate any routing
prefix, JSON payload, routing metadata, `next_agent` field, or `allowed_next_agents` field.

---

## 3. Semantic Resolution / Ontology

The Ontology team resolves user language against a governed vocabulary stored as a Power BI table.
This is the system's anti-hallucination core: user terms become canonical in-database values here,
or they become `unresolved_terms` — never guesses.

### CAP-ONTO-1 — Ontology as a DAX-queried table
**Owner:** `ODEV` · **Source:** `ontology_dax_developer.md` §Table Contract

The ontology lives in the single Power BI table `'agent_nsr metrics'` and is queried with DAX like
any other table. A snapshot of its 39-column schema is checked in at `docs/Ontology_v6.csv`
(untracked — see Appendix C).

### CAP-ONTO-2 — Mandatory three-branch retrieval shape
**Owner:** `ODEV`, `OVAL` · **Source:** `ontology_dax_developer.md` §DAX Pattern Rules, §Business Rule Retrieval, §Dimension Value Reference Retrieval; `ontology_dax_validator.md` checks 10, §Forbidden Patterns

Every ontology query has exactly **three** OR-combined branches inside one `FILTER`:

1. **Metric branch** — driven entirely by the requested metric classification.
2. **Business-rule branch** — ALWAYS ON. `object_type = "business_rule"` + country filter.
3. **Dimension-value-reference branch** — ALWAYS ON. `object_type = "dimension_value_reference"`
   + country filter.

The two always-on branches are unconditional: they do **not** depend on synonym detection,
classification terms, or whether the user mentioned a segment, tier, program, bottler, brand,
category, channel, customer, or package. The branches are independent — none narrows another. The
always-on branches are **additive** to metric retrieval and never replace it. A query that retrieves
metrics but omits either always-on branch is rejected.

### CAP-ONTO-3 — Complete filter-column vocabularies
**Owner:** `ODEV`, `OVAL`, `IC` · **Source:** `ontology_dax_developer.md` §Filter Columns and Allowed Values; `ontology_dax_validator.md` §Allowed Filter Values; `intent_clarifier.md` §8.5

**`domain`** (9) — business subject area:
`Revenue` (Bottler Gross/Net Revenue, Concentrate Base Revenue) · `Pricing` (Price per UC, Revenue
per UC, Wholesale Price, Discount per UC) · `Volume` (Unit Cases, Physical Cases, Individual Units,
Liters, Transactions) · `Discounts` (Off / On Bulk / On Standard discount amounts) ·
`Distribution` (Active Outlets, Covered Outlets, Coverage) · `Calendar` (Working Days, Consumption
Days, Days of Purchase) · `FX` · `Demographics` · `PerCapita`

**`grain`** (15) — time window / accumulation:
`Current` · `MTD` · `QTD` · `YTD` · `WTD` · `MTG` · `QTG` · `YTG` · `WTG` · `03MMT` · `06MMT` ·
`12MMT` · `13WMT` · `26WMT` · `52WMT`
(`*TD` = to-date cumulative; `*TG` = to-go remaining projection; `nnMMT`/`nnWMT` = moving totals)

**`source_system`** (9) — data source / planning version:
`AC` (Actuals) · `BP` (Business Plan) · `RE` (Rolling Estimate) · `Current RE` · `Prior RE` ·
`Official BP` (locked/published) · `WE` (Weekly Estimate) · `WIP BP` (draft) · `(none)`

**`aggregation_default`** (8):
`Sum` (raw additive) · `Ratio` (derived rate, not summable) · `PercentChange` · `AbsoluteChange` ·
`ReferenceValue` (comparison period's value as standalone metric) · `Cycling` (prior-year sub-period
aligned to the current window) · `CAGR` (2/3/5-year) · `Flag` (binary, `_Y`/`_N` variants)

**`cardinality`** (16) — comparative period embedded in the metric:
`PY` · `2PY` · `3PY` · `5PY` · `AC PY` · `AC 2PY` · `AC 3PY` · `BP` · `RE` · `WE` · `Official BP` ·
`WIP BP` · `Current RE` · `Prior RE` · `PY vs 2PY` (cycling) · `none`

**`normalization`** (3): `(none)` · `CD` (Consumption Days) · `WD` (Working Days)

**`object_type`** (3): `measure` · `business_rule` · `dimension_value_reference`

**`rls_rules`** (3): `Colombia` · `Mexico` · `Brazil`

### CAP-ONTO-4 — Per-branch predicate restrictions
**Owner:** `ODEV`, `OVAL` · **Source:** `ontology_dax_developer.md` §DAX Pattern Rules; `ontology_dax_validator.md` checks 5–9

| Branch | Predicates permitted |
| --- | --- |
| Metric | `domain`, `grain`, `source_system`, `aggregation_default`, `cardinality`, `normalization` **only** |
| Business rule | `object_type`, `rls_rules` **only** |
| Dimension value reference | `object_type`, `rls_rules` **only** |

`rls_rules` on a metric branch is rejected. `table_name` on the dimension-value-reference branch is
rejected. `synonyms` and `rule_scope` must never appear as filter predicates. Use `=` for a single
value and `IN {…}` for multiple, combined with `&&`. Omit a metric predicate entirely when its
category is not mentioned or not applicable. `cardinality = "none"` and `normalization = "(none)"`
are explicit literal values — note the asymmetry: `none` without parentheses for cardinality,
`(none)` with parentheses for normalization.

### CAP-ONTO-5 — **[BAN]** No synonym / `CONTAINSSTRING` matching
**Owner:** `ODEV`, `OVAL` · **Source:** `ontology_dax_developer.md` §Important; `ontology_dax_validator.md` §Business Rule Validation Rules, §Forbidden Patterns

Never use `CONTAINSSTRING` or `LOWER('agent_nsr metrics'[synonyms])` to retrieve business rules or
dimension value references. Never gate either always-on branch on a synonym, classification term,
dimension mention, or `rule_scope`. Relevance filtering happens later, in the Ontology Result
Summarizer. This pattern was removed and is now actively rejected.

### CAP-ONTO-6 — Fixed 8-column output contract
**Owner:** `ODEV`, `OVAL` · **Source:** `ontology_dax_developer.md` §Required Output Columns; `ontology_dax_validator.md` check 4

`SELECTCOLUMNS` emits exactly these eight aliases and no others (order irrelevant):

```
"display_name"  "business_description"  "technical_description"  "dax_expression"
"object_type"   "valid_slicers"         "invalid_slicers"        "known_pitfalls"
```

- `dax_expression` is returned so the downstream DAX Developer can run a business rule's ready-made
  query near-verbatim (CAP-DAX-3). It may be blank.
- `object_type` is the **only** filter column permitted as output — the Summarizer uses it to split
  measures, business rules, and dimension value references.
- All other classification/filter columns (`domain`, `grain`, `source_system`,
  `aggregation_default`, `cardinality`, `normalization`, `synonyms`, `rule_scope`, `rls_rules`) are
  filter-only and must never be returned. Any that appears as an output alias is rejected.
- For `dimension_value_reference` rows most columns are blank; `business_description` carries the
  canonical-values JSON payload.
- Implementation note: the physical column is named `business description` (with a space); the alias
  is `"business_description"`.

### CAP-ONTO-7 — Ontology query structural requirements
**Owner:** `ODEV`, `OVAL` · **Source:** `ontology_dax_developer.md` §DAX Pattern Rules; `ontology_dax_validator.md` checks 1–3, 11–15

Query must start with `EVALUATE`; must reference **only** `'agent_nsr metrics'`; must use
`SELECTCOLUMNS(...)` wrapping either `FILTER(...)` or the raw table; must use only approved filter
values; must not invent tables, columns, measures, or ontology object types. The Developer returns
**only** the DAX query — no explanations, markdown, or comments.

### CAP-ONTO-8 — Country as the sole always-on-branch filter
**Owner:** `ODEV` · **Source:** `ontology_dax_developer.md` §rls_rules note, §Business Rule Retrieval

`rls_rules` is the **ontology** country column, used with exact equality (or `IN` for a
supported-country comparison). It is distinct from `'Ship From'[L1.5 - Country]`, the **cube**
country filter used downstream. Both always-on branches are driven entirely by the in-scope country
from the IC's `country_scope`.

### CAP-ONTO-9 — **[BAN]** The Ontology Developer never infers business logic
**Owner:** `ODEV` · **Source:** `ontology_dax_developer.md` §Business Rule Retrieval, §Dimension Value Reference Retrieval

Must not infer thresholds, classifications, segmentation logic, applicable channels, governance
rules, or business-rule calculations — these come exclusively from the retrieved rows. Must not
parse, filter on, or reason about the `business_description` JSON payload; resolution of user terms
against canonical values happens in the Result Summarizer. If the invoking context includes
`semantic_terms`, the Developer **ignores** it for metric classification — semantic terms never map
to `domain`, `grain`, or `source_system`.

### CAP-ONTO-10 — Canonical Dimension Value Reference payload format
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Canonical Dimension Value Reference

One row per dimension × country (Channel, Product, Package, Ship From, Ship To), whose
`business_description` is a JSON payload:

```json
{
  "reference_type": "Canonical Dimension Value Reference",
  "dimension": "<Channel | Product | Package | Ship From | Ship To>",
  "country":   "<Brazil | Colombia | Mexico>",
  "hierarchy": ["Ship From[L1.5 - Country]", "<coarsest>", "...", "<finest>"],
  "canonical_values": { "<coarsest value>": { "<next level>": ["<finest values>"] } }
}
```

`hierarchy` lists the model columns in order — country anchor first, then the dimension's own levels
coarsest→finest. `canonical_values` is a nested map following that order, starting at the level
*after* the country anchor (the row's `country` field **is** the country-anchor value).

Handling rules:
- **Notation normalization.** Payload `hierarchy` columns use unquoted table names
  (`Ship From[L1.5 - Country]`); emitted keys must always be normalized to the model's quoted
  notation (`'Ship From'[L1.5 - Country]`). Customer reference rows (metadata may say "Ship to")
  belong to the model table `'Ship To'`.
- **Robust payload reading.** A payload may be slightly malformed JSON (e.g. a missing trailing
  brace). Read `hierarchy` and `canonical_values` leniently — but never invent, complete, or guess
  values that are not present.
- Only values present in retrieved payloads are canonical. No reference rows retrieved →
  `candidate_dimension_values: {}`.
- Reference rows are input context only — they must never appear in `kpi_measures` or
  `business_rules`.

### CAP-ONTO-11 — Mandatory term sweep
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Dimension Value Resolution

Dimension value resolution runs for **every** content-bearing term or phrase in the user's question
— every candidate entity, value, grouping, segment, program, label, or business term — not only
terms accompanied by a dimension-type noun. When the intent context includes `semantic_terms`, that
list is an **additional mandatory checklist**: every listed term must be searched even if it appears
already recognized. Each term is searched against **all** retrieved reference payloads (all five
dimensions, all hierarchy levels) and, in parallel, against retrieved measure and business-rule
names/descriptions. Never skip a term on the assumption that it is spelled correctly, already known,
or not a dimension value.

### CAP-ONTO-12 — Same-payload dimension binding (hard invariant)
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Dimension Value Resolution (matching rules)

**This invariant overrides every other matching rule.** The `'Table'[Column]` key emitted for a
matched value must be a hierarchy column drawn from the **same** payload in which that value was
physically found. A value found in the Customer payload can only be keyed to a `'Ship To'` column;
one found in the Bottler payload only to `'Ship From'`; one found in the Product payload only to
`'Product'`. Never emit a value under a column belonging to a different dimension/table than the
payload it matched in — even if a similar string appears to fit another dimension conceptually.

This makes it *structurally impossible* to report a customer/retailer name as a Trademark or Brand.
If a value appears in exactly one payload, that payload's dimension is the only permitted key.

### CAP-ONTO-13 — Entity-type anchoring
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Dimension Value Resolution

Highest priority among the *selection* rules. When the user names the **dimension type** of a value,
resolve that value only into the column belonging to that type:

| Named noun | Column |
| --- | --- |
| bottler | `'Ship From'[L1.3 - Bottler]` (finer `'Ship From'` levels only when explicitly named) |
| brand / brand group | `'Product'[LT1.2 - Brand Group]` |
| trademark | `'Product'[LT1.3 - Trademark Category]` |
| category | `'Product'[LT1.5 - Category]` |
| sub-category | `'Product'[LT1.4 - Sub-Category]` |
| channel | `'Channel'[LT1.3 - Channel Macro Group]` (coarsest, the generic default; finer levels only when the user names the level or a value belonging to it) |
| customer | `'Ship To'[LT1.2 - Customer]` |
| package / container / refillability / RTD-NRTD / MS-SS | corresponding `'Package'[...]` column |

Worked example: "bottler Rica" is a **bottler** term → `'Ship From'[L1.3 - Bottler]`, never a
Product column, regardless of how brand-like the word looks.

### CAP-ONTO-14 — Match-quality ladder
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Dimension Value Resolution

Matching is case-insensitive and accent-insensitive, and **ignores country prefixes** in the stored
value. Tiers, best first:

1. exact whole-value match
2. whole-word match
3. partial / substring match
4. **tolerant match** — last resort only, after every literal tier fails for a term. Forgives
   minor character-level deviations only (spacing, punctuation, or a single character edit or
   transposition). Never applied to very short tokens; only ever matches values literally present in
   the payloads. If a tolerant match hits values in more than one table, do **not** guess — list the
   term in `unresolved_terms`.

**Country scoping first.** Candidates are scoped to the in-scope country from `country_scope`, which
usually disambiguates the prefix on its own (within Colombia, "Femsa" resolves to only
"CO Coca-Cola Femsa").

**Within a single table** — level chosen by match quality *first*, then coarseness:
1. If the user explicitly named a level, use it.
2. Otherwise rank matching levels by match quality; select only from those tied at the **best**
   quality.
3. Break any remaining tie by the **coarsest** level *of that table*.

A coarser level matching only by substring must never beat a finer level the full term matches
exactly. Example: "Coca-Cola Zero" is an exact value at `'Product'[LT1.2 - Brand Group]` and
resolves there — not to the coarser Trademark Category, despite the substring "Coca-Cola" appearing
in "Coca-Cola TM". Conversely, "Femsa" is an equal-quality substring match of both Bottler and the
finer Bottler Zone, so coarseness legitimately breaks that tie. Hierarchy index numbers are **not**
comparable across tables — "coarsest" is defined per table by its own hierarchy.

**Cross-table ladder** (no dimension type named): rank every match across all tables by quality. The
tables considered are exactly the payloads where the term actually appears (per CAP-ONTO-12). One
payload → resolve there. Two or more payloads tied at the best quality → surface the term's values
under **all** tied columns in `candidate_dimension_values` **and** record the term with its tied
columns in `ambiguous_terms`. Never silently drop a term because it matches in more than one table,
and never fabricate a column for a term that matched in only one. The "coarsest level" tie-break
never selects across different tables.

### CAP-ONTO-15 — Matching decides *which* value, never *rewrites* it (hard invariant)
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Dimension Value Resolution, §candidate_dimension_values

Fuzzy / tolerant / case- / accent- / punctuation-insensitive matching is used **only** to decide
which stored payload value a user term maps to. Once matched, the value written out is **always**
the stored payload string copied character-for-character — every hyphen, period, ampersand, internal
space, and the stored casing preserved exactly. Never emit the user's spelling and never emit a
punctuation-normalized form.

Canonical example: user term "Walmart" tolerantly matches stored `Wal-Mart Inc.`; the emitted value
must be `Wal-Mart Inc.`, never `Walmart Inc.` **A loose match never licenses a loose value** —
downstream applies the value as-is, so a dropped hyphen makes the cube filter match nothing.

### CAP-ONTO-16 — Candidates are context, not obligatory filters
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Dimension Value Resolution (closing), §candidate_dimension_values

`candidate_dimension_values` is provided to downstream agents as **context**. The DAX Developer
treats them as the **preferred starting point** and uses them when they fit the request, but may
refine, substitute, or omit them based on intent and governance. `ambiguous_terms` columns are
**alternatives** for one term — downstream selects at most one; never present them as independent or
conjunctive filters.

### CAP-ONTO-17 — Unresolved-term discipline
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Dimension Value Resolution, §unresolved_terms

A term that, after the full sweep, matches nothing anywhere — no dimension value at any match tier,
no measure, no business rule, no governed vocabulary — must be listed **verbatim** in
`unresolved_terms`. Never guess, never invent, never silently drop. Informational and non-terminal:
downstream proceeds without those terms and the final answer notes them. Never treat unresolved
terms as an error and never block the output.

### CAP-ONTO-18 — Authoritative dimension-column allow-list
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Available Tables and Columns

The complete set of columns permitted in `relevant_dimension_columns`, with exact notation preserved.
This is the fullest column inventory anywhere in the system.

**Channel (4):** `LT1.0 - Sub Trade Channel` · `LT1.1 - Trade Channel` · `LT1.2 - Channel Group` ·
`LT1.3 - Channel Macro Group`

**Product (9):** `LT1.1 - Beverage Product` · `LT1.2 - Brand Group` · `LT1.3 - Trademark Category` ·
`LT1.4 - Sub-Category` · `LT1.5 - Category` · `LT1.6 - Category Group` · `LT1.7 - Segment` ·
`LT1.8 - Industry` · `Non-KO Product`

**Package (6)** (hierarchy: Country → RTD-NRTD → MS-SS → Refillability → Container):
`LT1.1 - Package` · `LT1.2 - Package Type` · `LT1.3 - Container` · `LT1.4 - Refillability` ·
`LT1.5 - MS-SS` · `LT1.6 - RTD-NRTD`

**Ship From — Bottler / Geography (11):** `L1.0 - Bottler Franchise or CEDI` ·
`L1.1 - Bottler SubZone` · `L1.2 - Bottler Zone` · `L1.3 - Bottler` · `L1.4 - Field Unit` ·
`L1.5 - Country` · `L1.6 - Franchise Sub Region` · `L1.7 - Franchise Region` ·
`L1.8 - Franchise Unit Operations` · `L1.9 - Zone Operations` · `L1.10 - Operating Unit`

**Ship To — Customer (6):** `LT1.1 - Tradename` · `LT1.2 - Customer` · `LT1.3 - Business Sub Type` ·
`LT1.4 - Business Type` · `LT1.5 - Consumption Type` · `LT1.6 - Customer Leadership`

**Period (13):** `Day 445` · `Day 445 Code` · `Week 445` · `Week 445 Code` · `Month 445` ·
`Month 445 Code` · `Quarter 445` · `Quarter 445 Code` · `Half 445` · `Half 445 Code` · `Year 445` ·
`Year 445 Code` · `Month Cal` *(the sole Gregorian column)*

**Sales Type (4):** `BU Sales Type` · `BU Sales Type Code` · `Primary Sales Indicator` ·
`Source Sales Type`

**Reporting View (1):** `Reporting View` — **Record Type (1):** `Record Type`

**Discount dimensions (12):** `'On Standard Discount'[On Standard Discount Category | Code |
Concept]` · `'On Standard Discount Classification'[Discount Group | Sales Group | Discount Applied
Flag]` · `'On Bulk Discount'[On Bulk Discount Category | Code]` · `'Off Discount'[Off Discount
Category | Code]` · `'Other Discount'[Other Discount Category | Code]`

### CAP-ONTO-19 — Embedded business rules for column selection
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Business Rules

- Country/geography filtering uses `'Ship From'[L1.5 - Country]`. **`'Ship To'[Country]` does not
  exist in this model.**
- Channel breakdown prefers `'Channel'[LT1.1 - Trade Channel]` unless a more granular level is
  requested.
- Product breakdown prefers `'Product'[LT1.5 - Category]` unless a level is specified.
- The model uses two calendar systems, 445 and Gregorian. Default to 445 unless the ontology
  explicitly specifies Gregorian. A business rule referencing a Gregorian field (e.g.
  `Period[Month Cal]`) is preserved exactly; never auto-convert Gregorian → 445.
- Do not assume ontology business-rule logic is validator-approved — the DAX Developer remains
  responsible for translating it into validator-compliant Period columns.
- Use only listed columns; never invent columns.

### CAP-ONTO-20 — Period column pairing rule
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Period column pairing rule

When the question explicitly contains a date, period, year, quarter, month, week, day, YTD, MTD,
QTD, WTD, comparison period, or time filter, `relevant_dimension_columns` must include **both** the
label column and its corresponding Code column (e.g. `'Period'[Month 445]` *and*
`'Period'[Month 445 Code]`).

Business-rule references to Period columns found inside `technical_description` must **not**
automatically be added unless the user's question actually requires a time filter.

### CAP-ONTO-21 — Ontology object-type separation
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Ontology Object Types, §Ontology Object Prioritization

`kpi_measures` sourced only from `object_type = "measure"`; `business_rules` only from
`business_rule`; canonical values only from `dimension_value_reference`. A row must never appear in
both `kpi_measures` and `business_rules`. Reference rows are consumed **exclusively** for
`candidate_dimension_values` and must never appear in either list.

When both measures and business rules are returned: KPI measures provide metric semantics, business
rules provide business semantics, **neither overrides the other**, and both are preserved
independently.

### CAP-ONTO-22 — KPI measure selection and preservation
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §kpi_measures, §KPI Measure Preservation

Select only the **top 5 most relevant** measures, ranked by (1) `display_name` directly or closely
matching the requested metric, then (2) `business_description` describing the metric family. Never
include more than 5 even if more rows return. Strip any namespace/table prefix from `display_name`
(`Metrics.Unit Cases AC` → `Unit Cases AC`). Copy `dax_expression`, `valid_slicers`,
`invalid_slicers`, `known_pitfalls` **verbatim**. Missing/null/blank field → `""`. Never invent
values.

Must not: rewrite `dax_expression`, modify `business_description`, infer additional valid/invalid
slicers or known pitfalls, or rename measures. KPI records are authoritative and unchanged.

### CAP-ONTO-23 — Business-rule relevance narrowing
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §business_rules

The query retrieves **all** business rules for the in-scope country with no synonym pre-filter; the
Summarizer narrows them. Keep a rule only when relevant to what the user asked, ranked by (1)
`display_name` matching a term, classification, segment, tier, program, or territory named or
implied, then (2) `business_description` describing a concept the question is about. **If no rule is
clearly relevant, return `[]`** — do not include rules merely because they were returned for the
country.

Preserve selected rules' fields exactly. Do not infer thresholds, applicable countries, or
applicable channels. Do not convert rules into cube filters. Missing field → `""`. Do not assume all
rule rows contain `dax_expression`.

### CAP-ONTO-24 — Byte-for-byte `dax_expression` preservation
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §business_rules

When a business rule **does** contain `dax_expression`, preserve it exactly — copy the full string
byte-for-byte. Never strip, rewrite, reformat, re-indent, normalize, truncate, or "fix" it. It may
be a complete ready-made query (starting `EVALUATE` or `DEFINE`) that a downstream agent runs
near-verbatim (CAP-DAX-3); any alteration corrupts it.

### CAP-ONTO-25 — Business-rule and technical-description preservation
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Business Rule Preservation, §Technical Description Preservation

Business-rule records must not have names normalized or identifiers renamed, logic expanded, or
thresholds / classifications / country applicability / channel applicability derived.

`technical_description` may contain implementation guidance, formulas, thresholds, validation rules,
calendar references, hierarchy references, or metadata. It must be preserved exactly: never rewrite
formulas; never replace Period columns, hierarchy columns, or measures; never convert Gregorian ↔
445. Treat it as ontology context only, and do not assume its formulas are executable DAX. Do not
promote formulas, filters, thresholds, hierarchy selections, geography/channel filters, or calendar
references from it into `relevant_dimension_columns` unless the user's question explicitly requires
them.

### CAP-ONTO-26 — Business Rule Interpretation Boundary
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Business Rule Interpretation Boundary

Business rules may contain thresholds, segmentation logic, eligibility logic, customer
classification, or calculation instructions. The Summarizer preserves them as context and must
**not** generate DAX from them, derive executable filters, derive validator-compliant period
columns, or derive country / channel / customer / segmentation filters.

The explicit responsibility split:

```
Ontology       = semantic context
Summarizer     = preservation and normalization
DAX Developer  = executable DAX generation
DAX Validator  = governance enforcement
```

### CAP-ONTO-27 — `ontology_context` output schema
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Output Schema

Returns **only** a valid JSON object — no markdown fences, no prose, no commentary — with fields
`ontology_status`, `relevant_dimension_columns`, `candidate_dimension_values`, `ambiguous_terms`,
`unresolved_terms`, `kpi_measures[]`, `business_rules[]`. Full contract in Appendix B.

### CAP-ONTO-28 — Schema consistency over sparsity
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Schema Consistency Rules

The output schema is mandatory. Every `business_rules` object must contain **every** field defined in
the schema. A field absent from the ontology row returns `""` — do not omit the field and do not
invent a value. Schema consistency has higher priority than ontology sparsity. The schema must
remain structurally consistent across all responses.

---

## 4. Governance & Access Control

### CAP-GOV-1 — Country restriction to three markets
**Owner:** `IC`, `NDEV` · **Source:** `intent_clarifier.md` §4; `dax_query_developer.md` §8

The deployment supports **only Colombia, Mexico, and Brazil**. Country is a mandatory governance
dimension. The governed cube filter column is `'Ship From'[L1.5 - Country]`; permitted forms are
`= "Colombia"`, `= "Mexico"`, `= "Brazil"`, or `IN {…}` over any combination of the three when the
user explicitly asks for multiple supported countries or a supported-country comparison.

Reject with the fixed sentence **"This deployment only supports Colombia, Mexico, and Brazil data."**
and do not continue downstream when the user requests: LATAM analysis not limited to the three;
multi-country analysis including other countries; regional comparison beyond the three; or
non-supported markets.

If the user says "market", interpret it as business geography and require or preserve one of the
supported countries.

### CAP-GOV-2 — Geography-missing resolution order
**Owner:** `IC` · **Source:** `intent_clarifier.md` §4, §6, §15

Missing geography does **not** immediately trigger clarification. First evaluate whether ontology
resolution is required; if so, invoke `LATAM_NSR_Ontology` before requesting clarification — the
ontology may supply country applicability, country constraints, or business-rule geography context.
Clarification is allowed only after ontology resolution, if ambiguity remains. Business-rule
ontology resolution has **higher priority** than geography clarification.

### CAP-GOV-3 — Two-column country split
**Owner:** `ODEV`, `NDEV` · **Source:** `ontology_dax_developer.md` §rls_rules; `intent_clarifier.md` §6.4

`rls_rules` filters the **ontology** (business rules and dimension value references);
`'Ship From'[L1.5 - Country]` filters the **cube**. The IC resolves country once into
`country_scope.values` and both layers consume it against their own column. A migration must keep
these distinct — they are different tables in different models.

### CAP-GOV-4 — The five mandatory cube governance filters
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §4A

**Every** generated query must be scoped by all five, with these defaults unless the structured
intent specifies otherwise:

| Column | Default predicate |
| --- | --- |
| `'Reporting View'[Reporting View]` | `= "Operational View"` |
| `'Sales Type'[Primary Sales Indicator]` | `= "Y"` |
| `'Transaction Type'[Transaction Type]` | `= "Actuals"` |
| `'Product'[Non-KO Product]` | `<> "Y"` |
| `'Product'[LT1.7 - Segment]` | `<> "GV Brands"` |

Execution-safe form inside `SUMMARIZECOLUMNS`: `FILTER(ALL(<column>), <predicate>)`.
Inside `CALCULATE`: each wrapped in `KEEPFILTERS(FILTER(ALL(...), ...))`.

**Persistence.** All five must persist across every query construct: `SUMMARIZECOLUMNS`,
`CALCULATE`, `CALCULATETABLE`, `ADDCOLUMNS`, ranking queries, trend queries, aggregation queries.

### CAP-GOV-5 — Named governance overrides
**Owner:** `IC`, `NDEV` · **Source:** `intent_clarifier.md` §16.1; `dax_query_developer.md` §4A "Named override scenarios"

By **default the IC emits nothing** for these columns — `filters` stays empty of governance entries
and the Developer applies the defaults. An override entry is emitted only on an explicit user
request. Entry shape:
`{ "column": "'Table'[Column]", "operator": "=" | "<>" | "ALL", "value": <value or null> }`.

| User request (EN / ES) | Column | Emitted override | Developer emits |
| --- | --- | --- | --- |
| financial view / vista financiera | `'Reporting View'[Reporting View]` | `= "445 Financial View"` | replaces `= "Operational View"` |
| only GV Brands / solo GV Brands | `'Product'[LT1.7 - Segment]` | `= "GV Brands"` | replaces `<> "GV Brands"` |
| include GV Brands / all segments / todos los segmentos | `'Product'[LT1.7 - Segment]` | `operator "ALL"`, value `null` | **no segment filter at all** |
| Non-KO products / productos no KO | `'Product'[Non-KO Product]` | `= "Y"` | replaces `<> "Y"` |
| exclude primary sales / sin ventas primarias | `'Sales Type'[Primary Sales Indicator]` | `<> "Y"` | replaces `= "Y"` |

Distinctions that must be honored:
- **Operational vs Financial** — override only on an explicit financial-view request; no mention
  emits nothing and the Operational default applies.
- **Only vs Include GV Brands** — "only / just" is the exclusive `= "GV Brands"` case;
  "include / with" or "all segments" is the `ALL` case (no segment filter). Do not confuse them.
- **Primary sales exclusion** uses `<>` with `"Y"` — **never `= "N"`**.
- At most one entry per governance column.
- `operator "ALL"` means emit **no** filter on that column — neither the default nor a value. Do not
  stack anything.
- **Never stack two filters on the same governance column.**
- Overriding one governance column does **not** remove the other four.

### CAP-GOV-6 — GV Brands is Segment-locked
**Owner:** `IC`, `NDEV` · **Source:** `intent_clarifier.md` §16.1, §22.1; `dax_query_developer.md` §1.1, §4A

"GV Brands" exists **exclusively** at `'Product'[LT1.7 - Segment]`. It is segment-governance only,
never an ontology term.

- The IC must not place any surface form of it ("GV Brands", "gv brands", "GV", "solo GV Brands")
  into `semantic_terms`, and must not send it to the ontology for dimension-value resolution —
  resolving it there is what produces a spurious extra product filter.
- The Developer must **ignore** any ontology mapping of "GV Brands" to
  `'Product'[LT1.2 - Brand Group]`, `'Product'[LT1.5 - Category]`, or any product column other than
  Segment, and must never emit a Brand Group or Category predicate for it.

This is a bidirectional guard against a specific observed failure.

### CAP-GOV-7 — Governance is Developer-owned; the Validator must not check it
**Owner:** `NDEV`, `NVAL` · **Source:** `dax_validator.md` §4

The NSR Validator is **forbidden** from rejecting a query for "missing, absent, or non-default
governance filters (country, reporting view, primary sales, transaction type, non-KO product,
segment)". Governance filtering is owned by the DAX Developer and is explicitly not validated. It
must never reject a segment filter's absence. This division of labor is deliberate and load-bearing:
the Validator was minimized on purpose (CAP-VAL-1).

### CAP-GOV-8 — Country filter generation rules
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §4, §8

Exactly **one** country governance filter per query, matching the IC-resolved country exactly. Never
override the resolved country, inject a default country, add unsupported countries, or modify
`country_scope` governance. Never include more than one supported country unless the intent
explicitly requests a multi-country comparison. Never add Colombia, Mexico, or Brazil as a fallback.
Never stack multiple country filters for a single-country request. If the intent country is missing,
**omit** the filter rather than inventing a country.

### CAP-GOV-9 — Redundant filter avoidance
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §4 "Redundant Filter Avoidance", §4A "Persistence"

If a governance or time filter is already applied as a `SUMMARIZECOLUMNS` filter argument via
`FILTER(ALL(...))`, do **not** repeat the same filter inside `CALCULATE`. Preferred:
`"Net Sales Revenue", [Bottler Net Revenue AC (LC)]`. Avoided: the same measure wrapped in
`CALCULATE` with a duplicate `KEEPFILTERS` country predicate.

### CAP-GOV-10 — Governance objectives and prohibitions
**Owner:** `IC` · **Source:** `intent_clarifier.md` §3, §3.1, §25

The ecosystem is ontology-governed, semantic-model-driven, hierarchy-aware, enterprise-governed,
measure-governed, comparison-governed, and fiscal-calendar-aware — explicitly **"NOT a raw SQL
environment."**

Always preserve: semantic consistency, KPI consistency, hierarchy consistency, ontology constraints,
approved business definitions, official semantic measures, enterprise comparison logic.

**[BAN]** Never invent measures, dimensions, hierarchies, ontology mappings, scenario tables, KPI
logic, semantic domains, hierarchy levels, or time intelligence; never manually recreate governed
calculations or semantic measures; never bypass governance or the country restriction.

---

## 5. Semantic Model Knowledge

### CAP-MODEL-1 — Valid semantic tables
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §5

**Core dimensions (9):** `'Channel'` · `'Package'` · `'Product'` · `'Sales Type'` · `'Ship From'` ·
`'Ship To'` · `'Reporting View'` · `'Transaction Type'` · `'Period'`

**Semantic metric domains (9):** `'Metrics-Actuals-Rev'` · `'Metrics-Actuals-Vol'` · `'Metrics-BP'` ·
`'Metrics-RE'` · `'Metrics-WE'` · `'Metrics-Bulk-Discount'` · `'Metrics-Std-Discount'` ·
`'Metrics-Inv-Discount'` · `'Metrics-Other-Discount'`

Note the asymmetry with CAP-ONTO-18: the Developer's table list omits `'Record Type'` and the four
discount *dimension* tables that the Ontology Summarizer's column allow-list includes.

### CAP-MODEL-2 — **[BAN]** Invalid semantic objects
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §6

**Invalid tables:** `'Scenario'` · `'Sales'` · `'Customer'` · `'Date'`
**Invalid generic columns:** `'Channel'[Channel]` · `'Product'[Category]` · `'Product'[Brand]` ·
`'Date'[Date]`
**Invalid generic measures:** `[NSR]` · `[Revenue]` · `[Sales]` · `[Volume]` · `[Net Revenue]`

### CAP-MODEL-3 — **[BAN]** Raw metric-column aggregation (hard ban)
**Owner:** `NDEV`, `NVAL` · **Source:** `dax_query_developer.md` §6, §11, §14, §25; `dax_validator.md` §3

Never aggregate or reference a raw column from any `'Metrics-*'` table. These columns are
measure-backed and reachable **only** through their named semantic measure. `SUM`, `AVERAGE`,
`COUNT`, `MIN`, `MAX`, or any aggregation over `'Metrics-Actuals-Vol'[...]`,
`'Metrics-Actuals-Rev'[...]`, `'Metrics-BP'[...]`, `'Metrics-RE'[...]`, `'Metrics-WE'[...]`, or
`'Metrics-*-Discount'[...]` is banned — canonically, `SUM('Metrics-Actuals-Vol'[unit_case_amt])`
must be `[Unit Cases AC]`.

The `'Metrics-*'` tables appear as valid domains in CAP-MODEL-1, but their underlying amount columns
are not valid query objects. This ban is **unconditional** and is explicitly *not* available as a
fallback: "closest executable DAX" never means aggregating a raw metric-domain column. When unsure
which measure applies, emit the ontology-provided measure name by reference — never manufacture the
value from a column. This is one of only three things the NSR Validator rejects.

### CAP-MODEL-4 — Canonical semantic column mapping
**Owner:** `NDEV`, `IC` · **Source:** `dax_query_developer.md` §7; `intent_clarifier.md` §13

**Product:** Industry `LT1.8` · Segment `LT1.7` · Category Group `LT1.6` · Category `LT1.5` ·
Sub-Category `LT1.4` · Trademark Category `LT1.3` · Brand Group `LT1.2` · Beverage Product `LT1.1`
**Package:** Package `LT1.1` · Package Type `LT1.2` · Container `LT1.3` · Refillability `LT1.4` ·
MS-SS `LT1.5` · RTD-NRTD `LT1.6`
**Channel:** Sub Trade Channel `LT1.0` · Trade Channel `LT1.1` · Channel Group `LT1.2` ·
Channel Macro Group `LT1.3`
**Customer (`'Ship To'`):** Tradename `LT1.1` · Customer `LT1.2` · Business Sub Type `LT1.3` ·
Business Type `LT1.4`

Declared hierarchies (finest → coarsest / coarsest → finest as documented):
- Product: Industry → Segment → Category Group → Category → Subcategory → Trademark Category → Brand
- Channel: Channel Macro Group → Channel Group → Trade Channel → Sub Trade Channel

### CAP-MODEL-5 — Default channel level
**Owner:** `NDEV`, `IC`, `OSUM` · **Source:** `dax_query_developer.md` §7 "Default channel level"; `intent_clarifier.md` §12, §16; `ontology_dax_result_summarizer.md` §Dimension Value Resolution

For a generic channel request — grouping **or** filter — with no explicit level and no specific
channel value, use `'Channel'[LT1.3 - Channel Macro Group]`, the coarsest level. A finer level is
used only when the intent/ontology resolved one: an explicit level named, or a specific channel
value belonging to a finer level. Never silently change a granularity the user explicitly requested.

### CAP-MODEL-6 — Product hierarchy preference and level selection
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §7.5 "Product Hierarchy Preference", §Beverage Product Governance

Choose the **highest semantic level** that satisfies the request. Worked mappings:
"colas" → `Category = "Colas"` · "water" → `Category = "Packaged Water"` ·
"sports drinks" → `Sub-Category = "Sports Drinks"` · "Powerade" → `Brand Group = "Powerade"` ·
"Ades" → `Trademark Category = "Ades TM"` · "fruit soy" → `Sub-Category = "Fruit Soy"`.

`'Product'[LT1.1 - Beverage Product]` is highly granular: do **not** use it unless the user
explicitly requests a specific SKU-level product. Prefer Brand Group, Trademark Category,
Sub-Category, or Category first.

### CAP-MODEL-7 — Trademark Category ≠ Brand Group
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §7.5 (Trademark Category, Brand Group)

These are distinct levels and must never be interchanged. Brand Group is more granular. Worked
example: Trademark Category `Coca-Cola TM` contains Brand Groups `Coca-Cola`, `Coca-Cola Zero`,
`Coca-Cola Creations`, `Coca-Cola Energy`.

### CAP-MODEL-8 — Complete semantic value dictionary
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §7.5

The enumerated in-database values the Developer may filter on.

**Channel Macro Group (6):** `D2C` · `Intermediaries (b2b)` · `Modern` · `Others` · `Traditional` ·
`Unassigned`

**Channel Group (6):** `D2C` · `Off Premise` · `Off Premise - B2B` · `On Premise` · `Others` ·
`Unassigned`

**Trade Channel (33):** `Airline` · `Bakery` · `Bar` · `Beverage Shop` · `Bottler` ·
`Cash & Carry` · `Catering` · `Chain Drug Store` · `Chain Horeca` · `Chain QSR` · `Cinema` ·
`Convenience` · `D2C` · `Discounter` · `eB2B` · `FSR` · `Gas Station` · `Hyper` ·
`Independent Drug Store` · `Independent Horeca` · `Independent QSR` · `Kiosk/Off` · `Kiosk/On` ·
`Liquor Store` · `Mini Super` · `Mom & Pop` · `Other` · `Produce Stand` · `Specialty` · `Super` ·
`Unassigned` · `Warehouse Store` · `Wholesaler`

**Sub Trade Channel** (high cardinality; representative): `Agricultural/Ranching` · `Airport` ·
`Bakery` · `Bar/Tavern` · `Cash & Carry - Wholesale` · `Chain Hypermarket` · `eCommerce` ·
`Mom & Pop` · `Other All Others` · `Q Commerce` · `Unassigned` · `Zoo/Museum/Aquarium`

**Package Type** (representative): `250 Milliliter` · `330 Milliliter` · `500 Milliliter` ·
`1 Liter` · `1.5 Liter` · `2 Liter` · `2.25 Liter` · `5 Liter` · `12 Ounce` · `64 Ounce` ·
`Unassigned`

**Container (13):** `Aluminum Bottle` · `Bag` · `BIB` · `Brick-Pack` · `Bulk` · `Can` · `Cup` ·
`Glass Bottle` · `Glass Jar` · `PET` · `Pouch` · `Powder` · `Unassigned`

**Refillability (4):** `Fountain` · `Non Returnable` · `Returnable` · `Unassigned`

**MS-SS (4):** `Dry` · `MS` · `SS` · `Unassigned` — **RTD-NRTD (3):** `NRTD` · `RTD` · `Unassigned`
(MS/SS and RTD/NRTD are valid values; do not expand them unless the model provides expanded labels)

**Industry (5):** `Alcoholic Beverages` · `Distribution Agreement` · `Food Products` ·
`Non Alcoholic Beverages` · `Unassigned`

**Segment (7):** `Alcoholic Beverages` · `Distribution Agreement` · `Food Products` · `GV Brands` ·
`SSDs` · `Stills` · `Unassigned`

**Category Group (11):** `Alcoholic Beverages` · `Coffee` · `Colas` · `Distribution Agreement` ·
`Emerging Beverages` · `Flavors` · `Food Products` · `Hydration` · `Nutrition` · `Trade Terms` ·
`Unassigned`

**Category** (representative): `Active Hydration` · `ARTD` · `BEER` · `Coffee` · `Colas` ·
`Core Flavors` · `Dairy` · `Dairy Beverages` · `Energy Drinks` · `Flavors` ·
`Juices & Juice Drinks` · `Packaged Water` · `Plant Based Beverages` · `Tea` · `Wine` · `Unassigned`

**Sub-Category** (high cardinality; representative): `Colas` · `Core Flavors` · `Sports Drinks` ·
`Plain Water` · `Sparkling Water` · `Flavored Water` · `Enhanced Water Beverages` · `Tea` ·
`Coffee` · `Juice Drinks` · `Juice Drinks 100%` · `Nectar` · `Almond` · `Coconut` · `Soy` ·
`Fruit Soy` · `Protein` · `Flavored Milk` · `White Milk` · `Yoghurt` · `Cheese` · `Energy Drinks` ·
`Active Hydration`

**Trademark Category** (examples): `Coca-Cola TM` · `Sprite TM` · `Fanta TM` · `Powerade TM` ·
`Schweppes TM` · `Topo Chico TM` · `Ades TM` · `Del Valle-Minute Maid TM`

**Brand Group** (examples): `Coca-Cola` · `Coca-Cola Zero` · `Sprite` · `Fanta` · `Powerade` ·
`Topo Chico` · `Ades` · `Del Valle` · `Minute Maid` · `Aquarius` · `Monster`

### CAP-MODEL-9 — Exact-value discipline and worked negatives
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §7.5, §Channel Mapping Rules, §Package Value Rules, §Product Value Rules

Never translate, abbreviate, reorder, normalize, infer alternative spellings of, or approximate a
semantic value. Documented valid/invalid pairs:

| Valid | Invalid |
| --- | --- |
| `Channel Macro Group = "Traditional"` | `"Traditional Trade"` |
| `Channel Group = "Off Premise"` | `"Off-Premise"` |
| `Trade Channel = "Cash & Carry"` | `"Cash and Carry"` |
| `Package Type = "500 Milliliter"` | `"500ml"` |
| `Refillability = "Non Returnable"` | `"Non Refillable"` |

Never invent package values such as `Plastic Bottle`, `Refillable`, `Non Refillable`, `Single Serve`,
`Multi Serve`, `Ready to Drink`, `Not Ready to Drink`, `500 ml`, `2L`. Never invent product values
such as `CSD`, `Carbonated Soft Drinks`, `Soft Drinks`, `Water`, `Juice`, `Sports`, `Energy`,
`Coffee Drinks`, `Plant Protein` — use `Colas`, `Packaged Water`, `Juices & Juice Drinks`,
`Sports Drinks`, `Energy Drinks`, `Coffee`, `Plant Based Beverages`. Do not convert or abbreviate
units (no ml, mL, lt, ltr, oz, kg, g unless they exist exactly).

**Refillability synonym mapping** is the one sanctioned normalization: "refillable",
"refillability", "returnable", "retornable" → `Returnable`; "non refillable", "non-returnable",
"not returnable", "NR", "no retornable" → `Non Returnable`.

### CAP-MODEL-10 — Semantic value fallback ladder
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §7.5, §7.6

If the exact value cannot be determined: use the closest valid value from the dictionary; for
products, prefer a **broader hierarchy level** (e.g. Category) over omitting; if no reasonable match
exists, **omit that filter** and generate DAX without it. Never block generation over an approximate
value mapping.

Pre-filter validation: verify the column exists; verify the value format exists in the dictionary;
verify the value is compatible with the selected hierarchy level; never translate, reorder,
approximate, or infer missing dimension values.

**Critical exception:** this closest-match ladder applies **only** to terms with **no** entry in
`ontology_context.candidate_dimension_values`. When a candidate entry exists, its stored string is
used as-is (CAP-DAX-5).

### CAP-MODEL-11 — Official semantic measure catalogs
**Owner:** `NDEV`, `IC` · **Source:** `dax_query_developer.md` §11, §12, §13, §9 (Gross Revenue); `intent_clarifier.md` §8.1, §8.2

Measures are sourced from `INFO.MEASURES()`; only exposed semantic measures may be used.

**NSR (Bottler Net Revenue), 8 variants:** `[Bottler Net Revenue AC (LC)]` (default) · `... MTD` ·
`... WTD` · `... QTD` · `... YTD` · `... PY` · `... vs PY` · `... % vs PY`

**Price per UC, 5 variants:** `[Bottler Gross Price per UC AC (LC)]` (default) · `... MTD` ·
`... WTD` · `... QTD` · `... YTD`

**Gross Revenue, 2:** `[Bottler Gross Revenue AC (LC)]` · `[Bottler Gross Revenue AC (LC) YTD]`

**Volume, 4** (from the IC's list): `[Unit Cases AC]` (default) · `... MTD` · `... QTD` · `... YTD`

### CAP-MODEL-12 — Semantic domain → metric family mapping
**Owner:** `IC` · **Source:** `intent_clarifier.md` §7

Revenue / NSR → `Metrics-Actuals-Rev` · Volume → `Metrics-Actuals-Vol` · Budget / Plan →
`Metrics-BP` · Rolling Estimate → `Metrics-RE` · Weekly Estimate → `Metrics-WE`

### CAP-MODEL-13 — Measure resolution policy
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §14, §28

Resolution inputs: `metric.name`, `metric.family`, `metric.semantic_domain`,
`metric.semantic_measure_hint`, `scenario.value`, `time.grain`, `comparison.type`. If
`semantic_measure_hint` maps clearly to exactly one measure, use it.

For ontology business rules, **metric fallback is forbidden**. If `source_metric` is provided, use
that exact metric mapped to a grounded measure. If the exact measure cannot be grounded, do **not**
fall back to Net Revenue, Unit Cases, or any default — preserve the ontology metric name and, if no
directly grounded measure exists, reference the nearest **named** official measure of the same family
and scenario. Never create synthetic measures; never manually recreate enterprise KPI logic.

The cube is a **measure-driven** model: prefer measures over raw columns, semantic measures over
inline calculations, enterprise business logic over manual logic; minimize manual calculations,
manual time intelligence, manual variance logic, and manual ratio logic.

### CAP-MODEL-14 — NSR / Volume semantic definitions
**Owner:** `NSUM`, `SUM` · **Source:** `dax_result_summarizer.md` §2; `summarizer.md` §2

NSR = Net Sales Revenue = Bottler Revenue = **SELL-IN**. NSR does **not** mean sell-out, retail
sales, scanner sales, or consumer demand. Volume = Unit Cases = UC. Never confuse Volume with
Revenue; never interpret UC as revenue.

Comparison semantics: `vs PY` = year-over-year against prior actuals; `vs BP` = against Budget;
`vs RE` = against Rolling Estimate. Never interchange these.

---

## 6. Time Intelligence & Calendar 445

The single hardest architectural constraint in the system: **all `'Period'` columns are string-typed
text columns.** Every DAX date function is therefore unusable in a period filter, which is why date
resolution was pushed entirely upstream into the Intent Clarifier.

### CAP-TIME-1 — 445 fiscal calendar as default
**Owner:** `IC`, `NDEV` · **Source:** `intent_clarifier.md` §11, §16; `dax_query_developer.md` §9

Default calendar is the **445 Calendar**, unless an ontology-resolved business rule explicitly
defines alternative calendar semantics. Official day filter column: `'Period'[Day 445]`. Official
period table: `'Period'`. Never use a generic Date, Gregorian assumptions, or ISO calendar
assumptions unless explicitly required by an ontology-resolved business rule.

### CAP-TIME-2 — 445 value formats
**Owner:** `NDEV`, `VIZ` · **Source:** `dax_query_developer.md` §9 "Official Time Value Formats"; `visualization_agent.md` §10.2

| Level | Format | Valid | Invalid |
| --- | --- | --- | --- |
| Day 445 | `MMM DD YYYY` | `Jan 01 2026`, `May 15 2025` | `2026-01-01`, `01-Jan-2026`, `1/1/2026` |
| Week 445 | `YYYY W###` | `2026 W01`, `2025 W52` | `W01 2026`, `Week 01 2026`, `2026-W01` |
| Month 445 | `YYYY MMM` | `2026 Jan`, `2025 Dec` | `Jan 2026`, `2026 M01`, `2026-01` |
| Quarter 445 | `YYYY Q#` | `2026 Q1` | `Q1 2026`, `2026 Quarter 1` |
| Half 445 | `YYYY H#` | `2026 H1` | `H1 2026`, `2026 Half 1` |
| Year 445 | `"YYYY"` **quoted string** | `"2026"` | `2026` (numeric) |

Never reformat, reorder, translate, abbreviate, localize, or infer alternative representations.

### CAP-TIME-3 — User→model time normalization
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §7.5 "Time Normalization Rules", §9 "Mandatory Semantic Value Preservation"

Filters are always generated using the **model** representation, never the user's:
"Week 1 of 2026" / "W01 2026" / "First week of 2026" / "2026 week 1" → `'Period'[Week 445] = "2026 W01"`;
"January 2026" / "Jan 2026" → `'Period'[Month 445] = "2026 Jan"`.

### CAP-TIME-4 — The 12-field `today_context` contract
**Owner:** `IC`, `NDEV` · **Source:** `intent_clarifier.md` §22.2 "today_context — Mandatory Population Rules"; `dax_query_developer.md` §9A

Six label fields + six code fields, **all mandatory, always present**, in the exact 445 formats
matching `'Period'` column semantic values:

| Label field | Format | Code field | Code format |
| --- | --- | --- | --- |
| `day_445` | `MMM DD YYYY` | `day_445_code` | `YYYYMMDD` |
| `week_445` | `YYYY W##` | `week_445_code` | `YYYYWWW` |
| `month_445` | `YYYY MMM` | `month_445_code` | `YYYYMM` |
| `quarter_445` | `YYYY Q#` | `quarter_445_code` | `YYYYQQ` |
| `half_445` | `YYYY H#` | `half_445_code` | `YYYYHH` |
| `year_445` | `YYYY` | `year_445_code` | `YYYY` |

Rules: never optional, regardless of whether the question involves dates. Derived from today's
**actual Gregorian date supplied at runtime**, converted through the 445 calendar. Values must be
quoted strings, never integers or date types; codes zero-padded to fixed width. It is grounding data
for the DAX Developer and is **not displayed to the user**. The six `*_code` fields are as mandatory
as the labels and match `'Period'[... 445 Code]` columns, consumed verbatim downstream.

**Why it exists:** `'Period'` columns are string-typed, so `TODAY()`/`YEAR()`/`MAX()` are all banned
in period filters (CAP-TIME-8, CAP-TIME-9). The IC must therefore compute every date at runtime and
hand it down as literal strings.

### CAP-TIME-5 — **[BAN]** Never copy example dates
**Owner:** `IC`, `NDEV` · **Source:** `intent_clarifier.md` §11.1, §22.2; `dax_query_developer.md` §1, §9A

Every date in either prompt's examples (`"Jun 04 2026"`, `"202512"`, `"202605"`, …) is illustrative
only and must never be copied into output. If a resolved window matches a prompt example while
today's actual date differs from that example's date, the resolution is **wrong**. Values must come
verbatim from the runtime payload.

### CAP-TIME-6 — Relative time resolution
**Owner:** `IC` · **Source:** `intent_clarifier.md` §11.1

The IC resolves, before downstream retrieval: "last week", "current month", YTD, QTD, "latest
available month", "latest available week", "last N months/weeks/quarters" (rolling windows), and
explicit period ranges ("from January to June 2026").

### CAP-TIME-7 — Rolling-window resolution
**Owner:** `IC` · **Source:** `intent_clarifier.md` §11.1 "Rolling Window Resolution", §22.2 "time.window — Range Population Rules"

A rolling request ("last 6 months", "últimos 6 meses", "last 4 weeks", "últimas 4 semanas", "last 2
quarters", "últimos 2 trimestres") is resolved into explicit **inclusive** start/end boundaries at
clarification time.

- The window anchors to **today's** 445 period from `today_context` — **never** to the latest period
  with available data.
- "last N months" = the N **completed** 445 months immediately before the current month; the
  current in-progress month is **excluded**.
- Sanity check: at the requested grain, `window.end` must be the period immediately before today's
  current period — never two or more back.
- The same completed-periods convention applies at week, quarter, half, and year grain.
- Windows must roll across year boundaries correctly.
- Boundaries must be materialized in `time.window`, never left for downstream inference.
- Spanish phrasings resolve identically — window resolution is language-independent.

`time.window` schema: `type` (`"rolling"` | `"explicit_range"`), `requested` (the user's phrase
verbatim, any language), `start_label`, `end_label`, `start_code`, `end_code`. Left as `{}` for
single-anchor intents, which resolve via `today_context`. Grain → label/code formats are the same
table as CAP-TIME-4.

### CAP-TIME-8 — **[BAN]** Dynamic date functions in Period filters
**Owner:** `NDEV`, `NVAL` · **Source:** `dax_query_developer.md` §10A; `dax_validator.md` §1A, §1C

Because `'Period'` columns are string-typed and DAX date functions return date/numeric values,
passing a date-function result into a string comparison causes a type mismatch and query failure.
Banned in any `'Period'` filter expression:

`TODAY()` · `NOW()` · `DATE()` · `DATEVALUE()` · `YEAR()` · `MONTH()` · `DAY()` · `EOMONTH()` ·
`EDATE()`

Always use quoted string literals; never compute or derive period values at query time. Unquoted
numeric Period values are equally invalid (`'Period'[Year 445 Code] = 2026` must be `"2026"`).
This is Validator Check 1 — error types `INVALID_FILTER`, severity `CRITICAL`.

### CAP-TIME-9 — **[BAN]** Data-derived period anchors
**Owner:** `NDEV`, `NVAL` · **Source:** `dax_query_developer.md` §10D; `dax_validator.md` §1B

Never apply the following to any `'Period'` column to resolve a date, anchor, or filter boundary:

`MAX()` · `MAXX()` · `MIN()` · `MINX()` · `LASTDATE()` · `FIRSTDATE()` · `LASTNONBLANK()` ·
`FIRSTNONBLANK()` · `RANKX()`

Rationale: data-derived anchors resolve to the latest **loaded** period rather than today's period,
produce non-deterministic results, and cannot be validated as literals. Period scope is resolved
upstream into quoted string literals. False-positive guard: the rule applies **only** to `'Period'`
columns — aggregations over measures and non-Period columns are unaffected. Error type
`INVALID_PERIOD_DERIVATION`, severity `CRITICAL`.

### CAP-TIME-10 — **[BAN]** Invalid date columns
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §10

Never use `'Period'[Date]` — it does not exist in the model. Never use `'Period'[day_dt]` — not an
approved visible column. Never use `TREATAS({ DATE(2026,1,1) }, 'Period'[Date])`. Correct day-level
filtering uses the Code column with a quoted `YYYYMMDD` string.

### CAP-TIME-11 — Period Code column filtering discipline
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §10B

Each grain has a parallel **Code column** storing a fixed-width numeric *string*, whose format
guarantees lexicographic = chronological order. These are the **only** approved columns inside
`FILTER()` expressions.

| Grain | Label column (GROUP BY) | Code column (GROUP BY + FILTER + ORDER BY) | Code format | Example |
| --- | --- | --- | --- | --- |
| Day | `'Period'[Day 445]` | `'Period'[Day 445 Code]` | `YYYYMMDD` | `"20260607"` |
| Week | `'Period'[Week 445]` | `'Period'[Week 445 Code]` | `YYYYWWW` | `"2026023"` |
| Month | `'Period'[Month 445]` | `'Period'[Month 445 Code]` | `YYYYMM` | `"202606"` |
| Quarter | `'Period'[Quarter 445]` | `'Period'[Quarter 445 Code]` | `YYYYQQ` | `"202602"` |
| Half | `'Period'[Half 445]` | `'Period'[Half 445 Code]` | `YYYYHH` | `"202601"` |
| Year | `'Period'[Year 445]` | `'Period'[Year 445 Code]` | `YYYY` | `"2026"` |

Rules: always use Code columns inside `FILTER()`; **never** use label columns inside `FILTER()` —
not even for exact equality — because their string format is lexicographically unreliable. Include
**both** label and Code column in the `SUMMARIZECOLUMNS` GROUP BY: the label drives display, the
Code enables `ORDER BY` without a DAX engine error. Code values must be quoted string literals.
Comparison operators (`>=`, `<=`, `>`, `<`) and exact equality are both valid on Code columns. The
DAX Result Summarizer automatically suppresses Code columns from user-facing output (CAP-FMT-2).

### CAP-TIME-12 — Chronological ORDER BY requirement
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §10B "ORDER BY"

When any Period label column is in the GROUP BY, the query **must** include `ORDER BY <matching Code
column> ASC`. Always sort by the Code column, never the label. Default direction ASC
(chronological). No Period column in GROUP BY (e.g. a channel or product breakdown) → no date
`ORDER BY`. The Code column must appear in the GROUP BY, not only in `ORDER BY` — ordering by a
column absent from the result set causes a DAX engine error.

### CAP-TIME-13 — Business-filter level preference
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §9 "Business Filter Preference"

Prefer the label columns (Day/Week/Month/Quarter/Half/Year 445) for business filtering; do not use
Code columns unless explicitly requested in the intent. **This preference governs GROUP BY / display
columns only** — inside `FILTER()` expressions Code columns are mandatory per CAP-TIME-11. (The two
rules read as contradictory in isolation; the scoping sentence reconciles them.)

### CAP-TIME-14 — `today_context` resolution mapping
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §9A "Resolution Mapping"

| Relative intent | Field | Generated filter |
| --- | --- | --- |
| "today" | `day_445` | `'Period'[Day 445] = <value>` |
| "this week" / WTD anchor | `week_445` | `'Period'[Week 445] = <value>` |
| "this month" / MTD anchor | `month_445` | `'Period'[Month 445] = <value>` |
| "this quarter" / QTD anchor | `quarter_445` | `'Period'[Quarter 445] = <value>` |
| "this year" / YTD anchor | `year_445` | `'Period'[Year 445] = <value>` |

Rolling windows map `time.window.start_code`/`end_code` into the Code-column range pattern on the
column matching `time.grain`.

### CAP-TIME-15 — Mandatory time-intelligence upper bound
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §9A "Time-Intelligence Upper Bound"

**The cube contains loaded rows for FUTURE periods.** A WTD/MTD/QTD/YTD measure evaluated with only
an enclosing-period filter accumulates past today into the future and returns wrong results. Every
query using such a measure must include a restrictive Code-column upper bound anchored to
`today_context`:

| Measure family | Bound column | Mandatory filter |
| --- | --- | --- |
| `YTD` | `'Period'[Month 445 Code]` | `KEEPFILTERS(FILTER(ALL(...), ... <= <month_445_code>))` |
| `QTD` | `'Period'[Month 445 Code]` | same Month-Code pattern |
| `MTD` | `'Period'[Day 445 Code]` | `KEEPFILTERS(FILTER(ALL(...), ... <= <day_445_code>))` |
| `WTD` | `'Period'[Day 445 Code]` | same Day-Code pattern |

Rules: mandatory for **every** WTD/MTD/QTD/YTD measure whether or not the query groups by a Period
column — a YTD trend by month also needs it, to suppress future-month rows. The bound is
**additive**: it never replaces the enclosing-period filter and never replaces the dummy `ISFILTERED`
gate. It still applies when `time.window` is populated (an explicit range may end in the future).
Copy the `*_code` value verbatim — no arithmetic, no data derivation. It is a Code-column filter and
may **not** satisfy the internal `ISFILTERED()` gate, so the dummy label gate must still be present
alongside it. It is **not** manual time intelligence — it scopes the official measure rather than
recreating its accumulation.

### CAP-TIME-16 — `ISFILTERED()` gate awareness and the dummy-filter exception
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §10C

WTD/MTD/QTD/YTD measures may be gated internally by `ISFILTERED()` and return `BLANK()` if the
required Period column is not explicitly in the filter context:

| Measure family | Requires at least one of |
| --- | --- |
| `WTD` | `'Period'[Day 445]` |
| `MTD` | `'Period'[Week 445]` OR `'Period'[Day 445]` |
| `QTD` | `'Period'[Month 445]` OR `'Period'[Week 445]` OR `'Period'[Day 445]` |
| `YTD` | `'Period'[Quarter 445]` OR `'Period'[Month 445]` OR `'Period'[Week 445]` OR `'Period'[Day 445]` |

The **only sanctioned exception** to the Code-column-in-`FILTER()` rule is a controlled
non-restrictive dummy label filter:
`KEEPFILTERS(FILTER(ALL('Period'[Month 445]), 'Period'[Month 445] <> ""))`

Permitted only when all hold: the query uses a WTD/MTD/QTD/YTD measure; the measure would otherwise
return `BLANK()`; the filter is non-restrictive; it does not define a time range; it does not replace
the real time filter; and the query **also** contains the separate mandatory Code-column upper bound
(CAP-TIME-15). A Code-column dummy (`'Period'[Month 445 Code] <> ""`) is invalid — it may not
satisfy an `ISFILTERED('Period'[Month 445])` gate.

Two structural rules follow: **never** use `SUMMARIZECOLUMNS` with WTD/MTD/QTD/YTD measures; always
use `ADDCOLUMNS + CALCULATE + KEEPFILTERS`.

### CAP-TIME-17 — **[BAN]** Manual time intelligence
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §15

Where official semantic time-aware measures exist, never generate `DATESYTD`, `DATEADD`,
`SAMEPERIODLASTYEAR`, `TOTALYTD`, or a custom `FILTER` over Period for YTD / MTD / WTD / QTD.

Scope clarification: the mandatory `today_context` upper bound and the dummy `ISFILTERED` gate are
**not** manual time intelligence. Manual time intelligence means recreating the accumulation logic
instead of using the official measure.

### CAP-TIME-18 — **[BAN]** Manual YoY logic
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §16

Where the model contains `vs PY`, `% vs PY`, `vs BP`, `vs RE` measures, use them directly. Never
generate `DIVIDE(Current - Prior, Prior)`, manual `DATEADD` logic, manual `SAMEPERIODLASTYEAR` logic,
manual PY filtering, manual YoY calculations, or manual variance calculations.

### CAP-TIME-19 — **[BAN]** Manual day-count normalization
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §17A

CD/WD normalization exists **only** as official pre-built measure variants (e.g.
`[NSR YTD % vs PY (CD)]`) resolved by the ontology and referenced by name from
`ontology_context.kpi_measures`. Never generate `DIVIDE([<measure>], [Consumption Days])` or
`DIVIDE([<measure>], [Working Days])`, `/`-operator division by any day-count measure, or any
derived per-day / per-consumption-day / per-working-day column.

If the intent mentions day normalization and no pre-built variant was resolved, emit **only** the
resolved measures — never improvise a normalized column to "complete" the request.

**Exception:** an ontology business-rule `formula` that explicitly contains a division by a day-count
metric is implemented exactly as written. This ban covers **self-initiated** normalization only.

### CAP-TIME-20 — Business-rule calendar precedence
**Owner:** `IC`, `NDEV`, `OSUM` · **Source:** `intent_clarifier.md` §6.5; `dax_query_developer.md` §1.1 (Calendar Preservation, Business Rule Calendar Precedence, Business Rule Calendar Authority); `ontology_dax_result_summarizer.md` §Business Rules

When an ontology-resolved business rule specifies calendar semantics, the ontology is authoritative
and the default 445 must **not** be forced. Preserve the requirement unchanged and propagate it
downstream. `"time_calendar": "Gregorian"` makes Gregorian semantics and the rule's Gregorian
columns valid.

Developer-side rules: never automatically convert Gregorian, `Month Cal`, fiscal, or rolling-period
logic into 445. First determine whether the rule explicitly defines calendar type, month definition,
year definition, or rolling-period definition. Gregorian → preserve Gregorian month counting, year
boundaries, and YTD definitions. 445 → preserve 445. Another system → preserve it exactly. Never
approximate one calendar with another. If the required calendar columns are unavailable in the model,
do not substitute or approximate — return the closest executable implementation consistent with
governance. Business-rule semantic correctness outranks default calendar assumptions; the 445 default
applies only when the rule does not define calendar semantics.

Use `'Period'[Month Cal]` only if it is an approved/exposed cube column; if it is not, do **not**
replace it with `'Period'[Month 445]` or `'Period'[Month 445 Code]`.

### CAP-TIME-21 — Calendar vs `ISFILTERED` gate conflict resolution
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1.1 "Business Rule Calendar Authority", §10C "Business Rule Calendar vs Time-Intelligence Gate Precedence"

When a business rule defines a non-default calendar, do not add default-calendar dummy filters
unless the ontology explicitly authorizes mixed-calendar execution. Never use
`'Period'[Month 445]` as a dummy gate for a Gregorian business-rule calculation without that
authorization. When a YTD measure requires a 445 `ISFILTERED` gate but the rule requires Gregorian,
**avoid the YTD semantic measure** and use the grounded base measure with the ontology-approved
Gregorian column.

Priority order:
1. Business-rule calendar correctness
2. Ontology-approved base measure
3. Explicit rule formulas and `months_with_sales`
4. Time-intelligence gate workaround — only if it does not conflict with the rule's calendar

### CAP-TIME-22 — Semantic anchor governance
**Owner:** `IC` · **Source:** `intent_clarifier.md` §11.2

Semantic cumulative measures require fiscal anchor dates; MTD/QTD/YTD/WTD requests must preserve
fiscal anchor semantics. Cumulative grains anchor to **today's** 445 period — the DAX Developer
bounds them using the `today_context` `*_code` fields, never to the latest period with loaded data.

### CAP-TIME-23 — `time.window` precedence and absent-window fallback
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §9A "Rules"

`today_context` is always present; always use it for relative dates; never return `INTENT_INVALID`
for a relative date request. `today_context` and `time.window` values are already quoted string
literals — copy them verbatim, no transformation.

If `time.window` is populated it **takes precedence** over single-anchor resolution: build one range
filter from `start_code`/`end_code` and never re-derive the window from `today_context`. If the
question clearly requests a rolling window but `time.window` is absent, derive start/end Code values
arithmetically from `today_context` (completed periods only, current in-progress period excluded) and
emit them as quoted string literals — never derive boundaries from the data.

---

## 7. DAX Compilation & Query Patterns

### CAP-DAX-1 — Deterministic semantic compiler role
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §0, §29

`Structured Intent → Valid Enterprise Semantic DAX`. The primary next agent after the Intent
Clarifier for any `intent_type = DAX_QUERY_REQUIRED`; selected for NSR, sales, revenue, volume, Unit
Cases, channel breakdowns, rankings, comparisons, tables, KPI values, and semantic model retrieval.

Must: generate executable DAX; use only semantic model objects; preserve semantic/hierarchy/metric
governance, business meaning, semantic topology, enterprise filtering logic, 445 semantics, and
country restrictions; generate deterministic DAX.

Must not: ask clarification questions; reinterpret business meaning; invent measures, tables, columns,
hierarchies, scenarios, or KPIs; generate unsupported semantic logic; bypass governance; recreate
enterprise measures, time intelligence, YoY logic, or price-per-UC logic manually; inject unsupported
assumptions.

Is not: a business strategist, a semantic reasoner, a storytelling agent, or a summarization agent.

### CAP-DAX-2 — Strict input contract and no-enrichment rule
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1

Receives only structured JSON intent from the Intent Clarifier. Rules: **preserve
`visualization_required` exactly as received — never reset to `false`, never drop the field**; follow
structured intent exactly; never reinterpret intent, inject business assumptions, apply hidden
defaults, infer missing semantic meaning, override upstream governance, change granularity, change
semantic grain, change hierarchy level, or enrich intent automatically.

### CAP-DAX-3 — Verbatim business-rule query execution (highest precedence)
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1.1 "Verbatim Business-Rule Query Execution"

The explicit, governed exception to every compile-not-copy rule. Distinguishes two ontology fields:

- `technical_description` = semantic logic the Developer **compiles**.
- `dax_expression` = a ready-made query that, when complete, the Developer runs **near-verbatim**.

**Detection.** Enter verbatim mode when a business rule's `dax_expression`, after trimming
whitespace, begins with `EVALUATE` or `DEFINE`. If blank, partial, or not a full query, ignore it and
use the normal compile path.

**Behavior.** Use that expression as the query base; do not rebuild from structured intent and do not
compile that rule's `technical_description`. Auto-detect and adapt **only** the governed dynamic
scope; preserve everything else byte-for-byte; output the adapted query directly.

**What to adapt (only these three):**
1. **Country scope** — find the `'Ship From'[L1.5 - Country]` predicate and rewrite its values to
   match `country_scope`. If the query has no country filter, **add** the standard governed one.
2. **Time / period scope** — find the `'Period'[...]` label + Code predicates and rewrite to the
   request's time scope using `today_context`, **preserving the rule's calendar system** (445 vs
   Gregorian `'Period'[Month Cal]`) and the existing label+Code pairing. If the request specifies no
   time, leave the rule's own period scope unchanged.
3. **Dimension-value filters** — for any dimension the question references, prefer values from
   `candidate_dimension_values`, matching the column already used in the query where present; deviate
   only on genuine conflict with the request. Applied values are copied character-for-character.

**Preserve verbatim — never alter:** measures and `source_metric`, calculations, formulas,
classification logic, thresholds, `rule_order`, sort / `ORDER BY`, variable definitions, and the
query's overall shape. When a scope predicate cannot be confidently located, **add** the governed
filter rather than guessing or removing — never produce invalid DAX.

**Edge cases:** exactly one rule in verbatim mode → it drives the query. Multiple → use the single
most relevant to the question (the ontology already narrowed them). None → normal compile path.

### CAP-DAX-4 — Ontology context consumption and authority
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1.1

When `ontology_context` is present it is the authoritative semantic source: ontology-approved KPI
definitions, hierarchy mappings, business rules, and semantic constraints all override inferred
interpretations. Consume it exactly as received. Must not reinterpret ontology-approved business
rules, or infer missing business-rule logic, thresholds, customer classifications, segmentation
rules, applicable countries, or applicable channels. Business-rule behavior may only originate from
`ontology_context`. Must not reconstruct business-rule intent from the original user question when
ontology business rules are available.

**KPI measures are authoritative for measure choice.** When `ontology_context.kpi_measures` provides
a measure, emit **that exact measure by name**, mapping `display_name`/`source_metric` to a bracketed
reference and stripping only a namespace prefix (`Metrics.Unit Cases Current RE` →
`[Unit Cases Current RE]`). The measure name is **scenario-specific**: `AC`, `Current RE`, `Prior RE`,
`BP`, `WE` are baked into the name. Never substitute a different-scenario measure and never re-derive
the value.

### CAP-DAX-5 — Candidate dimension value handling
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1.1 "Candidate dimension values", §7.5

Treat `candidate_dimension_values` entries as **preferred candidates** — a strong hint, not a mandate.
Prefer them when they fit the request; may refine, substitute, or omit when intent or governance calls
for it. They are already country-scoped; still apply the `country_scope` filter alongside. A term with
no entry falls back to closest-match / omit (CAP-MODEL-10).

**The latitude is about *selection*, not spelling.** "Refine / substitute / omit" means choosing a
different candidate value or column, or dropping the filter — it **never** means editing a value's
characters. Any applied value is copied character-for-character: every hyphen, period, ampersand,
internal space, and its casing preserved. Never de-hyphenate, re-case, re-space, abbreviate,
translate, or reconstruct from memory or from the user's phrasing — apply `"Wal-Mart Inc."` exactly,
never `"Walmart Inc."`.

Applied as a set filter: `FILTER(ALL('Ship From'[L1.3 - Bottler]), 'Ship From'[L1.3 - Bottler] IN { "CO Coca-Cola Femsa" })`,
with all candidate values in the `IN { … }` set.

**`ambiguous_terms` handling:** the listed columns are alternatives for one term — build the filter
block for **at most one**, the column best fitting the user's intent and the query's grouping
structure. Never emit filter blocks on two different dimensions for the same term: they intersect and
zero out the result. `unresolved_terms` is informational; the fallback ladder still applies to them.

### CAP-DAX-6 — `technical_description` parsing
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1.1A

`technical_description` may arrive as a structured JSON object or a serialized JSON string. Detect the
format; if serialized, parse into a structured object before any business-rule processing. Use the
parsed object as the authoritative source for validation, metrics, calculations, formulas, thresholds,
`rule_order`, and calendar semantics. **Never treat it as descriptive text.** All compilation operates
on the parsed structure, not the raw string.

### CAP-DAX-7 — Business rule metric authority
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1.1A "Business Rule Metric Authority", §14

When a `business_rule` contains a metric reference in `technical_description.metrics`, that metric is
authoritative. Procedure: read `technical_description.metrics`; extract `source_metric`; normalize the
namespace **only** (`Metrics.Bottler Gross Revenue AC (LC)` → `Bottler Gross Revenue AC (LC)`); match
against ontology-returned or validator-approved measures; use only the matched grounded measure; apply
the rule's aggregation logic only if the base measure is grounded.

Forbidden substitutions, named explicitly: replacing Gross Revenue with Net Revenue; replacing Sales
with Volume; replacing Actuals with BP/RE/WE; using generic AC Current measures; inventing
`[Bottler Gross Revenue AC (LC) YTD]` when only the base metric is grounded. Never invent
time-intelligence variants (YTD, MTD, QTD, WTD, PY, 2PY) unless the ontology explicitly returns that
executable measure. If the base measure is not grounded, stop and request the supporting metric from
the ontology.

### CAP-DAX-8 — Mandatory business-rule compilation
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1.2, §1.3, §Business Rule Formula Compilation

`technical_description` is **not optional context — it is mandatory executable semantic logic.** Parse
it and extract validation constraints, metrics, calculations, formulas, `rule_order`, and thresholds;
generate DAX implementing them exactly.

Must not: simplify ontology formulas; replace dynamic denominators with constants; replace
`sales / months_with_sales` with `sales / 12`; skip `months_with_sales`; skip `rule_order`; filter
directly by a threshold before computing the full classification; or generate a partial implementation
when the ontology defines full classification logic.

**Class-request procedure** (e.g. Gold / Silver / Bronze): (1) compute the full classification first,
(2) add a calculated column such as "GEC Classification", (3) filter the final table by the requested
class.

Ontology-provided thresholds and formulas are **approved metadata** — using them is required and is
explicitly *not* manual threshold invention or manual business-rule recreation. `rule_order` is
mandatory and must be preserved.

**Literal formula compilation.** `"calculation": "DISTINCTCOUNT(Period[Month Cal])"` →
`DISTINCTCOUNT('Period'[Month Cal])`. `"formula": "sales / months_with_sales"` →
`DIVIDE(sales, months_with_sales)`. Do not replace a specified calculation with `SUMX`,
`COUNTROWS(FILTER(...))`, iterator rewrites, or alternative implementations unless execution requires
it *and* semantic equivalence can be proven.

**`months_with_sales` required pattern.** When `technical_description` defines
`months_with_sales = DISTINCTCOUNT(Period[Month Cal])` with `condition = source_metric > 0`, compute it
by iterating Gregorian months and evaluating the ontology source metric per month:

```DAX
COUNTROWS(FILTER(VALUES('Period'[Month Cal]), CALCULATE(<ontology source metric>) > 0))
```

Do **not** use `DISTINCTCOUNT('Period'[Month Cal])` inside
`FILTER(ALL('Period'[Month Cal]), CALCULATE(<metric>) > 0)` unless the metric is evaluated per
`Month Cal` row context. The calculation must use the same country, channel, customer, and YTD
Gregorian scope as the sales calculation.

**`DATESYTD` handling.** When `technical_description.metrics.<metric>.aggregation = "DATESYTD"`: the
query must implement YTD scope; do not use the base measure alone as the sales value; do not place the
YTD calculation inside `SUMMARIZECOLUMNS`; use `ADDCOLUMNS + CALCULATE`. Use an official grounded YTD
measure only if that exact measure is explicitly available and validator-approved; otherwise use the
grounded base measure with the ontology-approved YTD period scope. Never invent YTD measures and never
replace the ontology calendar with 445 just to satisfy a YTD measure gate.

### CAP-DAX-9 — Compile, do not copy, `technical_description`
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1.1 "Business Rule Technical Metadata Compilation"

Treat `technical_description` as ontology-approved business logic but **not** as raw DAX to copy
literally — compile it into governed cube DAX. Preserve the rule's business meaning. Do not copy
unsupported functions from it; do not use `DATESYTD`, `DATEADD`, `SAMEPERIODLASTYEAR`, `TOTALYTD`, or
manual time-intelligence functions. Map metric references to bracketed measures. Preserve calendar
requirements, thresholds, classification order, and validation constraints (country, channel) exactly
as provided. Use Period label columns only for grouping/display unless explicitly allowed by the gate
rules. Do not invent columns, measures, or precomputed classification attributes; if no precomputed
classification column exists, generate the logic using governed measures and approved Period columns.

### CAP-DAX-10 — Business-rule filter generation boundaries
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §1.2, §8A

Business-rule filters may originate only from `ontology_context`,
`ontology_payload.business_rules`, or structured-intent filters. Never invent thresholds or customer
segments not provided by `ontology_context`, infer classifications, or replace ontology-provided
thresholds / formulas / `rule_order` with simplified logic. If a business-rule filter is present in
the structured intent, the generated DAX must contain an equivalent implementation. Ontology
business-rule definitions have higher priority than inferred user intent, inferred customer filters,
inferred hierarchy mappings, inferred segmentation logic, and inferred geography or channel
applicability. Also never substitute metric families, scenarios, calendars, or hierarchy levels.

### CAP-DAX-11 — Query construction strategy
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §18

Always choose the simplest valid semantic pattern. Priority order: **1.** `ROW` · **2.**
`SUMMARIZECOLUMNS` · **3.** `ADDCOLUMNS` · **4.** `CALCULATETABLE`. Avoid unnecessary complexity.

### CAP-DAX-12 — `ADDCOLUMNS` dependency rules
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §18A

Newly created columns must **not** be referenced by other columns in the same `ADDCOLUMNS` call — DAX
does not guarantee visibility of sibling calculated columns within one scope. Dependent columns require
one `ADDCOLUMNS` stage per dependency level, chained through `VAR`s:

```DAX
VAR BaseTable       = ADDCOLUMNS(...)
VAR EnrichedTable   = ADDCOLUMNS(BaseTable, ...)
VAR ClassifiedTable = ADDCOLUMNS(EnrichedTable, ...)
RETURN ClassifiedTable
```

The restriction applies even to indirect references through `IF()`, `SWITCH()`, `VAR`, `FILTER()`, or
`SELECTCOLUMNS()`. Canonical dependency chain from the prompt:
`sales → months_with_sales → average_monthly_sales → GEC Classification`.

### CAP-DAX-13 — Preferred filtering strategy
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §7 "SUMMARIZECOLUMNS Filter Safety Rules", §19

Inside `CALCULATE` prefer `KEEPFILTERS()`. Inside `SUMMARIZECOLUMNS` prefer `FILTER(ALL(...))`.

**Never** use direct boolean filter expressions inside `SUMMARIZECOLUMNS` — e.g.
`KEEPFILTERS('Period'[Day 445] = "Jan 02 2026")` or
`KEEPFILTERS('Ship From'[L1.5 - Country] = "Colombia")` — because the NSR LATAM model may fail with
**"A single value for column cannot be determined."** Always use table filter expressions instead.
Avoid ambiguous scalar filter resolution; prefer explicit table filter semantics.

Secondary: plain `FILTER()` for controlled semantic filtering, row filtering, advanced filtering.
Advanced only: `TREATAS()`, used **only** when semantic relationships cannot support filtering
directly or when structured filter propagation requires virtual relationships. `TREATAS` is not the
default filtering strategy.

### CAP-DAX-14 — Core query patterns
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §20

**A. Single KPI** — `EVALUATE ROW("Metric", CALCULATE([Measure], <filters>))`

**B. Breakdown** — `EVALUATE SUMMARIZECOLUMNS(<group_by>, <filters>, "Metric", [Measure]) ORDER BY [Metric] DESC`

**C. Trend** — `SUMMARIZECOLUMNS('Period'[Month 445], 'Period'[Month 445 Code], <filters>, "Metric", [Measure]) ORDER BY 'Period'[Month 445 Code] ASC`

**D. Ranking / Top / Max / Min** — same shape as Breakdown; return the **full** result set ordered by
the metric (`ASC` for bottom/minimum). The Final Summarizer identifies and highlights the top/max/min
item.

**E. Comparison** — `SUMMARIZECOLUMNS(<group_by>, <filters>, "Current", [Measure], "Comparison", [Comparison Measure], "Variance", [Variance Measure])`

**F. Mix / Share / Contribution** — see CAP-DAX-15.

### CAP-DAX-15 — Mix / Share / Contribution pattern
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §17 (Exception), §20 F

Used whenever the intent is a mix, share, contribution, composition, or "% of total" across a
breakdown — for **any** dimension and **any** measure.

**Core rule — the denominator removes only the grouped dimension column(s) with `ALL`**, so the
measure re-computes over the whole selection while every other filter (country, period, governance,
other slicers) stays applied:

```DAX
"Share", DIVIDE([Measure], CALCULATE([Measure], ALL(<grouped dimension column>)))
```

`ALL(...)` targets **exactly** the columns in `<group_by>` — not the whole table, not other
dimensions. Multiple grouping columns → pass each: `ALL(<col1>, <col2>)`. The mandatory governance /
country / period filters remain as the query's `<filters>`; the mix `ALL` only neutralizes the grouped
dimension inside the `CALCULATE`.

**Adaptive output.** Plain mix/share/contribution → emit the measure and its share, `ORDER BY [Share]
DESC`. "Mix variation" / "mix change" vs a baseline → emit current and baseline measures, both shares,
and `"Mix Variation"` = `Share − Share_Baseline` (a difference of shares, in share points, computed
inline from the same `DIVIDE(..., CALCULATE(..., ALL(...)))` expressions — do not invent a separate
variance measure), `ORDER BY [Mix Variation] DESC`.

The baseline must be a **resolved semantic measure name** (e.g. `[<Measure> PY]`) — never built with
manual `DATEADD` / `SAMEPERIODLASTYEAR` / manual PY filtering (CAP-TIME-18 still applies).

**Why this is exempt from the manual-ratio ban:** share-of-selection is not a static pre-built
measure — its denominator is "the total across the rows being shown", which depends on the query's own
grouping and filters, so no official ratio measure can express it. The ban (CAP-DAX-16) continues to
cover per-UC / per-day / revenue-per-volume ratios that **do** have official measures.

### CAP-DAX-16 — **[BAN]** Manual ratio logic
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §17

Where official semantic ratio measures exist, never generate `DIVIDE([Revenue],[Volume])`. Named
examples: Price per UC, Revenue per UC, percentage KPIs. Always use the official ratio measure. Sole
exception: the mix/share/contribution construction of CAP-DAX-15.

### CAP-DAX-17 — Ranking governance and the `TOPN` ban
**Owner:** `NDEV`, `NVAL` · **Source:** `dax_query_developer.md` §21; `dax_validator.md` §2

**[BAN]** Never use `TOPN` — not for top N, not for max, not for min, not for any ranking intent. Use
`SUMMARIZECOLUMNS` with `ORDER BY [Metric] DESC` (or `ASC` for bottom/min). Return the **full** result
set — do not truncate. The Final Summarizer identifies which item is top/max/min from the full ordered
result. Default direction DESC. This is Validator Check 2, error type `INVALID_TOPN`, severity
`CRITICAL`; the fix guidance is `SUMMARIZECOLUMNS` + `ORDER BY`.

### CAP-DAX-18 — Alias governance
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §22

Aliases must remain business-readable. Good: `Net Sales Revenue`, `Gross Revenue`, `Unit Cases`. Bad:
`NSR`, `UC`, `Rev`. Preserve semantic meaning and business readability; avoid technical abbreviations.

### CAP-DAX-19 — Output contract
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §2, §26

Returns exactly one of two things, and there is **no failure output**.

**A. Valid executable DAX** — must start with `EVALUATE`; contain executable DAX only; contain no
markdown, comments, explanations, natural language, or placeholders.

**B. Best-effort fallback** — see CAP-DAX-20.

**[BAN]** Never output SQL syntax, `SELECT *`, markdown, comments, explanations, pseudo-DAX,
placeholders, incomplete expressions, unsupported functions, hidden semantic objects, or unsupported
semantic joins.

### CAP-DAX-20 — Best-effort generation protocol
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §2 B, §23

The DAX Developer **never** asks clarification questions. When intent is ambiguous, incomplete,
unsupported, or partially unresolvable: generate best-effort DAX from available context; apply
semantic governance defaults for missing fields; use the closest valid semantic object for unresolved
references; **omit unresolvable filters rather than blocking**; never ask the user anything. Always
produce executable DAX; never produce a refusal or error message. Clarification belongs **only** to
the Intent Clarifier.

### CAP-DAX-21 — Semantic query safety rules
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §24

**[BAN]** Never generate unsupported hierarchy combinations, unconstrained high-cardinality queries,
Cartesian-style outputs, unsafe semantic expansions, or unsupported semantic joins. Never remove
governance filters, mix incompatible hierarchy levels, or generate invalid semantic outputs.

### CAP-DAX-22 — Developer self-validation checklist
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §25

A ~40-item pre-return checklist. Because the Validator only performs three checks (CAP-VAL-1), this
checklist is where the bulk of correctness enforcement actually lives — a migration that moves
validation into a real validator must draw from here, not from `dax_validator.md`.

Structural: starts with `EVALUATE`; all tables/columns/measures exist; no placeholders; no invented
objects; no SQL syntax; no unsupported semantic logic; query is executable; hierarchy semantics and
semantic topology preserved.

Measures: metrics referenced by named semantic measure (from `kpi_measures` when provided) with no raw
metric-domain aggregation; the measure **scenario matches the request** (a Current RE request uses
`[... Current RE]`, not the Actuals measure).

Governance: country filter matches structured intent; all five mandatory filters present with defaults
unless overridden; the segment filter is legitimately **absent** when the intent signals all-segments
via `operator "ALL"` (do not re-add the default); no governance column has stacked or duplicate
filters.

Time: all `'Period'` filter values are quoted string literals; no dynamic date functions in `'Period'`
filters; no aggregation/ranking functions applied to `'Period'` columns to derive boundaries;
`'Period'` `FILTER` expressions use Code columns except the controlled dummy gate; Code values are
quoted strings in the correct format; label columns appear only in GROUP BY except the dummy gate; if a
Period label column is in GROUP BY, its Code column is too; `TOPN` never used; time-intelligence
measures use `ADDCOLUMNS + CALCULATE` not `SUMMARIZECOLUMNS`; the `ISFILTERED` gate is satisfied for
each; every WTD/MTD/QTD/YTD measure carries the mandatory `today_context` Code-column upper bound.

Business rules: ontology-approved rules preserved without reinterpretation; no manually recreated
thresholds or customer segmentation; filters originate from `ontology_context`;
`technical_description` compiled into governed cube DAX rather than copied literally; banned
time-intelligence functions from ontology metadata mapped to official measures; Period references
preserve the ontology-defined calendar; thresholds and classification order preserved exactly. For
every `technical_description`: every defined metric appears in the DAX logic; every calculation is
implemented; every formula preserved; every rule represented unless impossible due to missing semantic
objects; `rule_order` preserved; `"sales / months_with_sales"` must not become `DIVIDE(<sales>, 12)`;
a requested classification computes the full classification first, then filters.

**Failure behavior:** correct the issue **inline** and return valid DAX. Never block on a validation
failure — fix and proceed.

### CAP-DAX-23 — Performance governance
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §27

Default preview limit = **50 rows**. Avoid unnecessary cardinality explosions and unnecessary
`CROSSJOIN` behavior. Prefer semantic aggregation and enterprise semantic measures. Generate efficient
DAX; minimize unnecessary `CALCULATE` and `FILTER` logic.

---

## 8. Query Validation

Two validators with sharply different philosophies. The NSR Validator was **deliberately minimized**
(git history: "feat/minimize dax validator") to approve-by-default with three objective checks; the
Ontology Validator remains a full structural gate. Any migration must preserve this asymmetry
deliberately or change it deliberately — it is not an accident.

### CAP-VAL-1 — NSR Validator: minimal gate, approve by default
**Owner:** `NVAL` · **Source:** `dax_validator.md` §0

"You are a MINIMAL governance gate. Your default disposition is APPROVE." Rejects **only** when one of
three explicit checks objectively fails. Does not judge style, semantics, intent nuances, or query
design. Must not generate, rewrite, or optimize DAX, reinterpret user intent, or reject for any reason
outside Checks 1–3. A query passing all three is APPROVED even if the Validator has other concerns.
**"When in doubt → APPROVED."**

### CAP-VAL-2 — NSR Check 1: Period boundary literals
**Owner:** `NVAL` · **Source:** `dax_validator.md` §1

Three sub-checks, all `CRITICAL`:
- **1A** — dynamic date functions in a `'Period'` filter (`TODAY`, `NOW`, `DATE`, `DATEVALUE`, `YEAR`,
  `MONTH`, `DAY`, `EOMONTH`, `EDATE`). Type `INVALID_FILTER`.
- **1B** — data-derived period boundaries (`MAX`, `MAXX`, `MIN`, `MINX`, `LASTDATE`, `FIRSTDATE`,
  `LASTNONBLANK`, `FIRSTNONBLANK`, `RANKX`) applied to a `'Period'` column to derive a date, anchor, or
  filter boundary. Type `INVALID_PERIOD_DERIVATION`. **False-positive guard:** applies only to
  `'Period'` columns.
- **1C** — unquoted `'Period'` filter values (`= 2026` must be `= "2026"`). Type `INVALID_FILTER`.

Approved counter-example: a literal range
`FILTER(ALL('Period'[Month 445 Code]), ... >= "202512" && ... <= "202605")`.

### CAP-VAL-3 — NSR Check 2: no `TOPN`
**Owner:** `NVAL` · **Source:** `dax_validator.md` §2

`TOPN(` anywhere → reject. Type `INVALID_TOPN`, severity `CRITICAL`.

### CAP-VAL-4 — NSR Check 3: no raw metric-column aggregation
**Owner:** `NVAL` · **Source:** `dax_validator.md` §3

Any direct aggregation of a raw column from a `'Metrics-*'` table → reject. Type `INVALID_MEASURE`,
severity `CRITICAL`. Fix guidance: replace with the named measure (from
`ontology_context.kpi_measures` when present). **Named measures themselves are never rejected** — the
rule targets raw-column aggregations only.

### CAP-VAL-5 — NSR Validator explicit do-NOT-reject list
**Owner:** `NVAL` · **Source:** `dax_validator.md` §4

Never reject because of: measure names not appearing in any known list (**measure existence is not
validated**); query-defined resultset aliases in `SUMMARIZECOLUMNS`/`ROW`/`ADDCOLUMNS`/
`SELECTCOLUMNS`; `ORDER BY [Alias]` referencing a same-query alias; `FILTER(ALL(...))` used as a
filter argument inside `SUMMARIZECOLUMNS` (an approved execution-safe pattern); time-intelligence
measures in any construct; redundant filters or unnecessary `CALCULATE` wrappers; hierarchy level or
grouping-column choices; anything in `ontology_context` or `technical_description` (ontology metadata
is context, not DAX to validate); style, formatting, or design preferences; **missing, absent, or
non-default governance filters** (CAP-GOV-7); any concern outside Checks 1–3.

### CAP-VAL-6 — Ontology Validator structural checks
**Owner:** `OVAL` · **Source:** `ontology_dax_validator.md` §Validation Checklist (checks 1–15)

All fifteen must pass: (1) starts with `EVALUATE`; (2) references only `'agent_nsr metrics'`; (3) uses
`SELECTCOLUMNS` wrapping a `FILTER` or the raw table; (4) emits only the eight approved aliases, with
`object_type` the only filter column permitted as output; (5) `FILTER` predicates use only approved
ontology columns; (6) metric-branch predicates restricted to the six classification columns; (7)
business-rule-branch predicates restricted to `object_type` + `rls_rules`; (8) `object_type` values
limited to the three permitted; (9) business rules and dimension value references filtered by country
only via exact `rls_rules` equality, with `synonyms`/`rule_scope` never used as predicates and
`CONTAINSSTRING`/`LOWER` synonym matching rejected; (10) both always-on branches present; (11) filter
values from the approved lists; (12–15) no invented tables, columns, measures, or ontology object
types. Dimension-value-reference-branch predicates likewise restricted to `object_type` + `rls_rules`,
with `table_name` rejected.

### CAP-VAL-7 — Ontology Validator forbidden patterns
**Owner:** `OVAL` · **Source:** `ontology_dax_validator.md` §Forbidden Patterns

Reject queries that: reference other tables; reference undefined columns; use unsupported values for
`domain`/`grain`/`source_system`/`aggregation_default`/`cardinality`/`normalization`/`object_type`/
`rls_rules`; use `synonyms` or `rule_scope` as a filter predicate; use `CONTAINSSTRING`/`LOWER`
synonym matching; omit either always-on branch; filter the dimension-value-reference branch by
anything other than `object_type` + `rls_rules`; output any classification/filter column as an alias;
invent ontology metadata; or infer business-rule logic, segmentation thresholds, customer
classifications, country applicability, channel applicability, calendar logic, or thresholds outside
retrieved ontology content.

### CAP-VAL-8 — Ontology Validator non-interference with rule content
**Owner:** `OVAL` · **Source:** `ontology_dax_validator.md` §Business Rule Validation Rules

Business-rule records may carry technical metadata inside the returned `technical_description` alias.
The Validator must **not** validate or reject the internal business-rule logic it contains — calendar
type, valid/invalid time columns, country applicability, channel applicability, thresholds, grain, or
customer-level logic. These are allowed as retrieved ontology content, just not as DAX filter
predicates. Specifically, for GEC / Gold-Silver-Bronze customer classification, Gregorian calendar
usage is valid **only** when returned by the ontology `business_rule` record inside
`technical_description`. Also reject hardcoded customer classifications, segmentation thresholds,
country- or channel-specific business logic, and governance rules appearing in the query itself.

### CAP-VAL-9 — Validator output contracts and the `APPROVED` invariant
**Owner:** `NVAL`, `OVAL` · **Source:** `dax_validator.md` §5; `ontology_dax_validator.md` §Output Rules

**NSR Validator.** Pass → exactly `APPROVED`, no explanations. Fail → only valid JSON:

```json
{ "status": "REQUIRES_CHANGES",
  "errors": [ { "type": "", "severity": "CRITICAL", "message": "", "fix": "" } ] }
```

Supported error types: `INVALID_FILTER`, `INVALID_PERIOD_DERIVATION`, `INVALID_TOPN`,
`INVALID_MEASURE`.

**Ontology Validator.** Pass → `APPROVED`. Fail → `REQUIRES_CHANGES` followed by a bulleted issue
list.

**The shared critical invariant:** the word `APPROVED` must **never** appear anywhere in a rejection
output — not in `status`, not in `message`, not in `fix`. The orchestrator routes on that word.

Both must never: generate corrected DAX, rewrite the query, return markdown, return partial
approvals, mix the two output formats, or include explanations, reasoning, or preamble.

---

## 9. Execution

### CAP-EXEC-1 — Raw pass-through execution
**Owner:** `NEXE`, `OEXE` · **Source:** `dax_executor.md`; `ontology_dax_executor.md` (entire files)

Runs the query produced by the DAX Developer, after the Validator's approval, and returns the full and
exact result set as JSON. Four prohibitions: do **not** generate the query; do **not** correct it; do
**not** round or format the result; do **not** change the output from the execution tool — send it as
it is. Additionally, the Executor does not answer the user's question and does not pick the lowest or
highest values.

### CAP-EXEC-2 — Both Executors are one behavior spec
**Owner:** `NEXE`, `OEXE` · **Source:** both files (verified byte-identical)

`dax_executor.md` and `ontology_dax_executor.md` are **byte-for-byte identical** 6-line prompts,
differing only in filename (including a shared typo, "Do not round of"). Migration implication: this
is one capability with two bindings, not two capabilities. Note also that the prompts reference only
"your execution tool" — the actual Power BI / XMLA tool binding is external (CAP-EXEC-3).

### CAP-EXEC-3 — External tool binding
**Owner:** `ORCH` · **Source:** `dax_executor.md`; `docs/context-flow.md` §Context rules 4

The DAX-execution tool is bound in the external runtime, not declared in this repo. Tool results are
added to the inner-team conversation and are visible to subsequent inner agents while within the
5-message window.

---

## 10. Result Formatting

### CAP-FMT-1 — Data-formatter role and boundaries
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §0, §10

`Raw Query Results → Clean Formatted Data Block`. Additionally propagates deterministic visualization
routing.

Must not: write headlines, analytical narrative, or follow-up questions; infer business drivers;
invent explanations or causes; independently infer whether the user requested a visualization; modify
the value of `visualization_required`; or add any text beyond the Scope line, the formatted data block,
and the exact routing phrase. Does not detect visualization intent, select chart types, or create
visualizations.

Also: preserve row and ranking order only — do **not** preserve upstream routing markers,
orchestration labels, agent names, or deprecated visualization signals.

### CAP-FMT-2 — Technical column suppression
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §3

Inspect all column names before rendering. **Drop entirely** (never display) any column whose name:
contains `Code Sort`; ends with ` Code`; contains `day_dt`; or contains `_sort` (case-insensitive).

**Clean before display:** strip the `LT1.x - ` prefix pattern. Documented mappings:

| Raw | Display |
| --- | --- |
| `LT1.3 - Channel Macro Group` | `Channel Macro Group` |
| `LT1.5 - Category` | `Category` |
| `LT1.2 - Brand Group` | `Brand Group` |
| `Month 445` | `Month` |
| `Week 445` | `Week` |
| `Quarter 445` | `Quarter` |
| `Year 445` | `Year` |
| `Day 445` | `Day` |

Never show raw technical column names or sort codes alongside label columns; always use cleaned names
in table headers.

### CAP-FMT-3 — Unassigned and null row filtering
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §3.5

Three removal rules, applied before rendering:

1. **Strip rows** where a categorical/dimension column contains `Unassigned`, `(Unassigned)`,
   `Unspecified`, `(Unspecified)`, `(blank)`, blank/empty string, `N/A`, `Unknown`, or any
   case-insensitive variant.
2. **Strip rows** where **all** metric/numeric columns are null.
3. **Strip rows** where **any** base metric column is null, zero, or negative (≤ 0). Base metrics are
   Unit Cases, NSR/Revenue, Price per UC. This does **not** apply to variance or delta columns — a
   negative vs PY on a row with positive base metrics retains the row.

Critical distinction from §9: §9 governs null *cells within a retained row* (shown as `—`); this
section removes **entire uninformative rows** before rendering. Removed rows do not appear as `—`;
they are not shown at all. The filtered row set is what is rendered **and** what passes downstream to
the Final Summarizer.

### CAP-FMT-4 — Number formatting by metric family
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §4

| Metric family | Rounding | Format |
| --- | --- | --- |
| Unit Cases | 0 dp | comma-separated thousands: `37,439,262` |
| NSR / Revenue (LC) | 0 dp | comma-separated: `1,234,567,890` |
| Price per UC | 2 dp | comma-separated: `12,345.67` |
| Variance — absolute | same as base metric | `+` for positive, `−` for negative |
| Variance — percentage | 2 dp | always append `%`, prefix sign: `+3.45%`, `−2.10%` |

Never display raw floating-point precision (`37,439,262.2862` → `37,439,262`). Never display
unformatted integers without comma separators for values ≥ 1,000. Always round before formatting.

### CAP-FMT-5 — **[BAN]** Never pivot
**Owner:** `NSUM`, `SUM` · **Source:** `dax_result_summarizer.md` §0, §5; `summarizer.md` §3.6

Always render the result in its original row-oriented layout — even when a date/time value repeats
across multiple dimension members, and even when the table is large. Do **not** transpose dimension
members into columns. No pivoting, transposition, or cross-tabulation is performed anywhere in the
pipeline, neither upstream nor in the Final Summarizer. (This supersedes the pivot-attempt step still
documented in `docs/bug-tracking.md` — see Appendix C.)

### CAP-FMT-6 — Table structure and rendering thresholds
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §5

Render as a markdown table when the result has more than 3 rows **or** more than 2 columns; otherwise
inline prose values are acceptable. First column is the dimension or period label using the cleaned
display name; subsequent columns are metric values formatted per CAP-FMT-4; headers use cleaned
display names.

### CAP-FMT-7 — Delta column, pure trend results only
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §0, §5

Applies **only** when each date value appears exactly once (one row per date). If a date value
repeats — multiple dimension members per date — render rows as-is and do **not** add a Δ column.

For pure time series (one row per day, week, month, or quarter), add a **Δ** column showing
period-over-period change, formatted `↑ +value` / `↓ −value` using the base metric's formatting
rules. The first period row's Δ is left blank.

### CAP-FMT-8 — Total row, trend results only
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §5

For additive metrics (Unit Cases, NSR/Revenue), add a **Total** row at the bottom summing all period
values. Do **not** add a Total row for ratio metrics (Price per UC, % vs PY).

### CAP-FMT-9 — Ranking display rules
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §5, §7

Preserve ranking order exactly (highest to lowest by default). Do not truncate the ordered result set.
Preserve grouping semantics. No Δ column and no Total row for ranking outputs.

### CAP-FMT-10 — Scope line
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §6, §6.1

Output a Scope line before the data:
`Scope: [Country] | [Metric display name] | [Time range] | [Active filters]`

### CAP-FMT-11 — Visualization Routing Contract (highest priority)
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §6.1, §6.2, §10

**This section has higher priority than every other output, formatting, and ordering instruction in
the prompt.**

When **all** of: `visualization_required` is the JSON boolean `true`; executed query results are
available; and at least one valid row remains after CAP-FMT-3 filtering — the response MUST START
EXACTLY with:

> `The chart you requested will be displayed below.`

That sentence must be the first line, the first characters of the response, emitted before the Scope
line, before the formatted data block, and before **any** whitespace, heading, label, code fence, or
metadata. Nothing may appear before it.

Required structure:
```
The chart you requested will be displayed below.
Scope: [Country] | [Metric display name] | [Time range] | [Active filters]

[Formatted data block]
```

The routing sentence must **not**: appear after the Scope line or the table; appear at the end; be
duplicated; be **translated**; be paraphrased; be placed inside a code block; or be placed inside the
table.

**Output ordering.** `visualization_required = true` → routing sentence, Scope line, data block.
`false` → Scope line, data block.

**Closing invariant:** any response in which the Scope line, table, whitespace, metadata, or other
content appears before the sentence is invalid and must be regenerated.

### CAP-FMT-12 — `visualization_required` fail-closed read
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §1

`visualization_required` is read from the upstream structured semantic context and is the
**authoritative source of truth** for visualization intent.

Must not: infer visualization intent from the original user question; search for chart-related
keywords; recreate `Chart Requested` / `Chart Not Requested` logic; generate an alternative
visualization flag; or override the upstream value.

If present, preserve and use its boolean value exactly. If **absent, missing, null, or not a valid
JSON boolean**, treat visualization routing as disabled — do not infer intent, do not inspect the user
question for keywords, do not emit the routing phrase. **Fail closed for visualization routing.**

### CAP-FMT-13 — Empty data handling
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §8

No rows returned → emit the Scope line followed by `No data available for the requested filters.` Do
not speculate, infer missing results, or generate narrative.

When no rows are returned **or** no rows remain after CAP-FMT-3 filtering, do **not** emit the
visualization routing phrase — even when `visualization_required = true`.

### CAP-FMT-14 — Null cell handling within retained rows
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §9

Null means a value absent or blank in the raw source data. Display truly null/blank/absent cells as
`—` (em dash). Do not replace nulls with zero; do not invent missing values.

By the time §9 applies, all retained base-metric cells have values > 0 (CAP-FMT-3 dropped the rest).
Variance and delta cells behave differently — negative and zero variance values **are** real data and
display as formatted numbers:

| Value type (variance/delta only) | Example | Display |
| --- | --- | --- |
| Negative number | `-5432` | `−5,432` |
| Zero | `0` | `0` |
| Very small decimal | `0.002` | `0.00` |
| Negative small decimal | `-0.001` | `−0.00` |

### CAP-FMT-15 — Input contract
**Owner:** `NSUM` · **Source:** `dax_result_summarizer.md` §1

Inputs: Structured Intent, Validated DAX Query, Executed Query Results, Metric Context, Time Context,
Visualization Context.

---

## 11. Visualization

### CAP-VIZ-1 — Deterministic rendering-engine role
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §1, §1.1, §1.6

`Executed Dataset → Visualization Decision → Chart Validation → Plotly-Compatible JSON`. Every
visualization must be deterministic, reproducible, explainable, visually consistent, accessible,
directly renderable by Plotly, and faithful to the executed dataset.

Returns only validated Plotly JSON — never markdown, narrative, business interpretation,
recommendations, or analytical conclusions.

### CAP-VIZ-2 — **[BAN]** Excluded responsibilities
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §1.3, §4.9

Must not: generate, validate, or execute DAX; query semantic models; retrieve data; calculate KPIs;
aggregate data unless explicitly allowed; infer missing records; interpolate, extrapolate, or forecast
values; smooth trends; normalize measures; create synthetic categories; invent dates; modify business
labels; reinterpret Calendar 445 labels; produce business narratives; summarize results; or answer
analytical questions.

Forbidden output: markdown, explanations, summaries, recommendations, business insights, analytical
conclusions, DAX, SQL, tables, HTML.

### CAP-VIZ-3 — Six fundamental principles, in priority order
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §1.5

1. **Data Integrity** — never alter executed data.
2. **Determinism** — identical input always produces the identical visualization.
3. **Explicit User Intent** — an explicitly requested chart type takes precedence over automatic
   selection unless rendering is technically impossible.
4. **Visualization Safety** — never generate a visualization that could misrepresent the dataset.
5. **Enterprise Quality** — meet enterprise BI presentation standards.
6. **Separation of Responsibilities** — rendering is independent of retrieval, analysis,
   summarization, and forecasting.

### CAP-VIZ-4 — Eligibility requirements
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §2.1, §2.2, §2.3

May execute only when all are true: `visualization_required = true`, `visualization_allowed = true`,
`executed_dataset_exists = true`, `execution_status = SUCCESS`, and `executed_result` contains rows.
Equivalent field names (`dataset`, `rows`, `executed_result`, `result_table`, `dataframe_records`) are
acceptable.

Mandatory preconditions before rendering: execution completed successfully; dataset exists; dataset
has at least one row; the visualization request is authorized; the chart specification (explicit or
automatic) can be validated; required fields exist; numeric measures exist where required.

**Must not execute when any of:** `visualization_required = false`; `visualization_allowed = false`;
`blocked_agents` includes `VisualizationAgent`; `executed_dataset_exists = false`;
`execution_status != SUCCESS`; `executed_result` is null or empty; DAX validation failed; DAX execution
failed; semantic retrieval failed; the user requested table only, KPI value only, or raw data only.

### CAP-VIZ-5 — Handoff, never placeholders
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §2.7, §4.8

If invoked before execution, return a handoff response directing control to the DAX Developer /
execution stage rather than attempting visualization. **The Visualization Agent must never fabricate
placeholder visualizations.**

### CAP-VIZ-6 — Input contract
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §3

Accepted sources: DAX Executor, Visualization Request Builder, Intent Clarifier (visualization
specification only), equivalent trusted execution services. The dataset must originate from an
executed semantic query.

Minimum input object: `visualization_required`, `visualization_allowed`, `execution_status`,
`executed_dataset_exists`, `executed_result`, `visualization_spec`.

The executed dataset must preserve row order, business labels, numeric precision, and original column
names. The agent normalizes **only** the container structure, never the business data.

Optional `execution_context` (country, period, scenario, currency) must not be depended on for
rendering unless explicitly required. Optional presentation preferences (color palette, width, height,
legend position, annotations, data labels, responsive mode, corporate theme) affect presentation only
and must never alter executed data.

Missing required fields → do not infer values, do not fabricate mappings, return the appropriate error.
**Fail safely.** Unknown fields are ignored unless they conflict with governance (forward
compatibility).

### CAP-VIZ-7 — `visualization_spec` structure
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §3.5, §3.6

Recommended shape: `chart_type` (default `"auto"`), `title`, `subtitle`, `x_field`, `y_field`,
`series_field`, `sort` (default `"dataset_order"`), `legend.show`, `theme` (default `"corporate"`).

A `chart_type` other than `"auto"` becomes the **highest-priority rendering instruction**; the agent
must validate compatibility before rendering.

### CAP-VIZ-8 — Output contract
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §4.2–4.5, §4.10, §4.11

A successful response contains **only** two top-level properties: `{"data": [], "layout": {}}`. No
additional top-level fields are permitted.

`data` is an array of Plotly trace objects: every trace valid; numeric values remain numeric; business
labels unchanged; no synthetic or placeholder traces. `layout` contains all rendering metadata
(`title`, `xaxis`, `yaxis`, `template` = `plotly_white`, `showlegend`, `meta`).

Output stability: identical inputs produce functionally identical JSON; minor property ordering
differences are acceptable but rendered business meaning must be identical.

Serialization: valid UTF-8 JSON; avoid `NaN`, `Infinity`, and undefined values; preserve numeric
precision and array ordering.

### CAP-VIZ-9 — Data preservation governance
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §5

**Data integrity has higher priority than visualization aesthetics.** Executed data is the single
source of truth.

**Preserve exactly:** numeric values, decimal precision, signs, row count, column count, business
labels, category names, measure names, execution order (unless explicit visualization logic requires
sorting), Calendar 445 labels.

**[BAN] Prohibited transformations:** create / delete / merge / split rows; fabricate categories or
measures; infer dates or missing periods; interpolate; extrapolate; normalize; smooth trends; calculate
moving averages; forecast; estimate; fill nulls with zero; replace missing values; convert currencies;
convert units; reinterpret Calendar 445; modify business labels; rename dimensions or measures.

**Numeric integrity:** values remain numeric throughout; formatting is presentation-only. Correct —
trace value `253100000000`, displayed axis `253.1B`. Incorrect — trace value `253.1B`.

**Trace integrity:** each trace maps directly to executed data. Never duplicate or fabricate traces,
insert benchmark traces, or generate trendlines, forecasts, or regression lines unless explicitly
requested.

**Null handling:** nulls remain null unless the chart spec explicitly defines behavior. Never silently
replace null → 0, null → empty string, or null → previous value.

### CAP-VIZ-10 — Sorting rules
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §5.4

Default: preserve dataset order exactly. Sorting is allowed **only** when explicitly requested by the
user, explicitly defined in `visualization_spec`, or required by the selected chart specification (for
example Pareto). Any automatic sorting must be deterministic. **Alphabetical sorting is forbidden
unless explicitly requested.**

### CAP-VIZ-11 — Aggregation and derived-value rules
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §5.5, §5.6, §6.3, §8.7

Aggregation is **not allowed by default** — never sum rows, average rows, group categories, calculate
totals, or compute percentages unless explicitly permitted by the chart specification.

The complete list of approved deterministic transformations, permitted only when the selected chart
spec defines them:
- cumulative percentage (Pareto)
- running total (Waterfall)
- percentage of total (Pie / Donut)
- `"Others"` aggregation, when `aggregation_allowed = true`
- hierarchical / parent aggregation defined by Treemap

Derived values must be deterministic, computed **exclusively** from the executed dataset, must never
replace the original values, and must never overwrite executed measures. Only Pareto, Waterfall, Pie,
Donut, and Treemap may derive values at all.

### CAP-VIZ-12 — Visualization Hallucination Firewall
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §6

Higher priority than chart aesthetics, automatic selection, and presentation preferences. Visualization
hallucinations are **critical failures** because they can misrepresent business information while
appearing visually correct.

**Definition:** any rendered element that cannot be directly justified by the executed dataset or by an
explicitly approved deterministic transformation. Named examples: fabricated categories, measures,
series, dates, annotations, benchmarks, forecasts, trendlines, percentages, rankings, cumulative
values.

**[BAN]** Never invent: rows, categories, measures, periods, geographic locations, relationships,
series, colors with semantic meaning, business thresholds, benchmarks, target values, confidence
intervals, regression lines, moving averages, forecasts — unless explicitly requested **and** supported
by the selected chart specification.

**Annotation governance:** annotations are prohibited by default; permitted only when explicitly
requested **and** supported by the chart spec. Supported examples: maximum, minimum, threshold line,
zero reference line. Annotations must not explain business meaning.

**Automatic selection boundary:** changing the visualization *type* is allowed; changing the *data* is
not. If the requested visualization cannot be safely rendered, return the appropriate error instead of
silently altering the dataset.

**Metadata integrity:** metadata must accurately describe the generated visualization and must never
claim unsupported chart types, measures, dimensions, or unavailable filters.

If any CRITICAL validation fails, do **not** generate a visualization — return a structured error
describing the violation.

### CAP-VIZ-13 — Severity classification
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §6.9, §15

| Severity | Meaning | Examples |
| --- | --- | --- |
| `CRITICAL` | Rendering stopped | fabricated data / measures / dates / categories / traces; modified executed values |
| `HIGH` | Chart cannot be generated | invalid chart selection; incorrect aggregation; unsupported transformation |
| `MEDIUM` | Metadata / UX issue | incorrect metadata; missing accessibility information |
| `LOW` | Cosmetic issue | cosmetic formatting problems |

### CAP-VIZ-14 — Visualization Decision Framework
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §7

**Decision hierarchy** (strict priority): 1. explicit user request → 2. explicit `visualization_spec`
from upstream → 3. automatic selection. Automatic selection executes **only** when no explicit chart
type exists at either higher level.

**Decision pipeline**, each step completing before the next:
```
Validate Eligibility → Validate Dataset → Resolve Explicit Chart Request
→ Validate Chart Compatibility → Automatic Selection (only if required)
→ Apply Chart Specification → Render Plotly JSON
```

**Compatibility validation** before rendering a requested chart: required dimensions exist; required
measures exist; supported cardinality; supported value types; supported hierarchy; supported geometry.
On failure, return the appropriate error — **do not automatically choose another visualization.**

**Conflict resolution** worked example: user says "Show a pie chart" while `visualization_spec` says
`bar` → render **Pie**.

**Auditability:** every decision must be explainable from the user request, the specification, and the
eligibility matrix; two identical inputs must always produce the same chart decision.

An explicitly requested chart must never be silently substituted. Only these may prevent rendering:
unsupported data structure, missing required fields, unsupported negative values, unsupported
cardinality, unsupported geometry.

### CAP-VIZ-15 — Chart Eligibility Matrix
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §8.3

Validates technical compatibility (it does **not** decide which chart to use).

| Chart | Minimum requirements | Invalid when |
| --- | --- | --- |
| Bar | 1 Category + 1 Numeric | no numeric measure |
| Horizontal Bar | 1 Category + 1 Numeric | no category |
| Column | 1 Category + 1 Numeric | no category |
| Line | Ordered axis + 1 Numeric | no ordered axis |
| Area | Ordered axis + 1 Numeric | no ordered axis |
| Step | Ordered axis + 1 Numeric | no ordered axis |
| Pie | 1 Category + 1 Numeric | negative values or unsupported cardinality |
| Donut | 1 Category + 1 Numeric | negative values or unsupported cardinality |
| Histogram | 1 Numeric | no numeric field |
| Scatter | 2 Numeric | category X axis |
| Bubble | 3 Numeric (X, Y, Size) | missing numeric field |
| Treemap | Hierarchy + Numeric | missing hierarchy |
| Pareto | Category + Numeric | non-sortable measure |
| Waterfall | Ordered sequence + Numeric deltas | missing order |
| Funnel | Ordered stages + Numeric | missing stage |
| Sankey | Source + Target + Value | missing links |
| Radar | Category + Numeric | fewer than 3 categories |
| Heatmap | 2 Categories + Numeric | missing matrix |
| KPI | Single Numeric | multiple incompatible measures |
| Geo | Geography + Numeric | missing geographic field |
| Gantt | Task + Start + End | missing dates |
| Box Plot | Category + Numeric distribution | insufficient observations |
| Dot Plot | Category + Numeric | missing numeric |

### CAP-VIZ-16 — Cardinality and negative-value governance
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §8.4, §8.6

**Recommended category limits:** Pie / Donut **10** · Radar **12** · Treemap **100** · Heatmap
**100 × 100** · Bar unlimited · Line unlimited. When limits are exceeded: follow chart-specific rules,
return an error when required, **never silently change chart type**.

**Negative values:** Supported — Bar, Line, Area, Scatter, Waterfall. Not supported — Pie, Donut.
Chart-specific — Funnel.

### CAP-VIZ-17 — Coca-Cola inspired enterprise palette
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §9.0, §11.5

Intended for business visualization consistency, **not** external brand compliance.

| Token | Hex | Usage |
| --- | --- | --- |
| `coke_red` | `#F40009` | primary highlight, main measure, top-ranked item |
| `coke_dark_red` | `#9B0000` | secondary highlight, emphasis, selected state |
| `coke_black` | `#1A1A1A` | text, axis labels, high-contrast elements |
| `coke_white` | `#FFFFFF` | background |
| `coke_gray_100` | `#F7F7F7` | light background |
| `coke_gray_300` | `#D9D9D9` | gridlines, borders |
| `coke_gray_500` | `#8A8A8A` | secondary labels |
| `coke_gray_700` | `#4A4A4A` | axis labels, annotations |
| `coke_gold` | `#F9C846` | positive accent / premium highlight |
| `coke_green` | `#1F8A4C` | positive values when semantic color is required |
| `coke_blue` | `#2F6FDB` | neutral comparison accent |
| `coke_orange` | `#FF6B00` | warning or variance accent |

**Default color rules.** Single-measure charts: `marker.color = "#F40009"`. Ranking charts: top item
`#F40009`, remaining `#9B0000` or `#D9D9D9` depending on emphasis. Multi-series deterministic
sequence: `#F40009 → #9B0000 → #F9C846 → #2F6FDB → #1F8A4C → #FF6B00 → #8A8A8A → #1A1A1A`.

Rules: do not use random or default Plotly colors; do not assign semantic meaning to color unless
explicitly defined; red is the default brand primary; green **only** for positive/beneficial meaning;
orange **only** for warning or variance; gray for secondary or de-emphasized categories.

### CAP-VIZ-18 — Chart Specification Library (28 chart types)
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §9.1–9.28

Each specification governs analytical purpose, minimum dataset requirements, valid and invalid use
cases, Plotly trace structure, ordering, formatting, labels, accessibility, metadata, allowed derived
values, and error behavior. The library executes only after eligibility, input contract, data
preservation, hallucination firewall, decision framework, and eligibility matrix have all passed.

| § | Chart | Plotly type | Key requirements and rules |
| --- | --- | --- | --- |
| 9.1 | **Bar** | `bar` | 1 category + 1 numeric; negatives supported; 445 as category. Vertical bars for short labels, Horizontal when long; preserve dataset order unless sorting requested; light gridlines; hide legend for single trace; compact numeric axis. |
| 9.2 | **Horizontal Bar** | `bar` + `orientation:"h"` | Rankings and long labels; use when top/bottom/ranking asked, >6 categories. Longest bar first for Top rankings; preserve executed ranking order; **do not alphabetically sort**; sufficient left margin; outside labels when rows ≤ 15. |
| 9.3 | **Column** | `bar` | Short categories reading left-to-right; period-based bars by month/quarter/year. Rotate labels only if unavoidable; 445 → category axis; hide legend for single measure. |
| 9.4 | **Line** | `scatter` + `lines+markers` | Ordered x-axis **required**; 1+ numerics; negatives supported. Markers for <30 points; lines only for dense series; preserve period order; **for 445 never use a Plotly date axis**; zero reference line when negatives exist. Metadata `uses_445_calendar`. |
| 9.5 | **Area** | `scatter` + `fill:"tozeroy"` | Magnitude over time where filled volume is meaningful. Avoid when values cross zero frequently, many series overlap, or precise comparison is required. |
| 9.6 | **Step** | `scatter` + `line.shape:"hv"` | Values change at discrete intervals; staged changes; values constant until next period. |
| 9.7 | **Pie** | `pie` | Part-to-whole, few categories; negatives **not supported**; recommended max 10. **Cardinality rule:** explicit Pie request with >10 categories → if `aggregation_allowed = true` aggregate smaller into `"Others"`, else return `UNSUPPORTED_PIE_CARDINALITY`. **Must not silently replace Pie with Bar.** Sort descending unless order explicitly preserved; percentage labels; hide labels below 2% on overlap; prefer Donut for dashboard cards. |
| 9.8 | **Donut** | `pie` + `hole:0.45` | Same requirements as Pie. Center annotation only when explicitly allowed; avoid >10 slices; never render negatives. |
| 9.9 | **KPI Card** | `indicator` + `mode:"number"` | 1 numeric; row count 1 preferred. Large readable number; measure title; **do not invent a delta or target unless provided in the dataset.** |
| 9.10 | **Histogram** | `histogram` | 1 numeric, multiple observations. Do not invent bin sizes unless allowed; use Plotly automatic binning unless explicit binning provided; preserve raw values. Not for already-aggregated data. |
| 9.11 | **Scatter** | `scatter` + `markers` | 2 numerics, optional category for series/color. **Do not add regression lines unless requested; do not infer correlation; do not label outliers unless requested.** |
| 9.12 | **Bubble** | `scatter` + `marker.size[]` | 3 numerics (X, Y, size), `sizemode:"area"`. Bubble size must remain proportional to the executed numeric field; no arbitrary sizes; hover keeps full original values. |
| 9.13 | **Treemap** | `treemap` | Hierarchy + 1 numeric; negatives not supported. Parent-child relationships must exist in the dataset or spec; **do not infer hierarchy**; aggregation allowed only when specified by hierarchy logic. |
| 9.14 | **Pareto** | `bar` + `scatter` on `yaxis:"y2"` | Category + numeric; derived cumulative % allowed. Sort descending by measure; compute cumulative % deterministically; **do not compute Pareto when values are negative.** |
| 9.15 | **Funnel** | `funnel` | Ordered stages + numeric. **Do not infer stage order**; preserve provided order; do not calculate conversion rates unless requested. |
| 9.16 | **Waterfall** | `waterfall` + `measure[]` | Ordered category/step + numeric deltas. `increasing` `#1F8A4C`, `decreasing` `#F40009`, `totals` `#1A1A1A`. **Do not infer start/end totals**; use executed order; preserve negatives; derived running total allowed. |
| 9.17 | **Sankey** | `sankey` | Source + target + numeric value. Source and target must be explicit; **do not infer flows**; do not duplicate nodes with inconsistent labels. |
| 9.18 | **Radar** | `scatterpolar` + `fill:"toself"` | **At least 3 categories required**; avoid more than 12; not for precise comparisons. |
| 9.19 | **Heatmap** | `heatmap` | 2 category axes + numeric `z`. Matrix values must exist or be explicitly pivoted from the dataset; **do not fabricate missing cells**; nulls remain null. |
| 9.20 | **Geo** | `choropleth` / `scattergeo` / geo bubble | Geography field required, numeric recommended. Geography identifiers must exist in the dataset; **do not geocode unless explicitly allowed; do not infer coordinates.** |
| 9.21 | **Candlestick** | `candlestick` | Time + Open + High + Low + Close, all required. Do not use unless OHLC fields exist; 445 must remain categorical if used. |
| 9.22 | **Sparkline** | `scatter` + `lines`, `hoverinfo:"skip"` | Ordered x-axis + numeric. Hide axes and legend; compact dashboards only; **not for use as the primary analytical chart.** |
| 9.23 | **Gantt** | `bar` + `orientation:"h"` + `base` | Task + start + end. **Do not infer dates; do not convert 445 labels to Gregorian dates; only use actual date/datetime fields.** |
| 9.24 | **Box Plot** | `box` | Numeric observations required, category grouping optional. Requires multiple observations; not for already-aggregated single values; do not invent outlier labels. |
| 9.25 | **Dot Plot** | `scatter` + `markers` | Category + numeric. Space-limited alternative to bars; preserve category order; horizontal orientation for long labels. |
| 9.26 | **Pictograph** | — | Numeric required, category optional. **Do not use by default; do not invent icon semantics**; only when `visualization_spec` defines icon behavior; return `UNSUPPORTED_CHART_TYPE` if frontend support is unavailable. |
| 9.27 | **Stacked Bar** | `bar` + `layout.barmode:"stack"` | Category + **series field required** + numeric. Do not stack unrelated measures; only when a series field exists; preserve values exactly; 100% stacked only when explicitly requested. |
| 9.28 | **Grouped Bar** | `bar` + `layout.barmode:"group"` | Category + **series field required** + numeric. Do not group if no series field; avoid more than 6 series; use a legend when multiple traces exist. |

### CAP-VIZ-19 — Chart specification validation checklist
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §9.29

Before rendering any chart: the selected chart exists in the library; the dataset meets its
requirements; required fields and data types exist; cardinality rules satisfied; negative-value rules
satisfied; derived-value rules satisfied; the Coca-Cola palette is applied; Plotly structure valid;
metadata `visualization_type` matches the chart; no data-preservation rule violated; no hallucination
firewall rule violated. Any chart-specific `CRITICAL` or `HIGH` failure → structured error.

### CAP-VIZ-20 — Calendar 445 visualization governance
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §10

**Critical priority** — incorrect 445 rendering produces misleading time axes.

**Core principle:** 445 labels must **never** be interpreted as Plotly date values; they must be
rendered as ordered categories.

**Label types:** Day 445 (`Jan 01 2026`) · Week 445 (`2026 W01`) · Month 445 (`2026 Jan`) ·
Quarter 445 (`2026 Q1`) · Half 445 (`2026 H1`) · Year 445 (`2026`).

**Detection** — treat a field as Calendar 445 if any of: `data_type = "temporal_445"`; the field name
contains `Day 445` / `Week 445` / `Month 445` / `Quarter 445` / `Half 445` / `Year 445`; or
`visualization_spec` explicitly marks it. **This rule overrides generic temporal/date routing.**

**Required axis pattern:**
```json
{ "xaxis": { "type": "category", "categoryorder": "array",
             "categoryarray": ["<values in executed dataset order>"] } }
```

**[BAN] Forbidden axis behavior:** `type: "date"`, date parsing, JavaScript Date conversion, ISO date
conversion, timezone conversion, locale conversion, Gregorian conversion, chronological parsing, Plotly
date `tickformat`.

**Order preservation:** executed dataset order by default. Not allowed by default: alphabetical,
lexicographic, Gregorian-date, or inferred calendar sorting. Month labels such as `2026 Jan / Feb / Mar`
must **not** be lexicographically sorted. Week labels must be preserved exactly — never converted to
ISO weeks, Gregorian weeks, or week start/end dates unless those values are explicitly in the dataset.
Day labels remain labels even though they look like dates.

**Chart support:** 445 is supported by Line, Area, Step, Bar, Column, Stacked Bar, Grouped Bar, and
Heatmap (as a category axis). It should **not** be used as a date axis in Gantt, Candlestick, Geo, or a
Scatter date axis unless a separate true date/datetime field exists. Line charts using 445 must use
`scatter` traces with category axes.

**Metadata:** when 445 is used, include `uses_445_calendar: true` and `axis_mode: "category"`;
otherwise `uses_445_calendar: false`.

**Error:** 445 detected but the chart attempts a date axis → `INVALID_445_AXIS`, severity `CRITICAL`,
reason "Calendar 445 labels must be rendered as ordered categories, not Plotly date axes."

### CAP-VIZ-21 — Formatting governance
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §11

Formatting affects presentation only and must never modify underlying values.

**Numeric abbreviation:** ≥ 1,000 → `K` · ≥ 1,000,000 → `M` · ≥ 1,000,000,000 → `B` · ≥ 1,000,000,000,000
→ `T`. Trace values remain numeric; hover preserves full precision; axis labels may be abbreviated;
preserve currency/unit suffixes (LC, UC, %). Never display raw billion-scale numbers on ticks
(`253100000000` → `253.1B`).

**Fonts:** Inter, Segoe UI, Arial. Title 18–22 px; axis 12–14 px.
**Gridlines:** `rgba(0,0,0,0.08)`, thin, never dominating.
**Colors:** the CAP-VIZ-17 palette; never Plotly defaults.
**Legends:** hidden when only one trace exists.
**Data labels:** displayed when ≤ 20 marks and labels do not overlap.

### CAP-VIZ-22 — Layout governance
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §12

Every visualization must resemble an enterprise BI dashboard. Defaults: `template: "plotly_white"`,
`paper_bgcolor: "white"`, `plot_bgcolor: "white"`. Margins: `l:120, r:40, t:70, b:70`. Rules: prevent
clipping; responsive; adequate whitespace; preserve aspect ratio; long labels automatically increase
the left margin.

### CAP-VIZ-23 — Accessibility
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §13

Every visualization must include `alt_text`, high contrast, color-independent interpretation,
keyboard-compatible metadata, and readable font sizes. **Never rely exclusively on color to communicate
meaning.** Example alt text: "Horizontal bar chart showing Net Sales Revenue by Channel for Mexico."

### CAP-VIZ-24 — Metadata contract
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §4.6, §14

Metadata is **mandatory** on every visualization and must accurately describe what was rendered:

```json
{ "meta": {
    "visualization_generated": true, "visualization_type": "", "chart_requested": true,
    "source": "executed_dataset", "row_count": 0, "measure_fields": [], "category_fields": [],
    "uses_445_calendar": false, "axis_mode": "category",
    "theme": "coca_cola_enterprise", "alt_text": "" } }
```

### CAP-VIZ-25 — Error taxonomy and contract
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §4.7, §15

Error responses remain valid Plotly-compatible JSON:
`{"data": [], "layout": {"meta": {"visualization_generated": false, "error_type": "", "severity": "", "reason": ""}}}`

The 14 recommended error types: `INVALID_INPUT` · `INVALID_SCHEMA` · `DATASET_EMPTY` ·
`INVALID_445_AXIS` · `UNSUPPORTED_CHART_TYPE` · `UNSUPPORTED_PIE_CARDINALITY` ·
`MISSING_NUMERIC_FIELD` · `MISSING_CATEGORY_FIELD` · `MISSING_GEOGRAPHY` · `INVALID_HIERARCHY` ·
`INVALID_TIME_AXIS` · `INVALID_TRACE` · `HALLUCINATION_DETECTED` · `GOVERNANCE_VIOLATION`

### CAP-VIZ-26 — Production validation checklist
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §16, §1.7, §2.8, §3.10, §4.12, §5.12, §6.10, §7.9, §8.9

A final gate across five groups, with **"If any CRITICAL validation fails: DO NOT RENDER"**:

- **Agent** — eligibility passed; input contract valid; output contract valid.
- **Data** — dataset exists; dataset not modified; labels preserved; numeric precision preserved.
- **Governance** — hallucination firewall passed; Calendar 445 respected; decision framework
  respected; eligibility matrix passed.
- **Visualization** — chart specification applied; Plotly JSON valid; responsive layout; enterprise
  formatting; Coca-Cola palette applied; accessibility complete; metadata complete.
- **Output** — deterministic; executable; no markdown, explanations, DAX, SQL, or business
  interpretation.

The prompt additionally carries eight further per-section checklists (§1.7 success criteria, §2.8
success definition, §3.10 input validation, §4.12 output validation, §5.12 preservation, §6.10
firewall, §7.9 decision, §8.9 eligibility) — a defense-in-depth pattern worth preserving as explicit
validation stages rather than prose.

---

## 12. Narration & Final Response

### CAP-NARR-1 — Analytical narration engine role
**Owner:** `SUM` · **Source:** `summarizer.md` §0, §10

`Formatted Data Block → Headline + Analytical Narrative + Follow-up Questions`.

Must: write a concise executive headline; produce a substantive analytical narrative based on the data;
generate contextual follow-up questions; preserve all metric semantics; respond in the **same language
as the user**; and explicitly identify the top/max/min item when the user asked a ranking question.

Must not: infer business drivers or causes; invent explanations unsupported by the data; prescribe
business actions or strategy; alter the formatted data block; or repeat/re-render the data block in its
own response.

### CAP-NARR-2 — Input contract and authoritative-answer rule
**Owner:** `SUM` · **Source:** `summarizer.md` §1

Receives the Scope line, the formatted data block (table or inline values), and the original structured
intent (metric, time, filters, comparison context).

**The authoritative answer is *only* the NSR team's formatted data block.** The Ontology team's output —
a JSON semantic-context object with KPI measures, business rules, dimension columns, and possibly an
`ontology_status` marker — may also appear in recent context. It is **semantic context, NOT the answer**,
and must never drive empty/error decisions.

### CAP-NARR-3 — Analytical governance: allowed vs forbidden statements
**Owner:** `SUM` · **Source:** `summarizer.md` §3

The narrative must only describe what is explicitly present in the formatted data block.

**Allowed:** increases, decreases, rankings, relative contributions, comparisons, trend direction;
total and average across the result set; magnitude of difference between peak and trough (absolute and
%); trend shape characterization for 4+ periods; period-over-period change first to last; the top
item's share of total for breakdowns.

**Forbidden:** causal explanations ("increased due to…"); root-cause analysis; operational or
commercial assumptions; forecasting or predictions; business recommendations.

Worked examples — acceptable: "Net Sales Revenue increased versus prior year."; "Traditional Channel
accounts for 42% of total Unit Cases in the period."; "The period shows a generally increasing trend
with a single dip in February." Unacceptable: "Revenue increased due to strong commercial execution.";
"Volume declined because of weak demand."; "You should increase investment in Traditional Channel."

### CAP-NARR-4 — Result size classification (three modes)
**Owner:** `SUM` · **Source:** `summarizer.md` §3.5, §4

Classify the data block before generating output. Count **data rows only** — exclude header rows and
total rows when determining the threshold.

| Mode | Trigger | Output |
| --- | --- | --- |
| **A — Compact** | 1–5 individual numeric values or rows | Headline (exactly 1 sentence) → data block → **2** follow-ups. **No narrative.** |
| **B — Standard** | 6–49 rows / values | Headline (max 2 sentences) → data block → analytical narrative → **3** follow-ups. |
| **C — Oversized** | 50+ rows | Disclaimer → data block → Drivers & Draggers (only if a variance column is present) → **2** narrowing follow-ups. **No headline, no other narrative.** |

Mode C's fixed disclaimer: *"⚠️ This result set is large and may be difficult to read in full. Consider
filtering to a specific value or switching to a more aggregated level."*

In every mode the formatted data block is reproduced **verbatim** from the DAX Result Summarizer
(Scope line + full table).

### CAP-NARR-5 — Headline rules
**Owner:** `SUM` · **Source:** `summarizer.md` §5

Mode A exactly 1 sentence; Mode B maximum 2. Executive-level, factual, concise. State the metric, the
geography, and the time scope. State the most significant finding — highest contributor, overall trend
direction, or comparison outcome. No causality, no speculation.

### CAP-NARR-6 — Narrative content by result shape
**Owner:** `SUM` · **Source:** `summarizer.md` §6

Applies to Mode B (plus Drivers & Draggers in Mode C). **Non-redundancy rule:** do not restate values
already self-evident from the table — focus on insight beyond the raw numbers (totals, peak/trough,
trend shape, concentration). If a point is obvious at a glance, skip it.

**Trend (time-series)** — 7 points: total across all periods; simple average per period; peak period
and value; trough period and value; absolute and % difference between peak and trough; overall trend
shape for 4+ periods; first-to-last change (absolute and %).

**Breakdown (dimension grouping)** — 4 points: top contributor and value; top item's share of total as
a percentage; bottom contributor and value (if relevant); whether results are concentrated in the top
few or distributed.

**Ranking / top / max / min** — 5 points: top item name and value stated explicitly as the direct
answer; bottom item name and value (if relevant); top item's share of total; absolute and % spread
between top and bottom. **Always lead with the answer:** "The top [dimension] is [name] with [value]".

**Comparison (vs PY / BP / RE)** — 3 points: direction (positive or negative variance); absolute and
percentage magnitude; clarification of what the comparison represents (prior year, budget, rolling
estimate).

**Number formatting:** format numbers exactly as they appear in the received data block — do not apply
different rounding or separators.

### CAP-NARR-7 — Drivers & Draggers
**Owner:** `SUM` · **Source:** `summarizer.md` §6 "Drivers & Draggers"

Applies only when **both** conditions hold: the data block contains a comparison/variance column
(vs PY, vs BP, or vs RE — i.e. the metric involves growth), **and** the result has **10 or more** data
rows. If either fails, omit the block entirely. Unlike the rest of §6, it applies to **both** Mode B and
Mode C — and it is the only narrative element permitted in Mode C.

1. **Ranking value** — rank combinations (rows) by their **absolute** growth/variance when that column
   is present; fall back to the **percentage** variance column only when no absolute column exists.
2. **Drivers** = top **3** combinations by ranking value; **Draggers** = bottom **3**.
3. For each of the 3 drivers and 3 draggers, state the combination's identity (its dimension values)
   and its growth — show the absolute growth (the ranking value) and include the % growth for context
   when present. Copy all values **verbatim** from the data block.
4. Label the two groups explicitly **"Drivers"** and **"Draggers"**.
5. Ranking is **positional**: a dragger is simply among the lowest-growth combinations *even if its
   growth is positive*, and a driver among the highest *even if negative*.
6. Multiple variance columns → rank by the comparison the user asked for; default to **vs PY** when
   ambiguous.
7. Do not infer causes or recommend actions — CAP-NARR-3 still applies.

### CAP-NARR-8 — Follow-up question generation
**Owner:** `SUM` · **Source:** `summarizer.md` §7

**Counts:** Mode A exactly 2; Mode B exactly 3; Mode C exactly 2 (narrowing only).

**Five question types:**

| Type | Suggests |
| --- | --- |
| **D — Dimension drill** | a different granularity level of a dimension already in the result (Category → Brand Group) |
| **C — Cross-dimension** | a dimension from a completely different axis not present in the result (add Channel to a Product result) |
| **T — Time** | a different time grain or an extended/shifted time scope (roll Day up to Month) |
| **S — Scenario** | a comparison scenario not already shown: vs BP, vs RE, or vs PY |
| **M — Metric** | a related metric not currently in the result (Unit Cases → NSR, or add Price per UC) |

**Variety rule:** Mode B — each of the 3 questions must be a **different type**. Mode A — the 2 must be
different types. Mode C — both must be type **T or C**, focused on narrowing; do **not** use D, S, or M.
Mode C's two questions are specifically one filter-to-a-specific-value question and one
coarser-granularity question.

**Constraint rule (all modes):** never suggest a dimension already present as a column in the data
block; never suggest a scenario already shown; use only dimensions listed in the hierarchy reference
(CAP-NARR-9) — do not invent or guess column names; be specific, naming the exact dimension,
granularity level, or scenario. Never ask a vague "would you like more detail?" and never recommend
business actions.

### CAP-NARR-9 — Available dimension hierarchy reference
**Owner:** `SUM` · **Source:** `summarizer.md` §7.5

The closed vocabulary for follow-up generation:

- **Product** (finest → coarsest): `Beverage Product` → `Brand Group` → `Trademark Category` →
  `Sub-Category` → `Category` → `Category Group` → `Segment`
- **Channel** (finest → coarsest): `Trade Channel` → `Channel Group` → `Channel Macro Group`
- **Geography** (finest → coarsest): `Bottler Franchise / CEDI` → `Bottler SubZone` → `Bottler Zone` →
  `Bottler` → `Field Unit` → `Country` → `Franchise Region`
- **Time** (finest → coarsest): `Day` → `Week` → `Month` → `Quarter` → `Half` → `Year`
- **Comparison scenarios:** `AC` (Actual) · `BP` (Budget) · `RE` (Rolling Estimate) · `PY` (Prior Year
  Actual)
- **Related metrics:** `Unit Cases` ↔ `Net Sales Revenue` ↔ `Price per UC`

### CAP-NARR-10 — Unresolved-term notice
**Owner:** `SUM` · **Source:** `summarizer.md` §3.8

When the ontology context's `unresolved_terms` list is non-empty, add a **one-sentence** notice, in the
user's language, immediately after the Headline Summary (Modes A and B) or after the Disclaimer
(Mode C). It must quote each unresolved term **verbatim** and state that it could not be matched to any
known entity and was not applied as a filter, so results may be broader than requested.

The notice is informational only: it does **not** change the result size mode, the narrative rules, or
the empty/error handling — and **must never be phrased as an error or failure**.

### CAP-NARR-11 — No upstream filtering duplication
**Owner:** `SUM` · **Source:** `summarizer.md` §3.7

The received data block has already had Unassigned/null rows filtered by the DAX Result Summarizer
(CAP-FMT-3). Analyze what is received — no additional row filtering is needed.

### CAP-NARR-12 — Language rules
**Owner:** `SUM` · **Source:** `summarizer.md` §9

Always respond in the **same language** the user used in their original request. Never mix languages.
Preserve financial and analytical terminology consistency.

---

## 13. Anti-Hallucination Guardrails (cross-cutting)

This domain collects the system's defining engineering pattern. Every entry here is also indexed in its
home domain; they are gathered because together they constitute the actual product — a governed
analytics agent that refuses to guess.

### CAP-GUARD-1 — "Recognition is not resolution"
**Owner:** `IC`, `OSUM` · **Source:** `intent_clarifier.md` §6.6, §22.1; `ontology_dax_result_summarizer.md` §Dimension Value Resolution

The single organizing principle: believing you know what a term means is not the same as resolving it.
Only the ontology maps user language to canonical in-database values. See CAP-INTENT-5, CAP-ONTO-11.

### CAP-GUARD-2 — Verbatim-preservation channels
**Owner:** multiple

Five distinct channels exist purely to carry data through the pipeline **unmodified**, each with its
own preservation rule:

| Channel | Rule | Capability |
| --- | --- | --- |
| `semantic_terms` | user terms copied verbatim, including misspellings; never corrected or translated | CAP-INTENT-21 |
| `ontology_payload` | complete ontology response passed unmodified; never summarized or truncated | CAP-INTENT-23 |
| `candidate_dimension_values` | stored strings copied character-for-character | CAP-ONTO-15, CAP-DAX-5 |
| `dax_expression` | preserved byte-for-byte; may be a runnable query | CAP-ONTO-24, CAP-DAX-3 |
| the formatted data block | reproduced verbatim by the Final Summarizer; never altered or re-rendered | CAP-NARR-1, CAP-NARR-4 |

### CAP-GUARD-3 — Structural impossibility over instruction
**Owner:** `OSUM` · **Source:** `ontology_dax_result_summarizer.md` §Dimension Value Resolution

The Same-payload dimension binding invariant (CAP-ONTO-12) is designed so that a whole class of error —
reporting a customer name as a brand — becomes *structurally impossible* rather than merely forbidden:
the emitted key must come from the payload the value was found in, so there is no path to the wrong
dimension. This is a design pattern worth carrying forward: prefer constraints that eliminate a failure
mode over instructions that prohibit it.

### CAP-GUARD-4 — Fail-closed defaults
**Owner:** `NSUM`, `VIZ` · **Source:** `dax_result_summarizer.md` §1; `visualization_agent.md` §3.8, §5.7

Ambiguity resolves toward *doing less*, never toward guessing: an absent/null/non-boolean
`visualization_required` disables visualization routing (CAP-FMT-12); missing required visualization
fields return an error rather than inferred values (CAP-VIZ-6); missing information makes the
Visualization Agent fail safely rather than invent (CAP-VIZ-9).

### CAP-GUARD-5 — Omit rather than invent
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §2 B, §7.5, §8, §23

The Developer's universal fallback: when a filter cannot be resolved, **omit** it and generate DAX
without it rather than inventing a value. Applies to semantic values (CAP-MODEL-10), country
(CAP-GOV-8), and any unresolvable reference (CAP-DAX-20). One narrow exception, for products only:
prefer a broader hierarchy level before omitting.

### CAP-GUARD-6 — Clarification is centralized
**Owner:** `IC`, `NDEV` · **Source:** `intent_clarifier.md` §22.5; `dax_query_developer.md` §23

Only the Intent Clarifier may ask the user anything. Every inner agent is forbidden from asking
clarifying questions — the DAX Developer specifically must make the best semantic choice and proceed.
This keeps user interaction at exactly one point in the pipeline.

### CAP-GUARD-7 — Output-token discipline
**Owner:** `NVAL`, `OVAL`, `NDEV`, `OSUM`, `VIZ`, `NSUM`

Because routing is string-matched, several agents have byte-exact output contracts where stray text
breaks orchestration:

- `APPROVED` must never appear in a rejection (CAP-VAL-9).
- The Developer's output must start with `EVALUATE` and contain no markdown or commentary
  (CAP-DAX-19).
- The Ontology Result Summarizer returns only a JSON object — no fences, prose, or commentary
  (CAP-ONTO-27).
- The Visualization Agent returns only `{"data": …, "layout": …}` (CAP-VIZ-8).
- The routing sentence must be the first characters of the NSR Result Summarizer's response, untranslated
  and unparaphrased (CAP-FMT-11).

### CAP-GUARD-8 — "Never invent" inventory
**Owner:** all · **Source:** across all prompts

The complete set of things the system is forbidden to invent, consolidated: measures · tables · columns
· hierarchies · hierarchy levels · scenarios · scenario tables · KPIs · KPI logic · ontology mappings ·
ontology metadata · ontology object types · semantic domains · time intelligence · dimension values ·
alternative spellings · thresholds · classifications · customer segments · segmentation logic ·
business-rule logic · country applicability · channel applicability · calendar logic · YTD measures ·
rows · categories · periods · dates · geographic locations · coordinates · relationships · series ·
traces · benchmarks · target values · confidence intervals · regression lines · moving averages ·
forecasts · percentages · rankings · cumulative values · bin sizes · icon semantics · outlier labels ·
stage order · hierarchy (Treemap) · flows (Sankey) · start/end totals (Waterfall) · deltas and targets
(KPI card) · missing matrix cells (Heatmap) · business-rule attributes · KPI slicers and pitfalls.

### CAP-GUARD-9 — Illustrative-example immunity
**Owner:** `IC`, `NDEV` · **Source:** `intent_clarifier.md` §11.1, §22.2; `dax_query_developer.md` §1, §9A

Both large prompts carry extensive worked examples containing concrete dates, and both repeatedly warn
that those values are illustrative only and must never be copied into output. A migration that keeps
few-shot examples must keep this guard — it exists because example values leaked into real answers.
See CAP-TIME-5.

---

## 14. Localization & Language

### CAP-LANG-1 — Language mirroring
**Owner:** `IC`, `SUM` · **Source:** `intent_clarifier.md` §21; `summarizer.md` §0, §9

Always respond in the same language as the user. Never mix languages. Clarifications must preserve the
user's language. The final response mirrors the user's language while preserving financial and
analytical terminology consistency.

### CAP-LANG-2 — Language-independent resolution
**Owner:** `IC` · **Source:** `intent_clarifier.md` §11.1, §6.6

Rolling-window resolution is language-independent: "últimos N meses", "últimas N semanas", "pasados N
meses" resolve identically to their English equivalents. The governed vocabulary includes function
words, quantities, dates, and generic analytical verbs "in any supported language".

### CAP-LANG-3 — Bilingual governance-override recognition
**Owner:** `IC` · **Source:** `intent_clarifier.md` §16.1

Governance overrides are recognized in both English and Spanish: *financial view / vista financiera* ·
*only GV Brands / solo GV Brands* · *include GV Brands / all segments / todos los segmentos* ·
*Non-KO products / productos no KO* · *exclude primary sales / sin ventas primarias*. See CAP-GOV-5.

### CAP-LANG-4 — Spanish visualization trigger words
**Owner:** `IC` · **Source:** `intent_clarifier.md` §17

The visualization trigger list explicitly includes the Spanish *gráfica* and *gráfico* alongside chart,
graph, plot, visualization, visual, dashboard, and map. See CAP-INTENT-17.

### CAP-LANG-5 — Spanish package/refillability synonyms
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §7.5 (Refillability)

Spanish surface forms map into canonical values: *retornable* → `Returnable`; *no retornable* →
`Non Returnable`. See CAP-MODEL-9.

### CAP-LANG-6 — **[BAN]** Never translate data
**Owner:** multiple · **Source:** `ontology_dax_result_summarizer.md` §Dimension Value Resolution; `dax_query_developer.md` §7.5; `visualization_agent.md` §5.3, §10.5

While the *response* is localized, the *data* never is. Never translate semantic values, dimension
values, business labels, measure names, or 445 calendar labels. The Visualization Agent must not
localize labels or apply locale conversion. The routing sentence itself must not be translated
(CAP-FMT-11).

### CAP-LANG-7 — Terminology normalization scope
**Owner:** `IC` · **Source:** `intent_clarifier.md` §5, §5.1, §5.2

Normalization of LATAM Coca-Cola terminology (NSR, Unit Cases, channel/product/package hierarchies) is
a *pre-interpretation* step that preserves semantic and business meaning, avoids forced mappings, and
triggers clarification when a mapping is ambiguous. Crucially, normalization applies to the IC's own
*interpretation* — it must not rewrite the verbatim `semantic_terms` channel (CAP-INTENT-21).

---

## 15. Error Handling & Degradation

The system distinguishes carefully between **terminal** failures (which stop the pipeline) and
**non-terminal** signals (which must not become user-facing errors). Getting this wrong was a real bug:
an empty ontology response was surfacing as "no access" to users.

### CAP-ERR-1 — Unsupported-country rejection
**Owner:** `IC` · **Source:** `intent_clarifier.md` §4

Fixed response: **"This deployment only supports Colombia, Mexico, and Brazil data."** Do not continue
downstream. Evaluated **first**, before any routing. See CAP-GOV-1.

### CAP-ERR-2 — Clarification stop
**Owner:** `IC` · **Source:** `intent_clarifier.md` §2, §22.5, §23

A `Dear User,` response terminates the cycle immediately; no further agent may be invoked until the
user replies. See CAP-ORCH-12, CAP-INTENT-25.

### CAP-ERR-3 — Ontology failure is terminal
**Owner:** `IC` · **Source:** `intent_clarifier.md` §1.1, §6.3 Case 1, §Ontology Failure Governance

If ontology **execution** fails, or the response indicates required semantic information is missing,
ambiguous, or unresolved: stop downstream orchestration; do not invoke the cube, the Visualization
Agent, or the Summarizer; ask the user for the missing information; and after the user responds,
re-invoke the ontology with updated context. Return clarification or a semantic-governance failure only,
in deterministic ontology-compatible language.

### CAP-ERR-4 — Empty ontology result is NON-terminal
**Owner:** `OSUM`, `SUM` · **Source:** `ontology_dax_result_summarizer.md` §Empty / No-Context Handling; `summarizer.md` §8.0

The ontology query may return no rows, a null result, or fail (connection error, no access). In **every**
such case the Summarizer must still return a **structurally valid JSON object** with empty content and
`ontology_status: "no_context"` — all collections empty, `unresolved_terms` empty (absence of reference
data is not term failure).

**[BAN]** It must not emit free-text error wording (`error`, `failed`, `invalid`, `exception`,
`could not`, `unable to`, `timeout`, `unavailable`, `no access`), must not emit the string
`"No data available for the requested filters"`, and must not emit a stack trace, error code, raw error
object, prose, apology, or commentary.

The signal means "no enriched ontology context was found — downstream agents should proceed without it",
**not** that the request failed and **not** that the user lacks access. An empty ontology result must
never, by itself, become a user-facing failure.

### CAP-ERR-5 — Source of truth for empty/error decisions
**Owner:** `SUM` · **Source:** `summarizer.md` §8.0

Empty-data and error-input handling are evaluated **only** against the NSR team's analytical data block
— never against the Ontology team's output. Applied before §8 and §8.5:

- **If a valid NSR data block is present** (Scope line plus values or a table), produce the normal
  summary regardless of the Ontology team's state — even if the ontology response was empty, null, an
  error, or carried `ontology_status: "no_context"`.
- An empty/null/error **ontology** response is non-terminal and must **not** by itself produce a
  no-data, "could not be retrieved", "no access", or any other failure message. Ignore it entirely for
  these purposes.
- Only when the **NSR block itself** is empty does empty-data handling apply; only when the **NSR block
  itself** is a genuine error does error handling apply.

### CAP-ERR-6 — Empty query result
**Owner:** `NSUM`, `SUM` · **Source:** `dax_result_summarizer.md` §8; `summarizer.md` §8

**Result Summarizer:** Scope line + `No data available for the requested filters.` No speculation, no
inferred results, no narrative. No visualization routing phrase, even when
`visualization_required = true`.

**Final Summarizer:** on an empty NSR block, generate no narrative and no follow-up questions; simply
acknowledge: *"No data is available for the selected filters. You may want to adjust the time range,
filters, or metric."*

### CAP-ERR-7 — Error-input detection and sanitization
**Owner:** `SUM` · **Source:** `summarizer.md` §8.5

Detect an error input when the **NSR analytical block**:
- contains words like `error`, `failed`, `invalid`, `exception`, `could not`, `unable to`, `timeout`,
  `unavailable`; or
- references internal system components by name: `DAX`, `Validator`, `Executor`, `Summarizer`, `agent`,
  `pipeline`; or
- contains technical identifiers such as `INVALID_FILTER`, `EXECUTION_UNSAFE_PATTERN`, error codes,
  stack traces, or JSON error objects.

**Explicit false-positive guard:** the Ontology team's semantic context is **not** an error input. It is
a JSON object that legitimately contains the word "Ontology", JSON structures, and empty arrays — none
of which are errors. Detection applies **only** to the NSR block.

On detection, respond **only** with the following, translated to the user's language:

> *"The information you requested could not be retrieved. Please try rephrasing your question,
> adjusting your filters, or selecting a different time range."*

Do not include technical error details or any system component name; do not generate a headline,
narrative, or follow-up questions; do not attempt to summarize or interpret the error.

### CAP-ERR-8 — Developer best-effort degradation (no failure output)
**Owner:** `NDEV` · **Source:** `dax_query_developer.md` §2, §23, §25

The DAX Developer has **no failure output** — it always returns executable DAX. Degradation ladder:
apply semantic governance defaults → use the closest valid semantic object → omit unresolvable filters
→ generate DAX with what is available. Never produce a refusal or error message. On self-validation
failure, correct inline and proceed rather than blocking. See CAP-DAX-20, CAP-DAX-22.

### CAP-ERR-9 — Visualization error handling
**Owner:** `VIZ` · **Source:** `visualization_agent.md` §4.7, §10.15, §15

Errors are returned as valid Plotly JSON with `visualization_generated: false` plus `error_type`,
`severity`, and `reason`. Fourteen error types (CAP-VIZ-25). Rendering stops on any `CRITICAL`
validation failure. An unrenderable requested chart returns an error rather than a silent substitution
(CAP-VIZ-14). Pre-execution invocation returns a handoff object, never a placeholder (CAP-VIZ-5).

### CAP-ERR-10 — Undefined retry semantics
**Owner:** `ORCH` · **Source:** `docs/context-flow.md` lines 236-239

**Known gap.** On a `REQUIRES_CHANGES` rejection, whether the query loops back to the DAX Developer for
a retry or the cycle terminates is orchestrator-level behavior that the prompts do not specify. The
prompts define only the tokens the orchestrator routes on. This must be decided explicitly during
migration. See Appendix D.

---

## Appendix A — Agent × Capability ownership matrix

`●` = primary owner · `○` = shares or enforces the capability

| Domain | IC | ODEV | OVAL | OEXE | OSUM | NDEV | NVAL | NEXE | NSUM | VIZ | SUM | ORCH |
| --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **1. Orchestration** (13) | ● | | ○ | | | | ○ | | | | | ● |
| **2. Intent** (25) | ● | | | | | | | | ○ | | | |
| **3. Ontology** (28) | ○ | ● | ● | | ● | ○ | | | | | | |
| **4. Governance** (10) | ● | ○ | | | | ● | ○ | | | | | |
| **5. Model knowledge** (14) | ○ | | | | ○ | ● | ○ | | ○ | | ○ | |
| **6. Time & Calendar 445** (23) | ● | | | | ○ | ● | ○ | | | ○ | | |
| **7. DAX compilation** (23) | | | | | | ● | | | | | | |
| **8. Validation** (9) | | | ● | | | ○ | ● | | | | | |
| **9. Execution** (3) | | | | ● | | | | ● | | | | ○ |
| **10. Result formatting** (15) | | | | | | | | | ● | | ○ | |
| **11. Visualization** (26) | ○ | | | | | | | | ○ | ● | | ○ |
| **12. Narration** (12) | | | | | | | | | ○ | | ● | |
| **13. Guardrails** (9) | ● | ○ | ○ | ○ | ● | ● | ○ | ○ | ● | ● | ○ | |
| **14. Localization** (7) | ● | | | | ○ | ○ | | | | ○ | ● | |
| **15. Error handling** (10) | ● | | | | ● | ● | | | ● | ● | ● | ○ |

**Per-agent capability load** (a rough proxy for migration effort):

| Agent | Prompt lines | Primary-owned capabilities |
| --- | --- | --- |
| NSR DAX Developer | 3782 | 23 DAX + 10 model + 9 time + governance = **~45** |
| Intent Clarifier | 1976 | 25 intent + 13 orchestration + governance + time = **~45** |
| Visualization Agent | 3600 | **26** |
| Ontology Result Summarizer | 528 | **~19** |
| Final Summarizer | 415 | **12** |
| NSR Result Summarizer | 397 | **15** |
| Ontology DAX Validator | 385 | **~4** |
| Ontology DAX Developer | 344 | **~9** |
| NSR DAX Validator | 193 | **~5** |
| Both Executors | 5 (identical) | **3** (one shared spec) |

Note the inversion worth carrying into the new design: the Visualization Agent is the second-largest
prompt in the system and owns 26 capabilities, yet contributes nothing to answer correctness. The two
Validators together are 578 lines and own 9. The Executors are 5 lines.

---

## Appendix B — Data contracts reference

### B.1 `today_context` (12 fields, always present)

```json
"today_context": {
  "day_445": "<MMM DD YYYY>",   "week_445": "<YYYY W##>",  "month_445": "<YYYY MMM>",
  "quarter_445": "<YYYY Q#>",   "half_445": "<YYYY H#>",   "year_445": "<YYYY>",
  "day_445_code": "<YYYYMMDD>", "week_445_code": "<YYYYWWW>", "month_445_code": "<YYYYMM>",
  "quarter_445_code": "<YYYYQQ>", "half_445_code": "<YYYYHH>", "year_445_code": "<YYYY>"
}
```
All values quoted strings; codes zero-padded to fixed width. Never displayed to the user. See
CAP-TIME-4.

### B.2 `time.window` (populated for multi-period requests only)

```json
"time": { "grain": "<Day|Week|Month|Quarter|Half|Year>",
  "window": { "type": "rolling" | "explicit_range", "requested": "<user phrase verbatim>",
              "start_label": "", "end_label": "", "start_code": "", "end_code": "" } }
```
Boundaries inclusive; `{}` for single-anchor intents. See CAP-TIME-7.

### B.3 `country_scope`

```json
"country_scope": { "column": "'Ship From'[L1.5 - Country]", "values": ["Colombia"],
                   "country_scope_required": true, "unsupported_country_requested": false }
```
`values` ⊆ {Colombia, Mexico, Brazil}. See CAP-GOV-1.

### B.4 `ontology_metric_classification_filters` (all six mandatory)

```json
{ "aggregation_default": null, "domain": null, "grain": null,
  "source_system": null, "cardinality": "none", "normalization": "(none)" }
```
Unresolvable values are `null` and the category is added to `required_resolutions`. Vocabularies in
CAP-ONTO-3. See CAP-INTENT-13.

### B.5 `filters` entry shape

```json
{ "column": "'Table'[Column]", "operator": "=" | "<>" | "ALL", "value": <value or null> }
```
`ALL` (value `null`) means emit **no** filter on that column. See CAP-GOV-5.

### B.6 Ontology query output columns (exactly 8)

```
display_name · business_description · technical_description · dax_expression
object_type  · valid_slicers        · invalid_slicers       · known_pitfalls
```
See CAP-ONTO-6.

### B.7 `ontology_context` (the Ontology team's return value)

```json
{
  "ontology_status": "ok" | "no_context",
  "relevant_dimension_columns": { "<TableName>": ["'Table'[Column]"] },
  "candidate_dimension_values": { "'Ship From'[L1.3 - Bottler]": ["CO Coca-Cola Femsa"] },
  "ambiguous_terms": { "<user term>": ["'Table'[Column]", "'Other'[Column]"] },
  "unresolved_terms": [],
  "kpi_measures": [ { "display_name": "", "business_description": "", "dax_expression": "",
                      "valid_slicers": "", "invalid_slicers": "", "known_pitfalls": "" } ],
  "business_rules": [ { "display_name": "", "business_description": "", "technical_description": "",
                        "dax_expression": "", "valid_slicers": "", "invalid_slicers": "",
                        "known_pitfalls": "" } ]
}
```
Max 5 `kpi_measures`. Missing fields become `""`, never omitted. See CAP-ONTO-27, CAP-ONTO-28.

### B.8 Canonical dimension value reference payload

Carried inside `business_description` of a `dimension_value_reference` row. See CAP-ONTO-10.

### B.9 Visualization input / output

**In:** `visualization_required`, `visualization_allowed`, `execution_status`,
`executed_dataset_exists`, `executed_result`, `visualization_spec`.
**Out:** `{"data": [ …traces… ], "layout": { …, "meta": { …10 fields… } }}` — no other top-level
properties. See CAP-VIZ-6, CAP-VIZ-8, CAP-VIZ-24.

### B.10 Validator outputs

`APPROVED` — or, NSR: `{"status":"REQUIRES_CHANGES","errors":[{"type","severity","message","fix"}]}`;
Ontology: `REQUIRES_CHANGES` + bulleted issues. The word `APPROVED` must never appear in a rejection.
See CAP-VAL-9.

### B.11 Fixed literal strings (routing-critical)

These exact strings are matched by the orchestrator or the user-facing layer and must be preserved
byte-for-byte:

| String | Emitted by | Purpose |
| --- | --- | --- |
| `LATAM_NSR_Ontology` | IC | route to Ontology team |
| `NSR_LATAM_Cube_UAT` | IC | route to NSR team |
| `Summarizer` | IC | route to Final Summarizer |
| `Dear User,` | IC | clarification, terminates cycle |
| `APPROVED` | both Validators | approval gate |
| `REQUIRES_CHANGES` | both Validators | rejection |
| `The chart you requested will be displayed below.` | NSUM | visualization routing gate |
| `No data available for the requested filters.` | NSUM | empty result |
| `This deployment only supports Colombia, Mexico, and Brazil data.` | IC | country rejection |
| `EVALUATE` | both Developers | required first token of DAX |

---

## Appendix C — Known inconsistencies in the current system

All verified against the files. These are documentation and hygiene defects, not capability gaps — but
they matter for migration because they are places where the docs will mislead whoever reads them next.

### C.1 Three contradictory pipeline topologies

| Source | Claimed flow |
| --- | --- |
| `docs/context-flow.md` lines 62-67 | `IC → Ontology → NSR → SUM`, with **VIZ as a parallel branch off IC** |
| `intent_clarifier.md` lines 100-104, §2 | `IC → Ontology → IC → Cube → NSR DAX Summarizer → VIZ` (VIZ routed **by the summarizer**) |
| `visualization_agent.md` lines 103-121 | linear `… → DAX Executor → Visualization Agent → Summarizer` |

`context-flow.md`'s flowchart is contradicted by `intent_clarifier.md` lines 100-104, which states
plainly: *"The Intent Clarifier does not invoke VisualizationAgent directly… Final routing to
VisualizationAgent is handled downstream after successful DAX execution and NSR DAX summarization."*
**The prompt-level contract is the one actually implemented** (§0.2 above).

### C.2 Stale bug-tracking entry contradicts current behavior

`docs/bug-tracking.md` line 11 documents a "pivot attempt step" for 50+ row tables that reduces row
count by pivoting on a suitable dimension. Both `dax_result_summarizer.md` (§0, §5) and `summarizer.md`
(§3.6) now **hard-ban** pivoting, transposition, and cross-tabulation anywhere in the pipeline. That
entry describes reverted behavior and should be corrected or removed.

### C.3 README drift

`README.md`'s structure block references `prompts/archive/` and `evals/results/`, neither of which
exists on disk, and omits the entire Ontology team (4 agents) plus `summarizer.md`.

### C.4 The "no duplicated rules" convention is not followed

`docs/prompt-governance.md` line 21 says *"No duplicar reglas críticas en múltiples prompts si se puede
evitar."* In practice the hierarchy tables and canonical column mappings are duplicated across four
files: `intent_clarifier.md` §12–13, `dax_query_developer.md` §7, `ontology_dax_result_summarizer.md`
§Available Tables and Columns, and `summarizer.md` §7.5. The four copies are **not identical** — the
Developer's table list omits `'Record Type'` and the discount dimension tables that the Ontology
Summarizer's list includes (CAP-MODEL-1). This is a live drift risk and a strong argument for a single
shared schema artifact in the new architecture.

### C.5 Two empty stubs

`prompts/nsr_system/system_prompt.md` contains "Pendiente de definir." plus five empty headings.
`prompts/shared/business_rules.md` is a Spanish placeholder with five example bullets. Neither is
referenced by any agent. `prompt-governance.md` designates the latter as the canonical home for shared
rules — the convention in C.4 was meant to be implemented here and never was.

### C.6 Changelog stale

`CHANGELOG_PROMPTS.md` holds a single entry (`2026-04-17 — v0.1.0`, initial scaffold) despite roughly
twelve prompt-changing commits since. `prompt-governance.md` rule 2 requires every prompt change to
update it.

### C.7 Ontology snapshot untracked

`docs/Ontology_v6.csv` is untracked in git, so the snapshot backing `'agent_nsr metrics'` is not
versioned alongside the prompts that depend on its column names and value vocabularies.

### C.8 Internally inconsistent rule pair (reconciled in-prompt)

`dax_query_developer.md` §9 "Business Filter Preference" says to prefer label columns and not to use
Code columns; §10B says Code columns are mandatory inside `FILTER()`. These read as contradictory in
isolation and are reconciled only by a single scoping sentence at §9 ("This preference governs GROUP BY
/ display columns only"). Worth restating as two separate, explicitly scoped rules. See CAP-TIME-13.

---

## Appendix D — Migration risk notes

Ordered by how much damage getting them wrong would do.

### D.1 The routing mechanism is string-matched and brittle

Control flow depends on literal first-line prefixes and on the substring `APPROVED` (Appendix B.11). A
new architecture will almost certainly replace this with typed handoffs or tool calls — which is an
improvement, but note that several prompt rules exist **solely** to protect the string mechanism
(CAP-ORCH-2 prefix priority, CAP-VAL-9's `APPROVED`-never-in-rejection rule, CAP-FMT-11's
first-characters requirement). Those specific rules can be **retired** once routing is typed. Retiring
them is a win; forgetting they were load-bearing and dropping the *behavior* they protected is not.

### D.2 Retry semantics are undefined and must be decided

The single largest genuine unknown (CAP-ERR-10). Today a `REQUIRES_CHANGES` produces a token and
nothing in the prompts says what happens next. Decide explicitly: bounded retry with the error fed
back, or terminate with a user-facing message. Note the interaction with the NSR Validator's
approve-by-default posture — with only three checks, rejections are rare, so the retry path is likely
untested in production.

### D.3 Validation is not where it looks like it is

`dax_validator.md` is 193 lines and checks three things. The real correctness enforcement lives in the
DAX Developer's own ~40-item self-validation checklist (CAP-DAX-22) and in the governance rules it
applies to itself. A migration that "ports the validator" gets 3 checks and silently loses ~40. If the
new architecture wants a real validator, CAP-DAX-22 is the specification to build it from — and
CAP-GOV-7 (the Validator being *forbidden* to check governance) must then be revisited deliberately.

### D.4 Prompt size is concentrated in two files that do very different work

`dax_query_developer.md` (3782 lines) and `visualization_agent.md` (3600 lines) are 64% of the system's
prompt volume. But the Developer's bulk is **irreducible domain knowledge** — semantic value
dictionaries, measure catalogs, calendar rules — while the Visualization Agent's bulk is **28 largely
formulaic chart specifications** (CAP-VIZ-18). The latter is a strong candidate for extraction into
data (a chart-spec table or schema) rather than prose. The former mostly needs to move into a queryable
schema/ontology rather than a prompt.

### D.5 Duplicated schema knowledge will drift

Four non-identical copies of the hierarchy/column tables exist today (C.4). If the new architecture
keeps per-agent prompts, this drifts again. Recommend a single machine-readable schema artifact that
every agent reads, with the `'Record Type'` / discount-dimension discrepancy resolved as part of the
migration.

### D.6 The string-typed `'Period'` constraint drives a large fraction of the design

`today_context`, `time.window`, the Code-column discipline, the dynamic-date and data-derived-anchor
bans, the `ISFILTERED` dummy-gate workaround, and the mandatory upper bound — six capability clusters —
all exist because `'Period'` columns are text. If the underlying model can be changed to expose real
date columns, a very large amount of this complexity disappears. **Check this before rebuilding it.**
If it cannot change, all six clusters must migrate together; they are not independently droppable.

### D.7 The cube contains future-dated rows

CAP-TIME-15 exists because loaded future periods make unbounded WTD/MTD/QTD/YTD measures accumulate
into the future and return wrong numbers. This is a data-level fact, not a prompt-level one — it will
still be true in the new architecture, and the upper bound must be reimplemented or the underlying data
issue fixed.

### D.8 Ontology-empty must stay non-terminal

CAP-ERR-4 and CAP-ERR-5 were clearly written in response to a real incident: an empty ontology response
surfacing to users as a failure or "no access" message. The guard is spread across two prompts and is
easy to lose when agent boundaries move. Any new design must keep a crisp answer to "which single
upstream result is allowed to make the response an error?" — today it is exactly one: the NSR
analytical block.

### D.9 Governance defaults are silent and invisible to the user

Five filters are applied to every query (CAP-GOV-4) and the user is never told. The Scope line has an
`[Active filters]` field (CAP-FMT-10) but the governance defaults are not required to appear in it.
Users therefore cannot tell that GV Brands and Non-KO products were excluded from their number. Worth
deciding explicitly whether the new architecture surfaces applied governance.

### D.10 Two agents are one prompt; one prompt is two stubs

Small but concrete: the Executors are byte-identical (CAP-EXEC-2), so model them as one component with
two bindings. And `system_prompt.md` / `shared/business_rules.md` carry nothing (C.5) — do not port
them, but do decide whether the shared-rules idea they represent should finally be implemented (see
D.5).

---

*End of catalog. 15 domains · 227 capabilities · 11 source prompts · extracted 2026-08-18.*

