# Design Spec: Hybrid Agent Knowledge Memory, Scoped Retrieval & Episodic Promotion System

**Date:** 2026-12-09  
**Version:** v1.0  
**Scope:** `AgentWorkflowAdaptations` — SQLite-first hybrid knowledge memory engine (`SQLite + FTS5 + VectorBackend + explicit edges`), role-scoped progressive retrieval, agent-written episodic memory with hybrid promotion-to-Git (including failure/escalation capture), multimodal-ready embedding spaces, and `workspace-agent` MCP + V2 CLI integration.  
**Status:** Ready for Approval (Builder Check Completed & Incorporated)

---

## 1. Intent & Why

Agents across the V2 workflow (`coordinator`, `planner`, `implementer`, `reviewer`, `designer`, `asset-planner`, `creative-producer`, `infra`, `workflow-architect`) continuously produce and consume structured knowledge across ~12 repositories (`CoreEngine`, `GameSeeds/*`, `Apps/*`, `AgentWorkflowAdaptations`): L0–L3 strategic docs, GDDs, ADRs, specs, `docs/art/asset-manifest.yaml`, code interfaces, and hard-won debugging discoveries.

Today's retrieval stack has four structural gaps:
1. **No granular retrieval / context bloat:** `workflow/tools/build_knowledge_index.py` builds a flat per-repo `manifest.json` (`path`, `title`, `priority`, `tag`, `bytes`) with zero body indexing or section chunking. `workspace-agent` MCP `kb_search` matches `path`/`title` substrings only, and `kb_get` dumps entire files from `docs/strategic/`.
2. **No read-scope restriction:** `workflow/policies/access-policy.yaml` defines strict write boundaries per role, but every role still has `can_read: ["*"]`. There is no server-enforced way to keep an `implementer` focused on its active project/module/interfaces while granting `designer` and `asset-planner` cross-game portfolio visibility.
3. **No unified semantic + exact portfolio search:** `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md` specifies Phase-2 cross-game semantic asset search and bundle matching (`game_kb_asset_search`, `game_kb_match_bundle`, `game_kb_check_reuse`), while strategic docs and code contracts need exact lexical + relational lookup. Running two separate stores would duplicate plumbing and metadata.
4. **Lost runtime & failure learnings:** Valuable operational discoveries (build quirks, engine gotchas, review traps, debugging dead-ends—especially on failed or `ESCALATED` runs) evaporate between agent sessions, yet letting agents freely mutate an opaque DB as canonical truth would break GitHub-as-SSOT (`MEM-30`).

This project builds a **single SQLite-first hybrid knowledge engine** that keeps Git as the canonical single source of truth, cuts context size via 3-stage progressive disclosure, enforces hard pre-retrieval read scopes, captures agent-written episodic knowledge with a disciplined **promotion-to-Git** lifecycle (for both successful and failed runs), and exposes a thin `VectorBackend` + named embedding-space seam so selected projects can opt into multimodal embeddings (image/audio) later without schema or MCP migration.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
1. **Granular, context-budgeted retrieval (3-stage progressive disclosure):** `kb_toc` (compact structural map) → `kb_query` (compact ~45–60 token index cards) → `kb_fetch` (exact chunks bounded by `token_budget` and role caps, with optional parent/1-hop edge context).
2. **Hard pre-retrieval read scoping:** Extend `workflow/policies/access-policy.yaml` with per-role `knowledge_read` profiles (`allowed_doc_types`, `allowed_kb_levels`, `cross_project_read`, `include_episodic`, `max_fetch_tokens`), plus optional task narrowing and `coordinator`-minted HMAC-signed `scope_token`s for automated subagent isolation.
3. **Hybrid exact + semantic + edge retrieval in one embedded store:** Combine SQL pre-filtering, SQLite `FTS5` (BM25), exact cosine similarity over pre-filtered candidates via a pluggable `VectorBackend`, Reciprocal Rank Fusion (RRF), and lightweight deterministic `chunk_edges` (links, `supersedes`, asset refs, module deps).
4. **Preserve `workflow/` Python 3.10+ stdlib purity:** All chunkers, policy compilation, SQLite + FTS5 + relational + edge storage, episodic event log, promotion engine, CLI, and a stdlib `SqliteBlobVectorBackend` live in `workflow/knowledge/` with zero external runtime dependencies. Optional C/ONNX acceleration (`sqlite-vec` + `fastembed`) lives strictly inside `mcp/workspace_agent_mcp/`.
5. **Unify Strategic KB (`L0–L3`), Specs/ADRs, Code Interfaces, and Cross-Game Asset Memory:** Fulfill Phase 2 of `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md` (`game_asset` + `game_asset_profile` 18-field schema, canonical embedding template, `kb_asset_search`, `kb_match_bundle`, `kb_check_reuse`) inside the same index.
6. **Agent-written episodic memory + Hybrid Promotion-to-Git:** Allow any V2 role to record scoped runtime learnings (`gotcha`, `debugging_lesson`, `decision_candidate`, `interface_note`, `asset_note`, `failure_postmortem`) in an append-only local JSONL log immediately searchable as `[EPISODIC — unverified]` with TTL and automatic reuse counting; surface promotion candidates both **non-blockingly on FSM `FEATURE_READY` AND `ESCALATED` transitions** and via an **on-demand portfolio curator queue (`kb promote`)** that respects `access-policy.yaml` write boundaries and `GIT_ENABLED`.
7. **Zero-migration multimodal upgrade seam:** Model vectors via named embedding spaces (`chunk_id`, `space_id`, `content_hash`), keep `media_refs` pointers on asset chunks, abstract vector storage behind a 4-method `VectorBackend` Protocol, and add declarative per-project `knowledge_memory:` config in `workflow/project.yaml` so projects can later enable `"image"` / `"audio"` modalities or swap to a `LanceDBBackend`.

### Non-Goals
- **Implementing image/audio/video embedders or a `LanceDBBackend` in v1.** v1 builds and tests the multi-space `VectorBackend` seam, config schema, and `media_refs` metadata using text embeddings (plus mock multi-space tests); actual CLIP/SigLIP/CLAP or LanceDB plugins are future opt-in extensions.
- **Indexing entire raw source trees (`.cpp`, `.gd`, `.kt` implementation bodies).** Code search over implementation files stays with IDE/grep tools; this index targets docs, strategic KB, specs, ADRs, asset manifests, episodic notes, and explicit interface/contract surfaces (`src/interfaces/`, `core/interfaces/`, `ffi/`, `workflow/schemas/`, module registries).
- **Replacing or merging with Tudor's personal `memory` MCP server (`MEM-*`, `PRF-*`, `taste_profile`).** Personal tastes/instructions remain strictly separate; promotion can *suggest* routing a personal preference to `memory_propose`, never automatically mutating the personal memory server.
- **Modifying consumer repositories (`GameSeeds/*`, `CoreEngine`, `Apps/*`) now.** All edits in this project live strictly inside `AgentWorkflowAdaptations`.
- **Running a background database daemon or cloud vector service.** Storage is strictly local, file-backed SQLite (WAL mode).

