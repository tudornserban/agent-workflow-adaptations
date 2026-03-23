# Agentic Workflow Adaptation: C++ PC / Cross-Platform Game Development

> **Document type:** Workflow architecture analysis  
> **Author:** Workflow Architect (adapted from equinox-trading multi-agent framework)  
> **Target:** Minimal-engine or no-engine C++ game development, with a clear upgrade path to Unreal 5  
> **Coverage:** Full production — game design, art, UI, code, infra, QA

---

## 0. Orientation

### 0.1 Global workflow flags (`GIT_ENABLED`)

Mutating Git operations across this workspace are gated by **`AgentWorkflowAdaptations/workflow-flags.yaml`** (`GIT_ENABLED`). When `false`, agents must skip or defer commits, pushes, merges, submodule updates, and similar actions and append a line to **`AgentWorkflowAdaptations/logs/git-deferred-actions.log`**. Full rules: **`AgentWorkflowAdaptations/docs/GIT_WORKFLOW_POLICY.md`**. Cursor applies **`.cursor/rules/git-workflow-flags.mdc`** workspace-wide.

The equinox-trading workflow is a **multi-agent software factory** centred on a Python state machine (orchestrator), a coordinator agent that delegates through it, and a set of specialist agents (Feature Planner, TDD Planner, Coding Agent, Review Agent, Data Agent, Documentation Agent, Infrastructure Agent). The state machine is:

```
SPEC_ACCEPTED → TEST_PLAN_READY → REVIEW_TESTS_PASSED → IMPLEMENTATION
  → REVIEW_CODE_PASSED → BUILD_PASSED → UNIT_TESTS_PASSED → BACKTEST_TESTS_PASSED
  → SIMULATED_LIVE_PASSED → FEATURE_READY
```

For game development the **code loop is structurally identical** and the same orchestrator / coordinator approach applies with minor renaming. The main additions are an upstream **creative production layer** (Game Design, Art Direction, Level Design) and new specialist agents in the implementation and QA layers.

---

## 1. Architecture Overview

### 1.1 Layer Map

```
┌────────────────────────────────────────────────────────────┐
│  CREATIVE LAYER                                            │
│  Game Design Agent  ·  Art Direction Agent  ·  UX/UI Agent │
└────────────────────────────┬───────────────────────────────┘
                             │ Approved creative artifacts (GDD, Art Brief, UI Spec)
┌────────────────────────────▼───────────────────────────────┐
│  PLANNING LAYER                                            │
│  Epic Planner  ·  Feature Planner  ·  Coordinator         │
└────────────────────────────┬───────────────────────────────┘
                             │ SPEC_ACCEPTED
┌────────────────────────────▼───────────────────────────────┐
│  IMPLEMENTATION LAYER                                      │
│  TDD Planner  ·  C++ Game Coding Agent  ·  Shader Agent   │
│  Asset Pipeline Agent  ·  Level Scripting Agent            │
└────────────────────────────┬───────────────────────────────┘
                             │ FEATURE_READY
┌────────────────────────────▼───────────────────────────────┐
│  QUALITY LAYER                                             │
│  Review Agent  ·  QA / Playtest Agent  ·  Perf Agent      │
└────────────────────────────┬───────────────────────────────┘
                             │
┌────────────────────────────▼───────────────────────────────┐
│  INFRA / PLATFORM LAYER                                    │
│  Infrastructure Agent  ·  Platform / Port Agent            │
└────────────────────────────────────────────────────────────┘
```

### 1.2 Correspondence Table

