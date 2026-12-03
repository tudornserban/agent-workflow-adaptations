# Asset Planner Agent & Manifest Schema Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the complementary upstream `asset-planner` V2 role, two on-demand cataloging/sourcing skills, a schema-backed YAML asset manifest format with `check_project.py` validation, declarative per-game `asset_profile` adaptation, direct conversational invocation templates, and the future cross-game vector-DB integration roadmap.

**Architecture:** `asset-planner` joins the V2 roster as the 9th canonical role (strictly docs-only: `docs/art/`, `docs/asset-briefs/`), working upstream alongside `creative-producer` outside the 6+2 coding FSM. Static per-game art settings live in `workflow/project.yaml:asset_profile`, while living milestone/status state lives in `docs/art/asset-manifest.yaml` (stdlib-parseable YAML subset validated by `check_project.py`), keeping Phase 1 purely conversational with zero MCP server changes and zero new CLI subcommands.

**Tech Stack:** Python 3.10+ stdlib only (`unittest`, `json`, `re`, `posixpath`, `pathlib`), JSON Schema Draft 2020-12, YAML subset parsed by `workflow/config_loader.py:parse_yaml()`, Markdown skills & playbooks.

**Spec:** [`docs/superpowers/specs/2026-12-03-asset-planner-agent-design.md`](../specs/2026-12-03-asset-planner-agent-design.md)

## Global Constraints

- **Workspace scope:** Modify files strictly inside `/Users/tudorserban/Work/Separate/AgentWorkflowAdaptations`.
- **Zero external runtime dependencies under `workflow/`:** Python 3.10+ standard library only for all code and tests.
- **Stdlib YAML subset only:** Every YAML file (`project.game.yaml`, `asset-manifest.yaml`, `access-policy.yaml`, `model-routing.yaml`, `skills-registry.yaml`) must parse cleanly with `workflow/config_loader.py:parse_yaml()` — single-line quoted strings, no `|` or `>` multiline block scalars.
- **IDE-agnostic & personal memory compliant:** Works across Antigravity, Claude Code, Codex, Cursor, and Windsurf; `workflow/agents/asset-planner.md` and `workflow/templates/AGENTS.game.md` embed Tudor's `memory` MCP rule (`memory_core`, `memory_search`, `taste_profile`, `memory_propose`).
- **Backward compatibility:** Existing consumer repos without `asset_profile` or `docs/art/asset-manifest.yaml` must continue to pass `check_project.py` with zero errors and zero warnings; `mcp/workspace_agent_mcp/server.py` stays strictly unchanged in Phase 1.
- **Git safety:** Honor `workflow-flags.yaml` (`GIT_ENABLED`, `GIT_REQUIRE_FEATURE_BRANCH: true`, `GIT_TARGET_BRANCH: "main"`) — work on a feature branch (e.g., `feat/asset-planner-agent`), never commit directly to `main`.

## Review Focus

1. **Malformed, empty, or non-mapping/non-list `docs/art/asset-manifest.yaml` on disk:** `audit_project()` in `workflow/tools/check_project.py` must return `{"ok": False, "errors": [...]}` cleanly rather than raising an unhandled `ValueError`/`TypeError`/`AttributeError` (pinned in Task 3).
2. **Path traversal or absolute/drive paths in `asset_profile.manifest_path`, `asset_profile.art_bible_path`, `repo_paths`, or `style.reference_paths`:** Inputs like `../outside.yaml`, `/etc/passwd`, `C:\foo.png`, or `docs/art/../../.env` must be rejected as hard errors so manifests and profiles cannot escape the repository root (pinned in Tasks 2 & 3).
3. **Cross-file `asset.id` drift (`<project_id>:<medium>:<slug>`) and duplicate IDs:** Copied asset entries with mismatched `<project_id>` prefix, mismatched `<medium>` segment, or duplicate IDs must fail validation as hard errors so future cross-game vector-DB upserts never silently collide or misclassify (pinned in Task 3).
4. **Unknown keys (`additionalProperties: false`), `bool`-as-`int` traps, and invalid nested detail types:** Extra keys (e.g. `cost` instead of `estimated_cost_usd`), `quantity: true` or `quantity: 0`, or invalid enums inside `generation_options`/`ready_made_candidates`/`provenance` must fail validation cleanly (pinned in Tasks 2 & 3).
5. **Backward compatibility and `asset-planner` write-boundary isolation:** Repos omitting both `asset_profile` and `docs/art/asset-manifest.yaml` must audit cleanly with zero errors/warnings, while `validate_handoff.py` must reject `asset-planner` writes to `assets/`, `data/`, or `src/` (case-insensitively) and accept `docs/art/` and `docs/asset-briefs/` (pinned in Tasks 1 & 3).

---

## File Structure Map

- **Role & Policy Core (Task 1):**
  - Modify: `workflow/schemas/common.schema.json`, `workflow/policies/access-policy.yaml`, `workflow/policies/model-routing.yaml`, `workflow/tools/validate_handoff.py`
  - Create: `workflow/agents/asset-planner.md`
  - Modify: `workflow/agents/creative-producer.md`
  - Test: `workflow/tests/test_validate_handoff.py`
- **Per-Game `asset_profile` Config & Game Templates (Task 2):**
  - Modify: `workflow/schemas/project-config.schema.json`, `workflow/config_loader.py`, `workflow/tools/check_project.py`, `workflow/templates/project.game.yaml`, `workflow/templates/AGENTS.game.md`
  - Test: `workflow/tests/test_config_loader.py`, `workflow/tests/test_cli_and_templates.py`
- **Asset Manifest Schema, Starter Template & Validator (Task 3):**
  - Create: `workflow/schemas/asset-manifest.schema.json`, `workflow/templates/asset-manifest.yaml`, `workflow/tests/test_asset_manifest.py`
  - Modify: `workflow/tools/check_project.py`, `workflow/tests/test_cli_and_templates.py`
