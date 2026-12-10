# Hybrid Agent Knowledge Memory, Scoped Retrieval & Episodic Promotion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a SQLite-first hybrid knowledge memory engine (`SQLite WAL + FTS5 + thin VectorBackend + explicit edges`) with role-scoped 3-stage progressive retrieval, agent-written episodic memory and hybrid promotion-to-Git (covering both `FEATURE_READY` and `ESCALATED` runs), cross-game asset queries, and a zero-migration multimodal upgrade seam across `workflow/` and `mcp/workspace_agent_mcp/`.

**Architecture:** All canonical indexing, chunking, SQL policy scoping, FTS5 lexical search, explicit edges, episodic JSONL staging, promotion logic, CLI, and a stdlib `SqliteBlobVectorBackend` live in `workflow/knowledge/` using Python 3.10+ stdlib only. Optional C/ONNX acceleration (`sqlite-vec` + `fastembed`) lives exclusively in `mcp/workspace_agent_mcp/vector_runtime.py` behind a 4-method `VectorBackend` Protocol with named embedding spaces, while `mcp/workspace_agent_mcp/server.py` preserves all 11 legacy tools and adds 14 role-gated hybrid/episodic/asset tools.

**Tech Stack:** Python 3.10+ stdlib (`sqlite3` with FTS5, `array`, `hashlib`, `hmac`, `fcntl`, `json`, `re`, `pathlib`, `unittest`), JSON Schema Draft 2020-12, stdlib YAML subset (`workflow/config_loader.py:parse_yaml`), optional MCP `.venv` (`mcp>=1.2.0`, `sqlite-vec>=0.1.6`, `fastembed>=0.4.0`).

**Spec:** [`docs/superpowers/specs/2026-12-09-hybrid-knowledge-memory-design.md`](../specs/2026-12-09-hybrid-knowledge-memory-design.md)

## Global Constraints

- **Workspace scope:** Modify files strictly inside `/Users/tudorserban/Work/Separate/AgentWorkflowAdaptations`.
- **Zero external runtime dependencies under `workflow/`:** Python 3.10+ standard library only for all code and tests under `workflow/`; `python3 -m unittest discover -s workflow/tests -v` must pass with zero third-party packages installed.
- **Stdlib YAML subset only:** All YAML edits (`workflow/policies/access-policy.yaml`, `workflow/templates/project.*.yaml`) must parse cleanly via `workflow/config_loader.py:parse_yaml()` (no `|`/`>` multiline block scalars, no anchors/aliases).
- **Backward compatibility:** All 43 existing unit tests, legacy `kb-index` (`docs/strategic/_index/manifest.json`), all 11 existing MCP tool signatures (`kb_search`, `kb_get`, etc.), and repos with `knowledge_index.enabled: false` (e.g., `RationalInsanity`) must keep passing with zero regressions.
- **Multi-process & path safety:** SQLite opened with `WAL`, `synchronous=NORMAL`, `busy_timeout=5000`, `foreign_keys=ON`; `episodic.jsonl` appends locked with `fcntl.flock` (POSIX); all repo/workspace paths validated against traversal and symlink escapes.
- **Git safety:** Honor `workflow-flags.yaml` (`GIT_ENABLED: true`, `GIT_REQUIRE_FEATURE_BRANCH: true`, `GIT_TARGET_BRANCH: "main"`) — work on feature branch `feat/hybrid-knowledge-memory`, never commit directly to `main`, and promotion tools stay strictly filesystem-only.

## Review Focus

1. **FTS5 syntax crash on engineering symbols & punctuation:** Queries like `CoreEngine::DeterministicRNG`, `misspellcasters:sfx:spell-01`, `"unclosed quote`, or `AND OR NOT ()` must never raise `sqlite3.OperationalError` and must still return exact identifier matches (pinned in Task 5).
2. **Store split-brain vs. test-directory isolation in `resolve_kb_dir`:** Invoking CLI/FSM from a sibling repo physically under `workflow_root.parent` (`Separate/GameSeeds/<game>`) must share `Separate/.workflow-kb/` with MCP, while running tests on `/tmp/...` using the real `WORKFLOW_ROOT` must stay strictly isolated in `<repo>/.workflow-kb/` and never touch a real workspace `.workflow-kb/` (pinned in Task 2).
3. **IDOR & `scope_token` escalation/tampering:** Passing an out-of-scope `chunk_id` directly to `kb_fetch`, supplying a tampered/expired `scope_token`, or requesting wider `role`/`project_id`/`cross_project_read`/`allowed_doc_types`/`allowed_kb_levels` alongside a narrower `scope_token` must be denied cleanly with zero data leakage (pinned in Tasks 4 & 5).
4. **Malformed Markdown, invalid `asset-manifest.yaml`, and YAML promotion corruption:** `# comments` inside fenced code blocks, malformed frontmatter, one repo failing `validate_asset_manifest_dict` during portfolio sync, or `promote_draft(..., apply=True)` targeting `.yaml`/`.yml` must fail safely or isolate per repo without corrupting the DB or other repos (pinned in Tasks 3 & 6).
5. **Episodic replay, failure/escalation promotion & target existence:** Deleting `knowledge.db` and rebuilding must replay `episodic.jsonl` (preserving `reuse_count`, `promoted`, `retracted`, `expired`); `fail_feature` reaching `ESCALATED` must emit `episodic_promotion_summary` only when active notes exist for that `feature_id`; `promote_mark` must reject nonexistent `promoted_to_relative` files on disk (pinned in Tasks 6 & 8).

---

## File Structure Map

- **Task 1 — Config, Policy, Schema & Gitignore:**
  - Modify: `.gitignore`, `workflow/policies/access-policy.yaml`, `workflow/schemas/project-config.schema.json`, `workflow/config_loader.py`, `workflow/tools/check_project.py`, `workflow/templates/project.game.yaml`, `workflow/templates/project.library.yaml`, `workflow/templates/project.android.yaml`
  - Test: `workflow/tests/test_config_loader.py`
- **Task 2 — Store Locator, SQLite WAL Schema & `VectorBackend`:**
  - Create: `workflow/knowledge/__init__.py`, `workflow/knowledge/schema.py`, `workflow/knowledge/vector_backend.py`, `workflow/tests/test_knowledge_store.py`
- **Task 3 — Structure-Aware Chunkers & Incremental Indexer:**
  - Create: `workflow/knowledge/chunkers.py`, `workflow/knowledge/indexer.py`, `workflow/tests/test_knowledge_indexer.py`
- **Task 4 — Read-Scope Policy Compiler & Signed `scope_token`:**
  - Create: `workflow/knowledge/policy.py`, `workflow/tests/test_knowledge_policy.py`
