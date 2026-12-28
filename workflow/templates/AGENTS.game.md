# AGENTS.md — <Project Name> (Game)

IDE-agnostic operating instructions for all AI agents (Antigravity, Claude Code, Codex, Cursor, Windsurf, CLI runners).

## Personal memory (MCP server "memory")

You have access to Tudor's personal memory through the `memory` MCP server. Use it like this:

1. At the start of each new task or conversation, call `memory_core` once and follow any instructions it returns. They are Tudor's standing preferences.
2. Before making a choice that depends on Tudor's preferences, setup, projects, tools, or past decisions, call `memory_search` with a short natural-language query. Use `memory_get` for a specific fact ID.
3. When you learn something durable about Tudor that would still be true in a month (a preference, an instruction, a decision, a tool or project fact), call `memory_propose` with:
   - one atomic statement in English, in the third person ("Tudor prefers ..."), under 280 characters
   - the right `store`, `kind`, `scope`, `topic` and, when it replaces something, a `slot` or `target_fact_id` with `action: "update"`
   - `confidence`: 0.9+ if Tudor said it explicitly, 0.6–0.8 if strongly implied, below 0.6 if it's a guess
   - `evidence`: a short quote or a description of where it came from
4. Don't propose temporary task details, secrets, tokens, passwords, or anything about other people's health.
5. If Tudor corrects a remembered fact, propose an update or a retraction that points to the old fact's ID.
6. Never claim something was remembered until `memory_propose` returns a proposal ID. The curator merges proposals later.

## Shared V2 Workflow Engine

This repository consumes the canonical V2 workflow engine from `AgentWorkflowAdaptations` (resolved via `AGENT_WORKFLOW_ROOT` → `external/AgentWorkflowAdaptations` → `../../AgentWorkflowAdaptations` → `../AgentWorkflowAdaptations`) and configures project-specific rules in [`workflow/project.yaml`](workflow/project.yaml).

- Run workflow commands via `python3 scripts/workflow.py <subcommand>` (e.g., `check-project`, `state dry-run`, `validate`, `lifecycle status`, `decide propose`, `feedback ingest`, `kb-index`, `playtest verify`, `playtest critique --milestone M1 --tier budget`, `bot-manifest`, `git-mr check`).
- Follow the **engineering 6+2 FSM** (`PREFLIGHT → SPEC_READY → IMPLEMENTING → VERIFYING → REVIEWING → FEATURE_READY`, with `DEBUGGING` / `ESCALATED`) for code features under `specs/<feature_id>/`.
- Follow the **portfolio game lifecycle FSM** (`M0_CONCEPT` → `M5_LIVE_OPS`) in `workflow/lifecycle/state.json` when `lifecycle.enabled: true` — orthogonal to engineering state; advance with `lifecycle advance` and gate IDs from [`docs/COMPLETE_GAME_DEV_WORKFLOW_SPEC.md`](../../docs/COMPLETE_GAME_DEV_WORKFLOW_SPEC.md).
- **Lightweight tasks** (single-file doc/typo/config fixes outside protected/high-confirmation paths) may bypass full FSM ceremony while still running relevant checks and honoring Git safety flags.
- **Honesty rules:** Never fabricate token/cost telemetry; omit unmeasured fields. Never self-approve reviews; report unrun checks honestly.

## 15-role topology (global vs. local)

Load canonical prompts from `<workflow_root>/workflow/agents/<role_id>.md` (15 roles). **Global** (`execution_scope: global` or `dual`): `director-proxy`, `art-director`, `loremaster`, `game-marketing`, `game-critic` — portfolio KB read, no autonomous outbound publishing. **Local engineering (unchanged):** `coordinator`, `planner`, `implementer`, `reviewer`, `infra`, `workflow-architect`. **Local creative/QA:** `designer` (systems/GDD), `playtest-lead` (feedback hub), `asset-planner`, `creative-producer`.

| Concern | Owner | CLI / artifact |
|---------|--------|----------------|
| Cross-project taste & dispatch | `director-proxy` | `decide propose` / `decide log` → `docs/decisions/decision-log.jsonl` (+ portfolio checkout) |
| Lifecycle phase | `director-proxy` (+ human on `M4→M5`) | `lifecycle init|status|advance` → `workflow/lifecycle/state.json` |
| Player + AI feedback | `playtest-lead` | `feedback status|ingest|digest` → `workflow/feedback/ledger.jsonl` + `FeedbackDigestHandoff` |

External bots should consume `bot-manifest.json` (from `python3 scripts/workflow.py bot-manifest`) for role prompt hashes, schema hashes, and policy fingerprints.

## Golden Architectural Rules

1. Keep core simulation deterministic and free of rendering/UI/OS headers.
2. Never modify protected dependency trees listed in `workflow/project.yaml:protected_write_prefixes`.
3. Honor `GIT_ENABLED` (env + global `AgentWorkflowAdaptations/workflow-flags.yaml` + `workflow/project.yaml:flags`) before any mutating Git command.

## Direct Asset Planning Access (`asset-planner`)

When addressed as `asset-planner` — or asked about this game's asset needs, missing assets, or whether an external asset/bundle is usable — adopt the upstream `asset-planner` role immediately (docs-only, outside the 6+2 coding loop) by loading:

1. `<workflow_root>/workflow/agents/asset-planner.md`
2. `<repo>/workflow/agents/asset-planner.md` (if present)
3. `<repo>/workflow/project.yaml` (`asset_profile`) + `art_bible_path` (if present)
4. `<repo>/docs/art/asset-manifest.yaml` (if present)
5. Relevant on-demand skill(s) from `<workflow_root>/skills/`: `asset-needs-cataloging` and/or `asset-sourcing-and-vetting`
6. Personal memory via `memory` MCP (`memory_core`, `memory_search`, `taste_profile("VIS")` / `taste_profile("AUDIO")`)

Example direct chat triggers:
- *"As `asset-planner`, audit our design docs and update `docs/art/asset-manifest.yaml`."*
- *"As `asset-planner`, what assets are we still missing for M1 (Vertical Slice)?"*
- *"As `asset-planner`, is this asset/bundle usable in our project? [URL / pack description / local folder]"*