- **On-Demand Skills & Registry (Task 4):**
  - Create: `skills/asset-needs-cataloging/SKILL.md`, `skills/asset-sourcing-and-vetting/SKILL.md`
  - Modify: `skills-registry.yaml`, `workflow/tests/test_cli_and_templates.py`
- **Playbooks, Architecture Docs & Vector-DB Roadmap (Task 5):**
  - Create: `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`
  - Modify: `ASSET_PRODUCTION_WORKFLOW.md`, `GAME_DEV_WORKFLOW.md`, `README.md`, `docs/GENERIC_AGENTIC_WORKFLOWS.md`

---

### Task 1: Register `asset-planner` as 9th Canonical V2 Role

**Files:**
- Modify: `workflow/schemas/common.schema.json:6-18`
- Modify: `workflow/policies/access-policy.yaml:34-49`
- Modify: `workflow/policies/model-routing.yaml:20-29`
- Modify: `workflow/tools/validate_handoff.py:19-30`
- Create: `workflow/agents/asset-planner.md`
- Modify: `workflow/agents/creative-producer.md:1-24`
- Test: `workflow/tests/test_validate_handoff.py`

**Interfaces:**
- Consumes: `workflow.config_loader.load_project_config`, `workflow.tools.validate_handoff.validate_payload`
- Produces: Canonical role ID `"asset-planner"` accepted by `ROLE_IDS`, `common.schema.json`, `access-policy.yaml` (`default_tier: balanced`, `can_write: ["docs/art/", "docs/asset-briefs/"]`, `forbidden_write: ["src/", "tests/", "core/", "client/", "Source/", "app/src/", "assets/", "data/", "CMakeLists.txt"]`), `model-routing.yaml` (`asset-planner: balanced`), and canonical prompt `workflow/agents/asset-planner.md`.

- [ ] **Step 1: Create feature branch and commit the approved spec & plan**

Run:
```bash
git checkout -b feat/asset-planner-agent
git add docs/superpowers/specs/2026-12-03-asset-planner-agent-design.md docs/superpowers/plans/2026-12-03-asset-planner-agent.md
git commit -m "docs(spec): add asset-planner agent design spec and implementation plan"
```
Expected: Current branch is `feat/asset-planner-agent` (not `main`) and spec + plan are committed cleanly.

- [ ] **Step 2: Write the failing test in `workflow/tests/test_validate_handoff.py`**

Add `test_asset_planner_role_accepted_and_docs_only_boundaries_enforced` to `TestValidateHandoff`:

```python
    def test_asset_planner_role_accepted_and_docs_only_boundaries_enforced(self) -> None:
        cfg = self._config_for(
            """
schema_version: 2
project_id: g
project_name: G
project_type: game
flags:
  STRICT_ACCESS_CAN_WRITE: true
"""
        )
        ok_task = _make_task_handoff(
            to_role="asset-planner",
            scope={
                "read_files": ["docs/design/gdd.md"],
                "allowed_write_paths": ["docs/art/asset-manifest.yaml", "docs/asset-briefs/pack-vetting.md"],
                "forbidden_paths": [],
            },
        )
        self.assertEqual(validate_payload(ok_task, cfg), [])

        ok_result = _make_result_handoff(
            from_role="asset-planner",
            files_modified=["docs/art/asset-manifest.yaml"],
        )
        self.assertEqual(validate_payload(ok_result, cfg), [])

        for forbidden_path in ("assets/hero.png", "ASSETS/sfx/hit.ogg", "data/units.json", "src/core/foo.cpp", "CMakeLists.txt"):
            bad_task = _make_task_handoff(
                to_role="asset-planner",
                scope={
                    "read_files": [],
                    "allowed_write_paths": [forbidden_path],
                    "forbidden_paths": [],
                },
            )
            self.assertTrue(validate_payload(bad_task, cfg), f"Expected error for {forbidden_path}")

        self.assertEqual(cfg["roles"]["asset-planner"]["default_tier"], "balanced")
        self.assertEqual(cfg["routing"]["role_minimum_tier"]["asset-planner"], "balanced")
```

- [ ] **Step 3: Run the new test to verify it fails**

Run: `python3 -m unittest workflow.tests.test_validate_handoff.TestValidateHandoff.test_asset_planner_role_accepted_and_docs_only_boundaries_enforced -v`
Expected: FAIL because `"asset-planner"` is not in `ROLE_IDS` or policies.

- [ ] **Step 4: Register `"asset-planner"` across schema, policies, and handoff validator**

1. In `workflow/schemas/common.schema.json`: add `"asset-planner"` to `$defs.role_id.enum` right before `"creative-producer"`.
2. In `workflow/tools/validate_handoff.py`: add `"asset-planner"` to `ROLE_IDS`.
3. In `workflow/policies/access-policy.yaml`: add `asset-planner` under `roles`:
   - `default_tier: balanced`
   - `can_read: ["*"]`
   - `can_write: ["docs/art/", "docs/asset-briefs/"]`
   - `forbidden_write: ["src/", "tests/", "core/", "client/", "Source/", "app/src/", "assets/", "data/", "CMakeLists.txt"]`
4. In `workflow/policies/model-routing.yaml`: add `asset-planner: balanced` under `role_minimum_tier`.

- [ ] **Step 5: Create `workflow/agents/asset-planner.md` and update `workflow/agents/creative-producer.md`**

