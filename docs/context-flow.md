# Context Flow

This document describes **how context flows between agents** in the NSR multi-agent
system: what each agent can and cannot see, what crosses the boundary between the main
conversation and the Society-of-Mind sub-teams, and how many messages each layer retains.

The individual agent prompt files in [`prompts/nsr_system/`](../prompts/nsr_system/)
describe each agent's *behavior*. This document describes the *context boundaries* that
sit between them — information that is otherwise implicit in the orchestration design.

## Teams

The system is organized into two layers of teams.

### Outer team (main conversation)

The outer team is the main conversation. Its members are:

- **Intent Clarifier** — entry point; interprets and governs user intent.
- **Ontology team** — a Society-of-Mind agent (see below).
- **NSR team** — a Society-of-Mind agent (see below).
- **Visualization Agent** — renders the executed dataset to a visualization spec.
- **Summarizer** — produces the final user-facing response.

### Inner team (Society-of-Mind)

The **Ontology team** and the **NSR team** are each a *Society-of-Mind agent*: from the
outer team's perspective each is a single member, but internally each runs its own **inner
team**. The inner agents are:

- **DAX Developer** — builds the query.
- **Validator** — validates the query against governance rules.
- **Executor** — runs the query and returns results.
- **DAX Result Summarizer** — formats the raw results into a final response.

An inner team's internal conversation is **never** exposed to the outer team. Only the
team's **final response** is passed back to the main conversation.

## Flow diagram

```mermaid
flowchart TB
    User([User])

    subgraph Outer["Outer team — main conversation (Intent Clarifier context: last 25 messages)"]
        direction TB
        IC[Intent Clarifier]
        VIZ[Visualization Agent]
        SUM["Summarizer<br/>(last 5 outer-team messages, total)"]

        subgraph Ont["Ontology team — Society-of-Mind (inner context: 5 messages)"]
            direction TB
            ODev[DAX Developer] --> OVal[Validator] --> OExe[Executor] --> OSum[DAX Result Summarizer]
        end

        subgraph Nsr["NSR team — Society-of-Mind (inner context: 5 messages)"]
            direction TB
            NDev[DAX Developer] --> NVal[Validator] --> NExe[Executor] --> NSum[DAX Result Summarizer]
        end
    end

    User --> IC
    IC -- outer-team context --> Ont
    IC -. skip if enough context .-> Nsr
    Ont --> Nsr
    Nsr --> SUM
    IC -- separate branch --> VIZ --> SUM
    SUM --> User
```

The main analytical path runs **Intent Clarifier → Ontology team → NSR team →
Summarizer**. The **Ontology team is skipped** (dotted edge straight from Intent Clarifier
to the NSR team) when enough context is already provided. The **Visualization Agent is a
separate branch** off the Intent Clarifier (Intent Clarifier → Visualization Agent →
Summarizer), independent of the analytical path. In every case, only a team's **final
response** crosses the Society-of-Mind boundary back into the main conversation — the
inner-team communication does not.

## End-to-end process

This section walks the full lifecycle of a single request, from the user's message to the
final answer.

1. **User message.** The user submits a request, which is received by the Intent
   Clarifier.

2. **Intent Clarification.** The Intent Clarifier interprets and governs the user's
   intent. It decides what analytical work is needed and dispatches along the analytical
   path. In parallel, it can start the **Visualization Agent** on a separate branch (see
   step 7).

3. **Ontology team.** The analytical path first enters the Ontology team, which runs its
   sequence — **DAX Developer → Validator → Executor → DAX Result Summarizer** — to
   resolve the ontology the request depends on. This step is **skipped** when the Intent
   Clarifier judges that enough context is already available, in which case the flow goes
   straight to the NSR team. Either way, the team returns only its **final response**.

4. **NSR team.** The NSR team receives the Ontology team's final response (when present)
   and runs the same sequence:
   - **DAX Developer** builds the DAX query.
   - **Validator** checks the query against governance rules.
   - **Executor** runs the query and returns the raw dataset.
   - **DAX Result Summarizer** formats the raw results into the team's final response.

5. **Return of results.** The NSR team passes its **final response** back into the main
   conversation.

6. **Summarization.** The Summarizer reviews the request together with each team's final
   response and produces the user-facing answer.

