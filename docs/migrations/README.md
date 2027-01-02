# Consumer Repository Migration Plans (`docs/migrations/`)

Master rollout tracker for adopting the unified V2 workflow engine — including GitHub as canonical single source of truth (`host: github`, `mr_mode: gh_cli`) and the upstream `asset-planner` / `asset_profile` / `docs/art/asset-manifest.yaml` workflow — across `CoreEngine` and all 9 `GameSeeds` repositories (plus a bonus Android pointer for `Apps/MouthPiece`).

## Canonical GitHub Repo & Bootstrap Wiring

GitHub (`https://github.com/tudornserban/agent-workflow-adaptations.git`) is the canonical single source of truth for `AgentWorkflowAdaptations` (with GitLab kept as an optional mirror). All standalone clones and CI runners resolve it via:
- **Submodule option:** `git submodule add https://github.com/tudornserban/agent-workflow-adaptations.git external/AgentWorkflowAdaptations`
- **Lockfile bootstrap option:** Copy `workflow/templates/workflow_run.py` to `scripts/workflow.py`, add `workflow/workflow.lock.json` pointing to `https://github.com/tudornserban/agent-workflow-adaptations.git`, and run `python3 scripts/workflow.py --bootstrap check-project`.
- **Umbrella `Separate/` workspace:** Works automatically with zero extra setup via `../../AgentWorkflowAdaptations` (games) or `../AgentWorkflowAdaptations` (`CoreEngine`).

## Workflow-Only Schema Notes (Not Per-Game Rollouts)

| Note | Purpose |
|------|---------|
| [`asset-manifest-v1-rotoscope.md`](asset-manifest-v1-rotoscope.md) | Optional `rotoscope` block on asset manifest entries (`schema_version` stays 1). |

## Recommended Rollout Order

| Order | Repository | Current Gen | Migration Mode | Guide |
|-------|------------|-------------|----------------|-------|
| 1 | `CoreEngine` | Custom module-by-module | Add V2 `library` + `module_workflow` | [`coreengine.md`](coreengine.md) |
| 2 | `GameSeeds/RiotJam` | Clean V2 originator | De-duplicate `workflow/`, keep `sync/` | [`riotjam.md`](riotjam.md) |
| 3 | `GameSeeds/ChooseYourDestiny` | Clean V2 fork | De-duplicate `workflow/`, keep UE5 RTTI rules | [`chooseyourdestiny.md`](chooseyourdestiny.md) |
| 4 | `GameSeeds/misspellcasters` | Clean V2 fork | De-duplicate `workflow/`, keep FFI rules | [`misspellcasters.md`](misspellcasters.md) |
| 5 | `GameSeeds/DynamicGO` | Hybrid V2 + V1 `.cursor/` | De-duplicate `workflow/` + scrap legacy `.cursor/` | [`dynamicgo.md`](dynamicgo.md) |
| 6 | `GameSeeds/ZodiacWars` | Hybrid V2 + V1 `.cursor/` | De-duplicate `workflow/` + scrap legacy `.cursor/` | [`zodiacwars.md`](zodiacwars.md) |
| 7 | `GameSeeds/AscendantExpanse` | Legacy V1 Cursor-only | Fresh V2 adoption + scrap `.cursor/` | [`ascendantexpanse.md`](ascendantexpanse.md) |
| 8 | `GameSeeds/SwordDistrict` | Legacy V1 + `mvp_orchestrator.py` | Fresh V2 adoption + scrap V1 orchestrator & `.cursor/` | [`sworddistrict.md`](sworddistrict.md) |
| 9 | `GameSeeds/VenusWars` | Legacy V1 + `mvp_orchestrator.py` | Fresh V2 adoption + scrap V1 orchestrator & `.cursor/` | [`venuswars.md`](venuswars.md) |
| 10 | `GameSeeds/RationalInsanity` | Custom GitHub PR loop + V1 `.cursor/` | **Phase 1:** Adapt & Coexist (`knowledge_index.enabled: false`); **Phase 2:** `FR-V2-CONVERGENCE` | [`rationalinsanity.md`](rationalinsanity.md) |

## Bonus Pointer: `Apps/MouthPiece` (Android)

`Apps/MouthPiece` currently carries V1 `.cursor/agents/` (18 files), `.cursor/skills/` (7 skills), and v1 telemetry under `docs/telemetry/` and `docs/specs/*/telemetry/`. When ready to migrate:
1. Copy `workflow/templates/project.android.yaml` → `workflow/project.yaml` (`project_id: mouthpiece`, `project_name: "MouthPiece"`, `project_type: android`).
2. Copy `workflow/templates/AGENTS.android.md` → `AGENTS.md` and `workflow/templates/workflow_run.py` → `scripts/workflow.py`.
3. Follow [`ANDROID_APP_WORKFLOW.md`](../../ANDROID_APP_WORKFLOW.md), delete `.cursor/agents/` and `.cursor/skills/`, and verify with `python3 scripts/workflow.py check-project` and `./gradlew testDebugUnitTest lintDebug`.
