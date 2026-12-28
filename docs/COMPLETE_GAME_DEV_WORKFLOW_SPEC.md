# Complete Game Development Workflow — Architecture Specification (V2 Extension)

**Status:** Approved architecture (docs-only); implementation tracked in three follow-up PRs below.  
**Audience:** `workflow-architect`, consumer-repo integrators, IDE/CLI agents, and external bot operators.  
**Engine baseline:** AgentWorkflowAdaptations V2 (`schema_version: 2`, stdlib-only `workflow/` engine).  
**Related playbooks:** [`GAME_DEV_WORKFLOW.md`](../GAME_DEV_WORKFLOW.md), [`ASSET_PRODUCTION_WORKFLOW.md`](../ASSET_PRODUCTION_WORKFLOW.md), [`STRATEGIC_KB_HIERARCHY.md`](STRATEGIC_KB_HIERARCHY.md), [`ASSET_MEMORY_VECTOR_DB_ROADMAP.md`](ASSET_MEMORY_VECTOR_DB_ROADMAP.md).

---

## 1. Goals & Non-Goals

### 1.1 Goals

1. Cover **full game lifecycle** (concept → live ops), not only the engineering 6+2 FSM.
2. Introduce a **two-tier role topology** (5 global portfolio roles + 4 local creative/QA + 6 unchanged local engineering/platform roles = **15 total**).
3. Preserve V2 conventions: deterministic FSMs, JSON Schema handoffs, `access-policy.yaml` write boundaries, `AgentRunTelemetry`, `workflow/cli.py validate`, and `evaluate_runs.py` benchmarking.
4. Keep **AgentWorkflowAdaptations 100% generic and public**; wire private studio state through consumer `workflow/project.yaml` and a **separate private portfolio repository** (Option A).
5. Make every agent run (coding and non-coding) **traceable and comparable** via telemetry and typed handoffs.

### 1.2 Non-Goals (this spec does not implement)

- No changes to Python, JSON schemas, or role `.md` prompts in the docs-only PR.
- No hardcoding of private game titles, factions, or studio secrets in this repository.
- No autonomous external publishing (email, posts, DMs, store submissions) without explicit human approval.

---

## 2. Repository Boundary: Option A (Public Engine vs. Private Portfolio)

### 2.1 Public engine (`agent-workflow-adaptations`)

| Owns | Must not own |
|------|----------------|
| Generic FSM definitions, role prompts, JSON schemas, policies, CLI/MCP | Portfolio decision history, cross-project marketing calendar, private comp sets |
| Illustrative examples using placeholders (`<sample-game>`, `<universe-id>`) | Studio-specific lore canon text (only generic patterns) |
| `workflow/templates/project.game.yaml` field **names** and validation hooks | Private portfolio repo contents |

### 2.2 Private portfolio repository (e.g. `GameSeeds-Portfolio`)

Recommended parallel to any shared **Lore** canon repository:

```text
<GameSeeds-Portfolio>/                 # private; not a submodule of the public engine
  portfolio.yaml                       # portfolio_id, project_registry, default gates
  docs/decisions/decision-log.jsonl    # portfolio-scoped Director Proxy decisions
  docs/marketing/calendar.yaml         # Next Fest, launches, bundles (portfolio-wide)
  docs/art/style-guides/               # cross-project palettes, silhouette rules
  docs/assets/reuse-registry.yaml      # cross-project asset reuse index (IDs → repo paths)
  sync/                                # optional episodic shards (same pattern as KB sync)
```

### 2.3 Shared Lore repository (e.g. `Lore`)

- **Canon text** lives here; `loremaster` is the workflow gate, not the storage owner.
- Per-project KB (`docs/strategic/`) links into Lore topics; contradictions are **logged**, not silently merged.

### 2.4 Consumer wiring (`workflow/project.yaml`)

New top-level blocks (validated in **PR 2**; specified here for implementers):