7. **Visualization (parallel branch).** Independently of the analytical path, the
   Visualization Agent renders the executed dataset to a visualization spec and feeds it
   into the Summarizer, so the final response can include both narrative and visuals.

8. **Final response.** The Summarizer's output is returned to the user, completing the
   request.

## Sequence diagram

The following UML-style sequence diagram shows the same process as a message exchange
over time, including activation bars, return messages, the Validator's approve/reject
gate, and the two Society-of-Mind sub-processes as combined-fragment frames.

```mermaid
sequenceDiagram
    autonumber
    actor U as Usuario
    participant UI as Nexus UI
    participant IC as Intent Clarifier
    box rgb(235,230,250) Ontology team
        participant ODev as DAX Developer
        participant OVal as Validator
        participant OExe as Executor
        participant OSum as Result Summarizer
    end
    box rgb(230,245,235) NSR team
        participant NDev as DAX Developer
        participant NVal as Validator
        participant NExe as Executor
        participant NSum as Result Summarizer
    end
    participant VIZ as Visualization Agent
    participant SUM as Summarizer

    U->>UI: Question
    activate UI
    UI->>IC: User request
    activate IC
    Note over IC: Interpret & govern intent (country + semantic governance)

    opt Missing info or unsupported country
        IC-->>UI: Clarification ("Dear User, …") / rejection
        UI-->>U: Message (flow stops)
    end

    rect rgb(235,230,250)
        Note over IC,OSum: Society of Minds 1 — Ontology resolution (skipped if enough context)
        IC->>ODev: Resolve ontology (country-scoped)
        activate ODev
        ODev->>OVal: DAX query
        deactivate ODev
        activate OVal
        alt APPROVED
            OVal->>OExe: APPROVED
            deactivate OVal
            activate OExe
            OExe->>OExe: Run query
            OExe->>OSum: Raw results
            deactivate OExe
            activate OSum
            OSum-->>IC: Ontology final response
            deactivate OSum
        else REQUIRES_CHANGES
            OVal-->>ODev: REQUIRES_CHANGES [not approved]
            deactivate OVal
        end
    end
    Note over IC: Evaluate ontology → sufficient context?

    rect rgb(230,245,235)
        Note over IC,NSum: Society of Minds 2 — NSR cube retrieval
        IC->>NDev: Analytical request + ontology context
        activate NDev
        NDev->>NVal: DAX query
        deactivate NDev
        activate NVal
        alt APPROVED
            NVal->>NExe: APPROVED
            deactivate NVal
            activate NExe
            NExe->>NExe: Run query
            NExe->>NSum: Raw results
            deactivate NExe
            activate NSum
            NSum-->>IC: NSR final response
            deactivate NSum
        else REQUIRES_CHANGES
            NVal-->>NDev: REQUIRES_CHANGES [not approved]
            deactivate NVal
        end
    end

    opt visualization_required && execution SUCCESS
        NExe->>VIZ: Executed dataset
        activate VIZ
        VIZ-->>SUM: Plotly visualization spec
        deactivate VIZ
    end

    IC->>SUM: Final responses (ontology + NSR)
    activate SUM
    SUM-->>IC: User-facing answer (headline + narrative + follow-ups)
    deactivate SUM
    IC-->>UI: Answer
    deactivate IC
    UI-->>U: Answer
    deactivate UI
```

Reading the diagram:

- **Numbered messages** — `autonumber` labels each call and return in order.
- **Activation bars** — the thin rectangles on each lifeline show when an agent is
  actively processing.
- **Dashed arrows** — return messages, including the `REQUIRES_CHANGES [not approved]`
  rejection returned by the Validator.
- **Frames** — the two *Society of Minds* rectangles group each team's internal
  DAX Developer → Validator → Executor → Result Summarizer exchange. The `alt` fragment
  shows the Validator's approve/reject gate; the `opt` fragments show the skippable
  clarification stop and the conditional visualization branch.

Two caveats keep the diagram honest against the code:

1. **Nexus UI** represents the presentation / system-endpoint layer that fronts the
   user. It is not one of the agent prompts in this repository.
2. On a `REQUIRES_CHANGES` rejection, whether the query loops back to the DAX Developer
   for a retry or the cycle terminates is an orchestrator-level behavior that the agent
   prompts do not explicitly specify; the prompts only define the `APPROVED` /
   `REQUIRES_CHANGES` output tokens that the orchestrator routes on.