| equinox-trading agent | Game dev equivalent | Change required |
|-----------------------|---------------------|-----------------|
| Epic Planner | Epic Planner (Game) | Same pattern; epic → feature breakdown maps to milestone → mechanic breakdown |
| Feature Planner | Feature Planner (Game) | Same pattern; specs describe mechanics/systems, not financial algorithms |
| Coordinator Agent | Coordinator Agent | **No change** — state machine and delegation logic identical |
| C++ Coding Agent | C++ Game Coding Agent | Same language; different domain rules and namespace layout |
| TDD Planner | TDD Planner (Game) | Same structure; test categories change (unit, integration, gameplay sim) |
| Review Agent | Review Agent (Game) | Same pattern; review rules extended for rendering, ECS, allocation budgets |
| Data Agent | Asset / Test Data Agent | Provides test fixtures and synthetic gameplay data |
| Documentation Agent | Documentation Agent | Same pattern; target docs are GDD refs, architecture, API docs |
| Documentation Auditor | Documentation Auditor | Same pattern |
| Infrastructure Agent | Infrastructure Agent (Game) | Same CI/CD pattern; adds packaging, signing, depot build |
| User Clone Agent | User Clone Agent | Same; answers questions about game vision from design docs |
| Workflow Architect | Workflow Architect | **No change** — owns agent definitions, orchestrator, state machine |
| — | Game Design Agent | **New** |
| — | Art Direction Agent | **New** |
| — | UX / UI Design Agent | **New** |
| — | Shader / Graphics Agent | **New** |
| — | Level Design Agent | **New** |
| — | Audio Agent | **New** |
| — | QA / Playtest Agent | **New** |
| — | Platform / Port Agent | **New** |
| — | Performance Profiling Agent | **New** |

---

## 2. Agents That Transfer Directly

### 2.1 Coordinator Agent
**Status: Identical**

The coordinator runs `orchestrator/mvp_orchestrator.py --local --auto`. The state machine it drives is the same loop. The only change is renaming `BACKTEST_TESTS_PASSED` to `GAMEPLAY_TESTS_PASSED` and `SIMULATED_LIVE_PASSED` to `PLAYTEST_PASSED`. All retry counters, failure routing, escalation logic, and epic-run mode are unchanged.

### 2.2 Epic Planner
**Status: Same pattern, different domain knowledge**

Produces `docs/epics/<epic_id>/epic_understanding.md` and `feature_breakdown.md`. The discussion rules checklist is identical (scope, success criteria, feature boundary, dependency, risk). The domain vocabulary shifts: epics map to game milestones (e.g. "Combat System", "Inventory and Loot"), features map to mechanics or systems (e.g. "Melee Hit Detection", "Item Drop Tables").

Key skill required: `epic-planner-discussion-rules` (same skill, same format).

### 2.3 Feature Planner
**Status: Same pattern, different spec vocabulary**

Produces `specs/<feature_id>/feature_understanding.md`. The output format is identical (objective, modules affected, acceptance criteria, constraints). Domain additions:
- `systems_affected`: e.g. `game::ecs::components`, `game::physics`, `game::rendering::scene_graph`
- `performance_budget`: target frame cost (e.g. ≤ 0.2 ms on main thread at 60 fps)
- `platform_constraints`: PC minimum / recommended; Unreal migration notes

The Feature Planner discussion rules skill is reused; an additional `game-feature-discussion-rules` skill is added for game-specific discovery (player experience impact, designer sign-off, art dependency).

### 2.4 C++ Game Coding Agent
**Status: Same structure; coding rules adapted**

The micro-TDD cycle (STEP_PLAN → STEP_UNIT_TEST → STEP_IMPLEMENT → STEP_BUILD → STEP_UNIT_TEST_RUN → STEP_REVIEW → STEP_COMMIT) is **identical**. The checkpoint / metrics artefacts are the same. Debug workflow (build failures, test failures, review rejections) is the same.

