# Migration Plan: `GameSeeds/SwordDistrict` (*The Sword District*)

## 1. Current State Snapshot
- **Location:** `Separate/GameSeeds/SwordDistrict`
- **Remotes:** Canonical target GitHub (with legacy GitLab `gamedev4680743/behaviour-machine-games/sword-district` as optional mirror).
- **Current setup:** Legacy V1 Cursor + V1 orchestrator — no `AGENTS.md`, no `workflow/`. Contains 22 `.cursor/agents/*.md`, 3 `.cursor/rules/sworddistrict-*.mdc`, 1 `.cursor/skills/sworddistrict-naming-conventions/`, `docs/agents/{AGENT_CONFIGURATION.md, AGENT_RULES_AND_SKILLS.md}`, and `orchestrator/{mvp_orchestrator.py, README.md}`.
- **Stack:** `godot4`, `gdscript`, `cpp17`, `coreengine` (`project.godot` at repo root + `src_cpp/` & `tests_cpp/` with flat C FFI `src_cpp/ffi/sd_c_api.h` + GUT tests in `tests/`).

## 2. Ready-to-Copy `workflow/project.yaml`

```yaml
schema_version: 2
project_id: sworddistrict
project_name: "The Sword District"
project_type: game
maturity_tier: T2
stack: ["godot4", "gdscript", "cpp17", "coreengine"]
specs_dir: "specs"

protected_write_prefixes:
  - "build_cpp/_deps"
  - "addons/gut"
  - ".env"
  - ".env.local"

review_invariants:
  - "core_header_hygiene"
  - "determinism_preserved"
  - "scope_respected"
  - "tests_cover_acceptance_criteria"

creative_gates:
  - "mechanic_spec_accepted"
  - "visual_assets_ready"
  - "audio_assets_ready"

high_confirmation_paths:
  - "src_cpp/ffi/sd_c_api.h"
  - "src_cpp/core/"
  - "cmake/CoreEngineDependency.cmake"
  - "project.godot"

verification_commands:
  cpp_build_and_tests: "cmake -S . -B build_cpp && cmake --build build_cpp --parallel && ctest --test-dir build_cpp --output-on-failure"
  godot_gut: "godot --headless --path . -s addons/gut/gut_cmdln.gd -gdir=res://tests/ -gprefix=test_ -gsuffix=.gd -gexit"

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
  engine: "godot4"
  preferred_formats:
    image: "png"
    audio: "ogg"
    video: "ogv"
  style_pillars:
    - "noir hand-painted contrast and crisp martial silhouettes"
    - "dual-coded stance and combat readability"
  allowed_licenses: ["CC0", "MIT", "OFL", "CC-BY-4.0", "Royalty-Free Commercial"]
  disallowed_licenses: ["CC-BY-NC", "CC-BY-SA", "Engine-Locked-Other"]
  budget_posture: "indie_lean"
  custom_asset_classes: ["duelist_sprites", "stance_icons", "blade_sfx"]
```

## 3. New Root `AGENTS.md` Structure
- Start from `AgentWorkflowAdaptations/workflow/templates/AGENTS.game.md` (which already includes the `## Direct Asset Planning Access (asset-planner)` block for `M0`–`M4` gap audits and pack vetting).
- Fold rules from `.cursor/rules/sworddistrict-design-specs.mdc` and `sworddistrict-godot-implementation.mdc`: pure C++ core in `src_cpp/core/` (note: watched upstream by `RiotJam`!) behind `src_cpp/ffi/sd_c_api.h`; Godot 4.4 GDScript conventions & `GL Compatibility` renderer (`project.godot` at root); `.tres` combat/form data in `data/`, `COMPENDIUM_OF_FORMS.md`, `GAME_DESIGN.md`, `WORLDBUILDING.md`; noir hand-painted art direction.
- Include Tudor's verbatim `memory` MCP rule block:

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
- **Delete:** `orchestrator/mvp_orchestrator.py`, `orchestrator/README.md`, `docs/agents/`, `.cursor/agents/` (22 files), `.cursor/skills/`, `.cursor/rules/sworddistrict-agent-hub.mdc` (and retire the other two `.mdc` rules after folding into `AGENTS.md`).
- **Keep:** `COMPENDIUM_OF_FORMS.md`, `GAME_DESIGN.md`, `WORLDBUILDING.md`, `data/`, `src_cpp/`, `tests_cpp/`, `tests/`.
- **Add:** `AGENTS.md`, `workflow/project.yaml`, `scripts/workflow.py`, `docs/art/asset-manifest.yaml` (copied from `workflow/templates/asset-manifest.yaml`).

## 5. Canonical GitHub Repo & Standalone CI Wiring
```bash
git submodule add https://github.com/tudornserban/agent-workflow-adaptations.git external/AgentWorkflowAdaptations
```

## 6. Post-Migration Verification
```bash
python3 scripts/workflow.py check-project
python3 scripts/workflow.py state dry-run
cmake -S . -B build_cpp && cmake --build build_cpp --parallel && ctest --test-dir build_cpp --output-on-failure
```