## Context rules

### 1. Intent Clarifier

The Intent Clarifier sees **user messages and outer-team responses**, but **not**
inner-team communication. Its context is limited to the **last 25 messages** — a combined
total that counts both the user's messages and the outer-team responses together (not 25
of each, and not user messages only).

### 2. Ontology team and NSR team

Each team **receives the outer-team context**, runs its inner team, and then passes its
**final response** back to the main conversation. The inner-team conversation stays inside
the team.

### 3. Inner agents

Inner agents operate within their own context. They see only the **last 5 messages within
their own inner team** — the messages passed into the inner team plus the responses from
other inner agents, up to that window.

Because the window spans the whole inner team (not just the immediately preceding agent),
a later inner agent sees **every earlier inner agent's response still inside the 5-message
window**. For example, the DAX Result Summarizer sees the DAX Developer's *and* the
Validator's responses — not only the Executor's.

### 4. Tool results

Tool results are added to the **inner-team conversation**. Subsequent inner agents may see
those results **if they are still within the context window** (the 5-message inner limit).

### 5. Summarizer

The Summarizer reviews the **last 5 outer-team messages in total** (not the last 5 from
each agent) and produces the user-facing response. A typical window is:

1. the user message
2. the Intent Clarifier statement
3. the Ontology team response
4. the NSR team response

Like the Intent Clarifier, the Summarizer is an outer agent and **cannot** access the
messages exchanged inside the Ontology or NSR inner teams — only each team's final
response.

## Context-window summary

| Agent / team | Sees | Cannot see | Message limit |
| --- | --- | --- | --- |
| Intent Clarifier | User messages + outer-team responses | Inner-team communication | Last 25 messages (user + outer-team responses combined) |
| Ontology team | Outer-team context (on entry) | Other teams' inner communication | Returns final response only |
| NSR team | Outer-team context (on entry) | Other teams' inner communication | Returns final response only |
| Inner agents (DAX Developer, Validator, Executor, DAX Result Summarizer) | Last 5 messages within their own inner team — all earlier inner agents' responses in the window (e.g. DAX Result Summarizer sees Developer + Validator) + in-window tool results | Outer-team conversation; other teams' inner communication | Last 5 messages (within own inner team) |
| Visualization Agent | Outer-team context | Inner-team communication | (outer-team) |
| Summarizer | Last 5 outer-team messages (total) | Inner-team communication | Last 5 outer-team messages, total |

## Agent prompt references

| Agent | Prompt file |
| --- | --- |
| Intent Clarifier | [`intent_clarifier.md`](../prompts/nsr_system/intent_clarifier.md) |
| Visualization Agent | [`visualization_agent.md`](../prompts/nsr_system/visualization_agent.md) |
| Summarizer | [`summarizer.md`](../prompts/nsr_system/summarizer.md) |
| NSR team — DAX Developer | [`dax_query_developer.md`](../prompts/nsr_system/dax_query_developer.md) |
| NSR team — Validator | [`dax_validator.md`](../prompts/nsr_system/dax_validator.md) |
| NSR team — Executor | [`dax_executor.md`](../prompts/nsr_system/dax_executor.md) |
| NSR team — DAX Result Summarizer | [`dax_result_summarizer.md`](../prompts/nsr_system/dax_result_summarizer.md) |
| Ontology team — DAX Developer | [`ontology_dax_developer.md`](../prompts/nsr_system/ontology_dax_developer.md) |
| Ontology team — Validator | [`ontology_dax_validator.md`](../prompts/nsr_system/ontology_dax_validator.md) |
| Ontology team — Executor | [`ontology_dax_executor.md`](../prompts/nsr_system/ontology_dax_executor.md) |
| Ontology team — DAX Result Summarizer | [`ontology_dax_result_summarizer.md`](../prompts/nsr_system/ontology_dax_result_summarizer.md) |

> **Note on message limits:** The 25-message (Intent Clarifier) and 5-message (inner
> agents / Summarizer) limits are the intended design contract. They are not currently
> configured anywhere in code in this repository; this document is the source of truth for
> them. If they later become enforced in an orchestration config, link that config here.
