# Migration Plan: `GameSeeds/RationalInsanity` (*Rational Insanity*)

## 1. Current State Snapshot
- **Location:** `Separate/GameSeeds/RationalInsanity`
- **Remotes:** Working repo on GitHub (`tudornserban/rationalinsanity`, `.github/workflows/fast.yml`) + sync MR to GitLab (`gamedev4680743/behaviour-machine-games/rational-insanity`).
- **Current setup:** Custom GitHub PR builder/validator loop in `AGENTS.md` + `.cursor/rules/rational-insanity-agentic.mdc` (`docs/plans/LIVING_PLAN.md`, manifest-scoped PRs, pinned-SHA `VALIDATION: YES` squash automerge, public `tudornserban/coreengine` pinned via `external/coreengine.lock.json`) **PLUS** 22 legacy V1 `.cursor/agents/` (15 files) & `.cursor/skills/` (7 skills).
- **Stack:** `cpp17`, `coreengine`, `cmake`, `ctest`.
- **Critical repo constraint:** `AGENTS.md` explicitly bans recreating `docs/epics/`, `docs/strategic/`, `docs/specs/`, `docs/adr/`, `docs/architecture/SYSTEMS.md`, `src/main.cpp`, `src/Renderer.cpp`, and `client/`.

## 2. Phase 1 (Now — Adapt & Coexist): Ready-to-Copy `workflow/project.yaml`

```yaml
schema_version: 2
project_id: rationalinsanity
project_name: "Rational Insanity"
project_type: game
maturity_tier: T2
stack: ["cpp17", "coreengine", "cmake", "ctest"]
specs_dir: "docs/plans"

protected_write_prefixes:
  - "external/CoreEngine"
  - "external/coreengine.lock.json"
  - ".env"
  - ".env.local"

review_invariants:
  - "core_header_hygiene"
  - "determinism_preserved"
  - "scope_respected"
  - "tests_cover_acceptance_criteria"

creative_gates: []

high_confirmation_paths:
  - "src/BattlefieldMap.h"
  - "src/BattlefieldMap.cpp"
  - "src/behaviors/AggroBehavior.h"
  - "src/behaviors/AggroBehavior.cpp"
  - "src/behaviors/MarchBehavior.h"
  - "src/behaviors/MarchBehavior.cpp"
  - "src/behaviors/ScavengeBehavior.h"
  - "src/behaviors/ScavengeBehavior.cpp"
  - "CMakeLists.txt"

verification_commands:
  module_deps: "./scripts/check-module-deps.sh"
  build: "cmake --build build --parallel"
  unit_tests: "ctest --test-dir build --output-on-failure"

module_workflow:
  enabled: true
  single_module_default: true
  dependency_checker: "./scripts/check-module-deps.sh"

git:
  host: github
  remote: origin
  target_branch: main
  mr_mode: gh_cli
  require_feature_branch: true
  chain_branch_allowed: true

knowledge_index:
  enabled: false

preference_memory:
  enabled: true
  mcp_server: "memory"
  auto_resolve_confidence_threshold: 0.85
  escalate_domains: ["security", "breaking_api", "destructive_git"]

asset_profile:
  manifest_path: "docs/art/asset-manifest.yaml"
  art_bible_path: null
  universe_canon_ref: "rational-insanity"
  engine: "cpp17"
  preferred_formats:
    image: "png"
    audio: "ogg"
  style_pillars:
    - "Rational Insanity shared-universe silhouette canon"
    - "high-contrast tactical clarity"
  allowed_licenses: ["CC0", "MIT", "OFL", "CC-BY-4.0", "Royalty-Free Commercial"]
  disallowed_licenses: ["CC-BY-NC", "CC-BY-SA", "Engine-Locked-Other"]
  budget_posture: "zero_cost_first"
  custom_asset_classes: ["unit_sprites", "battlefield_sfx"]
```