### Anti-Goals (Failure Modes to Avoid)
- **Dual source of truth / phantom canon:** Episodic notes must NEVER silently override or impersonate Git-tracked specs/ADRs. They are always tagged `authority: "episodic"` with `[EPISODIC — unverified]`, ranked below equal-score canonical hits, TTL-bounded, and cleaned up once promoted.
- **IDOR scope bypass:** Passing a guessed `chunk_id` to `kb_fetch` must still re-verify the caller's compiled SQL scope predicate; unauthorized IDs are silently refused/reported as denied, never leaked.
- **Breaking existing V2 contracts or tests:** All 43 existing unit tests, legacy `kb-index` (`docs/strategic/_index/manifest.json`), existing 11 MCP tool signatures (`kb_search`, `kb_get`, etc.), and repos with `knowledge_index.enabled: false` (e.g., `RationalInsanity`) must keep working with zero regressions.
- **FTS5 syntax crashes on code/asset identifiers:** Queries containing `::`, `:`, `-`, `/`, or unmatched quotes (e.g., `CoreEngine::DeterministicRNG`, `misspellcasters:sfx:cast`) must never raise `sqlite3.OperationalError`.
- **External dependencies creeping into `workflow/`:** `python3 -m unittest discover -s workflow/tests -v` must run cleanly with plain Python 3.10+ stdlib only.

---

## 3. Constraints

1. **Workspace scope:** Only files inside `/Users/tudorserban/Work/Separate/AgentWorkflowAdaptations` are created or modified.
2. **Python 3.10+ stdlib-only core in `workflow/`:** Zero third-party imports under `workflow/`. `sqlite3` (with FTS5, standard on macOS/Linux Python 3.10+) + stdlib `array`/`struct`/`hashlib`/`hmac`/`json`/`re` only.
3. **Custom YAML parser subset:** Every YAML addition (`access-policy.yaml`, `workflow/templates/project.*.yaml`) must parse cleanly with `workflow/config_loader.py:parse_yaml()` (no `|`/`>` multiline block scalars, no anchors/aliases).
4. **Multi-process concurrency safety:** Multiple IDE clients (Antigravity, Claude Code, Codex, Cursor) and parallel subagents may read/write concurrently. SQLite must use `WAL` mode + `busy_timeout=5000`; `episodic.jsonl` appends must use advisory file locking (`fcntl.flock` on POSIX, graceful fallback on Windows).
5. **Strict path containment & Git safety:** All file paths resolved via `normalize_repo_path` and `Path.resolve().relative_to(...)` rejecting symlink escapes and traversal. Any Git-related promotion action honors `effective_GIT_ENABLED` (`env AND global AND project`).
6. **Personal memory alignment:** Keep the clean boundary between `memory` MCP (personal tastes/principles) and `workspace-agent` knowledge memory (repo-grounded + episodic workflow knowledge).

---

## 4. Approaches Considered

| Approach | Summary | Tradeoffs | Verdict |
|---|---|---|---|
| **A. SQLite FTS5 Only (No Vectors)** | Pure stdlib SQLite + FTS5 + heading-tree chunking + SQL scope filters. | Zero deps everywhere, unbeatable on exact symbols/IDs, but misses pure semantic paraphrases and cross-game aesthetic/bundle matching (`docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`). | Rejected (retained as stdlib/CI fallback mode) |
| **B. SQLite-First Hybrid (`SQLite + FTS5 + Thin VectorBackend + Explicit Edges`) + Episodic Staging & Hybrid Promotion** | Stdlib `workflow/knowledge/` core (chunkers, SQLite WAL + FTS5 + edges + policy SQL compiler + append-only `episodic.jsonl` + promotion engine + `VectorBackend` Protocol), with optional `sqlite-vec` + `fastembed` local ONNX runtime inside `mcp/workspace_agent_mcp/.venv` and named embedding spaces for future multimodal / LanceDB opt-in. | Single transactional embedded `.db` file (zero daemon, multi-process WAL safe), keeps `workflow/` 100% stdlib, supports exact + semantic + 1-hop graph retrieval, fulfills asset roadmap Phase 2, and leaves a zero-migration seam for multimodal/LanceDB per project. Minor cost: optional local ONNX weights (~67 MB) in MCP `.venv`. | **Selected by user** |
| **C. LanceDB Embedded Columnar Store** | Embedded Rust/Arrow columnar hybrid store (Tantivy FTS + native multimodal vectors). | Strongest native multimodal engine at million-vector scale, but breaks `workflow/` stdlib-only CI execution and has weaker relational join/multi-writer ergonomics than SQLite WAL for ~20k local chunks. | Deferred as future opt-in `VectorBackend` implementation |
| **D. Dedicated Qdrant Service + Stateful Write-Back Memory** | Local Qdrant daemon + Mem0-style agent-mutated fact store. | Great filtered ANN at massive scale, but requires running a persistent server daemon (embedded Qdrant locks single-process) and creates severe dual-SSOT drift risk against Git. | Rejected |

---

## 5. Architecture & Component Design

### 5.1 High-Level Data Flow & Package Layout

```text
Git Repositories (CANONICAL SSOT)                  Runtime Agent Runs (EPISODIC)
  Separate/{GameSeeds/*, Apps/*,                     Any V2 role via MCP / CLI
            CoreEngine, AgentWorkflowAdaptations}          │
       │                                                   ▼
       │ (incremental content_hash scan)       .workflow-kb/episodic.jsonl (append-only)
       ▼                                                   │ (folded event log + TTL)
┌──────────────────────────────────────────────────────────┴───────────────────────────┐
│  workflow/knowledge/  (100% Python 3.10+ stdlib)                                     │
│  ├── schema.py          SQLite WAL DDL: chunks, chunks_fts, chunk_tags, chunk_edges, │
│  │                      indexed_files, episodic_notes, embedding_spaces, vectors     │
│  ├── chunkers.py        Markdown heading-tree, Asset manifest/profile, Interfaces    │
│  ├── vector_backend.py  VectorBackend Protocol + NoopVectorBackend +                 │
│  │                      SqliteBlobVectorBackend (stdlib cosine) + Embedder Protocol  │
│  ├── policy.py          access-policy.yaml knowledge_read → SQL WHERE + scope_token  │
│  ├── episodic.py        Locked JSONL event log, folding, reuse tracking, TTL GC      │
│  ├── indexer.py         Single-repo & portfolio incremental sync + tombstones        │
│  ├── query.py           3-stage progressive retrieval (toc/query/fetch), RRF hybrid, │
│  │                      asset_search, match_bundle, check_reuse                      │
│  └── promotion.py       FSM summary hook + portfolio curator queue + write-gated     │
│                         patch drafting + promote_mark dedupe                         │
└──────────────────────────────────────────────────────────┬───────────────────────────┘
                                                           │
          ┌────────────────────────────────────────────────┴────────────────────┐
          ▼                                                                     ▼
  workflow/tools/kb_cli.py                                    mcp/workspace_agent_mcp/
  (via workflow/cli.py kb ...)                                ├── vector_runtime.py
  • Stdlib-only (CI & terminal)                               │   (SqliteVecBackend +
  • FTS5 + SQL + edges (+ optional                            │    FastEmbedTextEmbedder,
    stdlib blob vectors in tests)                             │    graceful fallback)
                                                              └── server.py (FastMCP)
                                                                  • Keeps 11 legacy tools
                                                                  • Adds 14 hybrid/episodic
                                                                    & asset MCP tools
```