```yaml
# --- PR 2: project-config.schema.json extensions (illustrative) ---
portfolio:
  enabled: true
  portfolio_repo: "git@github.com:<org>/GameSeeds-Portfolio.git"  # local path or URL
  portfolio_checkout: "external/portfolio"                          # optional relative path
  lore_repo: "git@github.com:<org>/Lore.git"
  lore_checkout: "external/lore"
  project_slug: "<sample-game>"           # key in portfolio project_registry

lifecycle:
  enabled: true
  state_path: "workflow/lifecycle/state.json"
  default_phase: "M0_CONCEPT"

director_proxy:
  enabled: true
  local_decision_log: "docs/decisions/decision-log.jsonl"
  portfolio_decision_log: "docs/decisions/decision-log.jsonl"  # resolved inside portfolio_repo root
  confidence_thresholds:
    low_risk_auto: 0.80
    medium_risk_auto: 0.90
  escalate_domains:
    - canon_override
    - spend_budget
    - external_publishing
    - core_loop_pivot
    - licensing_legal
  medium_risk_veto_digest_path: "workflow/logs/director-veto-digest.jsonl"

feedback_hub:
  enabled: true
  ledger_path: "workflow/feedback/ledger.jsonl"
  adapters:
    ai_playtest: { enabled: true }
    playtest_notes_forms: { enabled: true, inbox_glob: "workflow/feedback/imports/*.{md,csv}" }
    itch_io: { enabled: false, page_url: null }
    steam_reviews: { enabled: false }
    steam_forums: { enabled: false }
    discord: { enabled: false }
    social_comment_threads: { enabled: false }
```

**Resolution rule:** Paths under `portfolio_decision_log`, `docs/marketing/`, and `docs/assets/reuse-registry.yaml` resolve relative to the **portfolio checkout root**, not the game repo. Paths under `lore_repo` resolve relative to the lore checkout. The engine uses `workflow/config_loader.py` path discovery (same pattern as `workflow_root` / submodule layout).

---

## 3. Role Topology (15 Roles)

### 3.1 Naming & schema impact

- Existing `common.schema.json#/$defs/role_id` lists 9 roles; **PR 1** extends the enum with 6 new IDs (5 global + `playtest-lead`).
- Global roles use `knowledge_read.cross_project_read: portfolio` (or stricter) and **portfolio-scoped write prefixes** (PR 1 `access-policy.yaml`).
- `TaskHandoff.from_role` / `to_role` accept all 15 IDs after PR 1.

### 3.2 Global roles (portfolio-scoped)

| Role ID | Display name | Mission summary |
|---------|--------------|-----------------|
| `director-proxy` | Director Proxy / Global Coordinator | Cross-project orchestration; confidence-gated taste/decision proxy; dual-scope decision log; routes `TaskHandoff`s to local `coordinator`s and peer global roles. |
| `art-director` | Art Director | Portfolio visual steward; style bibles, readability, reuse registry; directs local `asset-planner` and `creative-producer`. |
| `loremaster` | Loremaster | Canon guardian vs. Lore repo + per-project KB; gates lore-bearing GDDs, assets, store copy. |
| `game-marketing` | Game Marketing | Positioning, store copy briefs, festival calendar, trailer beat sheets, launch cadence; **no outbound comms without human approval**. |
| `game-critic` | Game Critic | Portfolio-wide adversarial review before expensive implementation; `fatal` / `major` / `minor` findings. |

**`director-proxy` dual hat:** When acting as **Global Coordinator**, it emits `TaskHandoff` with `feature_id` = portfolio initiative or `lifecycle:<project_slug>`; when acting as **Decision Clone**, it emits `DirectorDecisionHandoff` (and may append decision logs without advancing engineering FSM).

### 3.3 Local roles — creative & QA

| Role ID | Change vs. V2 today |
|---------|---------------------|
| `designer` | **Narrowed:** gameplay loops, systems, balance, progression, UX, levels/encounters. **Offloads** playtest intake → `playtest-lead`; taste/decision proxying → `director-proxy`. |
| `playtest-lead` | **New:** Canonical feedback ledger; bridges AI playtest Episode Digests + human/player sources; emits prioritized `TaskHandoff`s. |
| `asset-planner` | Unchanged mission; **reports to** global `art-director` for style/reuse directives (`ArtDirectionHandoff`). |
| `creative-producer` | Unchanged mission; **reports to** global `art-director`. |

### 3.4 Local roles — engineering & platform (unchanged)

`coordinator`, `planner`, `implementer`, `reviewer`, `infra`, `workflow-architect` — same 6+2 FSM responsibilities as [`GAME_DEV_WORKFLOW.md`](../GAME_DEV_WORKFLOW.md).

