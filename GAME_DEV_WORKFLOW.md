# Game & CoreEngine Development Workflow (V2)

Canonical V2 engineering playbook for **GameSeeds** games (`project_type: game`) and **CoreEngine** (`project_type: library`), powered by [`workflow/`](workflow/README.md).

## 1. Engineering 6+2 FSM, lifecycle M0–M5, and 15 roles

**Engineering features** use the 6+2 state machine (`workflow/orchestrator/state_machine.py`). **Game lifecycle** (`M0_CONCEPT` … `M5_LIVE_OPS`) is a separate FSM in `workflow/lifecycle/state.json` — see [`docs/COMPLETE_GAME_DEV_WORKFLOW_SPEC.md`](docs/COMPLETE_GAME_DEV_WORKFLOW_SPEC.md). **Player feedback** is centralized by `playtest-lead` via `workflow/cli.py feedback {status|ingest|digest}` and `workflow/feedback/ledger.jsonl`.

All engineering features flow through one deterministic state machine:

```text
PREFLIGHT -> SPEC_READY -> IMPLEMENTING -> VERIFYING -> REVIEWING -> FEATURE_READY
                                ▲              │            │
                                └── DEBUGGING ◄┘            │ (fail / conditional)
                                └───────────────────────────┘
                                               └──► ESCALATED (retries exhausted)
```

| Layer | Roles | Purpose |
|-------|-------|---------|
| **Upstream (outside loop)** | `designer`, `asset-planner`, `creative-producer` | GDD/mechanic specs & L0–L3 KB (`designer`); game-wide M0–M4 `docs/art/asset-manifest.yaml`, scouting, gap audits & bundle vetting (`asset-planner`, optional `asset_manifest_ready` gate); hands-on 2D/3D/audio/cutscene production (`creative-producer`); unlock `creative_gates`. |
| **Engineering loop** | `coordinator`, `planner`, `implementer`, `reviewer` | Scoped `TaskHandoff` → micro-TDD → verification → isolated `ReviewHandoff`. |
| **Platform & Meta** | `infra`, `workflow-architect` | CMake/UBT/Godot/CI/submodules, `workflow/project.yaml` alignment. |
| **Global portfolio** | `director-proxy`, `art-director`, `loremaster`, `game-marketing`, `game-critic` | Cross-project coordination, canon, marketing briefs (human-approved outbound), adversarial critique. |
| **Local QA** | `playtest-lead` | Feedback adapters + ledger + `FeedbackDigestHandoff`. |

External operators consume `bot-manifest.json` (`python3 workflow/cli.py bot-manifest`) for role prompt and schema hashes.

**Lightweight-task rule:** Single-file doc, typo, or non-protected config edits outside `high_confirmation_paths` bypass full FSM ceremony while still running relevant checks and honoring `GIT_ENABLED`.

## 2. Portfolio Stack Patterns

### A. C++17 + `CoreEngine` Headless Simulation
- Keep `src/core/` and `src/interfaces/` pure C++17 + `CoreEngine` with zero rendering, audio, GUI, or OS headers.
- All randomness flows through `CoreEngine::DeterministicRNG`; gameplay tuning lives in `data/*.json`.
- Protect read-only `CoreEngine` checkouts (`external/coreengine`, `build/_deps`) via `protected_write_prefixes`.

### B. Godot 4.x (Full Root Project or Pattern B Client)
- **Pattern B Client (`DynamicGO`, `ZodiacWars`, `misspellcasters`):** Godot `client/` consumes snapshots/commands from headless C++ simulation via wire protocol or flat C FFI; never duplicate gameplay rules in GDScript.
- **Root Godot + C++ Core (`SwordDistrict`):** `project.godot` at root with `src_cpp/core/` behind `src_cpp/ffi/sd_c_api.h`; verify both `ctest` and headless Godot GUT tests.

### C. Unreal Engine 5.8+ Dual-Module RTTI Boundary (`ChooseYourDestiny`)
- Pure simulation module (`bUseRTTI = true`, C++17 + `CoreEngineCore`) exposes only pImpl value structs via `*_API` headers; UE gameplay module (`bUseRTTI = false`) never leaks `UObject`/`AActor`/Slate into sim.
- Guard `CoreEngine` includes with `#pragma push_macro("PI"/"HALF_PI"/"TWO_PI"/"check")`.

### D. Raylib & Web/TypeScript Clients (`DynamicGO`, `AscendantExpanse`)
- Enforce headless compilation (`-D..._BUILD_RAYLIB_CLIENT=OFF`) and automated serializer↔client wire parity (`contract-check.py`) via custom `review_invariants`.

### E. `CoreEngine` Library Mode (`project_type: library`)
- Enable `module_workflow: { enabled: true, single_module_default: true, registry_path: "docs/agentic/modules/registry.json", interfaces_changelog: "core/interfaces/CHANGELOG.md", dependency_checker: "./scripts/check-module-deps.sh" }`.
- Initialize tasks with `--module <module_id>` (or `--cross-cutting` when approved).
- Reviewer verifies `module_scope_respected`, `interface_semver_and_changelog`, `no_forbidden_cross_module_includes`, `determinism_preserved`, and `tests_cover_acceptance_criteria`.

## 3. Handoffs, Honesty & Personal Memory

- Validate all `TaskHandoff`, `ResultHandoff`, `ReviewHandoff`, `PlaytestVerdictHandoff`, and `AgentRunTelemetry` JSON via `python3 scripts/workflow.py validate <file.json>`.
- **Automated AI Playtesting (`playtest:`):**
  - *Aspect 1 (`playtest verify`):* Runs deterministic invariant, rollback fuzzing, and bot sweeps inside `VERIFYING` (failure routes to `DEBUGGING` and blocks `REVIEWING`).
  - *Aspect 2 (`playtest critique --milestone <name> --tier <local|budget|balanced|frontier>`):* Compresses Aspect 1 telemetry into a token-capped Episode Digest (`<= 5,000` tokens) and evaluates contrasting personas from `workflow/playtest/personas/base_archetypes.yaml`. Strictly non-blocking advisory output (`PlaytestVerdictHandoff`) used at milestones or upstream `designer` gates.
- **No fabrication:** Omit unmeasured token/cost/model fields in telemetry; never self-approve reviews; report unrun checks honestly.
- **Personal memory (`memory` MCP):** Consult `memory_core` at session start and `memory_search` / `taste_rank` before preference-dependent choices; auto-resolve when confidence `>= 0.85` outside `escalate_domains` and cite `MEM-*` IDs in `ResultHandoff.preference_citations`.
- **Git delivery:** Never commit or push directly to `main`; use `python3 scripts/workflow.py git-mr check` and `push-mr` (respecting `GIT_ENABLED`).