Changes:
- **Coding guidelines**: Google C++ Style retained. PascalCase classes, camelCase functions, snake_case variables, trailing underscore private members — all the same. Domain naming extended for game concepts (`PlayerController`, `HealthComponent`, `PhysicsWorld`).
- **Namespace layout**: e.g. `game::core`, `game::ecs`, `game::rendering`, `game::physics`, `game::audio`, `game::ui`, `game::platform`.
- **Performance contracts**: frame budget instead of p99 latency. Hot paths: `update()`, `render()`, `physicsStep()`. No heap allocations inside the game loop; pool allocators instead.
- **Modification zones**: same namespace-distance rules. Core ECS and physics engine = high confirmation zone. Gameplay scripts and UI = low confirmation zone.
- **Skills to use**: `cpp-implementation`, `cpp-best-practices` (same skills; game domain addendum added), `game-build-and-runtime-errors` (new — game-specific gotchas: OpenGL/Vulkan context, platform linker issues, asset not found at runtime).

### 2.5 TDD Planner (Game)
**Status: Same structure; test categories adapted**

The TDD Planner produces `specs/<feature_id>/tdd_plan.md` and test stubs. Category system:
- **Category 1 (Existing)**: Tests that must stay green — regression guard.
- **Category 2 (New unit)**: Deterministic unit tests for systems logic (ECS components, physics math, AI state machines). Same Google Test framework.
- **Category 3 (Gameplay simulation)**: Replaces backtester tests. A simulation harness replays scripted game scenarios and asserts on outcomes (e.g. "player attacks enemy with sword: enemy HP reduces by expected value"). Analogous to backtester functional tests.
- **Category 4 (Playtest simulation)**: Scripted bot-driven sessions that exercise a full mechanic loop. Analogous to simulated live tests.

State machine states rename:
```
BACKTEST_TESTS_PASSED  →  GAMEPLAY_TESTS_PASSED
SIMULATED_LIVE_PASSED  →  PLAYTEST_PASSED
```

### 2.6 Review Agent (Game)
**Status: Same structure; review rules extended**

Review gates are identical in position and purpose (Gate 1: TDD plan and test code; Gate 2: implementation and coder unit tests). Additional review rules for game code:
- Allocation policy in hot paths (no `new`/`delete` in update loop)
- Frame budget adherence (check if measured or estimated cost exceeds spec)
- ECS discipline (no component-type dependency cycles)
- Shader compilation guard (does the PR include a shader that must be validated)
- Platform macro hygiene (`#ifdef PLATFORM_WIN32` etc.)

### 2.7 Documentation Agent
**Status: Same; target documents change**

Runs at DOCS_UPDATED. Promotes feature requests to `docs/GLOBAL_FEATURE_REQUESTS.md`. Updates:
- New C++ classes → `docs/architecture/SYSTEMS.md` (analogue of NAMESPACES.md)
- Gameplay behaviour changes → `docs/design/MECHANICS_REFERENCE.md`
- New assets → `docs/art/ASSET_CATALOG.md`
- Platform-specific notes → `docs/platform/PORTING_NOTES.md`

### 2.8 Documentation Auditor
**Status: Same**

Audit mode and document-from-implementation mode work identically. Target documents expand to cover design docs, art briefs, and level scripts in addition to code architecture docs.

### 2.9 Infrastructure Agent (Game)
**Status: Same pattern; build targets and packaging change**

**Workspace canonical prompt:** Cross-project repository, CI, deployment, git dependencies, new repos, and shared static sites (landing/collection pages) are defined in `AgentWorkflowAdaptations/agents/infra-agent.md`. Per-game production topology (VPS hostnames, nginx units, title-specific deploy scripts) may live in that title’s `.cursor/agents/infra-agent.md` or `docs/` when present; the adaptation-layer file is the shared pattern and the fallback for games without a project copy.

The Infrastructure Agent owns:
- CMake build system (same technology stack: C++17, CMake, clang-format)
- CI/CD pipelines (GitHub Actions or GitLab CI): build, unit tests, gameplay sim tests
- Platform packaging: Windows installer (NSIS/WiX), Steam depot, GOG build
- Asset compilation pipeline integration (texture compression, audio encode)
- Symbol server / crash dump upload