### 3.5 Default routing tiers (PR 1 `model-routing.yaml`)

| Role | `default_tier` | `role_to_task_type` |
|------|----------------|---------------------|
| `director-proxy` | `reasoning` | `coordination` |
| `art-director` | `balanced` | `design` |
| `loremaster` | `reasoning` | `design` |
| `game-marketing` | `balanced` | `design` |
| `game-critic` | `reasoning` | `review` |
| `playtest-lead` | `balanced` | `coordination` |

---

## 4. Top-Level Game Lifecycle FSM

### 4.1 States

```text
M0_CONCEPT
    │
    ▼
M1_VERTICAL_SLICE ──loop──► M0_CONCEPT
    │
    ▼
M2_PRODUCTION ──loop──► M1_VERTICAL_SLICE
    │
    ▼
M3_PLAYTEST_POLISH ──loop──► M2_PRODUCTION
    │
    ▼
M4_LAUNCH_PREP ──loop──► M3_PLAYTEST_POLISH
    │
    ▼
M5_LIVE_OPS ──loop──► M3_PLAYTEST_POLISH | M2_PRODUCTION

Global modifiers (orthogonal):
  PAUSED      — explicit human or director-proxy hold; no destructive advancement
  ESCALATED   — retry/approval budget exhausted at lifecycle layer
  ARCHIVED    — terminal; read-only except workflow-architect metadata fixes
```

**Storage (PR 2):** `workflow/lifecycle/state.json` per project repo:

```json
{
  "schema_version": 2,
  "project_id": "<sample-game>",
  "lifecycle_state": "M1_VERTICAL_SLICE",
  "paused": false,
  "escalated": false,
  "archived": false,
  "entered_at": "2026-12-28T16:00:00Z",
  "gates_satisfied": ["mechanic_spec_accepted"],
  "active_sub_workflows": ["engineering_6plus2"],
  "notes": ""
}
```

`lifecycle_state` is **distinct** from engineering `workflow_state` in `specs/<feature_id>/state.json`.

### 4.2 Phase purposes & primary owners

| Phase | Purpose | Primary global | Primary local |
|-------|---------|--------------|---------------|
| `M0_CONCEPT` | Pitch, core loop hypothesis, comp landscape | `game-critic`, `game-marketing`, `director-proxy` | `designer` |
| `M1_VERTICAL_SLICE` | One shippable-quality loop + representative assets | `art-director`, `game-critic` | `designer`, `asset-planner`, `creative-producer`, `coordinator` |
| `M2_PRODUCTION` | Content-complete MVP | `art-director`, `loremaster` | All local roles |
| `M3_PLAYTEST_POLISH` | Human + AI feedback closure | `director-proxy` | `playtest-lead`, `designer`, `reviewer` |
| `M4_LAUNCH_PREP` | Store, trailer, press, platform compliance | `game-marketing`, `loremaster` | `infra`, `coordinator` |
| `M5_LIVE_OPS` | Updates, events, retention | `game-marketing`, `director-proxy` | `coordinator`, `designer` |

### 4.3 Entry / exit gates (lifecycle)

| Transition | Required gates (minimum) | Blocking handoffs |
|------------|--------------------------|-------------------|
| `M0 → M1` | `CriticVerdictHandoff` with no open `fatal`; `DirectorDecisionHandoff` on core loop; optional `MarketingBriefHandoff` positioning sketch | `game-critic`, `director-proxy` |
| `M1 → M2` | `mechanic_spec_accepted`; `visual_assets_ready` for slice scope; engineering feature(s) at `FEATURE_READY` for slice | `designer`, `creative-producer`, `coordinator` |
| `M2 → M3` | Content-complete checklist (project-defined); `CanonCheckHandoff` for shipping story/UI strings | `loremaster`, `coordinator` |
| `M3 → M4` | `FeedbackDigestHandoff` with no open `fatal` playtest issues; store copy `CanonCheckHandoff` | `playtest-lead`, `game-marketing` |
| `M4 → M5` | Human-approved launch checklist; **no** auto-send of marketing comms | `game-marketing`, human |
| `* → PAUSED` | `DirectorDecisionHandoff` or human | `director-proxy` |
| `* → ARCHIVED` | Human confirmation | `director-proxy` |

