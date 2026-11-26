# Design Spec: Unified V2 Agentic Workflow for GameSeeds & CoreEngine

**Date:** 2026-11-26  
**Scope:** `AgentWorkflowAdaptations` repository overhaul + per-repo migration plans for all 9 `GameSeeds` projects and `CoreEngine`  
**Status:** Ready for Approval (builder check completed & incorporated)

---

## 1. Intent & Why

Across `Work/Separate/GameSeeds/`, nine game repositories have drifted across three incompatible workflow generations:

1. **Five games (`RiotJam`, `ChooseYourDestiny`, `DynamicGO`, `ZodiacWars`, `misspellcasters`)** adopted a modernized, IDE-agnostic V2 workflow (`AGENTS.md` + `workflow/` with Python 3.10+ stdlib tools, 8 roles, a 6+2 deterministic FSM, JSON handoffs, and abstract model tiers). However, **~95–100% of the Python code, schemas, and policies were copy-pasted across all five repos**, and improvements became trapped in individual forks (`DynamicGO`'s `git_mr.py` & custom review invariants, `RiotJam`'s `check_upstream_divergence.py`, `ChooseYourDestiny`'s case-insensitive protected-path checks, `ZodiacWars`'s lightweight-task & no-fabrication guardrails).
2. **Three games (`AscendantExpanse`, `SwordDistrict`, `VenusWars`)** remain on the legacy V1 Cursor-only setup (15–22 `.cursor/agents/*.md` files, duplicated `.cursor/skills/`, and legacy `orchestrator/mvp_orchestrator.py`).
3. **One game (`RationalInsanity`)** uses a custom GitHub PR builder/validator `AGENTS.md` alongside legacy `.cursor/` files.
4. **`CoreEngine`** uses its own additive module-by-module `AGENTS.md` + `.cursor/rules/coreengine-agentic.mdc` without sharing the V2 state machine, handoffs, or telemetry/evaluation tools.
5. **This repository (`AgentWorkflowAdaptations`)** still contains only the legacy V1 Cursor-centric system (`sync-agents.py`, `AGENT_SYNC.md`, 13 `.cursor/` templates, v1 handoffs, early-2026 asset/Android docs and skills, v1 MCP server).

**Goal of this overhaul:** Make `AgentWorkflowAdaptations` the single, authoritative, IDE-agnostic **V2 workflow engine** consumed by all `GameSeeds` games and `CoreEngine` (and ready for Android apps), eliminating per-repo workflow duplication while keeping project-specific rules declarative and versioned inside each consumer repository.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
1. **Single shared V2 workflow engine in `AgentWorkflowAdaptations`:** Consolidate and merge all generic V2 improvements from `RiotJam`, `ChooseYourDestiny`, `DynamicGO`, `ZodiacWars`, `misspellcasters`, `RationalInsanity`, and `CoreEngine` into one stdlib-only Python 3.10+ workflow kernel (`workflow/`).
2. **Scrap legacy V1 cleanly (user decision):** Remove outdated V1 sync scripts, V1 `.cursor/` templates, V1 handoff schemas, and obsolete V1 docs rather than maintaining dual V1/V2 deprecation layers.
3. **CoreEngine-style consumption (user decision):** Consumer repos discover `AgentWorkflowAdaptations` via env var → submodule → workspace sibling (`$AGENT_WORKFLOW_ROOT` → `external/AgentWorkflowAdaptations` → `../../AgentWorkflowAdaptations` → `../AgentWorkflowAdaptations`) and keep only declarative project-specific configuration locally.
4. **First-class `CoreEngine` support (user decision):** Support `project_type: library` with additive module-by-module scoping, semver/changelog invariants, and module dependency checks alongside `project_type: game` and `project_type: android`.
5. **Late-2026 refactor of `ANDROID_APP_WORKFLOW.md`, `ASSET_PRODUCTION_WORKFLOW.md`, `skills/`, and `mcp/` (user decision):** Keep the core ideas while removing early-2026 micro-role over-granularity, updating for modern multimodal/agentic LLM and asset-generation capabilities (capability-first with current late-2026 examples, extensible as tools evolve), and aligning the MCP server directly onto the V2 engine.
6. **Complete per-repo migration plans (user decision):** Document concrete, repo-specific migration checklists and starter configs for all 9 `GameSeeds` games + `CoreEngine` (plus a pointer note for `Apps/MouthPiece`).
7. **Commit and push as we implement (user decision):** Respect `workflow-flags.yaml` (`GIT_ENABLED: true`), verify tests/checks before each commit, and push logical milestones to `origin`.

### Non-Goals
- **Modifying any repository outside `AgentWorkflowAdaptations` right now.** All changes in this effort happen strictly in `AgentWorkflowAdaptations`; consumer repos receive documented migration plans only.
- **Building an OS-level sandbox or IDE plugin.** Access policies and role separation remain contract-enforced via deterministic handoff validation, MCP role checks, and isolated reviewer checks.
- **Requiring third-party Python packages for core workflow CLIs.** Everything under `workflow/` runs on Python 3.10+ stdlib only. (Only `mcp/workspace_agent_mcp/` requires the optional `mcp` SDK package.)

### Anti-Goals (Failure Modes to Avoid)
- **Copy-paste drift returning:** Consumer repos should never need to copy `state_machine.py`, `validate_handoff.py`, `evaluate_runs.py`, `build_knowledge_index.py`, `git_mr.py`, or JSON schemas again.
- **Over-granular ceremony:** Do not recreate 20+ micro-agent markdown files or 8-document asset chains that slow down late-2026 frontier/balanced LLMs.
- **Hardcoded vendor/model lock-in:** Never hardcode dated model strings (e.g., `claude-4.6-sonnet-medium-thinking`, `DALL-E 3`) into role prompts or policies; use abstract capability tiers and capability-first tool lanes.
- **Fabricated telemetry or rubber-stamped reviews:** Preserve `ZodiacWars`'s honesty guardrails (omit unavailable token/cost fields rather than inventing numbers; never self-approve; report unrun checks honestly).

---

## 3. Constraints

1. **Workspace scope:** Only files inside `/Users/tudorserban/Work/Separate/AgentWorkflowAdaptations` may be edited during this implementation.
2. **Runtime compatibility:** Python 3.10+ stdlib only for all CLI tools and unit tests under `workflow/`. Works identically on macOS arm64, Linux, and Windows, and across Antigravity, Claude Code, Codex, Cursor, Windsurf, and CI runners (GitLab CI & GitHub Actions).
3. **Workspace Git kill-switch:** Global `workflow-flags.yaml` (`GIT_ENABLED`) at the root of `AgentWorkflowAdaptations` remains the workspace-wide safety switch, complemented by an env-var override (`AGENT_WORKFLOW_GIT_ENABLED=false`) so standalone/submodule clones never need to dirty the submodule tree. Fail-safe AND semantics apply across `(env var) AND (global workflow-flags.yaml) AND (project flags)`.
4. **Git remotes & public checkout mirror:** Primary workspace remote is `origin` (`git@gitlab-game:gamedev4680743/agent-workflow-adaptations.git`, branch `main`). A **public GitHub mirror** (`https://github.com/tudornserban/agent-workflow-adaptations.git` — or canonical GitHub repo if mirroring proves brittle) serves standalone clones, `.gitmodules`, and GitHub Actions/GitLab CI without local SSH aliases.
5. **Personal memory integration (`memory` MCP server — live now):** Tudor's custom `memory` MCP server (`memory_core`, `memory_search`, `memory_get`, `memory_propose`, plus `taste_profile`, `taste_rank`, `taste_log_choice`) is live and must be embedded as a standard rule across **all V2 agent prompts (`workflow/agents/*.md`), all `AGENTS.*.md` templates, `recommendation-with-confidence`, and all 10 migration plans**, enabling high-confidence preference lookups to reduce unnecessary human escalations.
6. **CI check:** `.gitlab-ci.yml` (and an optional `.github/workflows/ci.yml` for the GitHub mirror) must run the V2 workflow unit test suite and dry-run checks (replacing the old `test -f agents/infra-agent.md` stub).

---

## 4. Approaches Considered

### How Consumer Repos Reference `AgentWorkflowAdaptations`