- **Task 5 — Progressive Hybrid Query & Cross-Game Asset Engine:**
  - Create: `workflow/knowledge/query.py`, `workflow/tests/test_knowledge_query.py`
- **Task 6 — Episodic Staging Log, Hybrid Promotion & FSM Hooks:**
  - Create: `workflow/knowledge/episodic.py`, `workflow/knowledge/promotion.py`, `workflow/tests/test_knowledge_episodic_promotion.py`
  - Modify: `workflow/orchestrator/state_machine.py`
- **Task 7 — V2 CLI (`kb`) & Optional MCP Vector Runtime:**
  - Create: `workflow/tools/kb_cli.py`, `mcp/workspace_agent_mcp/vector_runtime.py`, `mcp/workspace_agent_mcp/requirements-vectors.txt`, `workflow/tests/test_kb_cli.py`
  - Modify: `workflow/cli.py`
- **Task 8 — MCP Server Tools, Skills, Playbooks & Regression Verification:**
  - Modify: `mcp/workspace_agent_mcp/server.py`, `mcp/workspace_agent_mcp/README.md`, `skills/knowledge-base-management/SKILL.md`, `docs/STRATEGIC_KB_HIERARCHY.md`, `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`, `README.md`, `workflow/tests/test_mcp_handlers.py`

---

### Task 1: Config, Read-Scope Policy, Schema & `.gitignore` Foundation

**Files:**
- Modify: `.gitignore:1-7`
- Modify: `workflow/policies/access-policy.yaml:8-54`
- Modify: `workflow/schemas/project-config.schema.json:52-135`
- Modify: `workflow/config_loader.py:27-73,401-430,522-578`
- Modify: `workflow/tools/check_project.py:19-38,130-217,466-560`
- Modify: `workflow/templates/project.game.yaml`, `workflow/templates/project.library.yaml`, `workflow/templates/project.android.yaml`
- Test: `workflow/tests/test_config_loader.py`

**Interfaces:**
- Consumes: `workflow.config_loader.parse_yaml`, `workflow.tools.validate_handoff.normalize_repo_path`
- Produces:
  - `workflow.config_loader.DEFAULT_KNOWLEDGE_MEMORY: dict[str, Any]` (`enabled: None`, `vector_backend: "sqlite_vec"`, `modalities: ["text"]`, `index_interfaces: True`, `interface_roots: ["src/interfaces", "core/interfaces", "ffi", "workflow/schemas"]`, `episodic_ttl_days: 30`)
  - `load_project_config(...)["knowledge_memory"]` (with `enabled` inheriting `knowledge_index.enabled` when omitted)
  - `load_project_config(...)["roles"][role]["knowledge_read"]` (5 keys: `cross_project_read`, `allowed_doc_types`, `allowed_kb_levels`, `include_episodic`, `max_fetch_tokens`, overridable via `access_overrides.<role>.knowledge_read`)
  - `check_project.validate_project_config_dict(raw)` and `audit_project(...)` validating `knowledge_memory` and `access_overrides.<role>.knowledge_read`, emitting non-blocking warnings for uninstalled `"lancedb"` / `"image"` / `"audio"` selections.

- [ ] **Step 1: Create feature branch and commit approved spec & plan**

Run:
```bash
git checkout -b feat/hybrid-knowledge-memory
git add docs/superpowers/specs/2026-12-09-hybrid-knowledge-memory-design.md docs/superpowers/plans/2026-12-10-hybrid-knowledge-memory.md
git commit -m "docs(spec): add hybrid knowledge memory design spec and plan"
```
Expected: Branch is `feat/hybrid-knowledge-memory` and both docs are committed cleanly.

- [ ] **Step 2: Write failing tests in `workflow/tests/test_config_loader.py`**

Add tests asserting:
1. `test_knowledge_memory_defaults_inheritance_and_role_read_profiles`:
   - Repo omitting `knowledge_memory` with `knowledge_index.enabled: false` resolves `cfg["knowledge_memory"]["enabled"] is False`.
   - Repo omitting `knowledge_memory` with default `knowledge_index` resolves `enabled is True`, `vector_backend == "sqlite_vec"`, `modalities == ["text"]`, `episodic_ttl_days == 30`.
   - All 9 roles in `cfg["roles"]` contain `knowledge_read` matching Spec §5.6 (e.g., `implementer`: `cross_project_read == "none"`, `allowed_kb_levels == ["L3", "interface", "episodic"]`, `max_fetch_tokens == 2500`; `asset-planner`: `cross_project_read == "portfolio"`, `max_fetch_tokens == 6000`).
   - `access_overrides.implementer.knowledge_read` overrides `max_fetch_tokens` and `allowed_kb_levels` cleanly without mutating sibling roles.
2. `test_knowledge_memory_validation_errors_and_multimodal_warnings`:
   - Unknown keys in `knowledge_memory`, invalid `vector_backend`, invalid `modalities`, `bool` or `< 1` `episodic_ttl_days`, unsafe `interface_roots` (`../escape`), or invalid `allowed_kb_levels` in `access_overrides.<role>.knowledge_read` fail `validate_project_config_dict`.
   - Valid opt-in `vector_backend: "lancedb"` or `modalities: ["text", "image"]` passes `validate_project_config_dict` with `[]` errors and produces non-blocking `warnings` in `audit_project(...)`.

- [ ] **Step 3: Run targeted tests to verify failure**

Run: `python3 -m unittest workflow.tests.test_config_loader -v`
Expected: FAIL (`KeyError: 'knowledge_memory'` / missing `knowledge_read`).

- [ ] **Step 4: Update `.gitignore`, `access-policy.yaml`, `project-config.schema.json`, `config_loader.py`, `check_project.py`, and starter templates**

- Append `.workflow-kb/` to `.gitignore`.
- Add `knowledge_read` block (all 5 fields from Spec §5.6) to all 9 roles in `workflow/policies/access-policy.yaml` using inline lists compatible with `parse_yaml()`.
- Add `knowledge_memory` and `access_overrides.<role>.knowledge_read` definitions to `workflow/schemas/project-config.schema.json` (valid `vector_backend`: `["none", "sqlite_blob", "sqlite_vec", "lancedb"]`; valid `modalities`: `["text", "image", "audio"]`; valid `allowed_kb_levels`: `["*", "L0", "L1", "L2", "L3", "asset", "interface", "episodic"]`; valid `cross_project_read`: `["none", "universe", "portfolio"]`).
- Update `workflow/config_loader.py`: add `DEFAULT_KNOWLEDGE_MEMORY`, merge `knowledge_memory` (inheriting `kb_cfg["enabled"]` when `enabled` is not explicitly set), and merge `ov["knowledge_read"]` inside `_apply_access_overrides`.
- Update `workflow/tools/check_project.py`: validate `knowledge_memory` and `access_overrides.<role>.knowledge_read` in `validate_project_config_dict`, and add non-blocking opt-in runtime warnings in `audit_project` when `vector_backend == "lancedb"` or any modality outside `{"text"}` is requested (returning `"knowledge_memory_enabled"` boolean in audit result).
- Add default `knowledge_memory` section (`enabled: true`, `vector_backend: "sqlite_vec"`, `modalities: ["text"]`) to `workflow/templates/project.{game,library,android}.yaml`.