Gate names re-use `creative_gates` where applicable; lifecycle-specific gates are recorded in `lifecycle/state.json:gates_satisfied`.

---

## 5. Modular Sub-Workflows

Child workflows are **nested**, not merged into one FSM table. Each exposes entry/exit hooks callable from lifecycle transitions or from `director-proxy` / local `coordinator`.

| Sub-workflow ID | State machine | Entry trigger | Exit artifact |
|-----------------|---------------|---------------|---------------|
| `engineering_6plus2` | Existing `PREFLIGHT…FEATURE_READY` + `DEBUGGING` + `ESCALATED` | `coordinator` `state init` when lifecycle ≥ `M1` | `ResultHandoff` + green verification |
| `asset_production` | Documented in [`ASSET_PRODUCTION_WORKFLOW.md`](../ASSET_PRODUCTION_WORKFLOW.md) (manifest → pilot → batch) | `ArtDirectionHandoff` or `asset-planner` ready | Updated `asset-manifest.yaml` + gate flags |
| `ai_playtest_milestone` | `playtest verify` + `playtest critique` (non-blocking Aspect 2) | `playtest-lead` or `designer` at milestone | `PlaytestVerdictHandoff` |
| `canon_review` | Single-shot `loremaster` pass | Lore-touching doc/asset/copy change | `CanonCheckHandoff` |
| `marketing_brief` | `game-marketing` draft → human approve | `M0`/`M4` entry | `MarketingBriefHandoff` |
| `critic_review` | `game-critic` structured attack | Before `M1` build-out or major pivot | `CriticVerdictHandoff` |
| `feedback_ingest` | Adapter-driven ledger append + digest | Scheduled or `workflow/cli.py feedback ingest` | `FeedbackDigestHandoff` |

**Composition rule:** Engineering FSM **never** advances lifecycle phase automatically; only `workflow/cli.py lifecycle advance` (PR 2) or `director-proxy` with satisfied gates may do so. Engineering can run inside any lifecycle phase ≥ `M1`.

---

## 6. Typed Handoffs (new schemas — PR 1)

All new handoffs use `schema_version: 2`, `handoff_schema` const, ISO-8601 UTC `created_at`, and validate via `workflow/cli.py validate`.

### 6.1 Shared extensions to `common.schema.json` (PR 1)

- **`role_id`:** add 6 enums (§3).
- **`lifecycle_state`:** `M0_CONCEPT` … `M5_LIVE_OPS`, `PAUSED`, `ESCALATED`, `ARCHIVED`.
- **`finding_severity`:** `fatal`, `major`, `minor`.
- **`decision_scope`:** `local`, `portfolio`, `both`.
- **`task_type`:** add `critique`, `marketing`, `canon`, `feedback` (for routing eval buckets).

### 6.2 `DirectorDecisionHandoff`

| Field | Type | Notes |
|-------|------|-------|
| `handoff_schema` | `"DirectorDecisionHandoff"` | |
| `decision_id` | string | UUID or `dec-<iso>-<slug>` |
| `scope` | `decision_scope` | `both` → dual append (§7) |
| `domain` | string | e.g. `VIS`, `SCOPE`, `canon_override` |
| `question` | string | |
| `options` | array | `{ "id", "label", "summary" }` |
| `chosen_option_id` | string | |
| `confidence` | number 0–1 | |
| `auto_resolved` | boolean | true if ≥ threshold and not in `escalate_domains` |
| `escalated` | boolean | |
| `override_of` | string \| null | prior `decision_id` if human overturned |
| `preference_citations` | string[] | `MEM-*` IDs |
| `evidence_refs` | string[] | repo paths, digest IDs |
| `from_role` / `to_role` | `director-proxy` → target role | |
| `project_id` | string | |
| `lifecycle_state` | `lifecycle_state` | |

### 6.3 `CriticVerdictHandoff`