Skills reused: `gitlab-ci-patterns`, `cpp-best-practices`.  
New skill required: `game-build-pipeline` (asset baking steps, platform SDK integration, Steam Pipe upload).

### 2.10 User Clone Agent
**Status: Same**

Answers questions about game vision, design intent, and priorities from `docs/strategic/` — which now contains the Game Design Document, art direction manifesto, and target player persona docs.

### 2.11 Workflow Architect
**Status: Identical**

Owns `.cursor/agents/`, `.cursor/skills/`, and `orchestrator/`. Golden rule: coordinator and orchestrator always produce the same state machine. No change to this role.

---

## 3. New Agents: Creative Layer

### 3.1 Game Design Agent
**Scope: Upstream of the code loop. Produces creative artifacts consumed by Feature Planner.**

**Responsibilities:**
- Maintain the living Game Design Document (GDD) at `docs/design/GDD.md`
- Translate high-level creative intent (from the human / director) into mechanic specifications
- Produce mechanic specs consumed by the Feature Planner (`docs/design/specs/<mechanic_id>.md`)
- Maintain balance sheets, tuning tables, economy models
- Validate that implemented features match design intent (post-feature playtest review)
- Maintain the global design backlog and version it

**Artifacts produced:**
- `docs/design/GDD.md` — living document
- `docs/design/specs/<mechanic_id>.md` — per-mechanic spec (input to Feature Planner)
- `docs/design/balance/<table>.csv` — tuning tables
- `docs/design/DESIGN_CHANGELOG.md`

**Interaction with the code loop:** The Game Design Agent operates outside the MVP loop. A mechanic spec must be approved (design_accepted flag set) before a Feature Planner run can start. The coordinator checks for this flag, just as it checks for SPEC_ACCEPTED.

> **Further analysis needed:** Discussion rules for design sessions (equivalent of `feature-planner-discussion-rules` but for mechanic ideation). Tooling for balance simulation (standalone Python or in-loop). Integration with Unreal 5 Blueprint iteration — when the design agent should prototype in Blueprint vs. handing off to the C++ coding agent.

### 3.2 Art Direction Agent
**Scope: Produces art briefs and reviews asset quality.**

**Responsibilities:**
- Maintain the Art Style Guide at `docs/art/STYLE_GUIDE.md`
- Produce asset briefs for each feature (`docs/art/briefs/<asset_id>.md`): mesh budget, texture resolution, material requirements
- Review delivered assets against style guide (visual review pass, analogous to code review gate)
- Maintain the Asset Catalog at `docs/art/ASSET_CATALOG.md`
- Flag art debt (inconsistent styles, placeholder assets in ship builds)

**Artifacts produced:**
- `docs/art/STYLE_GUIDE.md`
- `docs/art/briefs/<asset_id>.md`
- `docs/art/ASSET_CATALOG.md`
- Art review reports (analogous to review_gate reports)

**Note:** The Art Direction Agent reviews deliverables from human artists or external tools (Blender, Substance Painter) — it does not generate art. It validates that delivered assets conform to spec and integrates them into the pipeline.

> **Further analysis needed:** How to automate asset validation (polygon count, texture size, naming convention) as a pre-commit hook or CI step. Integration with Perforce / Git LFS for large binary assets.

### 3.3 UX / UI Design Agent
**Scope: UI/UX specifications and design system.**

**Responsibilities:**
- Maintain the UI Design System at `docs/ui/DESIGN_SYSTEM.md` (fonts, palette, component library)
- Produce UI flow specs and wireframes for each UI feature
- Review implemented UI against wireframes and accessibility standards
- Maintain HUD layout specs, menu navigation trees

**Artifacts produced:**
- `docs/ui/DESIGN_SYSTEM.md`
- `docs/ui/flows/<screen_id>.md` — screen-level specs with component descriptions
- `docs/ui/HUD_SPEC.md`
- UI review reports