1. Create `workflow/agents/asset-planner.md` (~28–35 lines, matching `creative-producer.md` and `designer.md` conventions):
   - Mission: own game-wide asset needs cataloging (`M0`–`M4`), multi-option acquisition/cost analysis, ready-made/stock asset scouting, missing-asset gap audits, and ad-hoc pack/bundle usability vetting **outside the automated coding loop** (docs-only).
   - Default Capability Tier: `balanced`.
   - Responsibilities: (1) maintain `docs/art/asset-manifest.yaml` (using `asset-needs-cataloging`), (2) answer direct missing-asset gap queries against `docs/art/asset-manifest.yaml`, GDD/specs, and `assets/`, (3) scout ready-made assets & run ad-hoc bundle vetting (using `asset-sourcing-and-vetting` + `recommendation-with-confidence`), (4) honor per-game `workflow/project.yaml:asset_profile` + optional local `workflow/agents/asset-planner.md` addendum, and hand off grouped `asset_class` entries to `creative-producer`.
   - Write Boundaries: Allowed `docs/art/`, `docs/asset-briefs/`; Forbidden `src/`, `tests/`, `core/`, `client/`, `Source/`, `app/src/`, `assets/`, `data/`, `CMakeLists.txt`, protected prefixes.
   - Personal Memory (`memory` MCP): query `memory_core`, `memory_search`, `taste_profile("VIS")` / `taste_profile("AUDIO")`, and `taste_rank`; propose durable art/licensing rules via `memory_propose`.
   - Honesty Guardrails: never fabricate prices, URLs, or license clearances; label unverified external links/terms as `unverified`; report missing disk files honestly.
2. In `workflow/agents/creative-producer.md`: add one bullet/note in Responsibilities stating that when `docs/art/asset-manifest.yaml` exists, `creative-producer` pulls scoped `asset_class` entries prepared by `asset-planner` and updates (or hands back for update) `status`, `repo_paths`, and `provenance` upon delivery, while continuing to support fast-path single assets standalone.

- [ ] **Step 6: Run tests to verify Task 1 passes**

Run: `python3 -m unittest workflow.tests.test_validate_handoff -v`
Expected: All tests in `test_validate_handoff.py` PASS.

- [ ] **Step 7: Commit Task 1**

```bash
git add workflow/schemas/common.schema.json workflow/policies/access-policy.yaml workflow/policies/model-routing.yaml workflow/tools/validate_handoff.py workflow/agents/asset-planner.md workflow/agents/creative-producer.md workflow/tests/test_validate_handoff.py
git commit -m "feat(workflow): add asset-planner canonical role and docs-only policy"
```

---

### Task 2: Add Declarative `asset_profile` to Project Config, Loader, Auditor & Game Templates

**Files:**
- Modify: `workflow/schemas/project-config.schema.json:100-116`
- Modify: `workflow/config_loader.py:45-61,515-555`
- Modify: `workflow/tools/check_project.py:17-70`
- Modify: `workflow/templates/project.game.yaml:1-57`
- Modify: `workflow/templates/AGENTS.game.md:1-33`
- Test: `workflow/tests/test_config_loader.py`, `workflow/tests/test_cli_and_templates.py`

**Interfaces:**
- Consumes: `workflow.tools.validate_handoff.normalize_repo_path` (for safe relative path validation), `workflow.config_loader.parse_yaml`.
- Produces:
  - `DEFAULT_ASSET_PROFILE: dict[str, Any]` in `workflow/config_loader.py` merged into `load_project_config(...)["asset_profile"]` with keys: `manifest_path` (`"docs/art/asset-manifest.yaml"`), `art_bible_path` (`None`), `universe_canon_ref` (`None`), `engine` (`None`), `preferred_formats` (`{}`), `style_pillars` (`[]`), `allowed_licenses` (`[]`), `disallowed_licenses` (`[]`), `budget_posture` (`"indie_lean"`), `custom_asset_classes` (`[]`).
  - `VALID_BUDGET_POSTURES = frozenset({"zero_cost_first", "indie_lean", "commercial_custom"})` and `asset_profile` validation inside `validate_project_config_dict(raw)` in `workflow/tools/check_project.py` (rejecting unknown keys including `target_milestone`, invalid `budget_posture`, unsafe `manifest_path`/`art_bible_path`, and non-list/non-dict field types).
  - Starter `asset_profile` block in `workflow/templates/project.game.yaml` and **Direct Asset Planning Access** block in `workflow/templates/AGENTS.game.md`.

- [ ] **Step 1: Write the failing tests in `workflow/tests/test_config_loader.py` and `workflow/tests/test_cli_and_templates.py`**

1. Add `test_asset_profile_defaults_and_validation` to `TestDiscoveryAndConfigLoader` in `workflow/tests/test_config_loader.py`:

```python
    def test_asset_profile_defaults_and_validation(self) -> None:
        from workflow.tools.check_project import audit_project, validate_project_config_dict

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "ProfileGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core.\n", encoding="utf-8")
            (repo / "workflow" / "project.yaml").write_text(
                """
schema_version: 2
project_id: profile-game
project_name: "Profile Game"
project_type: game
asset_profile:
  manifest_path: "docs/art/asset-manifest.yaml"
  art_bible_path: "docs/art/art-bible.md"
  universe_canon_ref: "zodiac-military"
  engine: "godot4"
  preferred_formats:
    image: "png"
    model_3d: "glb"
    audio: "ogg"
  style_pillars: ["high-contrast silhouette"]
  allowed_licenses: ["CC0", "MIT"]
  disallowed_licenses: ["CC-BY-NC"]
  budget_posture: "zero_cost_first"
  custom_asset_classes: ["unit_portraits"]
""",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(cfg["asset_profile"]["engine"], "godot4")
            self.assertEqual(cfg["asset_profile"]["budget_posture"], "zero_cost_first")
            self.assertEqual(cfg["asset_profile"]["preferred_formats"]["audio"], "ogg")

            audit = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertTrue(audit["ok"], audit)

        # Reject target_milestone (single source of truth is asset-manifest.yaml), bad budget_posture, and traversal paths
        bad_raw = {
            "schema_version": 2,
            "project_id": "g",
            "project_name": "G",
            "project_type": "game",
            "asset_profile": {
                "target_milestone": "M1",
                "budget_posture": "unlimited_aaa",
                "manifest_path": "../escape.yaml",
                "art_bible_path": "/abs/bible.md",
            },
        }
        errs = validate_project_config_dict(bad_raw)
        self.assertTrue(any("target_milestone" in e for e in errs), errs)
        self.assertTrue(any("budget_posture" in e for e in errs), errs)
        self.assertTrue(any("manifest_path" in e for e in errs), errs)
        self.assertTrue(any("art_bible_path" in e for e in errs), errs)
```

