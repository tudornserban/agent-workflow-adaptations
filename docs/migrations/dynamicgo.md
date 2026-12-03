# Migration Plan: `GameSeeds/DynamicGO` (*Dynamic GO*)

## 1. Current State Snapshot
- **Location:** `Separate/GameSeeds/DynamicGO`
- **Remotes:** Canonical target GitHub (with legacy GitLab `gamedev4680743/behaviour-machine-games/dynamic-go` as optional mirror).
- **Current setup:** Hybrid — full V2 (`AGENTS.md` + 26 files in `workflow/` including `workflow/tools/git_mr.py` + `.agent/rules/`) **PLUS** 26 leftover legacy V1 `.cursor/agents/*.md` (19 files), `.cursor/skills/*` (7 skills), and `docs/agents/{AGENTIC_WORKFLOWS.md, AGENTIC_WORKFLOW_REQUESTS.md, agentic-profile.yaml}`.
- **Stack:** `cpp17`, `coreengine`, `raylib`, `web-ts`, `godot4`.

## 2. Ready-to-Copy `workflow/project.yaml`

```yaml
schema_version: 2
project_id: dynamicgo
project_name: "Dynamic GO"
project_type: game
maturity_tier: T2
stack: ["cpp17", "coreengine", "raylib", "web-ts", "godot4"]
specs_dir: "specs"

protected_write_prefixes:
  - "third_party"
  - ".env"
  - ".env.local"
  - "game"
  - "game.pub"

review_invariants:
  - "headless_core_hygiene"
  - "contract_parity_preserved"
  - "determinism_preserved"
  - "scope_respected"
  - "tests_cover_acceptance_criteria"

creative_gates:
  - "mechanic_spec_accepted"
  - "visual_assets_ready"
  - "audio_assets_ready"

high_confirmation_paths:
  - "src/server/GameStateSerializer.cpp"
  - "client/src/types.ts"
  - "CMakeLists.txt"
  - "src/GameEngine.h"
  - "src/GameEngine.cpp"

verification_commands:
  contract_check: "python3 tools/contract-check.py"
  build: "cmake --build build --parallel"
  unit_tests: "ctest --test-dir build --output-on-failure"
  web_client_build: "cd client && npm run build"
  ci_full: "bash tools/run-ci.sh"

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
  style_pillars:
    - "crisp geometric board and stone readability"
    - "Godot SubViewport deterministic visual export"
  allowed_licenses: ["CC0", "MIT", "OFL", "CC-BY-4.0", "Royalty-Free Commercial"]
  disallowed_licenses: ["CC-BY-NC", "CC-BY-SA", "Engine-Locked-Other"]
  budget_posture: "zero_cost_first"
  custom_asset_classes: ["board_themes", "stone_sets", "ui_sfx"]
```

## 3. `AGENTS.md` Updates
- Preserve all golden rules: headless simulation hygiene (`-DDYNAMICGO_BUILD_RAYLIB_CLIENT=OFF`, zero `raylib.h` in `src/`, `src/ai/`, `src/server/`); `GameStateSerializer.cpp` ↔ `client/src/types.ts` ↔ `godot-client/` wire parity verified by `python3 tools/contract-check.py`; `HELP.md` & `RULES_LINES` in `src/Renderer.cpp` synced on gameplay/control/preset changes; fold `REQ-20260403-01` (keep `docs/user/player-guide.md` updated on gameplay/UI changes) into `AGENTS.md`.
- Extract any live deploy-host facts from `.cursor/agents/infra-agent.md` into `docs/ci/` or a short `workflow/agents/infra.md` addendum before deleting `.cursor/agents/`.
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
- **Delete:** `workflow/{orchestrator,tools,schemas,policies,agents,tests,workflow-flags.yaml,README.md}`, `.cursor/agents/` (19 files), `.cursor/skills/` (7 skills), `docs/agents/{AGENTIC_WORKFLOWS.md,agentic-profile.yaml}`.
- **Keep:** `workflow/logs/`, `.agent/rules/maintain-help-manual.md`, `godot-client/tools/visual_asset_export/`, `tools/contract-check.py`, `tools/run-ci.sh`, `docs/user/player-guide.md`.
- **Add:** `workflow/project.yaml`, `scripts/workflow.py`, `docs/art/asset-manifest.yaml` (copied from `workflow/templates/asset-manifest.yaml`).

## 5. Canonical GitHub Repo & Standalone CI Wiring
```bash
git submodule add https://github.com/tudornserban/agent-workflow-adaptations.git external/AgentWorkflowAdaptations
```

## 6. Post-Migration Verification
```bash
python3 scripts/workflow.py check-project
python3 scripts/workflow.py state dry-run
python3 scripts/workflow.py git-mr check
python3 tools/contract-check.py
cmake --build build --parallel && ctest --test-dir build --output-on-failure
```