> **Further analysis needed:** Integration with Figma / Storybook-equivalent for games. Automated screenshot diffing against reference frames as a test step. The boundary between UX Agent work and the Level Scripting Agent (in-world UI vs. menu UI).

---

## 4. New Agents: Implementation Layer

### 4.1 Shader / Graphics Agent
**Scope: HLSL/GLSL/SPIR-V shaders, render pass definitions, graphics pipeline configuration.**

**Responsibilities:**
- Implement and iterate on shaders (Vulkan/OpenGL/DX12 target)
- Own the render graph definition
- Run shader unit tests (shader compilation checks, render pipeline validation)
- Produce frame capture baseline images for regression testing
- Follow the same micro-TDD cycle as the Coding Agent for graphics features

**Modification zone:** Core render graph = high confirmation. Individual material shaders = low confirmation.

> **Further analysis needed:** Shader hot-reload workflow during development. RenderDoc / PIX integration for GPU capture review. Migration path to Unreal 5 materials (HLSL → UE5 Material Graph).

### 4.2 Asset Pipeline Agent
**Scope: Asset ingestion, compilation, and validation.**

**Responsibilities:**
- Ingest raw art deliverables (FBX, PNG, WAV) and produce engine-ready formats
- Run asset compilation steps (texture compression: BC7/ASTC, mesh LOD generation, audio encoding: Ogg/Opus)
- Validate output against asset briefs (polygon count ≤ budget, texture dimensions, atlas packing)
- Update `docs/art/ASSET_CATALOG.md`
- Analogous to the Data Agent — does not write production code; manages the asset side of the pipeline

**Skills:** `asset-pipeline-patterns` (new skill — asset schemas, compression settings, validation steps; analogous to `test-data-preparation`).

> **Further analysis needed:** Asynchronous streaming vs. front-loaded baking tradeoff. Addressable asset system design. Hot-patching assets in a running game build.

### 4.3 Level Design Agent
**Scope: Level geometry, scripting, entity placement.**

**Responsibilities:**
- Produce level scripts and entity configuration files from level design briefs
- Write level-specific logic (trigger zones, spawn tables, scripted sequences) in the game's scripting layer
- Run level validation (geometry leak check, nav-mesh generation, performance budget)
- Interfaces with the C++ Game Coding Agent for new entity types needed per level

**Artifacts:** Level source files, entity spawn configs, trigger scripts.

> **Further analysis needed:** Editor workflow (custom editor, Tiled, or Unreal 5 World Partition). Version control strategy for large level files (Git LFS, Perforce). The boundary between Level Design Agent and Game Design Agent for narrative / pacing decisions.

### 4.4 Audio Agent
**Scope: Audio integration, sound event system, music transitions.**

**Responsibilities:**
- Integrate audio assets into the sound event system (FMOD / custom)
- Define audio buses, mix presets, and dynamic music transitions
- Write audio trigger logic connected to gameplay events
- Validate audio playback in automated tests (event fires, no missing assets)

> **Further analysis needed:** FMOD Studio vs. custom event system tradeoff. 3D spatial audio calibration. Procedural / adaptive music architecture.

---

## 5. New Agents: Quality Layer

### 5.1 QA / Playtest Agent
**Scope: Test plans for manual QA sessions and automated playtest harness.**

**Responsibilities:**
- Produce playtest test plans from the feature spec (what to test, success criteria, edge cases)
- Run the automated playtest harness (bot-driven sessions, analogous to simulated live tests)
- File structured bug reports at `docs/qa/bugs/<bug_id>.md`
- Maintain regression test suite of known failure scenarios

**State machine:** Feeds `PLAYTEST_PASSED` state (renamed from `SIMULATED_LIVE_PASSED`).

> **Further analysis needed:** Bot AI design for playtest automation. Integration with crash reporting (Sentry, Backtrace). Manual QA session structure when automated coverage is insufficient.