### 5.2 Storage Location & Path Resolution (Shared Locator Contract)

All components (`workflow/knowledge/`, `workflow/tools/kb_cli.py`, `workflow/orchestrator/state_machine.py`, and `mcp/workspace_agent_mcp/server.py`) resolve the `.workflow-kb/` directory through one shared stdlib helper `resolve_kb_dir(repo_root=None, workspace_root=None, workflow_root=None, explicit_kb_dir=None)` using strict precedence so CLI/FSM and MCP never split-brain while `/tmp` tests stay 100% isolated:

1. **Explicit override:** `explicit_kb_dir` argument (`--kb-dir` / `--db-path` parent) or `AGENT_WORKFLOW_KB_DIR` env var.
2. **Explicit workspace root:** `workspace_root` argument (`--workspace-root`) or `SEPARATE_WORKSPACE_ROOT` env var — used when `repo_root` is omitted (portfolio mode) **or** when `repo_root.resolve()` is physically inside `workspace_root.resolve()`.
3. **Safe enclosing-workspace auto-discovery:** When `repo_root` and `workflow_root` are known, `not is_submodule_layout(repo_root, workflow_root)`, **and** `repo_root.resolve()` is physically inside `workflow_root.parent.resolve()` (e.g., `Separate/GameSeeds/Misspellcasters` next to `Separate/AgentWorkflowAdaptations`), resolve to `<workflow_root.parent>/.workflow-kb/`.
4. **Standalone / isolated fallback:** Otherwise (standalone repo outside `Separate/`, submodule layout, or `/tmp/...` unit test repo), resolve to `<repo_root>/.workflow-kb/`.

Files inside `.workflow-kb/` (gitignored):
- `knowledge.db` — derived SQLite database (WAL mode).
- `episodic.jsonl` — append-only episodic event log.
- `.scope_key` — lazily generated 32-byte HMAC-SHA256 secret (mode `0600`).

- **FSM pass-through:** `state_machine.advance_feature` and `state_machine.fail_feature` accept an optional `kb_dir: Path | None = None` parameter; `WorkspaceAgentHandlers.workflow_transition` passes its configured `self.kb_dir` directly so MCP-triggered FSM transitions always hit the exact same store.
- **Gitignore:** Add `.workflow-kb/` to `AgentWorkflowAdaptations/.gitignore` (and note in starter templates/docs that consumer repos should ignore `.workflow-kb/`).
- **Durability guarantee:** `knowledge.db` is strictly a **derived cache**. Deleting it and running `kb index` reconstructs every canonical chunk, edge, vector, and folded episodic note cleanly from Git files + `episodic.jsonl`.

### 5.3 SQLite Schema (`workflow/knowledge/schema.py`)

Opened with `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=5000; PRAGMA foreign_keys=ON;`.

- **`kb_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)`**: stores `schema_version = "1"`, `created_at`, `last_sync_at`.
- **`indexed_files(project_id TEXT, rel_path TEXT, file_sha256 TEXT, doc_type TEXT, mtime_ns INTEGER, indexed_at TEXT, PRIMARY KEY (project_id, rel_path))`**: skips unchanged files on incremental sync and detects deleted files for tombstoning.
- **`chunks`**:
  - `chunk_id TEXT PRIMARY KEY` — deterministic globally unique ID:
    - Markdown: `<project_id>:md:<rel_posix>#<heading_slug_path>` (with `~2` disambiguator / `#p2` paragraph split if > 3600 chars)
    - Asset entry: `<asset.id>` (`<project_id>:<medium>:<slug>`)
    - Asset profile: `<project_id>:asset_profile`
    - Code interface: `<project_id>:iface:<rel_posix>#<symbol_or_file>`
    - Episodic note: `<note_id>` (`ep:<project_id>:<YYYYMMDD>-<8hex>`)
  - `project_id TEXT NOT NULL`, `project_name TEXT NOT NULL`, `project_type TEXT NOT NULL`, `universe TEXT`
  - `authority TEXT NOT NULL` (`"canonical"` | `"episodic"`)
  - `doc_type TEXT NOT NULL` — closed taxonomy:
    - `"strategic_doc"`, `"design_doc"`, `"epic"`, `"spec"`, `"adr"`, `"art_bible"`, `"qa_doc"`, `"ci_doc"`, `"user_doc"`, `"workflow_doc"`, `"game_asset"`, `"game_asset_profile"`, `"interface_contract"`, `"episodic_note"`
  - `kb_level TEXT NOT NULL` — `"L0"` | `"L1"` | `"L2"` | `"L3"` | `"asset"` | `"interface"` | `"episodic"`
  - `rel_path TEXT` (repo-relative posix path; `NULL` for unpromoted episodic notes)
  - `heading_path TEXT` (breadcrumb, e.g., `"Combat > Status Effects"`)
  - `parent_chunk_id TEXT` (hierarchical parent section, nullable)
  - `module_id TEXT` (nullable; populated from frontmatter, path convention `modules/<id>/` or `core/<id>/`, or episodic metadata)
  - `feature_id TEXT` (nullable; populated from `<specs_dir>/<feature_id>/...` or episodic metadata)
  - `title TEXT NOT NULL`, `summary TEXT NOT NULL` (<= 200 chars for compact search cards)
  - `body TEXT NOT NULL`, `embed_text TEXT NOT NULL` (semantic-only text for embedding; excludes volatile fields for `game_asset`)
  - `est_tokens INTEGER NOT NULL` (`max(1, len(body) // 4)`)
  - `content_hash TEXT NOT NULL` (SHA-256 hex digest of canonical serialized chunk content + relevant profile slice)
  - `modality TEXT NOT NULL DEFAULT 'text'` (`"text"` | `"image"` | `"audio"` | `"video"` — primary modality of chunk)
  - `media_refs_json TEXT NOT NULL DEFAULT '[]'` (list of `{"path": "<rel_posix>", "modality": "image|audio|video|model_3d"}` pointers for future multimodal indexing)
  - `metadata_json TEXT NOT NULL DEFAULT '{}'` (structured extras, including all 18 asset metadata fields from `ASSET_MEMORY_VECTOR_DB_ROADMAP.md` §4!)
  - **First-class indexed asset/filter columns** (denormalized on `chunks` for fast SQL pre-filtering without JSON extraction overhead):
    - `engine TEXT`, `medium TEXT`, `asset_class TEXT`, `milestone_tier TEXT`, `asset_status TEXT`, `permanence_scope TEXT`, `permanence_ref TEXT`, `selected_lane TEXT`, `license TEXT`, `attribution_required INTEGER`, `has_repo_files INTEGER`
  - `updated_at TEXT NOT NULL` (ISO-8601 UTC)