2. In `workflow/tests/test_cli_and_templates.py`: extend `test_starter_templates_are_valid_and_include_memory_rule` to assert that when `kind == "game"`, `agents_text` includes `"asset-planner"` and `"docs/art/asset-manifest.yaml"`.

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `python3 -m unittest workflow.tests.test_config_loader.TestDiscoveryAndConfigLoader.test_asset_profile_defaults_and_validation workflow.tests.test_cli_and_templates.TestCliAndTemplates.test_starter_templates_are_valid_and_include_memory_rule -v`
Expected: FAIL (`KeyError: 'asset_profile'` and missing `"asset-planner"` in `AGENTS.game.md`).

- [ ] **Step 3: Update `workflow/schemas/project-config.schema.json` and `workflow/config_loader.py`**

1. In `workflow/schemas/project-config.schema.json`: add optional `asset_profile` object property with `additionalProperties: false` and exact properties:
   - `manifest_path` (`string`, `minLength: 1`)
   - `art_bible_path` (`["string", "null"]`)
   - `universe_canon_ref` (`["string", "null"]`)
   - `engine` (`["string", "null"]`)
   - `preferred_formats` (`object`, `additionalProperties: { "type": "string", "minLength": 1 }`)
   - `style_pillars` (`array` of `string`)
   - `allowed_licenses` (`array` of `string`)
   - `disallowed_licenses` (`array` of `string`)
   - `budget_posture` (`string`, `enum: ["zero_cost_first", "indie_lean", "commercial_custom"]`)
   - `custom_asset_classes` (`array` of `string`)
   (Explicitly omit `target_milestone`.)
2. In `workflow/config_loader.py`: define `DEFAULT_ASSET_PROFILE` and merge `raw_project.get("asset_profile")` (deep-merging `preferred_formats` dict) into `load_project_config(...)`'s returned dict as `"asset_profile"`.

- [ ] **Step 4: Add `asset_profile` validation to `validate_project_config_dict(raw)` in `workflow/tools/check_project.py`**

Validate `raw["asset_profile"]` when present:
- Must be a mapping; reject unknown keys against the 10 allowed `asset_profile` keys (including explicitly rejecting `target_milestone`).
- Validate `manifest_path` and non-null `art_bible_path` via `normalize_repo_path` from `workflow.tools.validate_handoff`.
- Validate `budget_posture` against `VALID_BUDGET_POSTURES = frozenset({"zero_cost_first", "indie_lean", "commercial_custom"})`.
- Validate `preferred_formats` is a `dict[str, str]` with non-empty string values; validate `style_pillars`, `allowed_licenses`, `disallowed_licenses`, `custom_asset_classes` are `list[str]`; validate `universe_canon_ref` and `engine` are `str | None`.

- [ ] **Step 5: Update `workflow/templates/project.game.yaml` and `workflow/templates/AGENTS.game.md`**

1. In `workflow/templates/project.game.yaml`: add a concise, valid `asset_profile:` section matching §5.5 of the spec (without `target_milestone`).
2. In `workflow/templates/AGENTS.game.md`: add a concise `## Direct Asset Planning Access` section instructing any IDE agent that when addressed as `asset-planner` (or asked about game asset needs, missing assets, or pack/bundle usability), it loads:
   - `<workflow_root>/workflow/agents/asset-planner.md`
   - `<repo>/workflow/agents/asset-planner.md` (if present)
   - `<repo>/workflow/project.yaml` (`asset_profile`) + `art_bible_path` (if present)
   - `<repo>/docs/art/asset-manifest.yaml` (if present)
   - `asset-needs-cataloging` and/or `asset-sourcing-and-vetting` skills on demand
   - `memory` MCP (`memory_core`, `memory_search`, `taste_profile("VIS")` / `taste_profile("AUDIO")`)
   plus the 3 example chat prompts from §5.6 of the spec.

- [ ] **Step 6: Run tests to verify Task 2 passes**

Run: `python3 -m unittest workflow.tests.test_config_loader workflow.tests.test_cli_and_templates -v`
Expected: All tests PASS.

- [ ] **Step 7: Commit Task 2**

```bash
git add workflow/schemas/project-config.schema.json workflow/config_loader.py workflow/tools/check_project.py workflow/templates/project.game.yaml workflow/templates/AGENTS.game.md workflow/tests/test_config_loader.py workflow/tests/test_cli_and_templates.py
git commit -m "feat(workflow): add declarative asset_profile config and game templates"
```

---

### Task 3: Create Asset Manifest Schema, Starter Template & `check_project.py` Manifest Validator

**Files:**
- Create: `workflow/schemas/asset-manifest.schema.json`
- Create: `workflow/templates/asset-manifest.yaml`
- Modify: `workflow/tools/check_project.py:72-126`
- Create: `workflow/tests/test_asset_manifest.py`
- Modify: `workflow/tests/test_cli_and_templates.py`

**Interfaces:**
- Consumes: `workflow.config_loader.parse_yaml`, `workflow.config_loader.load_project_config`, `workflow.tools.validate_handoff.normalize_repo_path`, `workflow.tools.validate_handoff.ISO8601_UTC_RE`.
- Produces:
  - `workflow/schemas/asset-manifest.schema.json` (JSON Schema Draft 2020-12, `schema_version: 1`, `additionalProperties: false`, 8 required per-asset core fields + optional/nullable detail blocks).
  - `workflow/templates/asset-manifest.yaml` (stdlib-parseable starter template with 2 sample assets: 1 2D/GUI + 1 audio).
  - `validate_asset_manifest_dict(raw: Any, *, expected_project_id: str | None = None, expected_universe: str | None = None) -> tuple[list[str], list[str]]` returning `(errors, warnings)` in `workflow/tools/check_project.py`, automatically invoked by `audit_project()` whenever the configured/default manifest file exists on disk (and emitting a warning if `asset_profile.manifest_path` was explicitly configured in `project.yaml` to a path that does not exist yet; silent no-op if neither `asset_profile` nor default manifest exists).

