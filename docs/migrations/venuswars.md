# Migration Plan: `GameSeeds/VenusWars` (*Venus Wars*)

## 1. Current State Snapshot
- **Location:** `Separate/GameSeeds/VenusWars`
- **Remotes:** Canonical target GitHub (with legacy GitLab `gamedev4680743/behaviour-machine-games/VenusWars` as optional mirror).
- **Current setup:** Legacy V1 Cursor + V1 orchestrator — no `AGENTS.md`, no `workflow/`. Contains 15 `.cursor/agents/*.md`, 7 `.cursor/skills/venus-wars-*`, `docs/agents/{AGENT_CONFIGURATION.md, AGENT_RULES_AND_SKILLS.md}`, and `orchestrator/{mvp_orchestrator.py, README.md}` alongside root docs (`ARCHITECTURE.md`, `DESIRED_ARCHITECTURE.md`, `CODING_GUIDELINES.md`, `GAME_DESIGN.md`, `PFC_IMPLEMENTATION_GUIDE.md`).
- **Stack:** `cpp17`, `coreengine`, `cmake`, `ctest`.

## 2. Ready-to-Copy `workflow/project.yaml`

```yaml
schema_version: 2
project_id: venuswars
project_name: "Venus Wars"
project_type: game
maturity_tier: T2
stack: ["cpp17", "coreengine", "cmake", "ctest"]
specs_dir: "specs"

protected_write_prefixes:
  - "build/_deps"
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
  - "CMakeLists.txt"

verification_commands:
  build: "cmake -S . -B build && cmake --build build --parallel"
  unit_tests: "ctest --test-dir build --output-on-failure"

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
  engine: "cpp17"
  preferred_formats:
    image: "png"
    audio: "ogg"
  style_pillars:
    - "high-contrast tactical battlefield readability"
    - "dual-coded unit and faction cues"
  allowed_licenses: ["CC0", "MIT", "OFL", "CC-BY-4.0", "Royalty-Free Commercial"]
  disallowed_licenses: ["CC-BY-NC", "CC-BY-SA", "Engine-Locked-Other"]
  budget_posture: "zero_cost_first"
  custom_asset_classes: ["unit_icons", "terrain_tiles", "combat_sfx"]
```

## 3. New Root `AGENTS.md` Structure
- Start from `AgentWorkflowAdaptations/workflow/templates/AGENTS.game.md` (which already includes the `## Direct Asset Planning Access (asset-planner)` block for `M0`–`M4` gap audits and pack vetting).
- Fold unique gameplay-testing and coding rules from `.cursor/skills/venus-wars-*` into `AGENTS.md` / `CODING_GUIDELINES.md`: C++17 + `CoreEngine` (`../../CoreEngine` or `../CoreEngine`, read-only); deterministic movement/PFC AI & combat simulation; follow `CODING_GUIDELINES.md` and `DESIRED_ARCHITECTURE.md`; specs under `specs/`.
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
- **Delete:** `orchestrator/mvp_orchestrator.py`, `orchestrator/README.md`, `docs/agents/`, `.cursor/agents/` (15 files), `.cursor/skills/` (7 skills).
- **Keep:** `ARCHITECTURE.md`, `DESIRED_ARCHITECTURE.md`, `CODING_GUIDELINES.md`, `GAME_DESIGN.md`, `PFC_IMPLEMENTATION_GUIDE.md`, `specs/`.
- **Add:** `AGENTS.md`, `workflow/project.yaml`, `scripts/workflow.py`, `docs/art/asset-manifest.yaml` (copied from `workflow/templates/asset-manifest.yaml`).

## 5. Canonical GitHub Repo & Standalone CI Wiring
```bash
git submodule add https://github.com/tudornserban/agent-workflow-adaptations.git external/AgentWorkflowAdaptations
```

## 6. Post-Migration Verification
```bash
python3 scripts/workflow.py check-project
python3 scripts/workflow.py state dry-run
cmake -S . -B build && cmake --build build --parallel && ctest --test-dir build --output-on-failure
```