- **`chunks_fts`** (`CREATE VIRTUAL TABLE chunks_fts USING fts5(chunk_id UNINDEXED, title, heading_path, summary, body, tags_text, tokenize='porter unicode61')`): kept synchronized inside the same SQLite transaction as `chunks`.
- **`chunk_tags(chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id) ON DELETE CASCADE, tag TEXT NOT NULL, tag_kind TEXT NOT NULL DEFAULT 'tag', PRIMARY KEY (chunk_id, tag, tag_kind))`**: supports exact filtering on `tags`, `style_tags` (`tag_kind='style'`), and scan-root tags.
- **`chunk_edges(src_chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id) ON DELETE CASCADE, edge_type TEXT NOT NULL, dst_ref TEXT NOT NULL, dst_chunk_id TEXT, PRIMARY KEY (src_chunk_id, edge_type, dst_ref))`**:
  - `edge_type`: `"LINKS_TO"`, `"SUPERSEDES"`, `"DEPENDS_ON"`, `"REFERENCES_ASSET"`, `"USED_BY_FEATURE"`, `"BELONGS_TO_MODULE"`, `"PROMOTED_TO"`, `"SHARES_PERMANENCE"`.
  - `dst_chunk_id` is resolved lazily/post-sync when the target exists in `chunks`, enabling deterministic 1-hop graph expansion without brittle LLM extraction.
- **`episodic_notes`**: folded materialized state of `episodic.jsonl`:
  - `note_id TEXT PRIMARY KEY`, `project_id TEXT NOT NULL`, `author_role TEXT NOT NULL`, `kind TEXT NOT NULL`, `title TEXT NOT NULL`, `body TEXT NOT NULL`, `evidence TEXT`, `module_id TEXT`, `feature_id TEXT`, `run_id TEXT`, `tags_json TEXT`, `status TEXT NOT NULL` (`"active"` | `"promoted"` | `"expired"` | `"retracted"`), `promotion_candidate INTEGER NOT NULL`, `suggested_target TEXT`, `reuse_count INTEGER NOT NULL DEFAULT 0`, `ttl_days INTEGER NOT NULL`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`, `expires_at TEXT NOT NULL`, `promoted_to_path TEXT`, `retract_reason TEXT`.
- **`embedding_spaces(space_id TEXT PRIMARY KEY, modality TEXT NOT NULL, model_id TEXT NOT NULL, dims INTEGER NOT NULL, backend TEXT NOT NULL, updated_at TEXT NOT NULL)`**: tracks active embedding spaces (`text_default`, future `image_siglip`, `audio_clap`) so swapping models detects stale dimensions/models cleanly.
- **`chunk_vectors(chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id) ON DELETE CASCADE, space_id TEXT NOT NULL, content_hash TEXT NOT NULL, dims INTEGER NOT NULL, vector_blob BLOB NOT NULL, PRIMARY KEY (chunk_id, space_id))`**: stores compact `float32` L2-normalized vectors in SQLite (used directly by stdlib `SqliteBlobVectorBackend` and mirrored/indexed by `SqliteVecBackend` via a `vec0` virtual table when `sqlite-vec` is loaded).

### 5.4 Thin `VectorBackend` Adapter & Multimodal Seam (`workflow/knowledge/vector_backend.py`)

```python
class Embedder(Protocol):
    space_id: str          # e.g. "text_default", future "image_siglip"
    modality: str          # "text" | "image" | "audio"
    model_id: str          # e.g. "BAAI/bge-small-en-v1.5"
    dims: int
    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

class VectorBackend(Protocol):
    backend_name: str      # "none" | "sqlite_blob" | "sqlite_vec" | future "lancedb"
    def ensure_space(self, space_id: str, modality: str, model_id: str, dims: int) -> None: ...
    def upsert(self, space_id: str, records: list[tuple[str, str, list[float]]]) -> int: ...
    def delete(self, space_id: str, chunk_ids: list[str]) -> int: ...
    def search_filtered(
        self,
        space_id: str,
        query_vector: list[float],
        candidate_chunk_ids: set[str],
        top_k: int,
    ) -> list[tuple[str, float]]: ...
    def list_spaces(self) -> list[dict[str, Any]]: ...