## 3. `AGENTS.md` Updates (Phase 1)
- **Keep intact:** `docs/plans/LIVING_PLAN.md`, the manifest-scoped PR workflow, the pinned-SHA `VALIDATION: YES` squash automerge contract, and the explicit ban on recreating `docs/strategic/`, `docs/specs/`, `docs/adr/`, `docs/epics/`.
- **Add:** Reference to `workflow/project.yaml` (`knowledge_index.enabled: false`), `scripts/workflow.py` (`check-project`, `validate`, `git-mr`), and the `## Direct Asset Planning Access (asset-planner)` block from `workflow/templates/AGENTS.game.md` (uses `docs/art/asset-manifest.yaml`, which does not violate the ban on legacy strategic/epic dirs).
- **Add Tudor's verbatim `memory` MCP rule block:**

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

## 4. Delete vs. Keep (Phase 1)
- **Delete:** `.cursor/agents/` (15 files) and `.cursor/skills/` (7 skills).
- **Keep:** `docs/plans/LIVING_PLAN.md`, `external/coreengine.lock.json`, `./scripts/check-module-deps.sh`, `.github/workflows/fast.yml`, `.cursor/rules/rational-insanity-agentic.mdc` (or fold into `AGENTS.md`).
- **Add:** `workflow/project.yaml`, `scripts/workflow.py`, `docs/art/asset-manifest.yaml` (copied from `workflow/templates/asset-manifest.yaml`).

## 5. Canonical GitHub Repo & Standalone CI Wiring
Matches `RationalInsanity`'s existing lockfile style (`external/coreengine.lock.json`): add `workflow/workflow.lock.json` pointing to `https://github.com/tudornserban/agent-workflow-adaptations.git` + commit SHA and invoke `python3 scripts/workflow.py --bootstrap check-project` in GitHub Actions (or add as a submodule under `external/AgentWorkflowAdaptations`).

## 6. Post-Migration Verification (Phase 1)
```bash
python3 scripts/workflow.py check-project
python3 scripts/workflow.py kb-index   # Must exit 0 with {"skipped": true} and NOT create docs/strategic/
python3 scripts/workflow.py state dry-run
./scripts/check-module-deps.sh
```

---

## 7. Phase 2 — Ready-to-File Feature Request (`FR-V2-CONVERGENCE`)

> **To:** `RationalInsanity` Dev Agent  
> **ID:** `FR-V2-CONVERGENCE`  
> **Trigger:** Execute once the active `docs/plans/LIVING_PLAN.md` PR slices stabilize.

### Objective
Evaluate and reconcile the remaining discrepancy between `RationalInsanity`'s custom GitHub PR builder/validator loop (`LIVING_PLAN.md` + `VALIDATION: YES` comment gate) and the portfolio-wide V2 6+2 FSM + `ReviewHandoff` contract in `AgentWorkflowAdaptations`.

### Proposed Convergence Mapping
1. **Manifest Slices → `TaskHandoff`:** Emit a schema-valid V2 `TaskHandoff` (setting `module_id` and `scope.allowed_write_paths` from the active `LIVING_PLAN.md` slice) so `validate_handoff.py` enforces `protected_write_prefixes` and `high_confirmation_paths` automatically in CI.
2. **Pinned-SHA `VALIDATION: YES/NO` → `ReviewHandoff`:** Have the validator emit a V2 `ReviewHandoff` JSON (`verdict: "pass" | "fail"`, `invariants` covering `core_header_hygiene`, `determinism_preserved`, `scope_respected`, `tests_cover_acceptance_criteria`) alongside or embedded in the PR review comment, so automerge gates on validated V2 `ReviewHandoff` output rather than a free-text regex alone.
3. **Truthful Telemetry:** Emit `AgentRunTelemetry` v2 JSON per PR slice so `AgentWorkflowAdaptations/workflow/tools/evaluate_runs.py --workspace-root` includes `RationalInsanity` in portfolio routing reviews.
4. **Preserve Non-Negotiables:** Keep `knowledge_index.enabled: false` and the ban on recreating legacy `docs/strategic/`, `docs/specs/`, `docs/adr/`, and `docs/epics/`.