### 5.2 Performance Profiling Agent
**Scope: Frame profiling, CPU/GPU budget validation, memory audit.**

**Responsibilities:**
- Run frame timing captures after each feature integration
- Compare against baseline (analogous to backtester regression baseline)
- Flag violations of frame budget per spec (`performance_budget` field)
- Produce `docs/perf/PERF_REPORT_<date>.md`
- Identify hot paths and propose optimisations (with Coding Agent executing them)

**State machine:** Runs as a sub-step inside `GAMEPLAY_TESTS_PASSED` or as a separate post-integration step.

> **Further analysis needed:** Tracy / Superluminal / Optick integration. GPU profiling automation (PIX, RenderDoc headless). Defining baseline capture reproducibility on CI.

---

## 6. New Agents: Platform Layer

### 6.1 Platform / Port Agent
**Scope: Cross-platform abstraction, platform-specific code, packaging.**

**Responsibilities:**
- Maintain the platform abstraction layer (`game::platform`)
- Implement platform-specific input, window management, file I/O
- Manage CMake toolchain files for each target (Windows x64, Linux x64, macOS arm64)
- Coordinate with Infrastructure Agent for CI matrix builds
- Produce porting notes at `docs/platform/PORTING_NOTES.md`

> **Further analysis needed:** Minimum viable cross-platform abstraction before Unreal 5. SDL2 vs. native windowing. Controller / input abstraction for Steam Input.

---

## 7. State Machine (Game MVP Loop)

The state machine is structurally identical to equinox-trading with two renames:

```
SPEC_ACCEPTED
  → TEST_PLAN_READY
  → REVIEW_TESTS_PASSED
  → IMPLEMENTATION
  → REVIEW_CODE_PASSED
  → BUILD_PASSED
  → UNIT_TESTS_PASSED
  → GAMEPLAY_TESTS_PASSED        ← was BACKTEST_TESTS_PASSED
  → PLAYTEST_PASSED              ← was SIMULATED_LIVE_PASSED
  → FEATURE_READY
```

Rollback rules, retry counters, DEBUG state, and escalation logic are identical.

**Pre-loop gate (creative layer):** Before `SPEC_ACCEPTED`, the Feature Planner checks that a `mechanic_spec_accepted` flag is set on the relevant design document. This mirrors how the coordinator checks for a human-approved spec before starting the loop. The creative agents operate outside the automated loop; their artifacts are prerequisites.

---

## 8. Artifacts Map

| equinox-trading artifact | Game equivalent |
|--------------------------|----------------|
| `specs/<feature_id>/feature_understanding.md` | Same |
| `specs/<feature_id>/tdd_plan.md` | Same |
| `specs/<feature_id>/checkpoint.md` | Same |
| `specs/<feature_id>/coding_agent_metrics.json` | Same |
| `docs/GLOBAL_FEATURE_REQUESTS.md` | Same |
| `docs/architecture/NAMESPACES.md` | `docs/architecture/SYSTEMS.md` |
| `docs/data/TEST_DATA_CATALOG.md` | `docs/art/ASSET_CATALOG.md` + `docs/data/TEST_SCENARIOS_CATALOG.md` |
| `docs/testing/LESSONS_LEARNED.md` | Same (game-specific gotchas) |
| — | `docs/design/GDD.md` |
| — | `docs/design/specs/<mechanic_id>.md` |
| — | `docs/art/STYLE_GUIDE.md` |
| — | `docs/art/briefs/<asset_id>.md` |
| — | `docs/ui/DESIGN_SYSTEM.md` |
| — | `docs/platform/PORTING_NOTES.md` |
| — | `docs/perf/PERF_REPORT_<date>.md` |
| — | `docs/qa/bugs/<bug_id>.md` |

---

## 9. Skills Map