```

- **Three concrete implementations:**
  1. `NoopVectorBackend` (`workflow/knowledge/vector_backend.py`, stdlib): CI/zero-dep fallback; `search_filtered` returns `[]` so `query.py` cleanly serves FTS5 + SQL + edges.
  2. `SqliteBlobVectorBackend` (`workflow/knowledge/vector_backend.py`, stdlib): stores L2-normalized `array('f')` blobs in `chunk_vectors` and performs exact dot-product cosine similarity over `candidate_chunk_ids` (fast for pre-filtered sets of 10–5,000 rows, 100% stdlib, makes full hybrid RRF & multi-space behavior unit-testable in `workflow/tests/` with zero external packages).
  3. `SqliteVecBackend` (`mcp/workspace_agent_mcp/vector_runtime.py`, optional MCP `.venv`): loads `sqlite_vec` into the same SQLite connection, maintains a `vec0` table per `space_id`, and performs C/SIMD-accelerated exact cosine search over `candidate_chunk_ids`. Paired with `FastEmbedTextEmbedder` (`fastembed`, default `BAAI/bge-small-en-v1.5`, 384d, local ONNX, offline). If `sqlite_vec` or `fastembed` is not installed, `vector_runtime.py` gracefully falls back to `SqliteBlobVectorBackend` / `NoopVectorBackend` without failing server startup.
- **Future multimodal / LanceDB upgrade guarantee:**
  - Every repo declares an optional `knowledge_memory:` block in `workflow/project.yaml`:
    ```yaml
    knowledge_memory:
      enabled: true
      vector_backend: "sqlite_vec"   # "none" | "sqlite_blob" | "sqlite_vec" | "lancedb"
      modalities: ["text"]           # future per-project opt-in: ["text", "image", "audio"]
      index_interfaces: true
      interface_roots: ["src/interfaces", "core/interfaces", "ffi", "workflow/schemas"]
      episodic_ttl_days: 30
    ```
  - *(Builder's Call)* Precedence with legacy `knowledge_index.enabled`: if `knowledge_memory.enabled` is omitted in `project.yaml`, it inherits `knowledge_index.enabled` (so repos like `RationalInsanity` / `NoKb` with `knowledge_index: { enabled: false }` stay cleanly skipped unless they explicitly opt into `knowledge_memory: { enabled: true }`).
  - *(Builder's Call)* If a project configures `vector_backend: "lancedb"` or includes `"image"`/`"audio"` in `modalities` before those optional plugins are installed, `check_project.py` emits a clear **warning** (not a hard error) and runtime indexing logs a warning and processes supported modalities (`"text"`) via the fallback backend.

### 5.5 Structure-Aware Chunkers (`workflow/knowledge/chunkers.py`)

1. **Markdown Heading-Tree Chunker:**
   - Scans `knowledge_index.scan_roots` (default 15 roots from `config_loader.py:DEFAULT_KNOWLEDGE_INDEX_ROOTS`).
   - Parses optional leading `---` YAML frontmatter safely (falls back gracefully if non-standard YAML appears in legacy Markdown).
   - Tracks fenced code blocks (` ``` ` / `~~~`) so `# comments` inside code blocks are never parsed as headings.
   - Emits one chunk per heading section (plus a preamble chunk if substantial prose precedes the first heading), with `heading_path`, `parent_chunk_id`, `summary` (frontmatter `summary` or first concise non-heading sentence <= 200 chars), and paragraph splitting when a section exceeds **3,600 chars (~900 tokens)**.
   - Classifies `doc_type` and `kb_level` deterministically from path (`docs/strategic/INDEX.md` → `L0`, `docs/strategic/pillars/` → `L1`, `docs/strategic/topics/` → `L2`, `docs/adr/` → `adr`/`L3`, `specs/` & `docs/specs/` → `spec`/`L3`, `docs/design/` → `design_doc`/`L3`, `docs/epics/` → `epic`/`L3`, `docs/art/art-bible*` → `art_bible`/`L2`, etc.).
   - Extracts explicit deterministic edges: relative Markdown links (`LINKS_TO`), frontmatter `supersedes` (`SUPERSEDES`), `depends_on` (`DEPENDS_ON`), `<project_id>:<medium>:<slug>` IDs (`REFERENCES_ASSET`), and `feature_id` inferred from `<specs_dir>/<feature_id>/...`.
2. **Asset Manifest & Profile Chunker (Phase 2 of `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`):**
   - Reads `asset_profile.manifest_path` (default `docs/art/asset-manifest.yaml`) and validates via `check_project.validate_asset_manifest_dict`. If hard validation errors exist, aborts asset ingestion for that repo and records the error in the sync report without aborting other repos.
   - Emits 1 `game_asset` chunk per `assets[]` entry (`chunk_id = asset.id`) using the exact canonical embedding template from `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md` §3 (semantic/style fields only; volatile operational fields like `status`, `estimated_cost_usd`, `repo_paths`, `updated_at`, `price_usd` kept strictly in metadata/filter columns).
   - Populates all 18 filterable metadata fields + `media_refs` derived from `repo_paths` + `medium`.
   - Emits 1 `game_asset_profile` chunk (`<project_id>:asset_profile`) synthesized from `workflow/project.yaml:asset_profile` (+ optional summary of `art_bible_path` if present).
3. **Code Interface & Module Contract Chunker:**
   - Active when `knowledge_memory.index_interfaces: true` (default `true`).
   - Scans only `knowledge_memory.interface_roots` (default `["src/interfaces", "core/interfaces", "ffi", "workflow/schemas"]`) plus `module_workflow.registry_path` and `module_workflow.manifests_glob` when `module_workflow.enabled: true`.
   - Supported extensions: `.h`, `.hpp`, `.hh`, `.hxx`, `.json`, `.yaml`, `.yml`, `.idl`, `.proto`, `.md`.
   - Chunks C++ headers into file overview + top-level `namespace`/`class`/`struct` blocks (simple brace/regex extractor, no clang dependency) and JSON schemas by top-level `$defs`/schema summary, tagging `module_id` from directory/manifest when present.

### 5.6 Role Read-Scope Policy & Hard Enforcement (`workflow/knowledge/policy.py`)

Extend `workflow/policies/access-policy.yaml` by adding a `knowledge_read` block (5 enforced fields) to each of the 9 roles, keeping existing `can_read`, `can_write`, `forbidden_write` intact. Valid `allowed_kb_levels` enum values: `"*"`, `"L0"`, `"L1"`, `"L2"`, `"L3"`, `"asset"`, `"interface"`, `"episodic"`.

| Role | `cross_project_read` | `allowed_doc_types` | `allowed_kb_levels` | `include_episodic` | `max_fetch_tokens` |
|---|---|---|---|---|---|
| `coordinator` | `"portfolio"` | `["*"]` | `["*"]` | `true` | `5000` |
| `planner` | `"universe"` | `["strategic_doc", "design_doc", "epic", "spec", "adr", "interface_contract", "workflow_doc", "episodic_note"]` | `["L0", "L1", "L2", "L3", "interface", "episodic"]` | `true` | `4000` |
| `implementer` | `"none"` | `["spec", "adr", "interface_contract", "qa_doc", "episodic_note"]` | `["L3", "interface", "episodic"]` | `true` | `2500` |
| `reviewer` | `"none"` | `["spec", "adr", "interface_contract", "qa_doc", "strategic_doc", "episodic_note"]` | `["L1", "L3", "interface", "episodic"]` | `true` | `4000` |
| `designer` | `"portfolio"` | `["strategic_doc", "design_doc", "epic", "art_bible", "game_asset", "game_asset_profile", "user_doc", "episodic_note"]` | `["L0", "L1", "L2", "L3", "asset", "episodic"]` | `true` | `6000` |
| `asset-planner` | `"portfolio"` | `["game_asset", "game_asset_profile", "art_bible", "strategic_doc", "design_doc", "epic", "episodic_note"]` | `["L0", "L1", "L2", "asset", "episodic"]` | `true` | `6000` |
| `creative-producer` | `"universe"` | `["game_asset", "game_asset_profile", "art_bible", "design_doc", "spec", "episodic_note"]` | `["L1", "L2", "L3", "asset", "episodic"]` | `true` | `4000` |
| `infra` | `"portfolio"` | `["ci_doc", "qa_doc", "adr", "workflow_doc", "interface_contract", "episodic_note"]` | `["L3", "interface", "episodic"]` | `true` | `4000` |
| `workflow-architect` | `"portfolio"` | `["*"]` | `["*"]` | `true` | `6000` |

- **How `cross_project_read` compiles to SQL `WHERE`:**
  - `"none"`: `c.project_id = :active_project_id` (requires active project; returns error if omitted!).
  - `"universe"`: `c.project_id = :active_project_id OR (c.universe IS NOT NULL AND c.universe = :active_universe) OR c.project_id = 'coreengine'` (so games can read shared-universe canon and CoreEngine interfaces without leaking unrelated games!).
  - `"portfolio"`: all indexed projects (unless narrowed by caller `project_id` filter).
