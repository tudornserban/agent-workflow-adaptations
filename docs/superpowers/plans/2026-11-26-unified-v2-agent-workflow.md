# Unified V2 Agentic Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Overhaul `AgentWorkflowAdaptations` into the single, canonical, IDE-agnostic V2 agentic workflow engine (Python 3.10+ stdlib only), refactor its role prompts, playbooks, late-2026 skills, and V2 MCP server, generate all 10 per-repo migration plans under `docs/migrations/`, and publish the public GitHub mirror.

**Architecture:** All reusable engine code (`workflow/`), JSON schemas (`workflow/schemas/`), policies (`workflow/policies/`), canonical role prompts (`workflow/agents/`), consumer starter templates (`workflow/templates/`), skills (`skills/`), and the V2 MCP server (`mcp/workspace_agent_mcp/`) live in `AgentWorkflowAdaptations`. Consumer repositories keep only declarative `workflow/project.yaml`, `AGENTS.md`, and an optional thin `scripts/workflow.py` launcher that discovers `AgentWorkflowAdaptations` via `--workflow-root` → `$AGENT_WORKFLOW_ROOT` → `external/AgentWorkflowAdaptations` → `../../AgentWorkflowAdaptations` → `../AgentWorkflowAdaptations`.

**Tech Stack:** Python 3.10+ stdlib (`unittest`, `json`, `argparse`, `subprocess`, `urllib.request`, `pathlib`, `re`), JSON Schema (Draft 2020-12), YAML (parsed via zero-dependency stdlib subset parser), GitLab CI + GitHub Actions, optional `mcp>=1.2.0` for `mcp/workspace_agent_mcp/server.py`.

**Spec:** `docs/superpowers/specs/2026-11-26-unified-v2-agent-workflow-design.md`

## Global Constraints

- Only edit files inside `/Users/tudorserban/Work/Separate/AgentWorkflowAdaptations`.
- Zero external runtime dependencies in `workflow/` — strictly Python 3.10+ stdlib only across all CLI tools and unit tests.
- Global Git kill-switch: `effective_GIT_ENABLED = env(AGENT_WORKFLOW_GIT_ENABLED) AND global(workflow-flags.yaml:GIT_ENABLED) AND project(flags.GIT_ENABLED)`.
- No hardcoded dated model strings or vendor lock-in in role prompts, policies, or skills; use abstract tiers (`nano`, `fast`, `balanced`, `reasoning`, `frontier`) and capability-first lanes.
- Embed Tudor's verbatim 6-point `memory` MCP rule (`memory_core`, `memory_search`, `memory_get`, `memory_propose`) in all `AGENTS.*.md` templates, role prompts, and migration plans, and wire `taste_profile` / `taste_rank` / `taste_log_choice` into `recommendation-with-confidence`.
- Honesty guardrails: omit unmeasured token/cost/model telemetry fields rather than fabricating values; never self-approve reviews.
- Commit and push logical milestones (`origin` + public GitHub mirror `https://github.com/tudornserban/agent-workflow-adaptations.git`).

## Review Focus

1. **Env-var Git kill-switch & malformed YAML handling (`config_loader.py`):** Setting `AGENT_WORKFLOW_GIT_ENABLED=false` (or `0`/`no`) must disable Git mutations even when both global and project `GIT_ENABLED` are `true`; malformed YAML must raise `ValueError` with line context rather than silently returning `{}`.
2. **Case-insensitive & cross-platform protected path bypasses (`validate_handoff.py`):** Paths like `EXTERNAL/CoreEngine/foo.h`, `./.env`, `src/../.env`, or Windows backslashes `external\coreengine\x.cpp` must be normalized and rejected against `protected_write_prefixes` and role `forbidden_write`.
3. **Module-workflow gate on `state_machine.py init`:** When `module_workflow.enabled: true` and `single_module_default: true`, `init` without `--module` or `--cross-cutting` must fail, and an unknown `--module` ID when `registry_path` exists must fail.
4. **Submodule-safe deferred Git logging (`git_mr.py`):** When `GIT_ENABLED` is effectively `false`, `git_mr.py` must log to `<repo>/workflow/logs/git-deferred-actions.log` and must NOT dirty `<workflow_root>/logs/git-deferred-actions.log` when `<workflow_root>` is inside `<repo>/external/...` (submodule layout).
5. **MCP path-traversal and role-gating (`mcp/workspace_agent_mcp/server.py`):** `kb_get`, `kb_search`, `profiler_get`, and `profiler_update` must reject `..` escapes outside the workspace/project, and non-privileged roles (e.g., `implementer`) calling `workflow_transition`, `audit_append`, `kb_rebuild_index`, or `profiler_update` must be rejected with `{"ok": false, "error": ...}`.