| Field | Type | Notes |
|-------|------|-------|
| `handoff_schema` | `"CriticVerdictHandoff"` | |
| `subject_type` | enum | `gdd`, `prototype`, `scope`, `market_fit`, `art_readability`, `store_hook`, `portfolio_overlap` |
| `steelman_summary` | string | Required before attack |
| `findings` | array | `{ severity, claim, evidence_refs, comparables[] }` |
| `taste_vs_flaw_flags` | array | per finding: `taste`, `flaw`, or `mixed` |
| `top_risks` | array (max 3) | `{ risk, cheapest_disproof_test }` |
| `portfolio_overlap` | array \| null | other `project_id`s at risk of cannibalization |
| `blocks_lifecycle_advance` | boolean | true if any `fatal` open |
| `from_role` | `game-critic` | `to_role` typically `director-proxy` or `designer` |

### 6.4 `FeedbackDigestHandoff`

| Field | Type | Notes |
|-------|------|-------|
| `handoff_schema` | `"FeedbackDigestHandoff"` | |
| `digest_id` | string | |
| `sources` | array | `{ adapter, item_count, time_range }` |
| `clusters` | array | `{ theme, sentiment, severity, linked_feedback_ids[] }` |
| `episode_digest_refs` | array | paths to AI playtest digests |
| `deduped_ticket_ids` | array | open `TaskHandoff` / issue IDs skipped |
| `recommended_routes` | array | `{ to_role, priority, objective }` |
| `from_role` | `playtest-lead` | |

### 6.5 `MarketingBriefHandoff`

| Field | Type | Notes |
|-------|------|-------|
| `handoff_schema` | `"MarketingBriefHandoff"` | |
| `brief_type` | enum | `positioning`, `store_page`, `trailer_beats`, `festival_pitch`, `launch_cadence`, `bundle` |
| `comps` | array | `{ title, relevance, lesson }` (generic examples OK in engine tests) |
| `hooks` | string[] | |
| `store_copy` | object \| null | capsule, short/long description **drafts** |
| `requires_human_approval` | const `true` | for any external use |
| `canon_check_ref` | string \| null | `CanonCheckHandoff` path if lore-touching |
| `from_role` | `game-marketing` | |

### 6.6 `ArtDirectionHandoff`

| Field | Type | Notes |
|-------|------|-------|
| `handoff_schema` | `"ArtDirectionHandoff"` | |
| `directive_type` | enum | `style_lock`, `palette`, `silhouette`, `reuse`, `key_art`, `trailer_visual` |
| `target_milestone` | `M0`–`M5` | |
| `affected_asset_classes` | string[] | |
| `reuse_candidates` | array \| null | `{ asset_id, source_project_id, rationale }` from portfolio registry |
| `prompt_sheet_refs` | string[] | paths in portfolio or project repo |
| `from_role` | `art-director` | `to_role` → `asset-planner` and/or `creative-producer` |

### 6.7 `CanonCheckHandoff`

| Field | Type | Notes |
|-------|------|-------|
| `handoff_schema` | `"CanonCheckHandoff"` | |
| `artifact_paths` | string[] | docs/assets/copy reviewed |
| `canon_status` | enum | `approved`, `tentative`, `proposal_only`, `rejected` |
| `contradictions` | array | `{ lore_ref, excerpt, conflict_summary, logged_not_merged: true }` |
| `proposal_tags` | array | lines flagged `[PROPOSAL]` |
| `blocks_gate` | string \| null | e.g. `store_copy_ready` |
| `from_role` | `loremaster` | |

Existing handoffs (`TaskHandoff`, `ResultHandoff`, `ReviewHandoff`, `PlaytestVerdictHandoff`) remain unchanged; lifecycle-aware runs add optional `lifecycle_state` field in PR 1 (non-breaking if optional).

---

## 7. Director Proxy: Dual-Scope Decision Log

### 7.1 Log format (JSONL)

One JSON object per line (append-only), local and portfolio files share schema:

```json
{
  "schema_version": 2,
  "decision_id": "dec-2026-12-28-core-loop-a",
  "scope": "both",
  "project_id": "<sample-game>",
  "domain": "SCOPE",
  "question": "Which core loop variant for vertical slice?",
  "chosen_option_id": "loop-b",
  "confidence": 0.91,
  "auto_resolved": true,
  "escalated": false,
  "override_of": null,
  "preference_citations": ["MEM-0123"],
  "evidence_refs": ["docs/design/core-loop.md"],
  "created_at": "2026-12-28T16:00:00Z",
  "director_proxy_run_id": "run-uuid"
}
```