- **Module & Feature narrowing:** When `module_id` is active in scope, `interface_contract`, `spec`, and `episodic_note` rows match `(c.module_id = :module_id OR c.module_id IS NULL)` so project-wide ADRs/shared interfaces remain visible while sibling modules are excluded.
- **Episodic isolation:** Even for `"universe"` roles, `episodic_note` rows default to `c.project_id = :active_project_id` unless the caller has `"portfolio"` access and explicitly requests cross-project episodic notes.
- **Tamper-resistant `scope_token` (optional hard lock for subagents):**
  - `coordinator` (strictly `coordinator`-only, matching `_TRANSITION_ROLES`) can mint a compact URL-safe base64 JSON payload signed with HMAC-SHA256 (`kb_mint_scope_token`): `{role, project_id, universe, cross_project_read, module_id, feature_id, allowed_doc_types, allowed_kb_levels, max_fetch_tokens, exp}`.
  - **`cross_project_read` capping rule:** Ordering is `none < universe < portfolio`. When `kb_mint_scope_token` is called with `project_id`, `cross_project_read` defaults to `"none"` (hard-pinning the subagent to `project_id`) unless `coordinator` explicitly passes `"universe"` or `"portfolio"`, and is always capped at `min(requested, role_policy.cross_project_read)`.
  - When a `scope_token` is supplied to `kb_toc`, `kb_query`, `kb_fetch`, `kb_asset_search`, `kb_match_bundle`, `kb_check_reuse`, `kb_promote_queue`, or `kb_note_write`, the server verifies signature + expiry and **ignores/rejects any attempt by the caller to widen** `role`, `project_id`, `cross_project_read`, `module_id`, `allowed_doc_types`, or `allowed_kb_levels` beyond the token's claims.
  - Per-project overrides: `workflow/project.yaml:access_overrides.<role>.knowledge_read` supports overriding `cross_project_read`, `allowed_doc_types`, `allowed_kb_levels`, `include_episodic`, and `max_fetch_tokens` (declared in `project-config.schema.json` and validated by `check_project.py`).

### 5.7 Progressive Retrieval & Hybrid Scoring (`workflow/knowledge/query.py`)

1. **Stage 1 — `kb_toc`:** Returns a tiny structured summary (~150–300 tokens) of accessible projects, chunk counts by `doc_type`, L0/L1 doc titles + chunk IDs, and active episodic note counts.
2. **Stage 2 — `kb_query` (and `kb_asset_search` / `kb_match_bundle` / `kb_check_reuse`):**
   - Compiles hard SQL scope `WHERE` + explicit metadata filters (`doc_type`, `kb_level`, `project_id`, `universe`, `module_id`, `feature_id`, `authority`, `tags`, plus all asset filters: `medium`, `asset_class`, `milestone_tier`, `asset_status`, `license`, `engine`, `permanence_scope`, `has_repo_files`).
   - Collects eligible `candidate_chunk_ids`.
   - **Lexical pass:** Sanitizes user query into safe FTS5 terms (quoting tokens containing `:`, `-`, `/`, `.` so identifiers like `CoreEngine::DeterministicRNG` or `misspellcasters:sfx:cast` work reliably!) and retrieves top `max(limit * 4, 40)` BM25-ranked hits constrained to `candidate_chunk_ids`.
   - **Vector pass (when `mode in ("hybrid", "vector")` and an embedder + non-noop `VectorBackend` is active):** Embeds query into `space_id` (`"text_default"` by default) and calls `vector_backend.search_filtered(space_id, q_vec, candidate_chunk_ids, top_k=max(limit * 4, 40))`.
   - **Reciprocal Rank Fusion (RRF):**
     $$\text{score}(c) = \text{authority\_mult}(c) \cdot \left(\frac{w_{\text{fts}}}{60 + r_{\text{fts}}(c)} + \frac{w_{\text{vec}}}{60 + r_{\text{vec}}(c)}\right)$$
     with defaults `w_fts = 0.55`, `w_vec = 0.45`, `authority_mult = 1.0` for `canonical` and `0.85` for `episodic` (so unverified episodic notes stay visible without outranking identical canonical ADRs/specs).
   - **Compact Card Output (~45–60 tokens/hit):**
     `{chunk_id, authority, badge, doc_type, kb_level, project_id, module_id, rel_path, heading_path, title, summary, est_tokens, score, tags, edge_count}` (plus key asset fields when `doc_type == "game_asset"`).
3. **Stage 3 — `kb_fetch`:**
   - Re-checks SQL scope policy on every requested `chunk_id` (returning `denied_ids` for any out-of-scope ID).
   - Enforces `effective_budget = min(requested_budget or role.max_fetch_tokens, role.max_fetch_tokens)`.
   - Packs full `body` + `metadata` + `edges` in requested order; stops cleanly once budget would be exceeded (always returning at least the first valid chunk if requested explicitly, truncated cleanly with `truncated: true` if that single chunk somehow exceeds budget) and reports `omitted_ids`.
   - Optional `include_neighbors`:
     - `"parent"`: prepends parent chunk's `heading_path` + `summary` (~40 tokens).
     - `"edges_1hop"`: appends compact index cards for up to 5 resolved 1-hop `chunk_edges` within scope and remaining token budget.
   - **Automatic citation tracking:** Any fetched `episodic_note` triggers an atomic `cite` event in `episodic.jsonl`, incrementing `reuse_count`.
4. **Cross-Game Reuse Contract (`kb_check_reuse(asset_id, direction="auto")`):**
   - **Bidirectional direction (`"auto"` | `"inbound"` | `"outbound"`):**
     - When `direction == "auto"`, branches on the source asset's `asset_status`:
       - Source in `{"missing", "tier0_placeholder", "candidate_found"}` → **inbound** (searches other projects for reusable assets with `asset_status IN ("ready", "in_production")` or `has_repo_files = 1`).
       - Source in `{"ready", "in_production"}` → **outbound** (searches other projects for unmet needs with `asset_status IN ("missing", "tier0_placeholder")` that could reuse it).
     - Candidates must match the source's `medium` and pass the caller's read-scope policy plus target repo `disallowed_licenses` filtering.
   - **Dual-Level Permanence Enforcement (aligned with `skills/asset-quality-and-permanence/SKILL.md`):**
     - If source has `permanence_scope == "universe"`: **hard-filter** candidates to the exact same `universe` (`c.universe = :source_universe`) and boost exact `permanence_ref` matches so cross-universe canon pollution never happens.
     - Other games' assets with `permanence_scope == "game"`: **hard-excluded** for cross-game reuse unless both share the exact same `universe` and `permanence_ref`, in which case they are returned with an explicit `adaptation_warning` flag (`"game-specific adaptation of shared universe canon; verify style/rig fit"`).
     - `permanence_scope == "none"` assets are freely eligible across projects subject to `medium` and license clearance.