- [ ] **Step 5: Run full test suite to verify pass and backward compatibility**

Run: `python3 -m unittest discover -s workflow/tests -v`
Expected: All existing 43 tests + new config/policy tests PASS with zero warnings on templates.

- [ ] **Step 6: Commit Task 1**

```bash
git add .gitignore workflow/policies/access-policy.yaml workflow/schemas/project-config.schema.json workflow/config_loader.py workflow/tools/check_project.py workflow/templates/project.game.yaml workflow/templates/project.library.yaml workflow/templates/project.android.yaml workflow/tests/test_config_loader.py
git commit -m "feat(kb): add knowledge_memory config, role read-scope policy, and schema validation"
```

---

### Task 2: Store Locator, SQLite WAL Schema & Pluggable `VectorBackend` Core

**Files:**
- Create: `workflow/knowledge/__init__.py`
- Create: `workflow/knowledge/schema.py`
- Create: `workflow/knowledge/vector_backend.py`
- Create: `workflow/tests/test_knowledge_store.py`

**Interfaces:**
- Consumes: `workflow.config_loader.is_submodule_layout`
- Produces:
  - `workflow.knowledge.schema.resolve_kb_dir(repo_root: Path | None = None, *, workspace_root: Path | None = None, workflow_root: Path | None = None, explicit_kb_dir: Path | None = None, env: Mapping[str, str] | None = None) -> Path`
  - `workflow.knowledge.schema.kb_paths(kb_dir: Path) -> dict[str, Path]` (keys: `"kb_dir"`, `"db_path"`, `"episodic_path"`, `"scope_key_path"`)
  - `workflow.knowledge.schema.open_kb_connection(db_path: Path) -> sqlite3.Connection` (WAL, `busy_timeout=5000`, `foreign_keys=ON`, `row_factory=sqlite3.Row`, initializes all tables/indexes from Spec §5.3)
  - `workflow.knowledge.vector_backend.Embedder` (Protocol: `space_id`, `modality`, `model_id`, `dims`, `embed_texts(texts: list[str]) -> list[list[float]]`)
  - `workflow.knowledge.vector_backend.VectorBackend` (Protocol: `backend_name`, `ensure_space(...)`, `upsert(...)`, `delete(...)`, `search_filtered(...)`, `list_spaces()`)
  - `workflow.knowledge.vector_backend.NoopVectorBackend`
  - `workflow.knowledge.vector_backend.SqliteBlobVectorBackend(conn: sqlite3.Connection)`
  - `workflow.knowledge.vector_backend.normalize_vector(vec: Sequence[float]) -> list[float]`

- [ ] **Step 1: Write failing tests in `workflow/tests/test_knowledge_store.py`**