### 7.2 Confidence policy

| Risk class | Auto-decide when | Side effects |
|------------|------------------|--------------|
| Low / reversible | confidence ≥ `director_proxy.confidence_thresholds.low_risk_auto` (default **0.80**) | Append log; emit knowledge extract |
| Medium | ≥ `medium_risk_auto` (default **0.90**) | Append log + **async human veto digest** (`director-veto-digest.jsonl`) |
| Hard escalate domains | Never auto | Always `escalated: true`; require human `DirectorDecisionHandoff` approval |

Domains always escalate (configurable): `canon_override`, `spend_budget`, `external_publishing`, `core_loop_pivot`, `licensing_legal`.

### 7.3 Knowledge propagation (`scope: both` or portfolio)

On commit of a decision:

1. Append to local and/or portfolio JSONL per `scope`.
2. Emit `kb_note_write` episodic stub with link to `decision_id` (promotion queue).
3. Call `memory_propose` + `taste_log_choice` when the decision encodes durable taste (same thresholds as [`skills/recommendation-with-confidence/SKILL.md`](../skills/recommendation-with-confidence/SKILL.md)).
4. **Override loop:** human sets `override_of`; director-proxy future runs weight overrides in `memory_search` / local digest.

### 7.4 Global coordination flows

```text
                    director-proxy (global)
                           │
         ┌─────────────────┼─────────────────┐
         ▼                 ▼                 ▼
   game-critic      art-director      game-marketing
         │                 │                 │
         └────────┬────────┴────────┬────────┘
                  ▼                 ▼
            loremaster          project A coordinator
                  │                 │
                  │                 ├── designer / playtest-lead
                  │                 ├── asset-planner / creative-producer
                  │                 └── engineering 6+2 FSM
                  ▼
            CanonCheckHandoff
```

---

## 8. Playtest & Player Feedback Hub (`playtest-lead`)

### 8.1 Canonical ledger: `FeedbackItem`

Stored in `workflow/feedback/ledger.jsonl` (PR 2):

| Field | Type | Notes |
|-------|------|-------|
| `feedback_id` | string | |
| `source_adapter` | string | §8.2 |
| `source_ref` | string | URL, file path, or digest path |
| `observed_at` | ISO-8601 | |
| `verbatim` | string | normalized quote |
| `tags` | string[] | |
| `severity` | `finding_severity` \| null | |
| `episode_digest_tick` | string \| null | ties to AI playtest evidence |
| `dedupe_key` | string | hash for ticket dedup |
| `status` | enum | `open`, `linked`, `resolved`, `wontfix` |

### 8.2 Adapter contract (PR 3)

```python
# Conceptual Protocol (PR 3: workflow/feedback/adapters/base.py)
class FeedbackAdapter(Protocol):
    adapter_id: str
    def ingest(self, config: dict, repo_root: Path) -> list[FeedbackItem]: ...
```

| Adapter ID | PR | Behavior |
|------------|-----|----------|
| `ai_playtest` | 3 | Reads `PlaytestVerdictHandoff` + Episode Digest paths from `workflow/playtest/` |
| `playtest_notes_forms` | 3 | Parses Markdown/CSV/form exports from `feedback_hub.adapters.playtest_notes_forms.inbox_glob` |
| `itch_io` | 3 | Fetches/comments from configured page/devlog (read-only; no post) |
| `steam_reviews` | stub | Interface + no-op `ingest` raising `NotConfigured` |
| `steam_forums` | stub | same |
| `discord` | stub | same |
| `social_comment_threads` | stub | Reddit/X/YouTube threads — config placeholders only |

### 8.3 Processing pipeline

1. **Ingest** → append `FeedbackItem`s.
2. **Cluster** — sentiment/theme vs. Episode Digest metrics (`playtest-lead`).
3. **Dedupe** — compare `dedupe_key` to open `TaskHandoff`s / issue tracker IDs (project-defined).
4. **Emit** — `FeedbackDigestHandoff` + targeted `TaskHandoff`s to `designer`, `art-director` (readability), or `coordinator` (engineering).

**CLI (PR 2):** `workflow/cli.py feedback {ingest|digest|status}` mirroring `playtest` subcommand style.

---