| equinox skill | Game equivalent | Status |
|---------------|-----------------|--------|
| `cpp-implementation` | `cpp-implementation` (game addendum) | Adapt |
| `cpp-best-practices` | `cpp-best-practices` (game addendum) | Adapt |
| `cpp-unit-tests` | `cpp-unit-tests` (game addendum) | Adapt |
| `cpp-debug` | `cpp-debug` + `game-build-and-runtime-errors` | Adapt + New |
| `test-data-preparation` | `test-scenario-preparation` | Adapt |
| `agentic-workflow-architecture` | Same | Identical |
| `multi-agent-patterns` | Same | Identical |
| `documentation-audit` | Same | Identical |
| `documentation-from-implementation` | Same | Identical |
| `autonomous-agent-patterns` | Same | Identical |
| `project-values` | `project-values` (game domain addendum) | Adapt |
| `gitlab-ci-patterns` | `gitlab-ci-patterns` + game build steps | Adapt |
| — | `game-feature-discussion-rules` | New |
| — | `game-build-pipeline` | New |
| — | `asset-pipeline-patterns` | New |
| — | `gameplay-simulation-testing` | New |
| — | `shader-and-graphics-patterns` | New |

---

## 10. Modification Zones (Game Equivalent)

Directly inherits the namespace-distance rule. Suggested zone definitions:

| Zone | Game equivalent | Confirmation |
|------|----------------|--------------|
| Protected | Third-party libs (`libs/`), generated shader bytecode | Never modify |
| High confirmation | Core ECS scheduler, physics integration, render graph, audio mixer | Always ask |
| Medium confirmation | Individual systems (`game::ai`, `game::inventory`), platform abstraction | Ask if unclear |
| Low confirmation | Gameplay scripts, UI screens, level scripts | Proceed with caution |
| Free | Test files, documentation, comments, asset manifests | Modify autonomously |

---

## 11. Unreal 5 Upgrade Path

The minimal-engine design should follow these principles to make a future Unreal 5 migration tractable:

1. **ECS / component model**: Use a component model similar to Unreal's `UActorComponent`. Classes named `*Component`, `*System`, `*Controller` have direct analogues.
2. **Namespace flattening**: Unreal does not use C++ namespaces heavily. The Platform Agent should document which namespace prefixes will need to be removed.
3. **Render graph**: Abstract behind `game::rendering::IRenderPipeline`. Replace with Unreal's render pipeline without touching game logic.
4. **Audio**: Abstract behind `game::audio::IAudioSystem`. Replace with MetaSounds without changing gameplay event triggers.
5. **Asset pipeline**: Distinguish between "content" (replaceable by Unreal Content Browser) and "code" (stays in C++). Keep asset catalog schema compatible.
6. **Agents**: The Game Design Agent, Art Direction Agent, and UX Agent are engine-agnostic. The Shader Agent and Platform Agent will need Unreal-specific skill addenda. The C++ Game Coding Agent gains a new skill: `unreal-cpp-implementation`.

> A Workflow Architect sprint should be scheduled at migration time to create an `unreal-workflow` branch of agent definitions and skills.

---

## 12. Open Questions (for Further Analysis)

1. **Multiplayer / networking layer**: No multiplayer agent defined. High-confirmation zone; needs its own planner and testing harness (simulated network conditions).
2. **Procedural generation**: Requires a data-driven spec format for proc-gen systems. The Data Agent / Asset Pipeline Agent boundary needs clarification.
3. **Localisation**: Text export, translation memory, font atlas management — a Localisation Agent would be needed for a shipped game.
4. **Analytics / telemetry in production**: Post-launch data collection, crash aggregation, player behaviour funnels — analogous to the Live Evaluator in equinox-trading.
5. **Player-facing modding API**: Exposes internals — requires a review gate that checks mod API stability, analogous to the public API review rule.
6. **Console ports (PS5 / Xbox)**: Requires platform-specific SDK agents under NDA. Not covered here.