Add tests asserting:
1. `test_resolve_kb_dir_precedence_and_tmp_isolation` *(pins Review Focus #2)*:
   - `explicit_kb_dir` beats `AGENT_WORKFLOW_KB_DIR`, `workspace_root`, and auto-discovery.
   - `AGENT_WORKFLOW_KB_DIR` beats `SEPARATE_WORKSPACE_ROOT` and auto-discovery.
   - `workspace_root` / `SEPARATE_WORKSPACE_ROOT` applies when `repo_root` is `None` or inside `workspace_root`, and is IGNORED when `repo_root` is outside (e.g., `/tmp/isolated`).
   - Sibling repo `<ws>/GameSeeds/Demo` with non-submodule `<ws>/AgentWorkflowAdaptations` auto-discovers `<ws>/.workflow-kb`.
   - Submodule repo `<repo>/external/AgentWorkflowAdaptations` or `/tmp/test_repo` using the real `WORKFLOW_ROOT` resolves strictly to `<repo>/.workflow-kb`.
2. `test_open_kb_connection_initializes_wal_schema_and_fts5`:
   - Verifies `PRAGMA journal_mode` == `"wal"`, `PRAGMA foreign_keys` == `1`, and all 9 tables exist (`kb_meta`, `indexed_files`, `chunks`, `chunks_fts`, `chunk_tags`, `chunk_edges`, `episodic_notes`, `embedding_spaces`, `chunk_vectors`).
   - Inserting a chunk and deleting it cascades `chunk_tags`, `chunk_edges`, and `chunk_vectors`.
3. `test_sqlite_blob_vector_backend_multi_space_and_candidate_filtering`:
   - `ensure_space("text_default", "text", "mock-text", 3)` and `ensure_space("image_siglip", "image", "mock-img", 4)` coexist cleanly in `list_spaces()`.
   - `upsert` + `search_filtered` restricts results strictly to `candidate_chunk_ids`, returns descending cosine scores (`~1.0` for identical vector), and `delete` removes only target `space_id` vectors.
   - `NoopVectorBackend` returns `[]` from `search_filtered` and `0` from `upsert`/`delete`.

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest workflow.tests.test_knowledge_store -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'workflow.knowledge'`).

- [ ] **Step 3: Implement `workflow/knowledge/__init__.py`, `schema.py`, and `vector_backend.py`**

- Implement `resolve_kb_dir` following exact 4-tier precedence in Spec §5.2 (`_is_within(child, parent)` via `.resolve().relative_to(...)`).
- Implement `open_kb_connection` with exact DDL from Spec §5.3 (including indexes on `(project_id, doc_type, kb_level)`, `(universe)`, `(module_id)`, `(feature_id)`, `(asset_status, medium)`, `(dst_chunk_id)`).
- Implement `NoopVectorBackend` and `SqliteBlobVectorBackend` using `array('f')` little-endian serialization (`tobytes()`/`frombytes()`), L2 normalization, and dot-product ranking over `candidate_chunk_ids`.

- [ ] **Step 4: Run tests to verify pass**

Run: `python3 -m unittest workflow.tests.test_knowledge_store -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 2**

```bash
git add workflow/knowledge/__init__.py workflow/knowledge/schema.py workflow/knowledge/vector_backend.py workflow/tests/test_knowledge_store.py
git commit -m "feat(kb): add shared store locator, SQLite WAL schema, and VectorBackend core"
```

---

### Task 3: Structure-Aware Chunkers & Incremental Portfolio Indexer

**Files:**
- Create: `workflow/knowledge/chunkers.py`
- Create: `workflow/knowledge/indexer.py`
- Create: `workflow/tests/test_knowledge_indexer.py`

**Interfaces:**
- Consumes: `workflow.config_loader.load_project_config`, `workflow.config_loader.parse_yaml`, `workflow.tools.check_project.validate_asset_manifest_dict`, `workflow.knowledge.schema.*`, `workflow.knowledge.vector_backend.{Embedder, VectorBackend, NoopVectorBackend}`
- Produces:
  - `workflow.knowledge.chunkers.ChunkRecord` (dataclass matching `chunks` columns + `tags: list[tuple[str, str]]` + `edges: list[tuple[str, str]]`)
  - `workflow.knowledge.chunkers.chunk_markdown_file(repo_root: Path, file_path: Path, cfg: dict[str, Any], *, scan_tag: str = "") -> list[ChunkRecord]`
  - `workflow.knowledge.chunkers.chunk_asset_manifest(repo_root: Path, cfg: dict[str, Any]) -> tuple[list[ChunkRecord], list[str]]` (returns `(chunks, errors)`)
  - `workflow.knowledge.chunkers.chunk_interface_file(repo_root: Path, file_path: Path, cfg: dict[str, Any]) -> list[ChunkRecord]`
  - `workflow.knowledge.indexer.index_repo(repo_root: Path, *, kb_dir: Path | None = None, workflow_root: Path | None = None, config: dict[str, Any] | None = None, full: bool = False, vector_backend: VectorBackend | None = None, embedder: Embedder | None = None) -> dict[str, Any]`
  - `workflow.knowledge.indexer.index_workspace(workspace_root: Path, *, kb_dir: Path | None = None, workflow_root: Path | None = None, full: bool = False, vector_backend: VectorBackend | None = None, embedder: Embedder | None = None) -> dict[str, Any]`

- [ ] **Step 1: Write failing tests in `workflow/tests/test_knowledge_indexer.py`**

Add tests asserting:
1. `test_markdown_chunker_headings_fenced_code_duplicates_splits_and_edges` *(pins Review Focus #4)*:
   - Ignores `# fake heading` inside ` ```python ... ``` ` and `~~~` fenced blocks.
   - Handles malformed frontmatter gracefully without crashing; parses valid frontmatter (`summary`, `module_id`, `supersedes`, `depends_on`, `tags`).
   - Disambiguates duplicate headings (`~2`) and splits sections > 3,600 chars into `#p1`, `#p2` sub-chunks with `parent_chunk_id` set.
   - Classifies `docs/strategic/INDEX.md` → `L0`/`strategic_doc`, `docs/strategic/pillars/p.md` → `L1`, `docs/strategic/topics/t.md` → `L2`, `docs/adr/a.md` → `L3`/`adr`, `specs/feat-1/spec.md` → `L3`/`spec` with `feature_id == "feat-1"`.
   - Extracts `LINKS_TO`, `SUPERSEDES`, `DEPENDS_ON`, and `REFERENCES_ASSET` edges.
2. `test_asset_manifest_chunker_canonical_embedding_and_error_isolation` *(pins Review Focus #4)*:
   - Valid `docs/art/asset-manifest.yaml` emits `game_asset` chunks (`chunk_id == asset.id`) whose `embed_text` follows `ASSET_MEMORY_VECTOR_DB_ROADMAP.md` §3 and **excludes** volatile fields (`status`, `estimated_cost_usd`, `repo_paths`, `updated_at`, `price_usd`), while populating all 18 metadata fields + `media_refs` + `game_asset_profile` chunk (`<project_id>:asset_profile`).
   - Invalid manifest in one repo during `index_workspace` records an error in that repo's report, skips asset ingestion for that repo, and still indexes all healthy sibling repos cleanly.
3. `test_interface_chunker_cpp_headers_and_json_schemas`:
   - Extracts `namespace`/`class`/`struct` declarations from `core/interfaces/rng.hpp` and `$defs` from JSON schemas as `doc_type == "interface_contract"`, `kb_level == "interface"`.
4. `test_incremental_sync_tombstones_vector_sync_and_disabled_repo`:
   - First `index_repo` inserts chunks + vectors (with a deterministic mock `Embedder` + `SqliteBlobVectorBackend`).
   - Second `index_repo` with no changes reports `files_skipped > 0`, `chunks_upserted == 0`, zero re-embeds.
   - Modifying one section re-embeds only the changed `content_hash` chunk; deleting a file removes its `indexed_files`, `chunks`, `chunks_fts`, and vector rows.
   - Repo with `knowledge_index.enabled: false` (and no explicit `knowledge_memory.enabled: true`) skips cleanly (`skipped: True`).

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest workflow.tests.test_knowledge_indexer -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `workflow/knowledge/chunkers.py` and `workflow/knowledge/indexer.py`**

- Follow exact chunk ID formats, `doc_type` / `kb_level` mappings, 3,600-char paragraph split threshold, 18 asset metadata fields, and canonical embedding template from Spec §5.3 & §5.5 (`docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md` §§2–4).
- In `indexer.py`: discover portfolio repos (`GameSeeds/*`, `Apps/*`, `CoreEngine`, and `AgentWorkflowAdaptations` itself when present under `workspace_root`), compute `file_sha256`, skip unchanged files unless `full=True`, upsert changed `content_hash` chunks + FTS5 + tags + edges inside transactions, tombstone deleted files/chunks (never deleting `authority = 'episodic'` chunks during canonical file sync!), resolve `chunk_edges.dst_chunk_id`, and sync vectors for changed/deleted chunks via `VectorBackend`.

- [ ] **Step 4: Run tests to verify pass**

Run: `python3 -m unittest workflow.tests.test_knowledge_indexer -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 3**

```bash
git add workflow/knowledge/chunkers.py workflow/knowledge/indexer.py workflow/tests/test_knowledge_indexer.py
git commit -m "feat(kb): add structure-aware chunkers and incremental portfolio indexer"
```

---

### Task 4: Role Read-Scope Policy Compiler & Signed `scope_token`

**Files:**
- Create: `workflow/knowledge/policy.py`
- Create: `workflow/tests/test_knowledge_policy.py`

**Interfaces:**
- Consumes: `workflow.config_loader.load_project_config`, `workflow.knowledge.schema.kb_paths`
- Produces:
  - `workflow.knowledge.policy.CROSS_PROJECT_ORDER: dict[str, int]` (`{"none": 0, "universe": 1, "portfolio": 2}`)
  - `workflow.knowledge.policy.ScopeContext` (dataclass: `role`, `project_id`, `universe`, `cross_project_read`, `allowed_doc_types`, `allowed_kb_levels`, `include_episodic`, `max_fetch_tokens`, `module_id`, `feature_id`, `token_bound: bool`)
  - `workflow.knowledge.policy.mint_scope_token(kb_dir: Path, *, minter_role: str, target_role: str, project_id: str, config: dict[str, Any], universe: str | None = None, cross_project_read: str | None = None, module_id: str | None = None, feature_id: str | None = None, allowed_doc_types: list[str] | None = None, allowed_kb_levels: list[str] | None = None, max_fetch_tokens: int | None = None, ttl_minutes: int = 120) -> dict[str, Any]`
  - `workflow.knowledge.policy.verify_scope_token(kb_dir: Path, token: str) -> dict[str, Any]`
  - `workflow.knowledge.policy.resolve_scope(agent_role: str, config: dict[str, Any], *, kb_dir: Path | None = None, project_id: str | None = None, universe: str | None = None, module_id: str | None = None, feature_id: str | None = None, scope_token: str | None = None) -> ScopeContext`
  - `workflow.knowledge.policy.compile_scope_sql(scope: ScopeContext, *, allow_cross_project_episodic: bool = False, table_alias: str = "c") -> tuple[str, dict[str, Any]]`

- [ ] **Step 1: Write failing tests in `workflow/tests/test_knowledge_policy.py`**

Add tests asserting:
1. `test_compile_scope_sql_role_profiles_and_module_isolation`:
   - `implementer` (`cross_project_read="none"`) requires `project_id` (raises `ValueError` if missing), restricts `doc_type`, `kb_level` (`L3`, `interface`, `episodic`), and when `module_id="physics"` matches `(c.module_id = :scope_module_id OR c.module_id IS NULL)` on `interface_contract`/`spec`/`episodic_note`.
   - `planner` (`cross_project_read="universe"`) permits active project, matching `universe`, and `coreengine`, while keeping `episodic_note` restricted to active `project_id`.
   - `asset-planner` (`cross_project_read="portfolio"`) allows cross-project chunks within its allowed doc types/levels.
2. `test_scope_token_mint_verify_tamper_expiry_and_non_widening` *(pins Review Focus #3)*:
   - Non-`coordinator` caller rejected by `mint_scope_token` (`PermissionError`).
   - Minted token creates `.scope_key` with `0o600` permissions on POSIX; tampered payload or expired `exp` raises `ValueError`.
   - `cross_project_read` defaults to `"none"` when pinned to `project_id` and is capped at `role_policy.cross_project_read` (minting `"portfolio"` for `implementer` caps to `"none"`).
   - Passing a wider `agent_role="coordinator"`, different `project_id`, or different `module_id` alongside an `implementer` `scope_token` rejects or clamps strictly to token claims—never widens!

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest workflow.tests.test_knowledge_policy -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `workflow/knowledge/policy.py`**

- Use stdlib `secrets.token_bytes(32)`, `os.chmod(..., 0o600)`, `hmac.new(..., hashlib.sha256)`, `hmac.compare_digest`, and URL-safe base64 `<payload_b64>.<sig_b64>`.
- Ensure `compile_scope_sql` produces strictly parameterized SQL fragments (`:scope_*` named binds) covering project/universe/portfolio, `allowed_doc_types`, `allowed_kb_levels`, `include_episodic`, episodic cross-project guard, and `module_id` narrowing.

- [ ] **Step 4: Run tests to verify pass**

Run: `python3 -m unittest workflow.tests.test_knowledge_policy -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 4**

```bash
git add workflow/knowledge/policy.py workflow/tests/test_knowledge_policy.py
git commit -m "feat(kb): add role read-scope SQL compiler and signed scope_token enforcement"
```

---

### Task 5: Progressive Hybrid Query Engine & Cross-Game Asset Queries

**Files:**
- Create: `workflow/knowledge/query.py`
- Create: `workflow/tests/test_knowledge_query.py`

**Interfaces:**
- Consumes: `workflow.knowledge.schema.*`, `workflow.knowledge.vector_backend.*`, `workflow.knowledge.policy.*`
- Produces:
  - `workflow.knowledge.query.sanitize_fts_query(raw_query: str) -> str`
  - `workflow.knowledge.query.kb_toc(conn: sqlite3.Connection, scope: ScopeContext, *, project_id: str | None = None) -> dict[str, Any]`
  - `workflow.knowledge.query.kb_query(conn: sqlite3.Connection, scope: ScopeContext, query: str, *, filters: dict[str, Any] | None = None, limit: int = 10, mode: str = "hybrid", space_id: str = "text_default", vector_backend: VectorBackend | None = None, embedder: Embedder | None = None) -> dict[str, Any]`
  - `workflow.knowledge.query.kb_fetch(conn: sqlite3.Connection, scope: ScopeContext, chunk_ids: list[str], *, token_budget: int | None = None, include_neighbors: str = "", on_episodic_fetch: Callable[[list[str]], None] | None = None) -> dict[str, Any]`
  - `workflow.knowledge.query.kb_asset_search(conn: sqlite3.Connection, scope: ScopeContext, query: str, *, filters: dict[str, Any] | None = None, limit: int = 10, vector_backend: VectorBackend | None = None, embedder: Embedder | None = None) -> dict[str, Any]`
  - `workflow.knowledge.query.kb_match_bundle(conn: sqlite3.Connection, scope: ScopeContext, bundle_summary: str, *, license_name: str | None = None, engine: str | None = None, project_id: str | None = None, target_tiers: list[str] | None = None, limit: int = 15, vector_backend: VectorBackend | None = None, embedder: Embedder | None = None) -> dict[str, Any]`
  - `workflow.knowledge.query.kb_check_reuse(conn: sqlite3.Connection, scope: ScopeContext, asset_id: str, *, direction: str = "auto", limit: int = 10, vector_backend: VectorBackend | None = None, embedder: Embedder | None = None) -> dict[str, Any]`

- [ ] **Step 1: Write failing tests in `workflow/tests/test_knowledge_query.py`**

Add tests asserting:
1. `test_fts_sanitizer_handles_symbols_and_operator_edge_cases` *(pins Review Focus #1)*:
   - Queries `"CoreEngine::DeterministicRNG"`, `"misspellcasters:sfx:spell-01"`, `'"unclosed quote'`, `"AND OR NOT ()"`, and `""` execute via `kb_query` without `sqlite3.OperationalError`, and symbol queries return their exact matching chunks.
2. `test_progressive_toc_hybrid_rrf_and_authority_ranking`:
   - `kb_toc` returns compact project/doc_type counts and L0/L1 pointers respecting `scope`.
   - `kb_query` returns compact cards (`chunk_id`, `authority`, `badge`, `summary`, `est_tokens`, `score`, `edge_count`—no full `body`), fuses FTS5 + `SqliteBlobVectorBackend` via RRF (`k=60`, `w_fts=0.55`, `w_vec=0.45`), and ranks equal-match `canonical` (`1.0`) above `episodic` (`0.85`, with `badge == "[EPISODIC — unverified]"`).
3. `test_kb_fetch_idor_denial_token_budget_neighbors_and_citation_callback` *(pins Review Focus #3)*:
   - Requesting an out-of-scope `chunk_id` puts it in `denied_ids` and omits its body.
   - `token_budget` caps returned chunks and lists overflow in `omitted_ids`; a single chunk exceeding budget returns truncated with `truncated: True`.
   - `include_neighbors="parent"` attaches parent breadcrumb+summary; `include_neighbors="edges_1hop"` attaches scoped resolved 1-hop linked cards only.
   - Fetching an `episodic_note` invokes `on_episodic_fetch([note_id])`.
4. `test_asset_search_match_bundle_and_bidirectional_check_reuse_permanence`:
   - `kb_asset_search` filters by `medium`, `milestone_tier`, `asset_status`, `license`, `has_repo_files`, `tags`, `style_tags`.
   - `kb_match_bundle` matches against `missing`/`tier0_placeholder` assets and rejects target games whose `asset_profile.disallowed_licenses` includes `license_name`.
   - `kb_check_reuse` runs inbound for `missing` source and outbound for `ready` source; hard-filters `permanence_scope == "universe"` to same `universe`; hard-excludes other games' `permanence_scope == "game"` unless same `universe` + `permanence_ref` (with `adaptation_warning` set).

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest workflow.tests.test_knowledge_query -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `workflow/knowledge/query.py`**

- Implement safe FTS5 token quoting (quoting any token containing non-alphanumeric chars or FTS5 reserved keywords `AND`/`OR`/`NOT`/`NEAR`, joining safely for match + fallback OR query if strict AND returns 0 hits).
- Always run hard SQL pre-filter first (`compile_scope_sql` + explicit metadata filters) to obtain `candidate_chunk_ids`, then score only inside that set via FTS5 + `VectorBackend.search_filtered` + RRF.
- Implement `kb_check_reuse` bidirectional branching and Dual-Level Permanence SQL/post-check rules from Spec §5.7.4.

- [ ] **Step 4: Run tests to verify pass**

Run: `python3 -m unittest workflow.tests.test_knowledge_query -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 5**

```bash
git add workflow/knowledge/query.py workflow/tests/test_knowledge_query.py
git commit -m "feat(kb): add progressive hybrid retrieval, FTS5 sanitizer, and asset reuse queries"
```

---

### Task 6: Episodic Staging Log, Hybrid Promotion-to-Git & FSM Hooks

**Files:**
- Create: `workflow/knowledge/episodic.py`
- Create: `workflow/knowledge/promotion.py`
- Modify: `workflow/knowledge/indexer.py`
- Modify: `workflow/orchestrator/state_machine.py:251-390`
- Create: `workflow/tests/test_knowledge_episodic_promotion.py`

**Interfaces:**
- Consumes: `workflow.config_loader.load_project_config`, `workflow.tools.validate_handoff.normalize_repo_path`, `workflow.knowledge.schema.*`, `workflow.knowledge.policy.*`, `workflow.knowledge.vector_backend.*`
- Produces:
  - `workflow.knowledge.episodic.VALID_NOTE_KINDS` (`gotcha`, `debugging_lesson`, `decision_candidate`, `interface_note`, `asset_note`, `failure_postmortem`)
  - `workflow.knowledge.episodic.write_note(kb_dir: Path, *, author_role: str, project_id: str, kind: str, title: str, body: str, project_name: str = "", project_type: str = "game", universe: str | None = None, module_id: str | None = None, feature_id: str | None = None, run_id: str | None = None, evidence: str = "", tags: list[str] | None = None, ttl_days: int | None = None, promotion_candidate: bool = False, suggested_target: str = "", vector_backend: VectorBackend | None = None, embedder: Embedder | None = None) -> dict[str, Any]`
  - `workflow.knowledge.episodic.record_citations(kb_dir: Path, note_ids: list[str]) -> int`
  - `workflow.knowledge.episodic.retract_note(kb_dir: Path, *, agent_role: str, note_id: str, reason: str, vector_backend: VectorBackend | None = None) -> dict[str, Any]`
  - `workflow.knowledge.episodic.replay_episodic_log(kb_dir: Path, conn: sqlite3.Connection, *, vector_backend: VectorBackend | None = None, embedder: Embedder | None = None) -> dict[str, int]`
  - `workflow.knowledge.episodic.gc_expired(kb_dir: Path, *, now_utc: datetime | None = None, vector_backend: VectorBackend | None = None) -> dict[str, Any]`
  - `workflow.knowledge.promotion.build_feature_promotion_summary(kb_dir: Path, project_id: str, feature_id: str) -> dict[str, Any] | None`
  - `workflow.knowledge.promotion.promote_queue(kb_dir: Path, scope: ScopeContext, *, project_id: str | None = None, feature_id: str | None = None, limit: int = 20) -> dict[str, Any]`
  - `workflow.knowledge.promotion.promote_draft(kb_dir: Path, *, agent_role: str, repo_root: Path, note_ids: list[str], target_relative: str, config: dict[str, Any], apply: bool = False, write_mode: str = "append") -> dict[str, Any]`
  - `workflow.knowledge.promotion.promote_mark(kb_dir: Path, *, agent_role: str, repo_root: Path, note_ids: list[str], promoted_to_relative: str, vector_backend: VectorBackend | None = None) -> dict[str, Any]`
  - Updated `state_machine.advance_feature(..., kb_dir: Path | None = None)` and `state_machine.fail_feature(..., kb_dir: Path | None = None)`.

- [ ] **Step 1: Write failing tests in `workflow/tests/test_knowledge_episodic_promotion.py`**

Add tests asserting:
1. `test_episodic_write_cite_retract_ttl_gc_and_full_db_rebuild_replay` *(pins Review Focus #5)*:
   - `write_note` appends to `episodic.jsonl`, inserts into `episodic_notes` + `chunks` (`authority == "episodic"`) + `chunks_fts`; default TTL is 30d for `gotcha` and 60d for `failure_postmortem`.
   - `kb_fetch` with `on_episodic_fetch=lambda ids: record_citations(kb_dir, ids)` increments `reuse_count`.
   - `retract_note` rejects unrelated `implementer` (`PermissionError`), allows original author or steward (`coordinator`/`designer`/`workflow-architect`).
   - `gc_expired(now_utc=future)` marks expired notes and removes them from `chunks`/`chunks_fts`.
   - Deleting `knowledge.db` and running `replay_episodic_log` restores exact `reuse_count`, `retracted`, `promoted`, and active chunks cleanly.
2. `test_promote_queue_draft_versioning_yaml_guard_and_mark_verification` *(pins Review Focus #4 & #5)*:
   - `promote_queue` enforces `scope` and scores `promotion_candidate` + `failure_postmortem` + `reuse_count` + near-expiry per Spec §5.8.
   - `promote_draft` enforces strict `access-policy.yaml` `can_write`/`forbidden_write` (blocks `implementer` writing to `docs/adr/`).
   - `promote_draft(..., target_relative="docs/art/asset-manifest.yaml", apply=True)` rejects with draft-only YAML guidance; `apply=False` returns YAML snippet.
   - `promote_draft(..., apply=True, write_mode="append")` appends to existing Markdown without overwriting; `write_mode="new_version"` writes sibling `<stem>-v1.1.md` with `supersedes:` frontmatter and returns `effective_target_relative`.
   - `promote_mark` rejects nonexistent `promoted_to_relative` file on disk; succeeds once file exists, updates `status == "promoted"`, removes active episodic chunk, and records `PROMOTED_TO` edge.
3. `test_fsm_hooks_attach_promotion_summary_on_feature_ready_and_escalated_only_when_notes_exist` *(pins Review Focus #5)*:
   - Advancing to `FEATURE_READY` or failing into `ESCALATED` with **no** episodic notes returns a state dict with NO `"episodic_promotion_summary"` key (backward compatible!).
   - With active episodic notes for `feature_id`, BOTH `advance_feature` → `FEATURE_READY` and `fail_feature` → `ESCALATED` return `"episodic_promotion_summary"` listing those notes without blocking the state transition.

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest workflow.tests.test_knowledge_episodic_promotion -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `episodic.py`, `promotion.py`, and non-blocking hooks in `workflow/orchestrator/state_machine.py`**

- Use `fcntl.flock(LOCK_EX)` (guarded by `try: import fcntl`) for atomic JSONL appends in `episodic.py`.
- Wire `indexer.index_repo` / `index_workspace` to call `replay_episodic_log` if `episodic.jsonl` exists and `episodic_notes` is empty (so deleting `knowledge.db` + `kb index` rebuilds everything!).
- In `state_machine.py`, accept optional `kb_dir: Path | None = None` on `advance_feature` and `fail_feature`; when transitioning to `FEATURE_READY`, `ESCALATED`, or failing with active `failure_postmortem`/`promotion_candidate` notes, resolve `kb_dir` via `resolve_kb_dir(repo_root=repo, workflow_root=Path(cfg["_meta"]["workflow_root"]), explicit_kb_dir=kb_dir)` and attach `"episodic_promotion_summary"` to the returned dict ONLY when active notes exist (do NOT mutate `state.json` schema unless notes exist—keep summary in return payload + event log!).

- [ ] **Step 4: Run tests (new + existing `test_state_machine`) to verify pass**

Run: `python3 -m unittest workflow.tests.test_knowledge_episodic_promotion workflow.tests.test_state_machine -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 6**

```bash
git add workflow/knowledge/episodic.py workflow/knowledge/promotion.py workflow/knowledge/indexer.py workflow/orchestrator/state_machine.py workflow/tests/test_knowledge_episodic_promotion.py
git commit -m "feat(kb): add episodic staging log, hybrid promotion-to-Git, and FSM hooks"
```

---

### Task 7: V2 CLI (`workflow/cli.py kb ...`) & Optional MCP Vector Runtime

**Files:**
- Create: `workflow/tools/kb_cli.py`
- Modify: `workflow/cli.py:13-50`
- Create: `mcp/workspace_agent_mcp/vector_runtime.py`
- Create: `mcp/workspace_agent_mcp/requirements-vectors.txt`
- Create: `workflow/tests/test_kb_cli.py`

**Interfaces:**
- Consumes: `workflow.knowledge.{schema, vector_backend, indexer, policy, query, episodic, promotion}`, `workflow.config_loader.load_project_config`
- Produces:
  - `workflow.tools.kb_cli.main(argv: list[str] | None = None) -> int` registered under `SUBCOMMANDS["kb"]` in `workflow/cli.py` (sub-actions: `index`, `toc`, `search`, `fetch`, `note {write|retract|list}`, `promote {list|draft|mark}`, `asset-search`, `match-bundle`, `check-reuse`, `gc`, `status`)
  - `mcp.workspace_agent_mcp.vector_runtime.SqliteVecBackend` (optional `sqlite_vec` C SIMD backend implementing `VectorBackend`)
  - `mcp.workspace_agent_mcp.vector_runtime.FastEmbedTextEmbedder` (optional `fastembed` local ONNX `BAAI/bge-small-en-v1.5` implementing `Embedder`)
  - `mcp.workspace_agent_mcp.vector_runtime.build_vector_runtime(conn: sqlite3.Connection, preferred_backend: str = "sqlite_vec", model_id: str = "BAAI/bge-small-en-v1.5") -> tuple[VectorBackend, Embedder | None, dict[str, Any]]` (always succeeds with graceful fallback to `SqliteBlobVectorBackend`/`NoopVectorBackend` + diagnostic status dict when optional packages are absent).

- [ ] **Step 1: Write failing tests in `workflow/tests/test_kb_cli.py`**

Add tests asserting:
1. `test_cli_kb_end_to_end_index_toc_search_fetch_note_promote_status`:
   - Runs `python3 workflow/cli.py --repo-root <tmp_repo> kb index`, `kb toc --role implementer`, `kb search --role implementer ...`, `kb fetch --role implementer ...`, `kb note write ...`, `kb promote list --role coordinator`, `kb promote draft --role planner --apply ...`, `kb promote mark ...`, `kb gc`, `kb status` via `subprocess.run` and verifies exit code `0` and structured JSON outputs.
2. `test_cli_legacy_kb_index_remains_backward_compatible`:
   - `workflow/cli.py kb-index` still writes `docs/strategic/_index/manifest.json` unchanged.
3. `test_vector_runtime_graceful_fallback_without_optional_deps`:
   - `build_vector_runtime(conn, preferred_backend="sqlite_vec")` returns a working `VectorBackend` and status metadata without raising `ImportError` even when `sqlite_vec` or `fastembed` are unavailable (also mocks missing imports to guarantee fallback branch is always tested).

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest workflow.tests.test_kb_cli -v`
Expected: FAIL (`invalid choice: 'kb'` / `ModuleNotFoundError`).

- [ ] **Step 3: Implement `workflow/tools/kb_cli.py`, wire `workflow/cli.py`, and create `mcp/workspace_agent_mcp/vector_runtime.py` + `requirements-vectors.txt`**

- Ensure `workflow/cli.py` forwards `--repo-root` and `--workflow-root` to `kb_cli.main` cleanly, and `kb_cli.py` supports `--kb-dir` and `--workspace-root` overrides.
- Create `mcp/workspace_agent_mcp/requirements-vectors.txt` listing `sqlite-vec>=0.1.6` and `fastembed>=0.4.0`.
- Implement `SqliteVecBackend` (using `sqlite_vec.load(conn)` + per-space `vec0` virtual tables while keeping `chunk_vectors` metadata in sync) and `FastEmbedTextEmbedder` lazily inside `vector_runtime.py` so importing `vector_runtime.py` never fails in stdlib-only environments.

- [ ] **Step 4: Run tests to verify pass**

Run: `python3 -m unittest workflow.tests.test_kb_cli workflow.tests.test_cli_and_templates -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 7**

```bash
git add workflow/tools/kb_cli.py workflow/cli.py mcp/workspace_agent_mcp/vector_runtime.py mcp/workspace_agent_mcp/requirements-vectors.txt workflow/tests/test_kb_cli.py
git commit -m "feat(kb): add V2 kb CLI subcommands and optional sqlite-vec/fastembed runtime"
```

---

### Task 8: `workspace-agent` MCP Tools, Docs, Skills & Full Regression Verification

**Files:**
- Modify: `mcp/workspace_agent_mcp/server.py:1-296`
- Modify: `mcp/workspace_agent_mcp/README.md`
- Modify: `skills/knowledge-base-management/SKILL.md`
- Modify: `docs/STRATEGIC_KB_HIERARCHY.md`
- Modify: `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`
- Modify: `README.md`
- Modify: `workflow/tests/test_mcp_handlers.py`

**Interfaces:**
- Consumes: `workflow.knowledge.*`, `mcp.workspace_agent_mcp.vector_runtime.build_vector_runtime`
- Produces:
  - Updated `WorkspaceAgentHandlers(..., kb_dir: Path | None = None, vector_backend: VectorBackend | None = None, embedder: Embedder | None = None)`
  - All 11 legacy MCP tools unchanged (`workflow_project_info` adds `"asset_profile"` and `"knowledge_memory"`; `_KB_REBUILD_ROLES` and `_AUDIT_ROLES` include `"asset-planner"`; `workflow_transition` passes `kb_dir=self.kb_dir` to `state_machine`)
  - 14 new MCP tools registered on `FastMCP("workspace-agent")`:
    - Read (8): `kb_toc`, `kb_query`, `kb_fetch`, `kb_asset_search`, `kb_match_bundle`, `kb_check_reuse`, `kb_promote_queue`, `kb_status`
    - Write / Role-gated (6): `kb_sync`, `kb_note_write`, `kb_note_retract`, `kb_promote_draft`, `kb_promote_mark`, `kb_mint_scope_token`

- [ ] **Step 1: Write failing MCP tests in `workflow/tests/test_mcp_handlers.py`**

Keep both existing test methods untouched, and add tests asserting:
1. `test_project_info_asset_profile_and_asset_planner_roles`:
   - `workflow_project_info` returns `"asset_profile"` and `"knowledge_memory"`.
   - `asset-planner` succeeds on `kb_rebuild_index` and `audit_append`.
2. `test_hybrid_kb_mcp_tools_scoping_tokens_and_role_gating` *(pins Review Focus #3 & #5)*:
   - `kb_sync` rejects `implementer`, allows `asset-planner` & `creative-producer`, indexes both repos.
   - `kb_toc`, `kb_query`, `kb_fetch` enforce role scope (`implementer` cannot fetch sibling-project chunk → `denied_ids`).
   - `kb_mint_scope_token` rejects non-`coordinator`, mints valid token for `implementer`, and blocks escalation when caller passes `agent_role="coordinator"` with that token.
   - `kb_asset_search`, `kb_match_bundle`, `kb_check_reuse` operate across indexed portfolio games respecting permanence/license rules.
3. `test_mcp_episodic_write_retract_promote_and_fsm_escalation_summary` *(pins Review Focus #5)*:
   - `kb_note_write` creates searchable `[EPISODIC — unverified]` note; `kb_note_retract` blocks unrelated role; `kb_promote_queue` respects caller read scope.
   - `workflow_transition("coordinator", ..., "fail", ...)` reaching `ESCALATED` shares `self.kb_dir` and returns `"episodic_promotion_summary"`.
   - `kb_promote_draft` enforces `can_write` + YAML draft-only guard + `write_mode="new_version"`; `kb_promote_mark` rejects missing target file and succeeds once written.

- [ ] **Step 2: Run MCP tests to verify failure**

Run: `python3 -m unittest workflow.tests.test_mcp_handlers -v`
Expected: FAIL (`AttributeError: 'WorkspaceAgentHandlers' object has no attribute 'kb_sync'`).

- [ ] **Step 3: Implement MCP handlers in `mcp/workspace_agent_mcp/server.py` and update docs/skills**

- Update `_AUDIT_ROLES`, `_KB_REBUILD_ROLES`, add `_KB_SYNC_ROLES`, `_KB_STEWARD_ROLES`, `_KB_PROMOTE_MARK_ROLES`, `_SCOPE_TOKEN_ROLES` matching Spec §5.9 verbatim.
- Wire `self.kb_dir = (kb_dir or resolve_kb_dir(workspace_root=self.workspace_root, workflow_root=self.workflow_root)).resolve()`, pass `kb_dir=self.kb_dir` in `workflow_transition`, and initialize optional vector runtime via `build_vector_runtime` cleanly (with constructor injection for deterministic tests).
- Register all 14 new tools in `create_mcp_server()`.
- Update `mcp/workspace_agent_mcp/README.md`, `skills/knowledge-base-management/SKILL.md`, `docs/STRATEGIC_KB_HIERARCHY.md`, `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md` (mark Phase 2 engine live!), and `README.md`.

- [ ] **Step 4: Run full regression suite and CLI smoke test**

Run:
```bash
python3 -m unittest discover -s workflow/tests -v
python3 workflow/cli.py --repo-root . kb status
```
Expected: All unit tests (43 legacy + all new knowledge/CLI/MCP tests) PASS with 0 failures/errors, and `kb status` exits `0` with valid JSON.

- [ ] **Step 5: Commit Task 8**

```bash
git add mcp/workspace_agent_mcp/server.py mcp/workspace_agent_mcp/README.md skills/knowledge-base-management/SKILL.md docs/STRATEGIC_KB_HIERARCHY.md docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md README.md workflow/tests/test_mcp_handlers.py
git commit -m "feat(mcp): expose hybrid KB, episodic promotion, and asset reuse MCP tools"
```
