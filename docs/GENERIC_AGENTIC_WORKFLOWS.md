# Generic Agentic Workflows

A compact overview of the reusable multi-agent production system in `AgentWorkflowAdaptations`. Domain playbooks (C++ games, Android, assets) are specializations of this kernel — they rename gates and add specialists; they do not invent a new control loop.

---

## Design thesis

LLM agents fail in production when they share one unbounded context, improvise handoffs, and mix planning with implementation. This system treats agent work as a **software factory**:

- **Roles** with write ownership and explicit “do not touch” zones
- **A state machine** that the coordinator and orchestrator must agree on
- **Prerequisite gates** for creative / product work that must not be crammed into that machine
- **Small, typed handoffs** instead of pasted transcripts
- **Maturity tiers** so a spike is not forced to carry the same machinery as a multi-title studio

The same skeleton was first proven on a trading-engine factory, then adapted to games and Android without changing coordination, retries, review gates, or the micro-TDD cycle.

---

## Layered factory

```
Creative / product (outside the automated loop)
        ↓  approved artifacts + flags
Planning   (epics → feature specs → coordinator)
        ↓  SPEC_ACCEPTED
Implementation  (TDD plan → code → build)
        ↓  FEATURE_READY
Quality    (review, domain tests, playtest / UI / security as needed)
        ↓
Infra / release
```

**Code loop (generic).** Specialists advance a feature through a linear machine. Domain names change; structure does not:

```
SPEC_ACCEPTED → TEST_PLAN_READY → REVIEW_TESTS_PASSED → IMPLEMENTATION
  → REVIEW_CODE_PASSED → BUILD_PASSED → UNIT_TESTS_PASSED
  → <domain integration tests> → <domain end-to-end> → FEATURE_READY
```

Trading used backtest / simulated-live. Games use gameplay / playtest. Android uses integration / UI. Rollback, retry budgets, DEBUG, and human escalation stay the same.

**Coding micro-cycle.** Plan → failing unit test → implement → build → re-run tests → review → (optional) commit. Language and build system are skill addenda, not a different process.

**Creative layer (parallel, not in-loop).** Design, UX, and art direction produce prerequisites (`mechanic_spec_accepted`, `ux_accepted`, `visual_assets_ready`, …). The coordinator checks flags before `SPEC_ACCEPTED` or `IMPLEMENTATION`. Pulling those agents into the state machine would mix open-ended judgment with a closed quality automaton — a deliberate non-goal.

**Asset production (second coordinator).** A creative coordinator merges requirement briefs and style constraints into class-level production plans, routes to visual / audio / GUI / 3D / animation / cutscene agents, then validation (style, permanence, cost). Integration into the engine is a later pipeline step, not the producer’s job.

---

## Contracts that keep agents honest

| Mechanism | What it solves |
|-----------|----------------|
| **Handoff DTOs** (JSON Schema: feature, review, strategic query, profiler signal) | Pointers + `context_pack` + `task_difficulty`, not whole knowledge bases. Validated via MCP or `jsonschema`. |
| **Access matrix** | Each role may write a narrow tree (specs, `src/`, strategic KB, infra). Soft-enforced in prompts and MCP allowlists; reviewed by humans. |
| **Git kill-switch** (`GIT_ENABLED`) | Agents keep editing and testing; mutating Git is deferred and logged. One workspace flag, workspace-wide Cursor rule. |
| **Modification zones** | Protected / high / medium / low / free confirmation. Core systems ask; tests and docs proceed. |
| **Recommendation-with-confidence** (T2+) | Options cite evidence, numeric confidence, disconfirming tests, and a user override prompt. |

---

## Knowledge, memory, and cost

**Strategic KB (L0–L3).** Navigation → pillars → topic pages → links to specs/ADRs. An index (`manifest.json`) is built so T2+ agents load a context pack instead of walking the whole tree.

**User profiler.** Preference signals land in structured summaries; the same recommendation skill consumes them so defaults track the director, not the model’s taste.

**Telemetry v2.** Each loop run records difficulty, routing, tokens, estimated cost, wrong assumptions, review fails. Aggregation feeds a **model-routing policy**: trivial work on fast models; failures bump the next run a tier. Cost is estimated from a local price table (Cursor does not expose billing).

**MCP workspace server.** Search/read KB, validate handoffs, append audit events, get/update profiler — tools gated by role. Soft enforcement by design: the interesting problem is protocol, not OS sandboxing.

---

## Scale without copy-paste rot

**T0–T3 maturity.** T0 is a single agent. T1 adds the coordinator loop and telemetry. T2 adds DTOs, KB hierarchy, confidence recommendations. T3 adds MCP, audit aggregation, and routing review. Games declare a tier; skills declare `tier_min`. Pause a title and demote docs — do not delete history.

**Base templates + sync.** Generic sections in `agents/*.md` (workflow, constraints, skill lists) propagate to per-game copies via markers (`GENERIC-SECTION` vs `GAME-SECTION`). No runtime inheritance: markdown stays reviewable; CI can `--audit` drift.

**Skills registry.** Machine-readable triggers, consumers, and outputs; human Invocation blocks live in each `SKILL.md`. Playbooks map 1:1 to agent files so a new title copies the factory and specializes style, paths, and anti-patterns.

---

## What this demonstrates

The transferable skill is not “many Cursor agents.” It is **operations design for unreliable workers**: a single control loop, domain adapters at the edges, typed interfaces, write-scoping, gated side effects, and a maturity ladder so complexity is earned. Creative work stays human-gated and parallel; implementation stays TDD-gated and serial. Templates stay syncable; games stay allowed to override.

That is the generic workflow. Everything else in this folder is an instance.