## 9. Access Policy: Global vs. Local Write Boundaries (PR 1)

New `access-policy.yaml` entries follow existing keys: `default_tier`, `can_read`, `can_write`, `forbidden_write`, `knowledge_read`.

| Role | `can_write` (engine defaults) | Notes |
|------|-------------------------------|-------|
| `director-proxy` | `workflow/logs/`, `docs/decisions/`, `workflow/lifecycle/`, `specs/` (dispatch only) | Portfolio log writes via checkout path |
| `art-director` | Portfolio: `docs/art/style-guides/`, `docs/assets/reuse-registry.yaml`; Project: `docs/art/` (read-mostly), `docs/asset-briefs/` | No `src/` |
| `loremaster` | Lore checkout (if mounted): canon paths; Project: `docs/strategic/`, `docs/design/` (canon sections only) | Contradiction logs to `workflow/logs/canon-conflicts.jsonl` |
| `game-marketing` | Portfolio: `docs/marketing/`; Project: `docs/marketing/` | No outbound API writes |
| `game-critic` | `workflow/logs/critic/` | Read-only on product repos |
| `playtest-lead` | `workflow/feedback/`, `workflow/logs/` | |

**`scope: global` policy flag (PR 1):** optional per-role `execution_scope: global | local | dual` for MCP `kb_sync` and portfolio path resolution (default `local` for engineering roles).

---

## 10. Telemetry & Benchmarking (all roles)

Every role run emits `AgentRunTelemetry` (existing schema) with PR 1 optional extensions:

| Field | Purpose |
|-------|---------|
| `lifecycle_state` | ties run to game phase |
| `handoff_schema_emitted` | e.g. `CriticVerdictHandoff` |
| `portfolio_scoped` | boolean |

`evaluate_runs.py` gains `--group-by lifecycle_state` and per-role rows for `game-critic`, `director-proxy`, etc. (PR 2). **Honesty rule unchanged:** omit `actual_model`, tokens, and cost when unknown.

Non-coding roles use `state: "SKIPPED"` or a new telemetry state `ADVISORY` (PR 1 discussion — prefer reusing `status: success` with `state` reflecting lifecycle phase string in optional field to avoid engineering FSM collision).

---

## 11. Single Source of Truth (IDE agents & external bots)

### 11.1 Canonical artifacts

| Artifact | Path | Consumers |
|----------|------|-----------|
| Role prompts | `workflow/agents/<role>.md` | IDE `@role`, Cloud agents, MCP |
| Handoff schemas | `workflow/schemas/*.schema.json` | `validate`, CI, bots |
| Policies | `workflow/policies/access-policy.yaml`, `model-routing.yaml` | Router, MCP scope |
| Skills | `skills-registry.yaml` + `skills/**/SKILL.md` | On-demand loading |
| Playbooks | `GAME_DEV_WORKFLOW.md`, this spec | Humans + planner agents |

### 11.2 Consumption contract

1. **Pin engine version:** consumer `workflow/project.yaml` + submodule SHA or lockfile (`external/AgentWorkflowAdaptations`).
2. **Startup:** agents call `memory_core` (if MCP available) + `workflow/cli.py check-project`.
3. **Outputs:** write handoffs under `workflow/handoffs/<run_id>/` (convention, PR 3) and validate before dispatch.
4. **External bots (PR 3):** `workflow/tools/export_bot_manifest.py` emits `bot-manifest.json` listing role prompt hashes, schema IDs, and eval thresholds for Slack/Discord/headless runners.
5. **MCP:** `workspace_agent_mcp` exposes `workflow_project_info`, `validate_handoff`, `kb_*`, `route_*` — extend with `lifecycle_status`, `feedback_ingest` (PR 2–3).

---

## 12. Three-PR Implementation Roadmap

### PR 1 — Roles, access policy, handoff schemas

- Add 6 role prompts under `workflow/agents/`.
- Extend `common.schema.json` (`role_id`, `lifecycle_state`, task types).
- Add JSON schemas: §6.2–6.7.
- Extend `access-policy.yaml` + `model-routing.yaml`.
- Update `validate_handoff.py` dispatch table.
- Narrow `designer.md` per §3.3.
- Unit tests: schema fixtures + validate golden files.