- [ ] **Step 1: Write the failing tests in `workflow/tests/test_asset_manifest.py` and `workflow/tests/test_cli_and_templates.py`**

Create `workflow/tests/test_asset_manifest.py` covering every spec invariant and Review Focus item:

```python
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import parse_yaml
from workflow.tools.check_project import audit_project, validate_asset_manifest_dict

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _minimal_manifest(**overrides):
    doc = {
        "schema_version": 1,
        "project_id": "demo-game",
        "project_name": "Demo Game",
        "universe": None,
        "updated_at": "2026-12-03T12:00:00Z",
        "target_milestone": "M1",
        "assets": [
            {
                "id": "demo-game:2d_sprite:hero-idle",
                "name": "Hero Idle Sprite",
                "asset_class": "character_sprites",
                "medium": "2d_sprite",
                "milestone_tier": "M0",
                "status": "missing",
                "summary": "Idle sprite for the playable hero.",
                "tier0_fallback": "Procedural colored capsule in Godot SubViewport",
            }
        ],
    }
    doc.update(overrides)
    return doc


class TestAssetManifest(unittest.TestCase):
    def test_template_manifest_and_json_schema_are_valid(self) -> None:
        schema_path = WORKFLOW_ROOT / "workflow" / "schemas" / "asset-manifest.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)

        tpl_path = WORKFLOW_ROOT / "workflow" / "templates" / "asset-manifest.yaml"
        parsed = parse_yaml(tpl_path.read_text(encoding="utf-8"))
        errs, warns = validate_asset_manifest_dict(parsed, expected_project_id="sample-game")
        self.assertEqual(errs, [], errs)
        self.assertEqual(warns, [], warns)
        self.assertGreaterEqual(len(parsed["assets"]), 2)

    def test_minimal_core_entry_passes_without_optional_blocks(self) -> None:
        errs, warns = validate_asset_manifest_dict(_minimal_manifest(), expected_project_id="demo-game")
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_rejects_id_drift_duplicates_and_project_id_mismatch(self) -> None:
        doc = _minimal_manifest(
            assets=[
                {
                    "id": "other-game:2d_sprite:hero",
                    "name": "Wrong Project Prefix",
                    "asset_class": "chars",
                    "medium": "2d_sprite",
                    "milestone_tier": "M0",
                    "status": "missing",
                    "summary": "s",
                    "tier0_fallback": "f",
                },
                {
                    "id": "demo-game:sfx:mismatch",
                    "name": "Wrong Medium Segment",
                    "asset_class": "chars",
                    "medium": "2d_sprite",
                    "milestone_tier": "M0",
                    "status": "missing",
                    "summary": "s",
                    "tier0_fallback": "f",
                },
                {
                    "id": "demo-game:sfx:dup",
                    "name": "Dup 1",
                    "asset_class": "sfx",
                    "medium": "sfx",
                    "milestone_tier": "M0",
                    "status": "missing",
                    "summary": "s",
                    "tier0_fallback": "f",
                },
                {
                    "id": "demo-game:sfx:dup",
                    "name": "Dup 2",
                    "asset_class": "sfx",
                    "medium": "sfx",
                    "milestone_tier": "M0",
                    "status": "missing",
                    "summary": "s",
                    "tier0_fallback": "f",
                },
            ]
        )
        errs, _ = validate_asset_manifest_dict(doc, expected_project_id="different-id")
        self.assertTrue(any("project_id" in e for e in errs), errs)
        self.assertTrue(any("other-game:2d_sprite:hero" in e for e in errs), errs)
        self.assertTrue(any("demo-game:sfx:mismatch" in e for e in errs), errs)
        self.assertTrue(any("duplicate" in e.lower() for e in errs), errs)

    def test_rejects_unknown_keys_bool_quantity_unsafe_paths_and_missing_universe_ref(self) -> None:
        doc = _minimal_manifest(
            unexpected_top_key=1,
            assets=[
                {
                    "id": "demo-game:2d_sprite:bad-item",
                    "name": "Bad Item",
                    "asset_class": "chars",
                    "medium": "2d_sprite",
                    "milestone_tier": "M1",
                    "status": "missing",
                    "quantity": True,
                    "summary": "s",
                    "tier0_fallback": "f",
                    "style": {
                        "permanence_scope": "universe",
                        "permanence_ref": None,
                        "reference_paths": ["../secret.md"],
                    },
                    "generation_options": [
                        {
                            "lane": "cloud_ai_api",
                            "feasibility": "high",
                            "cost": "$5",
                            "estimated_effort": "1h",
                            "consistency_risk": "low",
                        }
                    ],
                    "repo_paths": ["/abs/hero.png"],
                }
            ],
        )
        errs, _ = validate_asset_manifest_dict(doc, expected_project_id="demo-game")
        self.assertTrue(any("unexpected_top_key" in e for e in errs), errs)
        self.assertTrue(any("quantity" in e for e in errs), errs)
        self.assertTrue(any("permanence_ref" in e for e in errs), errs)
        self.assertTrue(any("reference_paths" in e for e in errs), errs)
        self.assertTrue(any("repo_paths" in e for e in errs), errs)
        self.assertTrue(any("cost" in e or "estimated_cost_usd" in e for e in errs), errs)

    def test_completeness_warnings_and_audit_project_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "WarnGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "docs" / "art").mkdir(parents=True)
            (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core.\n", encoding="utf-8")
            (repo / "workflow" / "project.yaml").write_text(
                """
schema_version: 2
project_id: warn-game
project_name: "Warn Game"
project_type: game
asset_profile:
  manifest_path: "docs/art/asset-manifest.yaml"
  universe_canon_ref: "zodiac-military"
""",
                encoding="utf-8",
            )
            # 1. Missing configured manifest -> ok: True with warning
            audit_missing = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertTrue(audit_missing["ok"], audit_missing)
            self.assertTrue(any("asset-manifest.yaml" in w for w in audit_missing["warnings"]), audit_missing)

            # 2. Malformed YAML manifest -> ok: False with error (no uncaught exception)
            (repo / "docs" / "art" / "asset-manifest.yaml").write_text("assets: [unclosed\n", encoding="utf-8")
            audit_bad_yaml = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertFalse(audit_bad_yaml["ok"])
            self.assertTrue(audit_bad_yaml["errors"])

            # 3. Ready entry without repo_paths/provenance + universe mismatch -> ok: True with warnings
            (repo / "docs" / "art" / "asset-manifest.yaml").write_text(
                """
schema_version: 1
project_id: warn-game
project_name: "Warn Game"
universe: "other-universe"
updated_at: "2026-12-03T12:00:00Z"
target_milestone: M1
assets:
  - id: "warn-game:sfx:slash"
    name: "Sword Slash"
    asset_class: "combat_sfx"
    medium: "sfx"
    milestone_tier: "M1"
    status: "ready"
    summary: "Metallic sword slash SFX."
    tier0_fallback: "Synthesized noise burst"
""",
                encoding="utf-8",
            )
            audit_warns = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertTrue(audit_warns["ok"], audit_warns)
            self.assertTrue(any("repo_paths" in w for w in audit_warns["warnings"]), audit_warns)
            self.assertTrue(any("provenance" in w for w in audit_warns["warnings"]), audit_warns)
            self.assertTrue(any("universe" in w for w in audit_warns["warnings"]), audit_warns)

    def test_backward_compat_repo_without_asset_profile_or_manifest_has_zero_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "PlainGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core.\n", encoding="utf-8")
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: plain\nproject_name: Plain\nproject_type: game\n",
                encoding="utf-8",
            )
            audit = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertTrue(audit["ok"], audit)
            self.assertEqual(audit["warnings"], [])
```