### 5.8 Episodic Memory & Hybrid Promotion-to-Git (`workflow/knowledge/episodic.py` & `promotion.py`)

1. **Event-Sourced Staging Log (`episodic.jsonl`):**
   - Append-only JSONL under `.workflow-kb/episodic.jsonl` with advisory POSIX file locking (`fcntl.flock`).
   - Event types: `create`, `cite`, `promote`, `retract`, `extend_ttl`.
   - Valid note `kind`s: `"gotcha"`, `"debugging_lesson"`, `"decision_candidate"`, `"interface_note"`, `"asset_note"`, `"failure_postmortem"`.
   - Default TTLs: `30` days (or `project.yaml:knowledge_memory.episodic_ttl_days`); `60` days for `"failure_postmortem"` and `"decision_candidate"`.
   - Immediately indexed into SQLite `episodic_notes` + `chunks` + `chunks_fts` (+ text vector if active) with `authority = "episodic"` and badge `"[EPISODIC — unverified]"`.
2. **Trigger 1 — Non-Blocking FSM Hooks (`workflow/orchestrator/state_machine.py`):**
   - On `advance_feature(...)` transitioning into **`FEATURE_READY`**, AND on `fail_feature(...)` transitioning into **`ESCALATED`** (or any retry failure when the feature already has `promotion_candidate` / `failure_postmortem` notes):
     - Queries active unpromoted episodic notes for `(project_id, feature_id)`.
     - If **zero** notes exist: leaves the returned state dict and `state.json` completely untouched (100% backward compatible with all existing FSM tests!).
     - If **>= 1** notes exist: attaches a non-blocking `"episodic_promotion_summary"` object to the command output (listing count, top candidates with `note_id`, `kind`, `title`, `reuse_count`, `suggested_target`, and the exact `kb promote` command to review/draft them) and logs an event in `workflow/logs/events.jsonl`.
     - *(Crucial benefit per Tudor's feedback: failed and escalated implementations never lose their failure postmortems or debugging lessons!)*
3. **Trigger 2 — On-Demand Portfolio Curator Queue (`workflow/knowledge/promotion.py`):**
   - **`promote_queue(...)`:** Enforces the caller's compiled `knowledge_read` scope (so `implementer` sees only its active project's episodic queue, while `coordinator`/`designer`/`workflow-architect` see the portfolio queue). Lists active unpromoted notes scored by:
     `priority = (3.0 if promotion_candidate) + (2.5 if kind == "failure_postmortem") + (1.0 * reuse_count) + (1.5 if days_to_expiry <= 7)`.
     Maps each `suggested_target` to a recommended canonical path & owning role:
     - `"adr"` → `docs/adr/<YYYY-MM-DD>-<slug>.md` (`planner`, `workflow-architect`)
     - `"strategic"` → `docs/strategic/topics/<slug>.md` (`designer`)
     - `"spec"` → `<specs_dir>/<feature_id>/notes.md` (`planner`, `coordinator`)
     - `"asset_manifest"` → `docs/art/asset-manifest.yaml` (`asset-planner`)
     - `"runbook"` → `docs/qa/<slug>.md` or `docs/ci/<slug>.md` (`infra`, `workflow-architect`)
     - `"personal_memory"` → advisory action `"Use personal memory MCP memory_propose(...)"` (never writes to Git).
   - **`promote_draft(agent_role, repo_root, note_ids, target_relative, apply=False, write_mode="append")`:**
     - Validates `target_relative` for path traversal, symlink escape, `protected_write_prefixes`, and `agent_role`'s `access-policy.yaml` `can_write` / `forbidden_write` rules (enforcing strict `can_write` on promotion writes regardless of `STRICT_ACCESS_CAN_WRITE`!).
     - Synthesizes a clean Markdown section (or structured YAML entry snippet for `asset_manifest`) citing the `note_id`s, `feature_id`, `evidence`, and timestamps.
     - **`asset-manifest.yaml` / `.yaml` guard:** Because `docs/art/asset-manifest.yaml` is strictly schema-validated (`additionalProperties: false`), `apply=True` is **rejected** for `.yaml`/`.yml` targets with a clear guidance message (`"draft-only for YAML manifests; integrate snippet manually and run check-project"`). `apply=False` returns the structured YAML candidate snippet safely.
     - **Existing Markdown target behavior (`write_mode`: `"append"` | `"new_version"`):**
       - With `apply=False` (default): returns the drafted content + target path preview without touching disk.
       - With `apply=True` on a nonexistent Markdown path: creates the new file cleanly.
       - With `apply=True` on an existing Markdown path:
         - `write_mode == "append"` (default for living logs/notes/runbooks): appends a timestamped promoted section without overwriting existing text.
         - `write_mode == "new_version"` (honoring `MEM-94` for evolving specs/topic docs): copies existing content + appended section into a new sibling versioned file (`<stem>-v1.1.md`, incrementing minor version if `-v<M>.<m>` already exists) with `supersedes: <original_rel_path>` frontmatter, never overwriting the original, and returns `effective_target_relative` so `promote_mark` links to the exact created version!
     - **Filesystem-only contract:** Promotion tools never run `git commit`, `git add`, or `git push` automatically. All Git mutations stay exclusively in `workflow/tools/git_mr.py` (which enforces `effective_GIT_ENABLED` and `logs/git-deferred-actions.log`).
   - **`promote_mark(agent_role, repo_root, note_ids, promoted_to_relative)`:**
     - Allowed roles: `{"coordinator", "designer", "planner", "asset-planner", "infra", "workflow-architect"}`.
     - Validates that `promoted_to_relative` resolves safely inside `repo_root` (no traversal/symlink escape) **and exists on disk** before mutating state—preventing accidental deletion of episodic notes pointing to nonexistent files.
     - Appends `promote` events to `episodic.jsonl`, updates `episodic_notes.status = 'promoted'` and `promoted_to_path`, removes the episodic chunk from active `chunks`/`chunks_fts`/vectors (eliminating duplicate hits once the promoted Git file is indexed), and records a `PROMOTED_TO` audit edge.
   - **`gc_expired()`:** Marks notes past `expires_at` as `expired` and purges them from active search tables while keeping full history in `episodic.jsonl`.

### 5.9 CLI, MCP Server & Documentation Integration

1. **CLI (`workflow/cli.py` + `workflow/tools/kb_cli.py`):**
   - Keeps `kb-index` completely unchanged for backward compatibility.
   - Adds `kb` subcommand: `index`, `toc`, `search`, `fetch`, `note {write|retract|list}`, `promote {list|draft|mark}`, `asset-search`, `match-bundle`, `check-reuse`, `gc`, `status`.