| Approach | Description | Tradeoffs | Verdict |
|----------|-------------|-----------|---------|
| **1. Path discovery + optional Git submodule** (mirrors `CoreEngine`) | Consumer repo stores only `AGENTS.md` + `workflow/project.yaml` (+ optional thin `scripts/workflow.py` launcher). Engine is resolved in order: `--workflow-root` / `$AGENT_WORKFLOW_ROOT` → `external/AgentWorkflowAdaptations` (submodule) → `../../AgentWorkflowAdaptations` (`Separate/GameSeeds/<game>`) → `../AgentWorkflowAdaptations` (sibling / `CoreEngine`). | Zero duplicated engine code or schemas; works out-of-the-box in `Separate/` and in standalone clones/CI via submodule or CI checkout. Slight one-time setup per repo to wire submodule if standalone CI needs it. | **Selected by user** ("similar to GameEngine, yes") |
| **2. Workspace-sibling only (`../../AgentWorkflowAdaptations`)** | No submodule support; assumes `Separate/` umbrella layout always exists. | Simplest, but breaks single-repo clones and standalone GitHub/GitLab CI pipelines (e.g., `RationalInsanity`'s GitHub Actions, `ChooseYourDestiny` standalone clones). | Rejected |
| **3. Sync / stamp generator** | Keep copying `workflow/` into every consumer repo and run a sync CLI when `AgentWorkflowAdaptations` changes. | Self-contained repos, but keeps the exact multi-repo copy/drift problem the user wants to eliminate. | Rejected |

### Where Project-Specific Configuration Lives *(Builder's Architectural Call)*

- **Call:** Project-specific configuration lives **inside each consumer repo** (`AGENTS.md` + `workflow/project.yaml` + optional `workflow/agents/<role>.md` addenda + optional `workflow/sync/*.yaml` parity manifests), **not** as per-game folders inside `AgentWorkflowAdaptations` and **not** in separate config repos.
- **Reason:** Architectural invariants, write allowlists, protected paths, and verification commands change in lockstep with a project's own code and PRs. Keeping `workflow/project.yaml` in the consumer repo prevents cross-repo lockstep PRs while keeping 100% of engine code, schemas, base prompts, policies, and skills centralized in `AgentWorkflowAdaptations`.
- **Exception for migration docs:** Starter `workflow/project.yaml` examples and migration guides live in `AgentWorkflowAdaptations/docs/migrations/` as reference templates until each repo applies them.

---

## 5. Target Repository Layout & Component Design

### 5.1 Repository Directory Map *(Builder's Architectural Call)*

```text
AgentWorkflowAdaptations/
├── README.md                                  # New: Single entry point for V2 architecture, CLI, and onboarding
├── AGENTS.md                                  # New: Operating rules for working on AgentWorkflowAdaptations itself
├── workflow-flags.yaml                        # Retained & upgraded to schema_version: 2 (workspace global kill-switch + defaults)
├── skills-registry.yaml                       # Refactored: Machine-readable registry for the 8 late-2026 skills
├── GAME_DEV_WORKFLOW.md                       # Replaces GAME_DEV_CPP_WORKFLOW.md (V2 multi-engine game playbook)
├── ANDROID_APP_WORKFLOW.md                    # Refactored: V2 late-2026 Android app playbook
├── ASSET_PRODUCTION_WORKFLOW.md               # Refactored: V2 late-2026 asset production playbook
├── .gitlab-ci.yml                             # Updated: Runs workflow unit tests, schema/config checks, dry-runs
│
├── workflow/                                  # NEW: Canonical IDE-agnostic V2 engine (Python 3.10+ stdlib only)
│   ├── README.md                              # Complete CLI & protocol manual
│   ├── cli.py                                 # Unified CLI entrypoint dispatching all subcommands
│   ├── config_loader.py                       # Stdlib YAML/JSON parser + project.yaml + preset + flag merger + path discovery
│   ├── orchestrator/
│   │   └── state_machine.py                   # Parameterized 6+2 FSM (reads flags/routing/project.yaml dynamically)
│   ├── tools/
│   │   ├── validate_handoff.py                # Parameterized validator (dynamic protected_write_prefixes + review_invariants, case-insensitive)
│   │   ├── evaluate_runs.py                   # Single-repo AND multi-repo (--workspace-root) telemetry evaluator + routing advisor
│   │   ├── build_knowledge_index.py           # Configurable doc scanner producing docs/strategic/_index/manifest.json
│   │   ├── git_mr.py                          # Branch & MR/PR delivery helper (GitLab push-options + GitHub gh CLI + GIT_ENABLED gate)
│   │   ├── check_upstream_divergence.py       # Generalized parity watcher (local git, GitLab API, GitHub API)
│   │   └── check_project.py                   # Validates consumer repo workflow/project.yaml, AGENTS.md, and policy alignment
│   ├── agents/                                # 8 lean, IDE-agnostic canonical V2 role prompts
│   │   ├── coordinator.md
│   │   ├── planner.md
│   │   ├── implementer.md
│   │   ├── reviewer.md
│   │   ├── designer.md
│   │   ├── creative-producer.md
│   │   ├── infra.md
│   │   └── workflow-architect.md
│   ├── policies/
│   │   ├── access-policy.yaml                 # Base role boundaries + project_type presets (game, library, android)
│   │   ├── model-routing.yaml                 # 5 abstract tiers + risk modifiers + advisory honesty rule + late-2026 adapter table
│   │   └── model-pricing.json                 # Illustrative USD/1M estimates by tier (explicitly non-billing)
│   ├── schemas/
│   │   ├── common.schema.json                 # Shared $defs (workflow_state, role_id, task_difficulty, model_tier, etc.)
│   │   ├── project-config.schema.json         # Schema for consumer workflow/project.yaml
│   │   ├── task-handoff.schema.json           # Coordinator -> Subagent work order (v2)
│   │   ├── result-handoff.schema.json         # Subagent -> Coordinator completion record (v2)
│   │   ├── review-handoff.schema.json         # Reviewer -> Coordinator gate verdict (v2, extensible boolean invariants)
│   │   └── telemetry-run.schema.json          # AgentRunTelemetry (v2, optional unmeasured token/cost fields)
│   ├── templates/                             # Ready-to-copy consumer repo starters
│   │   ├── workflow_run.py                    # ~60-line zero-dep launcher resolving AgentWorkflowAdaptations & forwarding CLI args
│   │   ├── AGENTS.game.md                     # Starter AGENTS.md for game repos
│   │   ├── AGENTS.library.md                  # Starter AGENTS.md for CoreEngine / library repos
│   │   ├── AGENTS.android.md                  # Starter AGENTS.md for Android app repos
│   │   ├── project.game.yaml                  # Starter workflow/project.yaml for games
│   │   ├── project.library.yaml               # Starter workflow/project.yaml for CoreEngine / libraries
│   │   └── project.android.yaml               # Starter workflow/project.yaml for Android apps
│   └── tests/                                 # Comprehensive stdlib unittest suite
│       ├── test_config_loader.py
│       ├── test_state_machine.py
│       ├── test_validate_handoff.py
│       ├── test_evaluate_runs.py
│       ├── test_git_mr.py
│       ├── test_divergence.py
│       ├── test_cli_and_templates.py
│       └── test_mcp_handlers.py
│
├── skills/                                    # Refactored: 8 high-signal, late-2026 composable skills
│   ├── v2-feature-delivery/SKILL.md           # Core V2 engineering loop, lightweight path, CoreEngine module rules, honesty rules
│   ├── creative-asset-production/SKILL.md     # Brief -> Class Plan -> Pilot -> Batch -> Delivery; capability-based acquisition & cost
│   ├── asset-quality-and-permanence/SKILL.md  # Automated tech gate + multimodal style check + dual-level character permanence
│   ├── visual-and-gui-assets/SKILL.md         # 2D art, engine-native export, GUI/HUD themes, WCAG AA accessibility
│   ├── 3d-and-animation-assets/SKILL.md       # Modern image-to-3D + Blender/MCP cleanup + 2D/3D animation & particles
│   ├── audio-and-cutscene-assets/SKILL.md     # SFX/ambient/music/stems/voice + Stylised 2D cutscene patterns A-G + modern video
│   ├── knowledge-base-management/SKILL.md     # L0-L3 strategic KB + manifest index refresh
│   └── recommendation-with-confidence/SKILL.md # Calibrated confidence recommendations (T2+ / profiler)
│
├── mcp/
│   └── workspace_agent_mcp/
│       ├── README.md                          # Updated: IDE-agnostic MCP setup (Antigravity, Claude Code, Codex, Cursor, Windsurf)
│       ├── requirements.txt
│       └── server.py                          # Refactored: Delegates directly to workflow/ modules; V2 roles & tools
│
├── docs/
│   ├── GENERIC_AGENTIC_WORKFLOWS.md           # Updated & tracked: Concise architectural thesis for V2
│   ├── GIT_WORKFLOW_POLICY.md                 # Updated: Global GIT_ENABLED + feature-branch/MR/PR policy
│   ├── STRATEGIC_KB_HIERARCHY.md              # Updated: L0-L3 KB layout + V2 index builder CLI
│   ├── WORKSPACE_REPOS_AND_DEPS.md            # Updated: All 9 GameSeeds + CoreEngine + AgentWorkflowAdaptations consumption
│   ├── INFRA_TODO.md                          # Retained
│   ├── adr/
│   │   ├── 2026-03-20-godot-visual-export-dynamicgo.md   # Retained
│   │   └── 2026-11-26-unified-v2-workflow-engine.md      # New ADR capturing V1 removal & V2 unification
│   ├── migrations/                            # NEW: Per-repo migration plans (9 games + CoreEngine + Android note)
│   │   ├── README.md                          # Master rollout tracker & order of migration
│   │   ├── coreengine.md
│   │   ├── riotjam.md
│   │   ├── chooseyourdestiny.md
│   │   ├── dynamicgo.md
│   │   ├── zodiacwars.md
│   │   ├── misspellcasters.md
│   │   ├── ascendantexpanse.md
│   │   ├── sworddistrict.md
│   │   ├── venuswars.md
│   │   └── rationalinsanity.md
│   └── superpowers/specs/                     # This design spec
└── logs/
    ├── git-deferred-actions.log               # Retained
    └── agent-audit/.gitkeep                   # Retained (old v1 summary removed or kept clean)
```

**Explicitly Removed (V1 Scrap List):**
- `AGENT_SYNC.md`, `GAME_DEV_CPP_WORKFLOW.md` (replaced by `GAME_DEV_WORKFLOW.md`)
- Entire `agents/` directory (all 13 legacy Cursor templates)
- Entire `tools/` directory (`sync-agents.py`, `agent-manifest.yaml`, `agent-access-policy.yaml`, `build-knowledge-index.py`, `aggregate-telemetry.py`, `model-price-table.json`)
- Entire `schemas/` directory (v1 `telemetry-run-v2.schema.json` and `schemas/handoffs/*`)
- Legacy V1 docs: `docs/AGENTIC_MATURITY_TIERS.md` (folded into `workflow/README.md` & `project.yaml`), `docs/TELEMETRY_V2.md`, `docs/agent-access-matrix.md`, `docs/model-routing-policy.md`
- Obsolete granular skill folders superseded by the 8 refactored skills: `creative-asset-workflow/`, `asset-acquisition-methods/`, `asset-cost-optimization/`, `character-permanence/`, `style-compliance-gate/`, `visual-asset-production/`, `3d-asset-production/`, `animation-production/`, `audio-asset-production/`, `gui-asset-production/`, `cutscene-production/`

---

### 5.2 Core V2 Engine Specification

#### A. Project Discovery, Bootstrap & Config Loader (`workflow/config_loader.py` + `workflow/templates/workflow_run.py`)
1. **Engine root discovery** (implemented in both `workflow/config_loader.py` and the tiny `workflow/templates/workflow_run.py` launcher):
   - Precedence: `--workflow-root` CLI arg → `AGENT_WORKFLOW_ROOT` env var → `<repo>/external/AgentWorkflowAdaptations` (and lowercase `external/agent-workflow-adaptations`) → `<repo>/../../AgentWorkflowAdaptations` → `<repo>/../AgentWorkflowAdaptations`.
   - **Standalone CI / fresh-clone bootstrap:** `workflow_run.py` supports an optional `--bootstrap` flag (and `workflow/workflow.lock.json` pin pointing to the public GitHub mirror `https://github.com/tudornserban/agent-workflow-adaptations.git` + commit SHA) so repos that prefer CoreEngine-style lockfile checkout over `.gitmodules` work identically in GitHub Actions and GitLab CI.
2. **Project config resolution:**
   - Looks for `<repo>/workflow/project.yaml`, then `<repo>/workflow/project.json`, then `<repo>/workflow.yaml`.
   - Parses YAML with a strict, well-tested **Python 3.10+ stdlib YAML parser** (supporting nested mappings, lists of scalars/mappings, inline `[...]` lists, quoted strings with colons, booleans, ints, floats, nulls, `#` comments — zero `PyYAML` requirement).
   - Merges: `workflow/policies/access-policy.yaml` preset (`project_type`: `game` | `library` | `android`) + global `workflow-flags.yaml` + project-local overrides from `workflow/project.yaml` (plus transitional fallback read of legacy consumer `workflow/workflow-flags.yaml` if `project.yaml:flags` omits a key; migration guides delete consumer `workflow/workflow-flags.yaml`).
   - **Global Git Kill-Switch Rule:** `effective_GIT_ENABLED = env_override AND global_flags.GIT_ENABLED AND project_flags.GIT_ENABLED` (where `AGENT_WORKFLOW_GIT_ENABLED=false|0|no` disables Git mutations without editing any tracked/submodule file).

#### B. Consumer `workflow/project.yaml` Schema (`workflow/schemas/project-config.schema.json`)
Key fields (all optional sections fall back to sensible `project_type` defaults):
- `schema_version: 2` (required)
- `project_id`, `project_name` (required)
- `project_type`: `"game"` | `"library"` | `"android"` (required)
- `maturity_tier`: `"T0"` | `"T1"` | `"T2"` | `"T3"` (default `"T2"`)
- `stack`: list of strings (e.g., `["cpp17", "coreengine", "godot4"]`, `["cpp17", "ue5.8"]`, `["kotlin", "compose"]`)
- `specs_dir`: string (default `"specs"`)
- `protected_write_prefixes`: list of case-insensitive path prefixes rejected in `TaskHandoff.scope.allowed_write_paths` (always unioned with `[".env", ".env.local"]`)
- `review_invariants`: list of mandatory boolean keys checked in `ReviewHandoff.invariants` (defaults per `project_type`, overridable per repo — e.g. `DynamicGO` sets `headless_core_hygiene` + `contract_parity_preserved`; `CoreEngine` sets `module_scope_respected` + `interface_semver_and_changelog` + `no_forbidden_cross_module_includes` + `tests_cover_acceptance_criteria`)
- `creative_gates`: list of valid pre-loop gate names (e.g., `["mechanic_spec_accepted", "visual_assets_ready", "audio_assets_ready"]`)
- `verification_commands`: mapping of named shell checks (e.g., `build`, `unit_tests`, `contract_check`, `module_deps`)
- `flags`: overrides for `GIT_ENABLED`, `GIT_REQUIRE_FEATURE_BRANCH`, `GIT_TARGET_BRANCH`, `GIT_MR_ON_PUSH`, `GIT_CHAIN_BRANCH_ALLOWED`, `MAX_DEBUG_RETRIES`, `MAX_REVIEW_RETRIES`, `AUTO_ESCALATE_MODEL_TIER`, `STRICT_HANDOFF_VALIDATION`, `STRICT_ACCESS_CAN_WRITE` (default `false`)
- `git`: `{ host: "gitlab" | "github", remote: "origin", target_branch: "main", mr_mode: "gitlab_push_options" | "gh_cli" | "manual", require_feature_branch: true, chain_branch_allowed: true }`
- `access_overrides`: per-role overrides with explicit, unambiguous merge semantics (`add_can_write`, `add_forbidden_write`, `replace_can_write`, `replace_forbidden_write`, `add_can_read`, `replace_can_read`, `default_tier`)
- `high_confirmation_paths`: list of high-risk path prefixes that automatically trigger `high_confirmation_zone = true` (+1 model tier bump) when matched by a `TaskHandoff`'s `allowed_write_paths`
- `knowledge_index`: `{ enabled: true | false, output_path: "docs/strategic/_index/manifest.json", scan_roots: [{ path, priority, tag }] }` — setting `enabled: false` cleanly supports repos like `RationalInsanity` that forbid `docs/strategic/` without failing `check_project.py` or `build_knowledge_index.py`
- `module_workflow` *(valid on **any** `project_type`, including `library` like `CoreEngine` and modular `game` repos like `RationalInsanity`)*: `{ enabled, single_module_default, registry_path, manifests_glob, interfaces_changelog, dependency_checker }`
- `preference_memory` *(live `memory` MCP integration)*: `{ enabled: true, mcp_server: "memory", auto_resolve_confidence_threshold: 0.85, escalate_domains: ["security", "breaking_api", "destructive_git"] }` — configures how workflows use Tudor's `memory` MCP server (`memory_core`, `memory_search`, `memory_get`, `memory_propose`, `taste_profile`, `taste_rank`, `taste_log_choice`) to resolve preference-dependent choices without unnecessary human escalation when confidence meets the threshold (falling back gracefully when an isolated CI/headless runner does not mount the `memory` MCP server)
- `upstream_watches`: optional list of watch manifest paths for `check_upstream_divergence.py`

#### C. Unified Deterministic State Machine (`workflow/orchestrator/state_machine.py`)
- Exact 6+2 FSM proven across the 5 V2 games:
  ```text
  PREFLIGHT → SPEC_READY → IMPLEMENTING → VERIFYING → REVIEWING → FEATURE_READY
                                 ▲              │            │
                                 └── DEBUGGING ◄┘            │ (fail / conditional)
                                 └───────────────────────────┘
                                                └──► ESCALATED (retries exhausted)
  ```
- **Upgrades over the 5 forked copies:**
  1. Loads `MAX_DEBUG_RETRIES`, `MAX_REVIEW_RETRIES`, `AUTO_ESCALATE_MODEL_TIER`, `STRICT_HANDOFF_VALIDATION`, `specs_dir`, and `role_minimum_tier` dynamically from `config_loader` (fixing `ZodiacWars`'s note that the FSM ignored `workflow-flags.yaml`).
  2. **Module-workflow awareness:** Supports `--module <module_id>` and `--cross-cutting` on `init`. When `module_workflow.enabled: true` and `single_module_default: true`, `init` requires `--module <id>` (validated against `registry_path` if present) unless `--cross-cutting` is passed, and records `module_id` / `cross_cutting` in `state.json` and `events.jsonl`. Actual C++ `#include` graph and `CHANGELOG.md` enforcement remains in the repo's own `dependency_checker` (`./scripts/check-module-deps.sh`) + `ReviewHandoff.invariants` rather than duplicating C++ include parsing in Python.
  3. **Automatic `high_confirmation_paths` escalation:** On `advance` with a `TaskHandoff`, if any path in `scope.allowed_write_paths` matches `project.yaml:high_confirmation_paths`, sets `high_confirmation_zone = true` automatically (in addition to `--high-confirmation` on `init`) and recomputes `next_recommended_tier`.
  4. Passes the resolved project config into `validate_handoff` so `advance` / `fail` enforce THAT project's protected paths, role `forbidden_write` rules, and review invariants.
  5. Persists state in `<repo>/<specs_dir>/<feature_id>/state.json` and audit trail in `<repo>/workflow/logs/events.jsonl`.
  6. Preserves `dry-run`, `init`, `advance`, `fail`, `status` subcommands with identical ergonomics.

#### D. Parameterized Validator (`workflow/tools/validate_handoff.py`)
- Validates `TaskHandoff`, `ResultHandoff`, `ReviewHandoff`, and `AgentRunTelemetry` (schema version 2).
- **Upgrades gathered from the games:**
  1. **Case-insensitive protected-path + role `forbidden_write` enforcement:** Rejects any `TaskHandoff.scope.allowed_write_paths` (and `ResultHandoff.files_modified`) that touches `protected_write_prefixes`, handoff-local `forbidden_paths`, OR the target role's merged `forbidden_write` prefixes from `access-policy.yaml` + `access_overrides`. `can_write` allowlists remain advisory/warning unless the project opts into `STRICT_ACCESS_CAN_WRITE: true`.
  2. **Dynamic `review_invariants`:** Checks exact required boolean keys from `workflow/project.yaml` (or `project_type` default when no config is passed).
  3. **Optional `module_id` & `preference_citations`:** Schemas (`TaskHandoff`, `ResultHandoff`, `AgentRunTelemetry`) allow optional `module_id` (for module-scoped tasks) and `ResultHandoff` allows optional `preference_citations` (for future preference-memory provenance) while keeping strict `additionalProperties: false`.
  4. **No-fabrication telemetry** (from `ZodiacWars`): token/cost/model fields remain optional/nullable so agents omit unmeasured metrics rather than guessing.
  5. **Strict scope conflict & path traversal checks:** rejects `..` escapes, absolute paths, protected writes, and `allowed_write_paths` colliding with `forbidden_paths`.
  6. **Semantic pass gate:** forbids `verdict == "pass"` whenever any invariant is `false` or any finding has `severity == "blocking"`.

#### E. Evaluator, Knowledge Index, Git MR/PR, Divergence Watcher, Project Checker
- **`evaluate_runs.py`:** Works in both **single-repo mode** (`--repo-root <project>`) and **portfolio mode** (`--workspace-root <Separate/>`, scanning all `GameSeeds/*`, `CoreEngine`, `Apps/*` and writing `AgentWorkflowAdaptations/logs/agent-audit/summary-YYYY-MM-DD.json` — replacing `tools/aggregate-telemetry.py`!). Computes pass rates, scope compliance, wrong-assumption rates, estimated costs (explicitly marked illustrative), and up-tier/down-tier recommendations.
- **`build_knowledge_index.py`:** Respects `knowledge_index.enabled` (exiting 0 with a clean skip message when `false`) and uses configurable `output_path` + `scan_roots` from `project.yaml`, defaulting to the full superset of doc directories (`docs/strategic`, `docs/architecture`, `docs/adr`, `docs/design`, `docs/epics`, `docs/specs`, `specs`, `docs/art`, `docs/asset-briefs`, `docs/qa`, `docs/ci`, `docs/user`, `docs/agents`, `docs/agentic`, `workflow`).
- **`git_mr.py`:** Generalized from `DynamicGO`. Enforces effective `GIT_ENABLED` (`env AND global AND project`), logging deferrals to `<repo>/workflow/logs/git-deferred-actions.log` (and mirroring to `<workflow_root>/logs/git-deferred-actions.log` ONLY when running from a non-submodule umbrella sibling so submodules/CI checkouts are never dirtied). Forbids direct commits/pushes to `target_branch` when `GIT_REQUIRE_FEATURE_BRANCH: true`, supports single-feature and chained-feature branches, and builds push/MR commands for **GitLab (`git push -u origin <branch> -o merge_request.create ...`)** OR **GitHub (`git push -u origin <branch>` + `gh pr create ...`)** based on `git.mr_mode`.
- **`check_upstream_divergence.py`:** Generalized from `RiotJam`. Supports `--upstream-dir` (local git), `--gitlab-api`, and `--github-api`, reading any watch YAML manifest (not hardcoded to `sword-district` or `riotjam_counterpart`).
- **`check_project.py`:** New verification CLI that audits a consumer repo's `workflow/project.yaml`, `AGENTS.md`, protected paths, `module_workflow` references (when enabled), `knowledge_index` settings, and verification command wiring so migrations and CI stay green.

#### F. Consolidated Role Prompts (`workflow/agents/*.md`)
Eight concise, high-signal, IDE-agnostic role files (~40–70 lines each, no hardcoded model names, no Cursor paths):
1. `coordinator.md` — Drives FSM, checks preflight gates, scopes `TaskHandoff`s, respects lightweight doc-only bypass (from `ZodiacWars`), enforces branch/MR policy, never fabricates metrics.
2. `planner.md` — Turns approved design/requirements into `spec.md` + test contract + narrow `allowed_write_paths` (supports game engine boundaries, CoreEngine module boundaries, and Android API/privacy surfaces).
3. `implementer.md` — Micro-TDD strictly inside `allowed_write_paths`, runs project verification commands, emits `ResultHandoff` + truthful telemetry.
4. `reviewer.md` — Runs in isolated read-only context, evaluates the project's `review_invariants` + acceptance criteria + real verification evidence, emits `ReviewHandoff`. Never self-approves; if runtime lacks isolated review, reports limitation honestly instead of faking a pass.
5. `designer.md` — Upstream creative & strategic authority (outside loop): GDD/PRD, mechanic specs, balance configs, strategic KB (L0–L3), user preference distillation; sets `mechanic_spec_accepted` / `ux_accepted`.
6. `creative-producer.md` — Upstream asset authority (outside loop): runs brief → class plan → pilot → batch → delivery across 2D/3D/audio/animation/GUI/cutscenes using the refactored late-2026 asset skills; sets `*_assets_ready`.
7. `infra.md` — Build systems (CMake/UBT/Gradle), CI/CD, submodules/dependencies, shared portal/deploys, packaging, cross-repo conventions; respects `GIT_ENABLED` & feature-branch policy.
8. `workflow-architect.md` — Maintains `AgentWorkflowAdaptations` and consumer `workflow/project.yaml` / `AGENTS.md`; ensures FSM, schemas, policies, MCP, and docs stay aligned and tests pass.

---

### 5.3 Late-2026 Refactors (`ANDROID_APP_WORKFLOW.md`, `ASSET_PRODUCTION_WORKFLOW.md`, `skills/`, `mcp/`)

1. **`GAME_DEV_WORKFLOW.md`** (replaces `GAME_DEV_CPP_WORKFLOW.md`):
   - Covers the real portfolio stacks: C++17 + `CoreEngine`, Godot 4.x (full Godot & Pattern B client), Unreal Engine 5.8+ (dual-module RTTI boundary), Raylib/Web clients, AND `CoreEngine` library module-by-module mode.
   - Replaces the old 10-state / 20-agent equinox-trading tables with the V2 6+2 FSM, 8 roles, `project.yaml` customization, and lightweight-task rule.
2. **`ANDROID_APP_WORKFLOW.md`**:
   - Rebuilt on the exact same V2 6+2 FSM and 8 roles (`project_type: android`), collapsing 22 micro-agents into structured `ReviewHandoff` invariants (architecture, security/privacy/R8, accessibility, performance) and modern tooling (Jetpack Compose Previews, Android CLI / `adb` / Device Hub visual inspection, multimodal UI verification, Robolectric/JVM + Compose UI tests, Gradle version catalogs, Play Store release outside loop).
3. **`ASSET_PRODUCTION_WORKFLOW.md`**:
   - Preserves the core pillars (parallel pre-loop gates, Style Compliance, Dual-Level Universe↔Game Character Permanence, Class-Level Cost Analysis with Tier-0 fallback, Stylised 2D Cutscene Patterns A–G, engine-native procedural/viewport export).
   - Cuts bureaucracy: single `creative-producer` role loading medium skills on demand; 3 streamlined artifacts (Asset Brief, Class Plan, Delivery & Gate Record) with fast-path shortcuts.
   - Updates acquisition methods & tool landscape for **late-2026 AI capabilities** using **capability lanes + current examples** (native multi-reference multimodal image gen/editing, open-weight ComfyUI/Flux/Wan pipelines, modern image-to-3D + auto-rigging + Blender CLI/MCP, modern audio/stems/expressive voice, modern video/motion, and multimodal LLM visual self-inspection for Tier-2 style compliance) while warning that tool lists are examples, not lock-in.
4. **`skills/` (8 focused skills + updated `skills-registry.yaml`)**:
   - Consolidates the 13 old files (3,700+ lines of overlapping checklists & 2025 tools) into 8 sharp, high-signal, late-2026 skills (listed in §5.1).
5. **`mcp/workspace_agent_mcp/`**:
   - Refactored `server.py` imports directly from `workflow/` (`config_loader`, `state_machine`, `validate_handoff`, `evaluate_runs`, `build_knowledge_index`) — zero duplicated validation logic!
   - Exposes clear, explicitly named V2 tools separating read vs write surfaces:
     - **Read-only tools:** `workflow_project_info`, `workflow_status`, `handoff_validate`, `telemetry_evaluate`, `kb_search`, `kb_get`, `profiler_get`.
     - **Role-gated mutating tools:** `workflow_transition` (`coordinator` only — `init` / `advance` / `fail` / `dry_run`), `kb_rebuild_index` (`designer` / `coordinator` / `workflow-architect`), `audit_append` (`coordinator` / `designer` / `workflow-architect` / `reviewer`), `profiler_update` (`designer` / `coordinator` — kept ready as the integration seam for the upcoming personal preference memory system).
   - Respects `knowledge_index.enabled: false` cleanly and enforces strict workspace path-containment checks.
   - Updated `README.md` for Antigravity, Claude Code, Codex, Cursor, and Windsurf.

---

### 5.4 Per-Repo Migration Plans (`docs/migrations/`)

Each of the 10 migration plans (`coreengine.md` + 9 games under `GameSeeds/`) will provide:
1. **Current state snapshot** (exact files present today, engine/stack, unique custom behaviors worth preserving).
2. **Exact `workflow/project.yaml`** tailored to that repo (ready to copy in).
3. **Exact `AGENTS.md` diff/structure** (preserving the repo's golden architectural rules while pointing at `AgentWorkflowAdaptations`).
4. **Exact files to delete** (duplicated `workflow/*.py`, `workflow/schemas/*`, consumer `workflow/workflow-flags.yaml`, legacy `.cursor/agents/*`, `.cursor/skills/*`, old `orchestrator/mvp_orchestrator.py`, etc.) vs **files to keep** (e.g., `RiotJam/workflow/sync/sword-district-watch.yaml`, `RationalInsanity/docs/plans/LIVING_PLAN.md`, game-specific design/art docs).
5. **Standalone CI / public GitHub mirror wiring** (exact `git submodule add https://github.com/tudornserban/agent-workflow-adaptations.git external/AgentWorkflowAdaptations` OR `workflow/workflow.lock.json` + `scripts/workflow.py --bootstrap`).
6. **Post-migration verification commands** (how to confirm the migrated repo passes `check_project`, `dry-run`, and repo tests).

**Special handling for `RationalInsanity` (`docs/migrations/rationalinsanity.md`):**
- **Phase 1 (Now — Adapt & Coexist):** Keep `docs/plans/LIVING_PLAN.md`, the GitHub PR `VALIDATION: YES` pinned-SHA squash automerge contract, and `knowledge_index.enabled: false` (honoring its ban on recreating `docs/strategic/`, `docs/specs/`, `docs/adr/`, `docs/epics/`). Adopt V2 `workflow/project.yaml` (with `module_workflow.enabled: true` pointing at its 7 module manifests and `./scripts/check-module-deps.sh`, `git.host: github`, `git.mr_mode: gh_cli`), remove legacy `.cursor/agents/` and `.cursor/skills/`.
- **Phase 2 (Future Feature Request for `RationalInsanity`'s dev agent):** Include a complete, ready-to-file feature request (`FR-V2-CONVERGENCE`) specifying how to evaluate and reconcile the discrepancy between its custom PR-validator loop and the standard V2 6+2 FSM + `ReviewHandoff` once `RationalInsanity`'s implementation stabilizes.

---

## 6. Decisions Made vs. Left to the Builder

### Decided by User
- Consumption model: CoreEngine-style path discovery + optional Git submodule / lockfile bootstrap.
- Hosting model: Public GitHub mirror of `AgentWorkflowAdaptations` (`https://github.com/tudornserban/agent-workflow-adaptations.git`, or move canonically to GitHub if mirroring proves brittle) so GitHub-hosted and GitLab-hosted repos share one frictionless checkout path.
- Scrap legacy V1 cleanly (overwrite, no gradual deprecation).
- Include `CoreEngine` in the unified workflow and migration plans.
- `RationalInsanity`: Adapt & coexist for now, plus include a future feature request for its dev agent to reconcile the workflow discrepancy once implementation stabilizes.
- Personal preference memory system: Integrate the live `memory` MCP server (`memory_core`, `memory_search`, `memory_get`, `memory_propose`, plus `taste_profile`, `taste_rank`, `taste_log_choice`) across all V2 agent prompts, `AGENTS.*.md` templates, `recommendation-with-confidence`, and migration plans so high-confidence preference lookups reduce unnecessary escalations.
- Gather generic improvements from all V2 game implementations into one shared engine.
- Refactor `ANDROID_APP_WORKFLOW.md`, `ASSET_PRODUCTION_WORKFLOW.md`, `skills/`, and `mcp/` for late-2026 LLM/AI capabilities (keep core ideas, less granular, account for newer tools especially for asset generation).
- Only modify `AgentWorkflowAdaptations` for now; document migration plans for every game + `CoreEngine`.
- Commit and push as implementation progresses.

### Builder's Calls (Check While Reviewing)
1. **Per-project config location:** Canonical `workflow/project.yaml` inside each consumer repo (with fallback to `workflow/project.json` or root `workflow.yaml`), deleting per-repo `workflow/workflow-flags.yaml` so each project has one declarative config file.
2. **Rename `GAME_DEV_CPP_WORKFLOW.md` → `GAME_DEV_WORKFLOW.md`:** Reflects that GameSeeds spans C++/CoreEngine, Godot 4, Unreal 5.8, Raylib, and TypeScript clients, plus `CoreEngine` library mode.
3. **Consolidate 13 skills → 8 skills:** Eliminates massive boilerplate duplication across the 11 old asset skills while preserving every durable concept (dual-level character permanence, stylised 2D cutscene patterns A–G, class-level cost analysis, Tier-0 fallbacks, engine-native export).
4. **Stdlib YAML subset parser in `workflow/config_loader.py`:** Keeps the entire `workflow/` CLI zero-dependency (Python 3.10+ stdlib only) while letting configs remain clean YAML (JSON also supported).
5. **Policy enforcement depth:** `validate_handoff.py` hard-enforces `protected_write_prefixes`, handoff-local `forbidden_paths`, and role `forbidden_write` prefixes from `access-policy.yaml` + `access_overrides` (explicit `add_*` / `replace_*` merge keys), keeping `can_write` advisory unless `STRICT_ACCESS_CAN_WRITE: true`. `state_machine.py` auto-enables `high_confirmation_zone` (+1 tier bump) whenever a `TaskHandoff` touches `high_confirmation_paths`.
6. **`module_workflow` scope:** Supported on both `library` (`CoreEngine`) and `game` (`RationalInsanity`) repos; `state_machine.py init` validates `--module <id>` against `registry_path` unless `--cross-cutting` is passed, while C++ `#include` and changelog checks stay in the repo's own `dependency_checker` + `ReviewHandoff.invariants`.
7. **Submodule-safe `GIT_ENABLED` & deferred log:** Precedence is `env AGENT_WORKFLOW_GIT_ENABLED` AND global `workflow-flags.yaml` AND project `flags.GIT_ENABLED`. Deferred Git actions always log to `<repo>/workflow/logs/git-deferred-actions.log` and mirror to `<workflow_root>/logs/git-deferred-actions.log` only in non-submodule umbrella layouts.
8. **MCP read/write separation:** Split feature-state operations into read-only `workflow_status` and coordinator-gated `workflow_transition` (alongside `workflow_project_info`, `handoff_validate`, `telemetry_evaluate`, `kb_search`, `kb_get`, `kb_rebuild_index`, `audit_append`, `profiler_get`, `profiler_update`).
9. **Personal memory (`memory` MCP) integration:** `preference_memory` block in `workflow/project.yaml` (`enabled: true`, `mcp_server: "memory"` by default, graceful no-op fallback in headless CI without MCP) + optional `preference_citations` array in `ResultHandoff` + verbatim 6-point `memory` MCP rule across all role prompts and `AGENTS.*.md` templates + `taste_profile` / `taste_rank` / `taste_log_choice` wired into `recommendation-with-confidence`.
10. **Commit cadence:** Commit and push in ~5 clean, verified logical commits (1. Core V2 workflow engine + schemas + templates + tests + CI; 2. Refactored V2 role prompts + Game/Android/Asset playbooks; 3. Refactored late-2026 skills + registry; 4. Refactored V2 MCP server + tests; 5. Updated workspace docs + all 10 per-repo migration plans + GitHub mirror setup/docs).

### Left to Implementation Planning (`writing-plans`)
- Exact Python helper signatures, error messages, and unit test edge cases.
- Exact prose layout and example snippets inside each skill, playbook, and migration guide.
- Exact `.gitlab-ci.yml` Python image tag and test job commands.


---

## Appendix A: Exact V2 Wire Contracts, Policies & CLI Signatures

*(Embedded so a fresh session can implement 100% of `workflow/` inside the sandbox with zero ambiguity and full compatibility with existing V2 repos.)*

### A.1 Core Enums (`workflow/schemas/common.schema.json`)
- **`role_id`:** `["coordinator", "planner", "implementer", "reviewer", "designer", "creative-producer", "infra", "workflow-architect"]`
- **`workflow_state`:** `["PREFLIGHT", "SPEC_READY", "IMPLEMENTING", "VERIFYING", "DEBUGGING", "REVIEWING", "FEATURE_READY", "ESCALATED"]`
- **`task_difficulty`:** `["trivial", "low", "medium", "high", "critical"]`
- **`model_tier`:** `["nano", "fast", "balanced", "reasoning", "frontier"]`
- **`context_pack`:** `["minimal", "standard", "deep"]`
- **`iso8601_utc`:** string matching `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$`
- **`repo_path`:** non-empty relative POSIX path (no leading `/`, no `..` segments)

### A.2 Handoff & Telemetry Schemas (`schema_version: 2`, `additionalProperties: false`)
1. **`TaskHandoff` (`task-handoff.schema.json`):**
   - **Required:** `handoff_schema` (`"TaskHandoff"`), `schema_version` (`2`), `feature_id`, `epic_id`, `run_id`, `state`, `from_role`, `to_role`, `created_at`, `task_difficulty`, `recommended_tier`, `routing_rationale`, `context_pack`, `objective`, `scope` (`{ read_files: string[], allowed_write_paths: string[], forbidden_paths: string[] }`), `acceptance_criteria` (`string[]`, `minItems: 1`).
   - **Optional:** `prior_feedback_path` (`string | null`), `module_id` (`string | null`), `cross_cutting` (`boolean`).
2. **`ResultHandoff` (`result-handoff.schema.json`):**
   - **Required:** `handoff_schema` (`"ResultHandoff"`), `schema_version` (`2`), `feature_id`, `run_id`, `state`, `from_role`, `to_role`, `created_at`, `status` (`"success" | "fail" | "blocked"`), `summary` (1..4000 chars), `files_modified` (`repo_path[]`), `commands_executed` (`Array<{ command: string, exit_code: integer }>`), `assumptions` (`string[]`).
   - **Optional:** `blockers` (`string[]`), `telemetry_path` (`string | null`), `module_id` (`string | null`), `preference_citations` (`string[]`).
3. **`ReviewHandoff` (`review-handoff.schema.json`):**
   - **Required:** `handoff_schema` (`"ReviewHandoff"`), `schema_version` (`2`), `feature_id`, `run_id`, `from_role` (`"reviewer"`), `to_role` (`"coordinator"`), `created_at`, `verdict` (`"pass" | "fail" | "conditional"`), `summary` (1..4000 chars), `invariants` (`Record<string, boolean>` — exact required keys enforced dynamically by `validate_handoff.py` from `project.yaml:review_invariants`), `findings` (`Array<{ severity: "blocking" | "warning" | "note", file: string, line?: integer | null, message: string }>`).
   - **Optional:** `review_notes_path` (`string | null`).
   - **Semantic rule:** `verdict == "pass"` is rejected if any invariant value is `false` or any finding has `severity == "blocking"`.
4. **`AgentRunTelemetry` (`telemetry-run.schema.json`):**
   - **Required:** `telemetry_schema_version` (`2`), `feature_id`, `run_id`, `role`, `state`, `status` (`"success" | "fail" | "blocked" | "skipped"`), `started_at`, `finished_at`, `duration_seconds` (`>= 0`), `task_difficulty`, `recommended_tier`, `actual_tier`, `routing_rationale`, `scope_compliant` (`boolean`), `wrong_assumptions_count` (`integer >= 0`), `inputs` (`string[]`), `outputs` (`string[]`).
   - **Optional:** `actual_model` (`string | null`), `estimated_input_tokens` (`int | null`), `estimated_output_tokens` (`int | null`), `estimated_cost_usd` (`number | null`), `review_verdict` (`"pass" | "fail" | "conditional" | null`), `wrong_assumptions` (`string[]`), `errors` (`string[]`), `module_id` (`string | null`).
5. **Default `review_invariants` by `project_type` (when `project.yaml` omits `review_invariants`):**
   - `game`: `["core_header_hygiene", "determinism_preserved", "scope_respected", "tests_cover_acceptance_criteria"]`
   - `library`: `["module_scope_respected", "interface_semver_and_changelog", "no_forbidden_cross_module_includes", "tests_cover_acceptance_criteria"]`
   - `android`: `["architecture_layer_hygiene", "security_and_privacy_checked", "accessibility_checked", "scope_respected", "tests_cover_acceptance_criteria"]`

### A.3 Model Routing & Pricing Defaults (`workflow/policies/`)
- **Difficulty → base tier:** `trivial -> nano`, `low -> fast`, `medium -> balanced`, `high -> reasoning`, `critical -> frontier`
- **Role minimum tier:** `coordinator: fast`, `planner: balanced`, `implementer: fast`, `reviewer: reasoning`, `designer: balanced`, `creative-producer: balanced`, `infra: balanced`, `workflow-architect: reasoning`
- **Risk modifiers (when `AUTO_ESCALATE_MODEL_TIER: true`):** `+1` if `review_fail_count > 0`; `+1` if `debug_retry_count >= 2`; `+1` if `wrong_assumptions_total > 0`; `+1` if `high_confirmation_zone` is `true` (capped at `frontier`).
- **Evaluator thresholds (`evaluate_runs.py`):**
  - `up_tier`: `n >= 4` and (`pass_rate < 0.70` or `wrong_assumption_rate >= 0.20`)
  - `down_tier`: `n >= 8` and `pass_rate >= 0.90` and `wrong_assumption_rate <= 0.05` and `scope_compliance_rate == 1.0`
- **Illustrative pricing (`model-pricing.json`, USD per 1M input/output tokens):** `nano: 0.15 / 0.60`, `fast: 0.50 / 2.00`, `balanced: 3.00 / 15.00`, `reasoning: 6.00 / 30.00`, `frontier: 15.00 / 75.00`, `models.default: 3.00 / 15.00`.

### A.4 CLI Subcommands
- **`workflow/cli.py`** (and consumer shim `workflow/templates/workflow_run.py`):
  - `python3 workflow/cli.py [--repo-root <dir>] state {dry-run|init|advance|fail|status} ...`
  - `python3 workflow/cli.py [--repo-root <dir>] validate <file.json> [<file2.json> ...]`
  - `python3 workflow/cli.py [--repo-root <dir>] eval [--write-report] [--workspace-root <Separate/>]`
  - `python3 workflow/cli.py [--repo-root <dir>] kb-index [--dry-run]`
  - `python3 workflow/cli.py [--repo-root <dir>] git-mr {check|push-mr} ...`
  - `python3 workflow/cli.py [--repo-root <dir>] divergence --manifest <yaml> (--upstream-dir <dir> | --gitlab-api | --github-api | --update-pin <sha>)`
  - `python3 workflow/cli.py [--repo-root <dir>] check-project`
- Every individual script under `workflow/orchestrator/` and `workflow/tools/` also remains directly runnable (`if __name__ == "__main__":`) accepting `--repo-root <dir>`.

---

## Appendix B: Verbatim Personal Memory Rule & `memory` MCP Tool Reference

Every `AGENTS.*.md` template, every `workflow/agents/*.md` role prompt (compact pointer for subagents + full block in `AGENTS.md`), and every migration guide's `AGENTS.md` section must include Tudor's exact rule block:

```markdown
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
```

### Additional `memory` MCP Tools Available for `recommendation-with-confidence`
- `memory_status()` — identity, allowed scopes, backend readiness.
- `taste_profile(domain, context?)` — principles, top loves/hates, and context modifiers for a taste domain (e.g. `"VIS"`, `"UX"`, `"ARCH"`, `"AUDIO"`, `"SCOPE"`).
- `taste_rank(domain, candidates, context?)` — ranks candidate options against Tudor's tastes with cited IDs.
- `taste_log_choice(offer_id, domain, options, predicted, predicted_confidence?, chosen?)` — logs predicted choice before asking Tudor and actual choice afterward to calibrate confidence over time.
- **Escalation-reduction rule:** When `preference_memory.enabled: true` and `memory_search` / `taste_rank` returns a clear match with confidence `>= auto_resolve_confidence_threshold` (`0.85`) outside `escalate_domains` (`security`, `breaking_api`, `destructive_git`), the agent may adopt that option without blocking on human escalation, recording the cited `MEM-*` fact IDs in `ResultHandoff.preference_citations` and `assumptions`. In headless CI or isolated subagents without MCP access, `coordinator` passes relevant retrieved preference citations in `TaskHandoff.objective` / `scope` notes.

---

## Appendix C: Complete Audited Snapshot of All 10 Consumer Repositories (+ `Apps/MouthPiece`)

*(Collected during the pre-design workspace audit so all 10 `docs/migrations/*.md` guides can be authored inside the sandbox without re-scanning `/Users/tudorserban/Work/Separate/`.)*

### 1. `CoreEngine` (`Separate/CoreEngine`)
- **Current state:** Custom additive module-by-module workflow (`AGENTS.md` + `.cursor/rules/coreengine-agentic.mdc` + `docs/agentic/INVENTORY.md`, `docs/agentic/manifest.schema.json`, `docs/agentic/modules/registry.json`, `docs/agentic/modules/core.*.module.json`). No `workflow/` directory yet.
- **Remotes / Hosting:** Public GitHub `https://github.com/tudornserban/coreengine.git` + GitLab `gamedev4680743/coreengine`.
- **Type & Stack:** `project_type: library`, `stack: ["cpp17", "cmake", "ninja", "ctest"]`.
- **Golden rules & module workflow:**
  - `module_workflow: { enabled: true, single_module_default: true, registry_path: "docs/agentic/modules/registry.json", manifests_glob: "docs/agentic/modules/*.module.json", interfaces_changelog: "core/interfaces/CHANGELOG.md", dependency_checker: "./scripts/check-module-deps.sh" }`.
  - One module per task unless `--cross-cutting`. Do not read other modules' implementations (only `core/interfaces/` + target module; exception: integration modules `core.gamestate`, `core.serialization`). No platform/FFI edits during `core/*` tasks.
  - Bump `version` in `docs/agentic/modules/core.<name>.module.json` (Patch/Minor/Major). Any `core.interfaces` bump MUST add matching `## [version]` in `core/interfaces/CHANGELOG.md` (`check-module-deps.sh` enforces this).
- **Review invariants:** `["module_scope_respected", "interface_semver_and_changelog", "no_forbidden_cross_module_includes", "determinism_preserved", "tests_cover_acceptance_criteria"]`.
- **High-confirmation paths:** `["core/interfaces/", "ffi/", "CMakeLists.txt", "scripts/check_module_deps.py"]`.
- **Verification commands:** `cmake -S . -B build -G Ninja -DBUILD_TESTS=ON && cmake --build build --parallel`, `ctest --test-dir build --output-on-failure`, `./scripts/check-module-deps.sh`, `python3 scripts/test_check_module_deps.py`, `./scripts/check_docs_links.py`, `python3 scripts/test_check_docs_links.py`, plus per-module `./scripts/run-<module>-module-tests.sh`.
- **Migration actions:** Keep `docs/agentic/**` and `scripts/*`; update `AGENTS.md` (add `memory` MCP rule + V2 CLI pointers); update or retire `.cursor/rules/coreengine-agentic.mdc` into thin pointer; add `workflow/project.yaml` + `scripts/workflow.py`.

### 2. `GameSeeds/RiotJam` (*Riot-Jam: Canopy Ascendant*)
- **Current state:** V2 originator (`AGENTS.md` + 27 files in `workflow/`, including unique `workflow/tools/check_upstream_divergence.py`, `workflow/sync/sword-district-watch.yaml`, `workflow/tests/test_divergence.py`). Zero `.cursor/` legacy files.
- **Remotes / Hosting:** GitHub (`.github/` workflows) + `external/coreengine` submodule.
- **Type & Stack:** `project_type: game`, `stack: ["cpp17", "coreengine", "cmake", "ctest"]`.
- **Golden rules:** Pure simulation in `src/core/` & `src/interfaces/` (zero SDL2/ImGui/FMOD/miniaudio/Win32/POSIX/UE headers); `external/coreengine/` read-only; all RNG via `CoreEngine::DeterministicRNG`; data-driven JSON under `data/`; UE5 portability interfaces (`IRenderPipeline`, `IAudioEngine`, `IInputProvider`, `IEchoStorage`).
- **Protected prefixes:** `["external/coreengine", ".env"]`.
- **High-confirmation paths:** `["src/interfaces/", "CMakeLists.txt"]`.
- **Upstream watches:** `["workflow/sync/sword-district-watch.yaml"]` (watches `SwordDistrict` shared candidates `SkillResearchPool`, `DuelistState`, `SwordDistrictDuel`, `BalanceSimulator`, `sd_c_api.h`, `CoreEngineDependency.cmake`).
- **Verification commands:** `cmake --build build --parallel`, `ctest --test-dir build --output-on-failure`.
- **Delete vs Keep:** Delete duplicated `workflow/orchestrator/`, `workflow/tools/`, `workflow/schemas/`, `workflow/policies/`, `workflow/agents/`, `workflow/tests/`, `workflow/workflow-flags.yaml`, `workflow/README.md`. **KEEP** `workflow/sync/sword-district-watch.yaml` and `workflow/logs/`. Add `workflow/project.yaml` + `scripts/workflow.py`; add `memory` MCP section to `AGENTS.md`.

### 3. `GameSeeds/ChooseYourDestiny` (*ChooseYourDestiny*)
- **Current state:** V2 fork (`AGENTS.md` + 24 files in `workflow/`). Zero `.cursor/` files. Uses `.gitmodules` (`external/CoreEngine`).
- **Remotes / Hosting:** GitHub (`.github/`) + cross-platform macOS arm64 & Windows Win64.
- **Type & Stack:** `project_type: game`, `stack: ["cpp17", "ue5.8", "coreengine"]`.
- **Golden rules:** Strict dual-module RTTI boundary (`Source/ChooseYourDestinySim/` has `bUseRTTI = true`, pure C++17 + `CoreEngineCore`, zero `UCLASS`/`UObject`/`AActor`/Slate/UMG/OS headers; `Source/ChooseYourDestiny/` has `bUseRTTI = false`, consumes sim only via `CHOOSEYOURDESTINYSIM_API` pImpl value structs `CydSimTypes.h`); guard `CoreEngine` headers with `#pragma push_macro("PI"/"HALF_PI"/"TWO_PI"/"check")`; `DeterministicRNG` only; data in `data/*.json` and `data/maps/*.json`.
- **Protected prefixes:** `["external/CoreEngine", "Plugins/CoreEngineUE5", ".env"]` (case-insensitive!).
- **Creative gates:** `["mechanic_spec_accepted", "anim_brief_accepted"]`.
- **High-confirmation paths:** `["Source/ChooseYourDestinySim/Public/CydSimTypes.h", "ChooseYourDestiny.uproject", "Source/ChooseYourDestiny.Build.cs", "Source/ChooseYourDestinySim/ChooseYourDestinySim.Build.cs", "scripts/setup_coreengine.py"]`.
- **Verification commands:** `python3 -m unittest discover -s scripts/tests -v`, `python3 scripts/setup_coreengine.py --check`, `./scripts/build_ue.sh --run-tests` (Windows: `scripts\build_ue.bat --run-tests`).
- **Delete vs Keep:** Delete all duplicated `workflow/{orchestrator,tools,schemas,policies,agents,tests,workflow-flags.yaml,README.md}`; keep `workflow/logs/`; add `workflow/project.yaml` + `scripts/workflow.py`; update `AGENTS.md` with `memory` MCP rule and shared engine CLI.

### 4. `GameSeeds/DynamicGO` (*Dynamic GO*)
- **Current state:** Hybrid — full V2 (`AGENTS.md` + 26 files in `workflow/` including `workflow/tools/git_mr.py` + `.agent/rules/`) **PLUS** 26 leftover legacy V1 `.cursor/agents/*.md` (19 files) & `.cursor/skills/*` (7 skills) & `docs/agents/{AGENTIC_WORKFLOWS.md, AGENTIC_WORKFLOW_REQUESTS.md, agentic-profile.yaml}`.
- **Remotes / Hosting:** GitLab `gamedev4680743/behaviour-machine-games/dynamic-go` (`.gitlab-ci.yml`).
- **Type & Stack:** `project_type: game`, `maturity_tier: T2`, `stack: ["cpp17", "coreengine", "raylib", "web-ts", "godot4"]`.
- **Golden rules:** Headless simulation hygiene (`src/` non-client files compile with `-DDYNAMICGO_BUILD_RAYLIB_CLIENT=OFF`, zero `raylib.h` in `src/`, `src/ai/`, `src/server/`); `GameStateSerializer.cpp` ↔ `client/src/types.ts` ↔ `godot-client/` wire parity verified by `python3 tools/contract-check.py`; `HELP.md` & `RULES_LINES` in `src/Renderer.cpp` synced on gameplay/control/preset changes; end-user `docs/user/player-guide.md` kept current (folding in `REQ-20260403-01`!).
- **Protected prefixes:** `["third_party", ".env", ".env.local", "game", "game.pub"]`.
- **Review invariants:** `["headless_core_hygiene", "contract_parity_preserved", "determinism_preserved", "scope_respected", "tests_cover_acceptance_criteria"]`.
- **High-confirmation paths:** `["src/server/GameStateSerializer.cpp", "client/src/types.ts", "CMakeLists.txt", "src/GameEngine.h", "src/GameEngine.cpp"]`.
- **Git config:** `{ host: "gitlab", mr_mode: "gitlab_push_options", require_feature_branch: true, chain_branch_allowed: true, target_branch: "main" }`.
- **Verification commands:** `python3 tools/contract-check.py`, `cmake --build build --parallel`, `ctest --test-dir build --output-on-failure`, `cd client && npm run build` (when `client/` touched), `bash tools/run-ci.sh`.
- **Delete vs Keep:** Delete duplicated `workflow/{orchestrator,tools,schemas,policies,agents,tests,workflow-flags.yaml,README.md}`, delete legacy `.cursor/agents/` (extracting any live deploy host facts from `.cursor/agents/infra-agent.md` into `docs/ci/` or `workflow/agents/infra.md` addendum first!), delete `.cursor/skills/`, delete `docs/agents/{AGENTIC_WORKFLOWS.md,agentic-profile.yaml}` (fold `REQ-20260403-01` player-guide rule into `AGENTS.md`). Keep `workflow/logs/`, `.agent/rules/maintain-help-manual.md`, `godot-client/tools/visual_asset_export/`.

### 5. `GameSeeds/ZodiacWars` (*ZodiacWars*)
- **Current state:** Hybrid — V2 (`AGENTS.md` + 25 files in `workflow/`) **PLUS** leftover V1 `.cursor/agents/` (15 files) & `.cursor/skills/` (7 skills).
- **Remotes / Hosting:** GitLab `gamedev4680743/behaviour-machine-games/zodiac-wars` (`.gitlab-ci.yml`).
- **Type & Stack:** `project_type: game`, `stack: ["cpp17", "coreengine", "raylib", "godot4"]`.
- **Golden rules:** Headless C++17 simulation in `src/` free of Raylib/Godot/OS deps; `cmake/CoreEngine.cmake` is the CoreEngine pin authority; `client/` is canonical Pattern B Godot 4.4 client (`SnapshotPoller.gd`) with native protocol bridge in `tools/`; deterministic seed/step simulation; team readability independent of faction colors; never claim planned faction perks as implemented without code evidence.
- **Protected prefixes:** `["build/dependencies/CoreEngine", "build/current/_deps", ".env"]`.
- **High-confirmation paths:** `["cmake/CoreEngine.cmake", "CMakeLists.txt", "src/MatchRuntime.h", "src/MatchRuntime.cpp", "client/src/net/SnapshotPoller.gd"]`.
- **Verification commands:** `cmake --build build --parallel`, `ctest --test-dir build --output-on-failure`, plus headless Godot GUT tests under `client/` when Godot is available.
- **Delete vs Keep:** Delete duplicated `workflow/{orchestrator,tools,schemas,policies,agents,tests,workflow-flags.yaml,README.md}` and historical `.cursor/agents/` + `.cursor/skills/` (extracting any canonical faction/balance constants worth keeping into `docs/design/` if not already there). Keep `workflow/logs/`, add `workflow/project.yaml` + `scripts/workflow.py`, add `memory` MCP rule to `AGENTS.md`.

### 6. `GameSeeds/misspellcasters` (*Misspellcasters: Orthographic Alchemy*)
- **Current state:** Clean V2 (`AGENTS.md` + 25 files in `workflow/`). Zero `.cursor/` files. Uses `.gitmodules` (`external/coreengine`).
- **Remotes / Hosting:** GitHub / standalone submodule layout.
- **Type & Stack:** `project_type: game`, `stack: ["cpp17", "coreengine", "godot4"]`.
- **Golden rules:** Pure simulation in `src/core/` & `src/interfaces/` (zero Godot/GDExtension/SDL2/ImGui/audio/socket/OS headers); `external/coreengine/` read-only; `DeterministicRNG` only; phoneme-to-grapheme rules & Exactness presets in `data/*.json`; narrow Command/Snapshot contracts in `src/interfaces/` + flat C FFI `src/ffi/` (never leak hidden `ActiveCipher` answers into client snapshots); Godot 4.4+ in `client/`.
- **Protected prefixes:** `["external/coreengine", ".env"]`.
- **High-confirmation paths:** `["src/interfaces/", "src/ffi/", "CMakeLists.txt", "scripts/check_boundaries.py"]`.
- **Verification commands:** `cmake --build build --parallel`, `ctest --test-dir build --output-on-failure`, `python3 scripts/check_boundaries.py`.
- **Delete vs Keep:** Delete duplicated `workflow/{orchestrator,tools,schemas,policies,agents,tests,workflow-flags.yaml,README.md}`; keep `workflow/logs/`; add `workflow/project.yaml` + `scripts/workflow.py`; add `memory` MCP rule to `AGENTS.md`.

### 7. `GameSeeds/AscendantExpanse` (*Ascendant Expanse*)
- **Current state:** Legacy V1 Cursor-only — no `AGENTS.md`, no `workflow/`. Has 19 `.cursor/agents/*.md` (including domain-specific `pilot-vehicle-system-agent.md`, `character-pilot-design-agent.md`, `balance-agent.md`, `ae-strategic-agent.md`, `ae-workflow-architect.md`) and 10 `.cursor/skills/ascendant-expanse-*`.
- **Remotes / Hosting:** GitLab `gamedev4680743/behaviour-machine-games/ascendant-expanse` (`.gitlab-ci.yml`).
- **Type & Stack:** `project_type: game`, `stack: ["cpp17", "coreengine", "raylib"]` (shared *Zodiac Military* universe with `ZodiacWars`).
- **Golden rules to preserve in new `AGENTS.md`:** C++/CMake + `CoreEngine` (`../../CoreEngine` or `../CoreEngine` read-only) + Raylib; deterministic simulation; data-driven balance tables under `balance/`; preserve pilot/vehicle system & Zodiac Military universe canon (`GAME_DESIGN.md`, `docs/strategic/`, `docs/design/`).
- **Protected prefixes:** `["build/_deps", ".env"]`.
- **Verification commands:** `cmake -S . -B build && cmake --build build --parallel`, `ctest --test-dir build --output-on-failure`.
- **Delete vs Keep:** Consolidate durable domain rules from `ascendant-expanse-pilot-vehicle-design`, `ascendant-expanse-lore-canon`, `ascendant-expanse-faction-balance-template`, `ascendant-expanse-coding-rules` into `docs/design/` or `AGENTS.md`; then delete `.cursor/agents/` and `.cursor/skills/`. Create root `AGENTS.md` (with `memory` MCP rule), `workflow/project.yaml`, and `scripts/workflow.py`.

### 8. `GameSeeds/SwordDistrict` (*The Sword District*)
- **Current state:** Legacy V1 Cursor + V1 orchestrator — no `AGENTS.md`, no `workflow/`. Has 22 `.cursor/agents/*.md` (including `combat-data-agent.md`, `narrative-writing-agent.md`, `ui-systems-agent.md`), 3 `.cursor/rules/sworddistrict-*.mdc`, 1 `.cursor/skills/sworddistrict-naming-conventions/`, `docs/agents/{AGENT_CONFIGURATION.md, AGENT_RULES_AND_SKILLS.md}`, and `orchestrator/{mvp_orchestrator.py, README.md}`.
- **Remotes / Hosting:** GitLab `gamedev4680743/behaviour-machine-games/sword-district` (`.gitlab-ci.yml`).
- **Type & Stack:** `project_type: game`, `stack: ["godot4", "gdscript", "cpp17", "coreengine"]` (Godot 4.4 project at repo root `project.godot` + C++ simulation core in `src_cpp/` & `tests_cpp/` with flat C FFI `src_cpp/ffi/sd_c_api.h` + GUT tests in `tests/`).
- **Golden rules to preserve in new `AGENTS.md`:** Pure C++ core in `src_cpp/core/` (note: watched upstream by `RiotJam`!) behind `src_cpp/ffi/sd_c_api.h`; Godot 4.4 GDScript style & `GL Compatibility` renderer (`project.godot` at root, `.tres` combat/form data in `data/`, `COMPENDIUM_OF_FORMS.md`, `GAME_DESIGN.md`, `WORLDBUILDING.md`); noir hand-painted art direction.
- **Protected prefixes:** `["build_cpp/_deps", "addons/gut", ".env"]`.
- **High-confirmation paths:** `["src_cpp/ffi/sd_c_api.h", "src_cpp/core/", "cmake/CoreEngineDependency.cmake", "project.godot"]`.
- **Verification commands:** `cmake -S . -B build_cpp && cmake --build build_cpp --parallel && ctest --test-dir build_cpp --output-on-failure`, plus headless Godot GUT `godot --headless --path . -s addons/gut/gut_cmdln.gd -gdir=res://tests/ -gprefix=test_ -gsuffix=.gd -gexit`.
- **Delete vs Keep:** Delete `orchestrator/mvp_orchestrator.py`, `orchestrator/README.md`, `docs/agents/`, `.cursor/agents/` (22 files), `.cursor/skills/`, and `.cursor/rules/sworddistrict-agent-hub.mdc` (fold `sworddistrict-design-specs.mdc` & `sworddistrict-godot-implementation.mdc` rules into `AGENTS.md`). Create `AGENTS.md` (with `memory` MCP rule), `workflow/project.yaml`, and `scripts/workflow.py`.

### 9. `GameSeeds/VenusWars` (*Venus Wars*)
- **Current state:** Legacy V1 Cursor + V1 orchestrator — no `AGENTS.md`, no `workflow/`. Has 15 `.cursor/agents/*.md`, 7 `.cursor/skills/` (`venus-wars-*`), `docs/agents/{AGENT_CONFIGURATION.md, AGENT_RULES_AND_SKILLS.md}`, and `orchestrator/{mvp_orchestrator.py, README.md}` (plus 20+ root markdown docs like `ARCHITECTURE.md`, `DESIRED_ARCHITECTURE.md`, `CODING_GUIDELINES.md`, `GAME_DESIGN.md`, `PFC_IMPLEMENTATION_GUIDE.md`).
- **Remotes / Hosting:** GitLab `gamedev4680743/behaviour-machine-games/VenusWars` (`.gitlab-ci.yml`).
- **Type & Stack:** `project_type: game`, `stack: ["cpp17", "coreengine", "cmake", "ctest"]` (with Pattern B Godot client path when present).
- **Golden rules to preserve in new `AGENTS.md`:** C++17 + `CoreEngine` (`../../CoreEngine` or `../CoreEngine` read-only); deterministic movement/PFC AI & combat simulation; follow `CODING_GUIDELINES.md` and `DESIRED_ARCHITECTURE.md`; specs under `specs/`.
- **Protected prefixes:** `["build/_deps", ".env"]`.
- **High-confirmation paths:** `["CMakeLists.txt"]`.
- **Verification commands:** `cmake -S . -B build && cmake --build build --parallel`, `ctest --test-dir build --output-on-failure`.
- **Delete vs Keep:** Delete `orchestrator/mvp_orchestrator.py`, `orchestrator/README.md`, `docs/agents/`, `.cursor/agents/` (15 files), and `.cursor/skills/` (7 skills, folding unique gameplay-testing/coding rules into `AGENTS.md` / `CODING_GUIDELINES.md`). Create `AGENTS.md` (with `memory` MCP rule), `workflow/project.yaml`, and `scripts/workflow.py`.

### 10. `GameSeeds/RationalInsanity` (*Rational Insanity*)
- **Current state:** Custom GitHub PR builder/validator loop in `AGENTS.md` + `.cursor/rules/rational-insanity-agentic.mdc` (`docs/plans/LIVING_PLAN.md`, manifest-scoped PRs, pinned-SHA `VALIDATION: YES` squash automerge, public `tudornserban/coreengine` pinned via `external/coreengine.lock.json`) **PLUS** 22 legacy V1 `.cursor/agents/` (15 files) & `.cursor/skills/` (7 skills).
- **Remotes / Hosting:** Working repo on GitHub (`tudornserban/rationalinsanity`, `.github/workflows/fast.yml`) + sync MR to GitLab (`gamedev4680743/behaviour-machine-games/rational-insanity`).
- **Type & Stack:** `project_type: game`, `stack: ["cpp17", "coreengine", "cmake", "ctest"]`.
- **Critical constraints (Adapt & Coexist):**
  - **DO NOT recreate** `docs/epics/`, `docs/strategic/`, `docs/specs/`, `docs/adr/`, `docs/architecture/SYSTEMS.md`, `src/main.cpp`, `src/Renderer.cpp`, or `client/` (explicitly banned in `AGENTS.md`). Therefore `knowledge_index: { enabled: false }` MUST be set in `workflow/project.yaml`!
  - `specs_dir: "docs/plans"` (or coexist alongside `docs/plans/LIVING_PLAN.md` manifests without creating `docs/specs/`).
  - `module_workflow: { enabled: true, dependency_checker: "./scripts/check-module-deps.sh" }`.
  - `git: { host: "github", mr_mode: "gh_cli", require_feature_branch: true, target_branch: "main" }`.
  - Protected prefixes: `["external/CoreEngine", "external/coreengine.lock.json", ".env"]`, plus portable fast-contract files (`src/BattlefieldMap.*`, `src/behaviors/AggroBehavior.*`, `MarchBehavior.*`, `ScavengeBehavior.*`) marked in `high_confirmation_paths`.
- **Delete vs Keep (Phase 1 — Adapt & Coexist):** Delete legacy `.cursor/agents/` (15 files) and `.cursor/skills/` (7 skills). Keep `AGENTS.md`'s `LIVING_PLAN.md` + `VALIDATION: YES` loop intact while adding the `memory` MCP rule, `workflow/project.yaml` (`knowledge_index.enabled: false`), and `scripts/workflow.py`.
- **Phase 2 Future Feature Request (`FR-V2-CONVERGENCE` in `docs/migrations/rationalinsanity.md`):** Document a self-contained feature request for `RationalInsanity`'s dev agent (once active `LIVING_PLAN.md` PR slices stabilize) to map `VALIDATION: YES/NO` directly onto V2 `ReviewHandoff` JSON (`verdict: "pass" | "fail"`) and unify manifest slices with `TaskHandoff.scope.allowed_write_paths`.

### 11. Pointer Note: `Apps/MouthPiece` (Android)
- Currently has V1 `.cursor/agents/` (18 files) + `.cursor/skills/` (7 skills) + v1 telemetry under `docs/telemetry/` and `docs/specs/*/telemetry/`. Covered as a bonus pointer section in `docs/migrations/README.md` showing how `MouthPiece` can adopt `ANDROID_APP_WORKFLOW.md` (`project_type: android`) later using the exact same `workflow/project.yaml` + `scripts/workflow.py` pattern.