- [ ] **Step 2: Run the new test file to verify it fails**

Run: `python3 -m unittest workflow.tests.test_asset_manifest -v`
Expected: FAIL (`ImportError: cannot import name 'validate_asset_manifest_dict'`).

- [ ] **Step 3: Create `workflow/schemas/asset-manifest.schema.json` and `workflow/templates/asset-manifest.yaml`**

1. Create `workflow/schemas/asset-manifest.schema.json` (JSON Schema Draft 2020-12, `additionalProperties: false` at top level and on every nested object):
   - Top-level required: `["schema_version", "project_id", "project_name", "updated_at", "target_milestone", "assets"]`. Optional top-level: `universe` (`["string", "null"]`).
   - Exact enums pinned from spec §5.4:
     - `medium`: `["2d_sprite", "2d_illustration", "gui_hud", "3d_model", "animation", "vfx", "sfx", "music", "ambient", "voice", "cutscene", "font_shader_misc"]`
     - `milestone_tier` / `target_milestone`: `["M0", "M1", "M2", "M3", "M4"]`
     - `status`: `["missing", "tier0_placeholder", "candidate_found", "in_production", "ready", "deferred"]`
     - `permanence_scope`: `["none", "game", "universe"]`
     - `lane` / `selected_lane`: `["tier0_procedural", "local_open_weight", "cloud_ai_api", "hybrid_3d_cleanup", "ready_made_store", "human_outsource"]`
     - `feasibility`: `["high", "medium", "low", "not_recommended"]`
     - `consistency_risk`: `["low", "medium", "high"]`
     - `fit_verdict`: `["direct_fit", "needs_adaptation", "prototype_only", "rejected"]`
   - Per-asset required core (8 fields): `["id", "name", "asset_class", "medium", "milestone_tier", "status", "summary", "tier0_fallback"]`; `id` pattern `^[a-z0-9-]+:[a-z0-9_]+:[a-z0-9-]+$`.
   - Optional detail blocks: `quantity` (integer `>= 1`), `characteristics` (all 5 subfields optional), `style` (all 5 subfields optional; conditional `if`/`then` requiring non-empty `permanence_ref` when `permanence_scope == "universe"`), `generation_options[]`, `ready_made_candidates[]`, `selected_lane` (nullable lane enum), `repo_paths[]` (repo-relative pattern), `provenance` (nullable object requiring `source`, `license`, `attribution_required` when non-null; optional `credit_text`, `cleared_at`), `tags[]`, `feature_refs[]`.
2. Create `workflow/templates/asset-manifest.yaml` with `project_id: sample-game`, `project_name: "Sample Game"`, `universe: null`, `target_milestone: M1`, and 2 realistic entries (`sample-game:2d_sprite:player-avatar` and `sample-game:sfx:ui-confirm`), strictly single-line quoted strings (zero `|`/`>` scalars).

- [ ] **Step 4: Implement `validate_asset_manifest_dict` and wire it into `audit_project` in `workflow/tools/check_project.py`**

1. Implement `validate_asset_manifest_dict(raw: Any, *, expected_project_id: str | None = None, expected_universe: str | None = None) -> tuple[list[str], list[str]]` enforcing every hard error and completeness warning from spec §5.4 (including `isinstance(val, bool)` guard on `quantity`, exact `<project_id>:<medium>:<slug>` check, duplicate ID detection, `additionalProperties: false` key checks, `normalize_repo_path` on `repo_paths` and `style.reference_paths`, `permanence_scope == "universe"` invariant, and warnings for `status == "ready"` without `repo_paths`/`provenance` or `universe` vs `expected_universe` drift).
2. In `audit_project(repo_root, workflow_root)`:
   - Resolve `manifest_rel = (cfg.get("asset_profile") or {}).get("manifest_path") or "docs/art/asset-manifest.yaml"`.
   - Check whether `asset_profile` was explicitly configured in `raw` project config (`has_explicit_manifest_path = isinstance((raw or {}).get("asset_profile"), dict) and "manifest_path" in raw["asset_profile"]`).
   - Only read `(repo / manifest_rel)` if `normalize_repo_path(manifest_rel)` succeeded.
   - If the file exists: parse via `parse_yaml` (catching `(ValueError, json.JSONDecodeError)` into `errors`), run `validate_asset_manifest_dict(..., expected_project_id=cfg.get("project_id"), expected_universe=(cfg.get("asset_profile") or {}).get("universe_canon_ref"))`, extend `errors` and `warnings`.
   - If the file does not exist and `has_explicit_manifest_path` is `True`: append a warning noting `asset_profile.manifest_path not found yet: <manifest_rel>`.