2. **MCP Server (`mcp/workspace_agent_mcp/server.py` + `vector_runtime.py`):**
   - Preserves all 11 existing tools with identical signatures and behavior.
   - Updates `workflow_project_info` to include `"asset_profile"` and `"knowledge_memory"`; adds `"asset-planner"` to `_KB_REBUILD_ROLES` and `_AUDIT_ROLES` (fulfilling `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md` §6A).
   - Adds **14 new tools** on `WorkspaceAgentHandlers` (all stdlib-testable directly without requiring `mcp` or `sqlite-vec`!) with explicit role gating:
     - **Read (8 tools, all enforce compiled `knowledge_read` scope + optional `scope_token`):** `kb_toc`, `kb_query`, `kb_fetch`, `kb_asset_search`, `kb_match_bundle`, `kb_check_reuse`, `kb_promote_queue`, `kb_status`.
     - **Write / Role-gated (6 tools):**
       - `kb_sync`: allowed roles `{"coordinator", "designer", "asset-planner", "creative-producer", "workflow-architect"}` (union of `_KB_REBUILD_ROLES` and Roadmap §5.3).
       - `kb_note_write`: any valid V2 role (scoped to caller's active project / `scope_token`).
       - `kb_note_retract`: note's original `author_role` **or** steward roles `{"coordinator", "designer", "workflow-architect"}`.
       - `kb_promote_draft`: enforces `access-policy.yaml` `can_write`/`forbidden_write` for `agent_role` against `target_relative` (draft-only for `.yaml`/`.yml`).
       - `kb_promote_mark`: allowed roles `{"coordinator", "designer", "planner", "asset-planner", "infra", "workflow-architect"}` + requires `promoted_to_relative` to exist on disk under `project_relative`.
       - `kb_mint_scope_token`: strictly `{"coordinator"}` only (matching `_TRANSITION_ROLES`).
   - Adds `mcp/workspace_agent_mcp/requirements-vectors.txt` (`sqlite-vec>=0.1.6`, `fastembed>=0.4.0`) and documents setup in `mcp/workspace_agent_mcp/README.md`.
3. **Config, Schemas, Templates & Docs:**
   - `workflow/config_loader.py`: add `DEFAULT_KNOWLEDGE_MEMORY`, merge `knowledge_memory`, merge `access_overrides.<role>.knowledge_read`.
   - `workflow/schemas/project-config.schema.json` + `workflow/tools/check_project.py`: validate optional `knowledge_memory` and `access_overrides.<role>.knowledge_read`.
   - `workflow/templates/project.{game,library,android}.yaml`: add commented/default `knowledge_memory` block passing `audit_project` with zero warnings.
   - `skills/knowledge-base-management/SKILL.md`, `docs/STRATEGIC_KB_HIERARCHY.md`, `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`, `README.md`: update to document the hybrid SQLite knowledge memory, progressive retrieval (`kb_toc` → `kb_query` → `kb_fetch`), episodic write/promotion workflow, and multimodal upgrade seam.

---

## 6. Decisions Made vs. Left to the Builder

### Decided by User
1. **Option B (SQLite-First Hybrid):** `SQLite + FTS5 + thin VectorBackend adapter + explicit edges`, keeping `workflow/` 100% stdlib and vectors inside `mcp/workspace_agent_mcp/.venv`.
2. **Multimodal upgrade seam via thin `VectorBackend` adapter + named embedding spaces** (per-project opt-in later, zero v1 multimodal bloat).
3. **Agent-written runtime/episodic memory + Hybrid Promotion-to-Git flow**, explicitly capturing lessons learned on **both** successful (`FEATURE_READY`) and failed/escalated (`ESCALATED`) runs, plus an on-demand curator queue.

### Calls Made in This Spec (Overrideable During Review)
1. **Shared `.workflow-kb/` store locator (anti-split-brain + test-safe):** Explicit `--kb-dir`/`AGENT_WORKFLOW_KB_DIR` → explicit workspace root (when `repo_root` is inside it) → safe sibling-workspace auto-discovery when `repo_root` lives inside non-submodule `workflow_root.parent` (`Separate/.workflow-kb/`) → standalone `<repo_root>/.workflow-kb/` fallback; `state_machine` also accepts `kb_dir` from MCP `workflow_transition`.
2. **Stdlib `SqliteBlobVectorBackend` alongside `SqliteVecBackend`:** Including a tiny stdlib float32-blob exact cosine backend in `workflow/knowledge/vector_backend.py` enables full hybrid RRF + multi-space unit testing in `workflow/tests/` with zero third-party deps, while MCP uses `SqliteVecBackend` + `fastembed` (`BAAI/bge-small-en-v1.5`).
3. **`kb_search` preserved, new hybrid tool named `kb_query`:** Keeping legacy `kb_search(project_relative, query)` untouched avoids breaking existing MCP callers/tests; new progressive workflow uses `kb_toc` → `kb_query` → `kb_fetch`.
4. **Config inheritance for `knowledge_memory.enabled`:** Omitting `knowledge_memory.enabled` inherits `knowledge_index.enabled`, preserving opt-out repos like `RationalInsanity`.
5. **Enforced `allowed_kb_levels` + `cross_project_read` inside `scope_token`:** Every role gets explicit `allowed_kb_levels` defaults (`implementer`: `L3/interface/episodic`, `reviewer`: `L1/L3/interface/episodic`, etc.), and `scope_token` carries capped `cross_project_read` (defaulting to `"none"` when pinned to a `project_id`).
6. **Promotion safety & `MEM-94` versioning:** `kb_promote_draft` is filesystem-only (Git commits stay in `git_mr.py`), enforces strict `can_write`/`forbidden_write`, supports `write_mode: "append" | "new_version"` (`-v1.x.md` + `supersedes:`) for Markdown, stays draft-only (`apply=False`) for strictly schema-validated `.yaml` manifests, and `kb_promote_mark` requires the target file to exist on disk.
7. **Bidirectional `kb_check_reuse` with Dual-Level Permanence enforcement:** Automatically branches inbound vs. outbound based on source asset `status`; hard-filters `permanence_scope == "universe"` to same `universe` and hard-excludes other games' `permanence_scope == "game"` assets unless same `universe` + `permanence_ref` (flagged with `adaptation_warning`).
8. **Role allowlists on new MCP write tools:** `kb_sync` allows `coordinator`, `designer`, `asset-planner`, `creative-producer`, `workflow-architect`; `kb_note_retract` allows note author or stewards (`coordinator`, `designer`, `workflow-architect`); `kb_mint_scope_token` is `coordinator`-only; `kb_promote_queue` enforces caller `knowledge_read` scope.

### Left to the Builder
- Exact SQL index names, internal helper decomposition, and FTS5 query sanitizer edge-case rules (so long as all symbol/punctuation test cases pass without `sqlite3.OperationalError`).
- Exact Markdown formatting of `kb_promote_draft` output sections and `kb_match_bundle` license-compatibility scoring heuristics.
- Exact unit test fixtures and mock deterministic embedder implementation in `workflow/tests/`.
