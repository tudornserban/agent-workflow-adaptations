# Migration Plan: `GameSeeds/ChooseYourDestiny`

## 1. Current State Snapshot
- **Location:** `Separate/GameSeeds/ChooseYourDestiny`
- **Remotes:** GitHub (`.github/`) + `.gitmodules` (`external/CoreEngine`), macOS arm64 & Windows Win64.
- **Current setup:** V2 fork (`AGENTS.md` + 24 files in `workflow/`). Zero `.cursor/` legacy files.
- **Stack:** `cpp17`, `ue5.8`, `coreengine`.

## 2. Ready-to-Copy `workflow/project.yaml`

```yaml
schema_version: 2
project_id: chooseyourdestiny
project_name: "ChooseYourDestiny"
project_type: game
maturity_tier: T2
stack: ["cpp17", "ue5.8", "coreengine"]
specs_dir: "specs"

protected_write_prefixes:
  - "external/CoreEngine"
  - "Plugins/CoreEngineUE5"
  - ".env"
  - ".env.local"

review_invariants:
  - "core_header_hygiene"
  - "determinism_preserved"
  - "scope_respected"
  - "tests_cover_acceptance_criteria"

creative_gates:
  - "mechanic_spec_accepted"
  - "anim_brief_accepted"

high_confirmation_paths:
  - "Source/ChooseYourDestinySim/Public/CydSimTypes.h"
  - "ChooseYourDestiny.uproject"
  - "Source/ChooseYourDestiny.Build.cs"
  - "Source/ChooseYourDestinySim/ChooseYourDestinySim.Build.cs"
  - "scripts/setup_coreengine.py"

verification_commands:
  script_tests: "python3 -m unittest discover -s scripts/tests -v"
  coreengine_check: "python3 scripts/setup_coreengine.py --check"
  ue_build_and_tests: "./scripts/build_ue.sh --run-tests"

git:
  host: github
  remote: origin
  target_branch: main
  mr_mode: gh_cli
  require_feature_branch: true
  chain_branch_allowed: true

knowledge_index:
  enabled: true
  output_path: "docs/strategic/_index/manifest.json"

preference_memory:
  enabled: true
  mcp_server: "memory"
  auto_resolve_confidence_threshold: 0.85
  escalate_domains: ["security", "breaking_api", "destructive_git"]

asset_profile:
  manifest_path: "docs/art/asset-manifest.yaml"
  art_bible_path: null
  universe_canon_ref: null
  engine: "ue5.8"
  preferred_formats:
    image: "png"
    model_3d: "fbx"
    audio: "wav"
    video: "mp4"
  style_pillars:
    - "high-contrast silhouette readability"
    - "clean UE5 skeletal retargeting compatibility"
  allowed_licenses: ["CC0", "MIT", "OFL", "CC-BY-4.0", "Royalty-Free Commercial", "Fab-UE-Standard"]
  disallowed_licenses: ["CC-BY-NC", "CC-BY-SA"]
  budget_posture: "indie_lean"
  custom_asset_classes: ["character_rigs", "combat_animations"]
```

## 3. `AGENTS.md` Updates
- Preserve all golden rules: strict dual-module RTTI boundary (`Source/ChooseYourDestinySim/` has `bUseRTTI = true`, pure C++17 + `CoreEngineCore`, zero `UCLASS`/`UObject`/`AActor`/Slate/UMG/OS headers; `Source/ChooseYourDestiny/` has `bUseRTTI = false`, consumes sim only via `CHOOSEYOURDESTINYSIM_API` pImpl value structs in `CydSimTypes.h`); guard `CoreEngine` headers with `#pragma push_macro("PI"/"HALF_PI"/"TWO_PI"/"check")`; `DeterministicRNG` only; data in `data/*.json` and `data/maps/*.json`.
- Point workflow commands at `python3 scripts/workflow.py ...`.
- Include the `## Direct Asset Planning Access (asset-planner)` block from `workflow/templates/AGENTS.game.md` so `asset-planner` can be summoned directly in chat for `M0`–`M4` gap audits and pack vetting.
- Embed Tudor's verbatim `memory` MCP rule block:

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

## 4. Delete vs. Keep
- **Delete:** `workflow/{orchestrator,tools,schemas,policies,agents,tests,workflow-flags.yaml,README.md}`.
- **Keep:** `workflow/logs/`, `scripts/setup_coreengine.py`, `scripts/tests/`, `scripts/build_ue.{sh,bat}`, `specs/`.
- **Add:** `workflow/project.yaml`, `scripts/workflow.py`, `docs/art/asset-manifest.yaml` (copied from `workflow/templates/asset-manifest.yaml`).

## 5. Canonical GitHub Repo & Standalone CI Wiring
```bash
git submodule add https://github.com/tudornserban/agent-workflow-adaptations.git external/AgentWorkflowAdaptations
```

## 6. Post-Migration Verification
```bash
python3 scripts/workflow.py check-project
python3 scripts/workflow.py state dry-run
python3 -m unittest discover -s scripts/tests -v
python3 scripts/setup_coreengine.py --check
```