3. Update `workflow/tests/test_cli_and_templates.py`: in `test_starter_templates_are_valid_and_include_memory_rule`, when `kind == "game"`, also copy `workflow/templates/asset-manifest.yaml` into `docs/art/asset-manifest.yaml` and verify `audit["ok"]` is `True` with `audit["warnings"] == []`.

- [ ] **Step 5: Run tests to verify Task 3 passes**

Run: `python3 -m unittest workflow.tests.test_asset_manifest workflow.tests.test_cli_and_templates -v`
Expected: All tests PASS.

- [ ] **Step 6: Commit Task 3**

```bash
git add workflow/schemas/asset-manifest.schema.json workflow/templates/asset-manifest.yaml workflow/tools/check_project.py workflow/tests/test_asset_manifest.py workflow/tests/test_cli_and_templates.py
git commit -m "feat(workflow): add asset manifest schema, template, and check-project validation"
```

---

### Task 4: Create On-Demand Asset Planning & Sourcing Skills and Register Them

**Files:**
- Create: `skills/asset-needs-cataloging/SKILL.md`
- Create: `skills/asset-sourcing-and-vetting/SKILL.md`
- Modify: `skills-registry.yaml:1-44`
- Test: `workflow/tests/test_cli_and_templates.py`

**Interfaces:**
- Consumes: `workflow/schemas/asset-manifest.schema.json`, `workflow/agents/asset-planner.md`, `workflow/config_loader.py:parse_yaml`.
- Produces: Two registered skills (`asset-needs-cataloging`, `asset-sourcing-and-vetting`) in `skills-registry.yaml` (total 10 canonical skills), consumable on demand by `asset-planner`, `designer`, and `creative-producer`.

- [ ] **Step 1: Write the failing test in `workflow/tests/test_cli_and_templates.py`**

Add `test_skills_registry_and_role_prompts_are_consistent` to `TestCliAndTemplates`:

```python
    def test_skills_registry_and_role_prompts_are_consistent(self) -> None:
        from workflow.config_loader import parse_yaml

        registry = parse_yaml((WORKFLOW_ROOT / "skills-registry.yaml").read_text(encoding="utf-8"))
        skills = registry.get("skills") or []
        skill_ids = {s["id"] for s in skills}
        self.assertIn("asset-needs-cataloging", skill_ids)
        self.assertIn("asset-sourcing-and-vetting", skill_ids)
        for skill in skills:
            skill_path = WORKFLOW_ROOT / skill["path"]
            self.assertTrue(skill_path.is_file(), f"Missing registered skill file: {skill['path']}")

        planner_prompt = (WORKFLOW_ROOT / "workflow" / "agents" / "asset-planner.md").read_text(encoding="utf-8")
        self.assertIn("memory_core", planner_prompt)
        self.assertIn("asset-needs-cataloging", planner_prompt)
        self.assertIn("asset-sourcing-and-vetting", planner_prompt)
```

- [ ] **Step 2: Run the new test to verify it fails**

Run: `python3 -m unittest workflow.tests.test_cli_and_templates.TestCliAndTemplates.test_skills_registry_and_role_prompts_are_consistent -v`
Expected: FAIL (`'asset-needs-cataloging' not found in skill_ids`).

- [ ] **Step 3: Author `skills/asset-needs-cataloging/SKILL.md` and `skills/asset-sourcing-and-vetting/SKILL.md` and update `skills-registry.yaml`**

1. Create `skills/asset-needs-cataloging/SKILL.md` (~70–100 lines, concise & high-signal):
   - Frontmatter: `name: asset-needs-cataloging`, `description: Game-wide M0-M4 milestone asset cataloging, generation feasibility & cost analysis, missing-asset gap audits, and handoff to creative-producer.`
   - Sections: When to Use; M0–M4 Milestone Tiers; Media Taxonomy (exact 12 `medium` values); Manifest & Dossier Rules (8 core required fields, optional detail blocks with zero `"N/A"` padding, single-line YAML subset rule, mandatory `tier0_fallback`, `<project_id>:<medium>:<slug>` ID format, `permanence_scope`/`permanence_ref` rule); Multi-Option Generation Feasibility & Cost Brackets (honest ranges, no fabricated prices); Gap Audit Protocol (manifest vs GDD/specs vs `assets/` disk check, grouped by milestone & `asset_class`); Handoff to `creative-producer`.
2. Create `skills/asset-sourcing-and-vetting/SKILL.md` (~70–100 lines, concise & high-signal):
   - Frontmatter: `name: asset-sourcing-and-vetting`, `description: Ready-made/stock asset source directory, license and engine-lock risk matrix, and ad-hoc pack/bundle usability vetting rubric.`
   - Sections: When to Use; Curated Non-Binding Source Landscape (CC0/public domain vs commercial/indie stores, explicit rule to verify live URLs/prices/licenses); License & Engine-Lock Risk Matrix (commercial-safe vs attribution-required vs reject + Fab/Unreal-only & Unity-only engine-lock traps); 6-Step Ad-Hoc Asset/Bundle Vetting Rubric (Legal/License → Engine/Technical → Style & Dual-Level Permanence + `taste_profile` → Manifest Gap Coverage → Economic ROI vs `generation_options` → Structured Verdict `RECOMMEND_USE` / `USE_WITH_ADAPTATION` / `PROTOTYPE_ONLY` / `REJECT` + manifest candidate updates).