### PR 2 — Lifecycle FSM, CLI, dual-scope decision log

- `workflow/orchestrator/lifecycle_machine.py` + `workflow/lifecycle/` state paths.
- CLI: `lifecycle {init|status|advance|pause|archive}`, `decide {propose|log|veto-digest}`, `feedback status` stub.
- `project-config.schema.json`: `portfolio`, `lifecycle`, `director_proxy`, `feedback_hub`.
- `config_loader.py` portfolio checkout resolution.
- Decision log append + dual-write.
- Telemetry optional fields + `evaluate_runs` grouping.

### PR 3 — Feedback adapters & bot alignment

- `workflow/feedback/adapters/{ai_playtest,playtest_notes_forms,itch_io}.py` + stubs.
- `feedback ingest` + `feedback digest` CLI.
- `export_bot_manifest.py` + CI check that manifest matches git hashes.
- MCP handlers for feedback + lifecycle read-only status.
- Documentation updates in consumer `AGENTS.game.md` template.

### Private portfolio repo scaffolding (human-driven, parallel)

1. Create private repo from §2.2 layout.
2. Add read-only CI token for game repos to clone/pull portfolio.
3. Register each game in `portfolio.yaml` with `project_id`, git URL, and `lifecycle_phase`.
4. Point each game's `workflow/project.yaml:portfolio` at the checkout.

---

## 13. Mapping to Existing V2 Assets

| Existing asset | Relationship |
|----------------|--------------|
| Asset tiers `M0`–`M4` in manifest | Align with lifecycle **phases** (`M0`–`M5`): manifest tiers describe **asset scope**; lifecycle describes **project phase**. A project in `M2_PRODUCTION` may still contain `M3` polish-tier assets for selected classes. |
| `PlaytestVerdictHandoff` | Feeds `ai_playtest` adapter; Aspect 1 remains blocking in engineering FSM only. |
| `preference_memory` / `recommendation-with-confidence` | Used by `director-proxy`, `designer`, `art-director`; thresholds in §7.2 supersede single global 0.85 for director decisions only. |
| Hybrid KB (`kb index --workspace`) | Indexes portfolio style guides and reuse registry when checkout paths are listed in `knowledge_index.scan_roots`. |

---

## 14. Open Design Edge Cases (for PR discussion)

1. **`role_id` vs. MCP tool allowlists:** MCP server hardcodes role sets (`_KB_SYNC_ROLES`, etc.); PR 1 must update every allowlist or move to policy-driven discovery.
2. **Telemetry `state` field collision:** Engineering FSM states vs. lifecycle states — recommended fix is optional `lifecycle_state` on telemetry only, not overloading `state`.
3. **Manifest `M0`–`M4` vs. lifecycle `M0`–`M5`:** Similar names, different namespaces; document in consumer onboarding to prevent operator confusion.
4. **Portfolio repo credentials in CI:** Clone vs. sparse checkout; may require separate secret per host (GitHub vs. GitLab) matching [`docs/GIT_WORKFLOW_POLICY.md`](GIT_WORKFLOW_POLICY.md).
5. **`game-critic` vs. `reviewer`:** Critic is pre-implementation adversarial; reviewer is post-implementation code isolation — keep schemas separate to prevent bypass of review isolation.
6. **Lore repo write access:** Only `loremaster` (+ human) should write canon; projects may only write `[PROPOSAL]` sections locally until `CanonCheckHandoff` approves promotion.
7. **`itch_io` / store adapters:** Rate limits and ToS; ingest must be read-only with cached snapshots in `workflow/feedback/cache/` (PR 3).
8. **Global coordinator deadlock:** Two projects escalated simultaneously — `director-proxy` should serialize via portfolio-level queue file (`workflow/logs/global-queue.jsonl`).

---

## 15. Verification (docs-only PR)

This PR does not change engine code. Regression suite must remain green:

```bash
python3 -m unittest discover -s workflow/tests -v
python3 workflow/cli.py state dry-run
```

After PR 2+, additional tests: lifecycle transitions, decision log dual-append, feedback adapter fixtures, validate new handoffs.

---

## 16. Document History

| Date | Change |
|------|--------|
| 2026-12-28 | Initial approved architecture (Option A, 15 roles, lifecycle FSM, 3-PR plan). |