---

### Task 1: V1 Cleanup, `workflow-flags.yaml` v2, JSON Schemas & Policies

**Files:**
- Delete (V1 scrap list): `AGENT_SYNC.md`, `GAME_DEV_CPP_WORKFLOW.md`, `agents/`, `tools/`, `schemas/`, `docs/AGENTIC_MATURITY_TIERS.md`, `docs/TELEMETRY_V2.md`, `docs/agent-access-matrix.md`, `docs/model-routing-policy.md`, `logs/agent-audit/summary-2026-04-05.json`, and the 11 obsolete skill dirs under `skills/` (`creative-asset-workflow`, `asset-acquisition-methods`, `asset-cost-optimization`, `character-permanence`, `style-compliance-gate`, `visual-asset-production`, `3d-asset-production`, `animation-production`, `audio-asset-production`, `gui-asset-production`, `cutscene-production`).
- Modify: `workflow-flags.yaml`
- Create: `workflow/__init__.py`, `workflow/orchestrator/__init__.py`, `workflow/tools/__init__.py`, `workflow/tests/__init__.py`
- Create: `workflow/schemas/{common,project-config,task-handoff,result-handoff,review-handoff,telemetry-run}.schema.json`
- Create: `workflow/policies/{access-policy.yaml,model-routing.yaml,model-pricing.json}`

**Interfaces:**
- Produces: JSON schemas (`schema_version: 2`) matching Spec Appendix A.1–A.2, `access-policy.yaml` with `project_type` presets (`game`, `library`, `android`), `model-routing.yaml` and `model-pricing.json` matching Appendix A.3.

- [ ] **Step 1: Delete the V1 scrap list files and directories**
- [ ] **Step 2: Upgrade `workflow-flags.yaml` to `schema_version: 2` with `GIT_ENABLED: true` and V2 defaults**
- [ ] **Step 3: Write all 6 JSON schemas under `workflow/schemas/` and 3 policy files under `workflow/policies/`**
- [ ] **Step 4: Verify all JSON files parse cleanly**

Run: `python3 -c "import json, glob; [json.load(open(p)) for p in glob.glob('workflow/schemas/*.json') + ['workflow/policies/model-pricing.json']]; print('OK')"`
Expected: `OK`

---

### Task 2: Stdlib YAML Parser & Config Loader (`workflow/config_loader.py`)

**Files:**
- Create: `workflow/config_loader.py`
- Test: `workflow/tests/test_config_loader.py`

**Interfaces:**
- Consumes: `workflow-flags.yaml`, `workflow/policies/access-policy.yaml`, `workflow/policies/model-routing.yaml`, `workflow/policies/model-pricing.json`
- Produces:
  - `parse_yaml(text: str) -> Any`
  - `discover_workflow_root(repo_root: Path, explicit: str | Path | None = None) -> Path`
  - `is_submodule_layout(repo_root: Path, workflow_root: Path) -> bool`
  - `load_project_config(repo_root: Path, workflow_root: Path | None = None) -> dict[str, Any]`
  - `resolve_effective_git_enabled(config: dict[str, Any], env: Mapping[str, str] | None = None) -> bool`

