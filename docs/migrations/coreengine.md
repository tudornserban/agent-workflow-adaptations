# Migration Plan: `CoreEngine`

## 1. Current State Snapshot
- **Location:** `Separate/CoreEngine`
- **Remotes:** Public GitHub `https://github.com/tudornserban/coreengine.git` + GitLab `gamedev4680743/coreengine`.
- **Current setup:** Custom additive module-by-module workflow (`AGENTS.md`, `.cursor/rules/coreengine-agentic.mdc`, `docs/agentic/INVENTORY.md`, `docs/agentic/manifest.schema.json`, `docs/agentic/modules/registry.json`, `docs/agentic/modules/core.*.module.json`). No `workflow/` directory yet.
- **Stack:** `cpp17`, `cmake`, `ninja`, `ctest`.

## 2. Ready-to-Copy `workflow/project.yaml`

```yaml
schema_version: 2
project_id: coreengine
project_name: "CoreEngine"
project_type: library
maturity_tier: T2
stack: ["cpp17", "cmake", "ninja", "ctest"]
specs_dir: "specs"

protected_write_prefixes:
  - ".env"
  - ".env.local"

review_invariants:
  - "module_scope_respected"
  - "interface_semver_and_changelog"
  - "no_forbidden_cross_module_includes"
  - "determinism_preserved"
  - "tests_cover_acceptance_criteria"

high_confirmation_paths:
  - "core/interfaces/"
  - "ffi/"
  - "CMakeLists.txt"
  - "scripts/check_module_deps.py"

verification_commands:
  build: "cmake -S . -B build -G Ninja -DBUILD_TESTS=ON && cmake --build build --parallel"
  unit_tests: "ctest --test-dir build --output-on-failure"
  module_deps: "./scripts/check-module-deps.sh"
  module_deps_tests: "python3 scripts/test_check_module_deps.py"
  docs_links: "./scripts/check_docs_links.py"
  docs_links_tests: "python3 scripts/test_check_docs_links.py"

module_workflow:
  enabled: true
  single_module_default: true
  registry_path: "docs/agentic/modules/registry.json"
  manifests_glob: "docs/agentic/modules/*.module.json"
  interfaces_changelog: "core/interfaces/CHANGELOG.md"
  dependency_checker: "./scripts/check-module-deps.sh"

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
```

## 3. `AGENTS.md` Updates
- Keep all existing `CoreEngine` golden module rules: one module per task (`--module <id>`) unless `--cross-cutting`; read only `core/interfaces/` + target module (exception: integration modules `core.gamestate`, `core.serialization`); no platform/FFI edits during `core/*` tasks; bump `version` in `docs/agentic/modules/core.<name>.module.json`; add matching `## [version]` entry in `core/interfaces/CHANGELOG.md` on `core.interfaces` bumps.
- Add V2 CLI pointers (`python3 scripts/workflow.py state init <id> --module <module_id>`, `validate`, `check-project`).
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
- **Keep:** `docs/agentic/**`, `scripts/check-module-deps.sh`, `scripts/test_check_module_deps.py`, `scripts/check_docs_links.py`, `scripts/run-*-module-tests.sh`, `core/interfaces/CHANGELOG.md`.
- **Update / Retire:** Reduce `.cursor/rules/coreengine-agentic.mdc` to a 5-line pointer to `AGENTS.md` (or delete it).
- **Add:** `workflow/project.yaml`, `scripts/workflow.py` (copied from `AgentWorkflowAdaptations/workflow/templates/workflow_run.py`).

## 5. Canonical GitHub Repo & Standalone CI Wiring
In `Separate/`, `scripts/workflow.py` automatically discovers `../AgentWorkflowAdaptations`. For standalone clones / GitHub Actions:
```bash
git submodule add https://github.com/tudornserban/agent-workflow-adaptations.git external/AgentWorkflowAdaptations
# OR use workflow/workflow.lock.json + `python3 scripts/workflow.py --bootstrap check-project`
```

## 6. Post-Migration Verification
```bash
python3 scripts/workflow.py check-project
python3 scripts/workflow.py state dry-run
./scripts/check-module-deps.sh
cmake -S . -B build -G Ninja -DBUILD_TESTS=ON && cmake --build build --parallel && ctest --test-dir build --output-on-failure
```