3. Update `skills-registry.yaml`:
   - Add `asset-needs-cataloging` (`tier_min: T1`, `consumers: ["asset-planner", "designer", "creative-producer"]`, `triggers: ["asset manifest", "asset needs", "missing assets", "milestone asset tiers", "asset gap audit", "asset cost estimate"]`).
   - Add `asset-sourcing-and-vetting` (`tier_min: T1`, `consumers: ["asset-planner", "creative-producer"]`, `triggers: ["ready-made assets", "asset store", "bundle evaluation", "pack usability", "asset license", "stock assets"]`).
   - Add `"asset-planner"` to `consumers` of `recommendation-with-confidence` (and optionally `asset-quality-and-permanence` for read-only permanence constraint reference).

- [ ] **Step 4: Run tests to verify Task 4 passes**

Run: `python3 -m unittest workflow.tests.test_cli_and_templates -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 4**

```bash
git add skills/asset-needs-cataloging/SKILL.md skills/asset-sourcing-and-vetting/SKILL.md skills-registry.yaml workflow/tests/test_cli_and_templates.py
git commit -m "feat(skills): add asset-needs-cataloging and asset-sourcing-and-vetting skills"
```

---

### Task 5: Update Workflow Playbooks, Architecture Docs & Write Future Vector-DB Roadmap

**Files:**
- Create: `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`
- Modify: `ASSET_PRODUCTION_WORKFLOW.md`
- Modify: `GAME_DEV_WORKFLOW.md`
- Modify: `README.md`
- Modify: `docs/GENERIC_AGENTIC_WORKFLOWS.md`

**Interfaces:**
- Consumes: Final role ID (`asset-planner`), manifest contract (`docs/art/asset-manifest.yaml`, `asset-manifest.schema.json`), `asset_profile` schema, and both new skills from Tasks 1–4.
- Produces: Updated canonical playbooks (9 roles, 10 skills, 2-role upstream asset pipeline, 4-step per-game adaptation recipe, direct conversational invocation guide) + implementation-ready `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`.

- [ ] **Step 1: Create `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`**

Cover all 6 blueprint sections from spec §5.7 concisely and unambiguously:
1. System Boundary: Personal `memory` MCP (`MEM-*`, `PRF-*`, `taste_profile`) vs. Future Game Knowledge Vector DB (repo-grounded GDDs, mechanics, lore, architecture, and `docs/art/asset-manifest.yaml`).
2. Atomic Chunking & Document Identity (`<project_id>:<medium>:<slug>` for asset records; `<project_id>:asset_profile` for game art profile).
3. Deterministic Embedding Text Composition (semantic/style fields included; volatile operational fields like `status`, `estimated_cost_usd`, `repo_paths`, `updated_at` excluded from vector text and kept in metadata).
4. Filterable Metadata Schema (exact 17 metadata fields + `content_hash` `sha256` of canonical JSON record).
5. Portfolio Sync & Incremental Indexing Pipeline (reusing `workflow/config_loader.py` discovery & `parse_yaml()` across `$SEPARATE_WORKSPACE_ROOT/{GameSeeds/*,Apps/*}`, idempotent hash-diff upserts, tombstones for removed IDs, CLI/hook/MCP triggers).
6. Planned Phase-2 Tooling:
   - `mcp/workspace_agent_mcp/server.py` upgrades: expose `"asset_profile"` in `workflow_project_info`, optional `asset-planner` access to `kb_rebuild_index`/`audit_append`.
   - Deterministic CLI/MCP queries: `assets missing`, `assets sync-disk`, `assets validate`.
   - Semantic cross-game MCP tools: `game_kb_asset_search`, `game_kb_match_bundle`, `game_kb_check_reuse`.

- [ ] **Step 2: Update `ASSET_PRODUCTION_WORKFLOW.md`, `GAME_DEV_WORKFLOW.md`, `README.md`, and `docs/GENERIC_AGENTIC_WORKFLOWS.md`**

1. `ASSET_PRODUCTION_WORKFLOW.md`:
   - Add Section 1 showing the 2-role upstream flow (`designer` → `asset-planner` [docs-only manifest/scouting/gap-audits/bundle-vetting] → `creative-producer` [Pilot/QA/Batch → `assets/`]) and M0–M4 milestone tiers.
   - Add a concrete 4-step **"Adapting to a Specific Game"** guide (add `asset_profile` to `workflow/project.yaml`, copy `workflow/templates/asset-manifest.yaml` to `docs/art/asset-manifest.yaml`, optional `workflow/agents/asset-planner.md` addendum, add Direct Access block to `AGENTS.md`, run `python3 scripts/workflow.py check-project`).
   - Add **"Direct Conversational Access"** examples and link `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`.
2. `GAME_DEV_WORKFLOW.md`: update `8 Roles` → `9 Roles` (`Upstream: designer, asset-planner, creative-producer`), noting `asset-planner` owns `docs/art/asset-manifest.yaml` and optional `asset_manifest_ready` gate.
3. `README.md`: update role count (`8` → `9`, adding `asset-planner`), skill count (`8` → `10`), schema list (adding `asset-manifest`), template list (adding `asset-manifest.yaml`), and link `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`.
4. `docs/GENERIC_AGENTIC_WORKFLOWS.md`: update `8 lean, IDE-agnostic roles` → `9 lean, IDE-agnostic roles` (Upstream: `designer`, `asset-planner`, `creative-producer`).

- [ ] **Step 3: Run full verification suite and verify constraints**

Run:
1. `python3 -m unittest discover -s workflow/tests -v`
2. `python3 workflow/cli.py state dry-run`
3. `git diff --name-only main -- mcp/workspace_agent_mcp/server.py`

Expected:
1. All unit tests PASS (zero errors, zero skipped).
2. `state dry-run` exits 0 with `"ok": true`.
3. `mcp/workspace_agent_mcp/server.py` has empty diff (strictly unchanged in Phase 1).

- [ ] **Step 4: Commit Task 5**

```bash
git add docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md ASSET_PRODUCTION_WORKFLOW.md GAME_DEV_WORKFLOW.md README.md docs/GENERIC_AGENTIC_WORKFLOWS.md
git commit -m "docs(workflow): document asset-planner workflow, game adaptation, and vector-db roadmap"
```