- [ ] **Step 1: Write failing tests in `workflow/tests/test_config_loader.py`**
  - Cover YAML parsing (nested dicts, lists of dicts, inline lists, quoted colons, booleans, ints, floats, nulls, `#` comments, and malformed YAML raising `ValueError`).
  - Cover `discover_workflow_root` precedence (`explicit` > `AGENT_WORKFLOW_ROOT` > `external/AgentWorkflowAdaptations` > `external/agent-workflow-adaptations` > `../../AgentWorkflowAdaptations` > `../AgentWorkflowAdaptations`).
  - Cover `load_project_config` merging `project_type` presets (`game`, `library`, `android`), `access_overrides` (`add_*`, `replace_*`), transitional consumer `workflow/workflow-flags.yaml`, and `GIT_ENABLED` AND-semantics including `AGENT_WORKFLOW_GIT_ENABLED=false` (Review Focus #1).
- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest workflow/tests/test_config_loader.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'workflow.config_loader'`)

- [ ] **Step 3: Implement `workflow/config_loader.py`**
- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest workflow/tests/test_config_loader.py -v`
Expected: PASS (0 failures)

---

### Task 3: Parameterized Handoff & Telemetry Validator (`workflow/tools/validate_handoff.py`)

**Files:**
- Create: `workflow/tools/validate_handoff.py`
- Test: `workflow/tests/test_validate_handoff.py`

**Interfaces:**
- Consumes: `workflow.config_loader.load_project_config`, `workflow/schemas/*.schema.json`
- Produces:
  - `validate_payload(data: dict[str, Any], config: dict[str, Any] | None = None) -> list[str]`
  - `validate_file(path: Path, config: dict[str, Any] | None = None) -> list[str]`
  - `main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: Write failing tests in `workflow/tests/test_validate_handoff.py`**
  - Cover valid/invalid `TaskHandoff`, `ResultHandoff`, `ReviewHandoff`, `AgentRunTelemetry`.
  - Cover case-insensitive protected prefixes, `./.env`, `src/../.env`, Windows backslash paths `external\coreengine\x.cpp`, role `forbidden_write`, and `STRICT_ACCESS_CAN_WRITE` (Review Focus #2).
  - Cover dynamic `review_invariants` per `project.yaml` and `project_type` defaults, plus rejecting `verdict == "pass"` when any invariant is `false` or any finding has `severity == "blocking"`.
  - Cover optional `module_id`, `cross_cutting`, `preference_citations`, and nullable/omitted telemetry token/cost fields.
- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest workflow/tests/test_validate_handoff.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `workflow/tools/validate_handoff.py`**
- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest workflow/tests/test_validate_handoff.py -v`
Expected: PASS (0 failures)

---

### Task 4: Unified Deterministic State Machine (`workflow/orchestrator/state_machine.py`)

**Files:**
- Create: `workflow/orchestrator/state_machine.py`
- Test: `workflow/tests/test_state_machine.py`

**Interfaces:**
- Consumes: `workflow.config_loader.load_project_config`, `workflow.tools.validate_handoff.validate_payload`
- Produces:
  - `compute_recommended_tier(role: str, difficulty: str, state_doc: dict[str, Any], config: dict[str, Any]) -> str`
  - `init_feature(repo_root: Path, feature_id: str, ..., module_id: str | None = None, cross_cutting: bool = False, high_confirmation: bool = False, config: dict[str, Any] | None = None) -> dict[str, Any]`
  - `advance_feature(repo_root: Path, feature_id: str, handoff_path: Path | None = None, config: dict[str, Any] | None = None) -> dict[str, Any]`
  - `fail_feature(repo_root: Path, feature_id: str, reason: str, handoff_path: Path | None = None, config: dict[str, Any] | None = None) -> dict[str, Any]`
  - `get_status(repo_root: Path, feature_id: str, config: dict[str, Any] | None = None) -> dict[str, Any]`
  - `run_dry_run(repo_root: Path, config: dict[str, Any] | None = None) -> dict[str, Any]`
  - `main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: Write failing tests in `workflow/tests/test_state_machine.py`**
  - Cover happy-path 6+2 FSM (`PREFLIGHT → SPEC_READY → IMPLEMENTING → VERIFYING → REVIEWING → FEATURE_READY`).
  - Cover `VERIFYING → DEBUGGING → IMPLEMENTING` retry loop and escalation when `debug_retry_count >= MAX_DEBUG_RETRIES` (read dynamically from config).
  - Cover `REVIEWING → IMPLEMENTING` fail loop and escalation when `review_fail_count >= MAX_REVIEW_RETRIES`.
  - Cover `module_workflow.enabled: true` + `single_module_default: true` rejecting `init` without `--module` or `--cross-cutting`, and rejecting unknown `--module` when `registry_path` exists (Review Focus #3).
  - Cover automatic `high_confirmation_paths` escalation on `advance` with `TaskHandoff`.
  - Cover `dry-run` exiting cleanly without polluting repo state.
- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest workflow/tests/test_state_machine.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `workflow/orchestrator/state_machine.py`**
- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest workflow/tests/test_state_machine.py -v`
Expected: PASS (0 failures)

---

### Task 5: Evaluator, Knowledge Index, Git MR/PR, Divergence Watcher, Project Checker

**Files:**
- Create: `workflow/tools/evaluate_runs.py`
- Create: `workflow/tools/build_knowledge_index.py`
- Create: `workflow/tools/git_mr.py`
- Create: `workflow/tools/check_upstream_divergence.py`
- Create: `workflow/tools/check_project.py`
- Test: `workflow/tests/test_evaluate_runs.py`
- Test: `workflow/tests/test_git_mr.py`
- Test: `workflow/tests/test_divergence.py`

**Interfaces:**
- Consumes: `workflow.config_loader.load_project_config`, `workflow.config_loader.resolve_effective_git_enabled`, `workflow.config_loader.is_submodule_layout`
- Produces:
  - `evaluate_runs.evaluate_repo(repo_root: Path, config: dict | None = None) -> dict` & `evaluate_workspace(workspace_root: Path) -> dict`
  - `build_knowledge_index.build_index(repo_root: Path, dry_run: bool = False, config: dict | None = None) -> dict`
  - `git_mr.check_git_mr(...) -> dict` & `git_mr.push_mr(...) -> dict`
  - `check_upstream_divergence.check_divergence(...) -> dict`
  - `check_project.audit_project(repo_root: Path, workflow_root: Path | None = None) -> dict`

- [ ] **Step 1: Write failing tests in `test_evaluate_runs.py`, `test_git_mr.py`, `test_divergence.py`**
  - `test_evaluate_runs.py`: single-repo + `--workspace-root` portfolio mode, `up_tier` (`n>=4`, `pass_rate<0.70` or `wrong_assumption_rate>=0.20`), `down_tier` (`n>=8`, `pass_rate>=0.90`, `wrong_assumption_rate<=0.05`, `scope_compliance_rate==1.0`), illustrative cost calculation with nullable token fields.
  - `test_git_mr.py`: effective `GIT_ENABLED=false` logs deferral to `<repo>/workflow/logs/git-deferred-actions.log` and does NOT write to `<workflow_root>/logs/git-deferred-actions.log` in submodule layout (Review Focus #4), mirrors in non-submodule umbrella layout; forbids direct push to `target_branch`; builds GitLab push-option command vs GitHub `gh pr create` command.
  - `test_divergence.py`: local git repo `--upstream-dir` divergence detection and `--update-pin` writing updated SHA into watch manifest.
- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest workflow/tests/test_evaluate_runs.py workflow/tests/test_git_mr.py workflow/tests/test_divergence.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Implement `evaluate_runs.py`, `build_knowledge_index.py`, `git_mr.py`, `check_upstream_divergence.py`, `check_project.py`**
- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest workflow/tests/test_evaluate_runs.py workflow/tests/test_git_mr.py workflow/tests/test_divergence.py -v`
Expected: PASS (0 failures)

---

### Task 6: Unified CLI, Consumer Templates, `workflow/README.md`, CI & Milestone 1 Commit/Push

**Files:**
- Create: `workflow/cli.py`
- Create: `workflow/README.md`
- Create: `workflow/templates/workflow_run.py`
- Create: `workflow/templates/AGENTS.game.md`, `AGENTS.library.md`, `AGENTS.android.md`
- Create: `workflow/templates/project.game.yaml`, `project.library.yaml`, `project.android.yaml`
- Modify: `.gitlab-ci.yml`
- Create: `.github/workflows/ci.yml`
- Test: `workflow/tests/test_cli_and_templates.py`

**Interfaces:**
- Consumes: all `workflow/` modules
- Produces: `workflow/cli.py` dispatching `state`, `validate`, `eval`, `kb-index`, `git-mr`, `divergence`, `check-project`; standalone `workflow/templates/workflow_run.py` with `--bootstrap` support.

- [ ] **Step 1: Write failing tests in `workflow/tests/test_cli_and_templates.py`**
  - Verify `workflow/cli.py` dispatches `state dry-run`, `validate`, `eval`, `kb-index` (both `enabled: true` and `enabled: false`), `check-project`.
  - Verify all three starter `project.{game,library,android}.yaml` templates pass `check_project.audit_project`.
  - Verify all three `AGENTS.{game,library,android}.md` templates contain the verbatim `memory` MCP rule heading and `memory_core`.
  - Verify `workflow/templates/workflow_run.py` resolves `--workflow-root` and forwards `state dry-run`.
- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest workflow/tests/test_cli_and_templates.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `workflow/cli.py`, `workflow/templates/*`, `workflow/README.md`, `.gitlab-ci.yml`, `.github/workflows/ci.yml`**
- [ ] **Step 4: Run full test suite**

Run: `python3 -m unittest discover -s workflow/tests -v`
Expected: PASS (all tests green)

- [ ] **Step 5: Commit & Push Milestone 1**

```bash
git add -A
git commit -m "feat(workflow): replace V1 with unified stdlib V2 engine, schemas, templates, tests, and CI"
git push origin main
```

---

### Task 7: Canonical V2 Role Prompts & Playbooks — Milestone 2 Commit/Push

**Files:**
- Create: `workflow/agents/{coordinator,planner,implementer,reviewer,designer,creative-producer,infra,workflow-architect}.md`
- Create: `README.md`, `GAME_DEV_WORKFLOW.md`
- Modify: `AGENTS.md`, `ANDROID_APP_WORKFLOW.md`, `ASSET_PRODUCTION_WORKFLOW.md`

- [ ] **Step 1: Write all 8 lean IDE-agnostic role prompts under `workflow/agents/`** (40–70 lines each, no hardcoded model strings, no Cursor paths, includes `memory` MCP pointer & honesty rules).
- [ ] **Step 2: Write `README.md`, update `AGENTS.md`, write `GAME_DEV_WORKFLOW.md`, refactor `ANDROID_APP_WORKFLOW.md` and `ASSET_PRODUCTION_WORKFLOW.md` for late-2026 capabilities.**
- [ ] **Step 3: Verify tests and check no hardcoded dated model names or `.cursor/agents/` references leaked into `workflow/agents/`**

Run: `python3 -m unittest discover -s workflow/tests -v && ! grep -rnE "claude-4|DALL-E 3|\.cursor/agents" workflow/agents/`
Expected: PASS

- [ ] **Step 4: Commit & Push Milestone 2**

```bash
git add -A
git commit -m "docs(playbooks): add V2 role prompts and late-2026 Game, Android, and Asset playbooks"
git push origin main
```

---

### Task 8: Refactored Late-2026 Skills & Registry — Milestone 3 Commit/Push

**Files:**
- Create/Update:
  - `skills/v2-feature-delivery/SKILL.md`
  - `skills/creative-asset-production/SKILL.md`
  - `skills/asset-quality-and-permanence/SKILL.md`
  - `skills/visual-and-gui-assets/SKILL.md`
  - `skills/3d-and-animation-assets/SKILL.md`
  - `skills/audio-and-cutscene-assets/SKILL.md`
  - `skills/knowledge-base-management/SKILL.md`
  - `skills/recommendation-with-confidence/SKILL.md`
- Modify: `skills-registry.yaml`

- [ ] **Step 1: Author the 8 high-signal skills and update `skills-registry.yaml`**
- [ ] **Step 2: Verify `skills-registry.yaml` parses with `config_loader.parse_yaml` and every registered skill path exists on disk**

Run: `python3 -c "from pathlib import Path; from workflow.config_loader import parse_yaml; d = parse_yaml(Path('skills-registry.yaml').read_text()); assert len(d['skills']) == 8; [Path(s['path']).stat() for s in d['skills']]; print('OK 8 skills')"`
Expected: `OK 8 skills`

- [ ] **Step 3: Commit & Push Milestone 3**

```bash
git add -A
git commit -m "feat(skills): consolidate into 8 late-2026 V2 skills and update skills-registry"
git push origin main
```

---

### Task 9: Refactored V2 MCP Server & Handler Tests — Milestone 4 Commit/Push

**Files:**
- Modify: `mcp/workspace_agent_mcp/server.py`, `mcp/workspace_agent_mcp/README.md`, `mcp/workspace_agent_mcp/requirements.txt`
- Test: `workflow/tests/test_mcp_handlers.py`

**Interfaces:**
- Consumes: `workflow.config_loader`, `workflow.orchestrator.state_machine`, `workflow.tools.validate_handoff`, `workflow.tools.evaluate_runs`, `workflow.tools.build_knowledge_index`
- Produces: Pure stdlib-testable handler functions + FastMCP tool wrappers for:
  - Read-only: `workflow_project_info`, `workflow_status`, `handoff_validate`, `telemetry_evaluate`, `kb_search`, `kb_get`, `profiler_get`
  - Role-gated mutating: `workflow_transition`, `kb_rebuild_index`, `audit_append`, `profiler_update`

- [ ] **Step 1: Write failing tests in `workflow/tests/test_mcp_handlers.py`**
  - Test all 11 handler functions against a temp workspace without requiring the external `mcp` package.
  - Test path traversal rejection on `kb_get`, `kb_search`, `profiler_get`, `profiler_update`, and role-gating rejection for unauthorized roles (Review Focus #5).
  - Test `knowledge_index.enabled: false` clean behavior on `kb_rebuild_index` and `kb_search`.
- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest workflow/tests/test_mcp_handlers.py -v`
Expected: FAIL

- [ ] **Step 3: Refactor `mcp/workspace_agent_mcp/server.py`, `README.md`, and `requirements.txt`**
- [ ] **Step 4: Run full test suite**

Run: `python3 -m unittest discover -s workflow/tests -v`
Expected: PASS (all tests green)

- [ ] **Step 5: Commit & Push Milestone 4**

```bash
git add -A
git commit -m "feat(mcp): align workspace-agent MCP server with V2 engine and add handler tests"
git push origin main
```

---

### Task 10: Workspace Docs, ADR, All 10 Per-Repo Migration Plans, & Public GitHub Mirror — Milestone 5 Commit/Push

**Files:**
- Modify: `docs/GENERIC_AGENTIC_WORKFLOWS.md`, `docs/GIT_WORKFLOW_POLICY.md`, `docs/STRATEGIC_KB_HIERARCHY.md`, `docs/WORKSPACE_REPOS_AND_DEPS.md`
- Create: `docs/adr/2026-11-26-unified-v2-workflow-engine.md`
- Create: `docs/migrations/README.md`
- Create: `docs/migrations/{coreengine,riotjam,chooseyourdestiny,dynamicgo,zodiacwars,misspellcasters,ascendantexpanse,sworddistrict,venuswars,rationalinsanity}.md`

- [ ] **Step 1: Update the 4 workspace docs and create the V2 unification ADR**
- [ ] **Step 2: Create `docs/migrations/README.md` (rollout tracker + `Apps/MouthPiece` bonus pointer) and all 10 per-repo migration plans** (each with snapshot, ready-to-copy `workflow/project.yaml`, `AGENTS.md` structure including verbatim `memory` MCP rule, delete/keep lists, public GitHub mirror submodule/bootstrap wiring, verification commands, and `FR-V2-CONVERGENCE` in `rationalinsanity.md`).
- [ ] **Step 3: Validate every `workflow/project.yaml` code block embedded in `docs/migrations/*.md` parses with `parse_yaml` and passes `check_project` schema rules**
- [ ] **Step 4: Set up public GitHub mirror (`https://github.com/tudornserban/agent-workflow-adaptations.git`), commit Milestone 5, and push to both `origin` and `github`**

```bash
git add -A
git commit -m "docs(migrations): update workspace docs, add V2 ADR, and generate all 10 repo migration plans"
git push origin main
git push github main
```

---

### Task 11: Fresh Whole-Branch Code Review & Final Verification

- [ ] **Step 1: Dispatch a fresh reviewer subagent (`pro` model) with the branch diff, spec, and Review Focus**
- [ ] **Step 2: Fix any Critical/Important findings via RED→GREEN TDD, run full test suite + `workflow/cli.py state dry-run`, commit & push any fixes to `origin` and `github`**
