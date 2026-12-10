# Cross-Game Asset Memory & Vector DB Integration Roadmap

Implementation blueprint for indexing `docs/art/asset-manifest.yaml` and `workflow/project.yaml:asset_profile` across all `GameSeeds` and app repositories into the cross-game hybrid knowledge and vector store integrated with Tudor's workflow ecosystem.

> **Status:** Phase 1 (Data Contract & Conversational `asset-planner`) AND **Phase 2 (Hybrid SQLite + FTS5 + VectorBackend Engine, CLI `workflow/cli.py kb ...`, and `workspace-agent` MCP tools)** are **LIVE**. Multimodal (`image`/`audio`) embedders and `LanceDBBackend` remain future opt-in extensions via the `VectorBackend` / `embedding_spaces` seam.

---

## 1. System Boundary: Personal `memory` MCP vs. Game Knowledge Vector DB

Keep personal tastes cleanly separated from versioned, repository-grounded project facts; query both together during asset planning and bundle vetting:

| System | Owns | Authority & Lifecycle |
|---|---|---|
| **Personal `memory` MCP** (`MEM-*`, `PRF-*`, `taste_profile`) | Tudor's durable cross-project tastes, aesthetic principles (`VIS`, `AUDIO`, `UX`), standing workflow rules, and personal decisions. | Curated via `memory_propose` / curator merges; independent of any single Git commit. |
| **Game Knowledge Vector DB** (hosted via `workspace-agent` MCP or sibling `game-kb` MCP) | Repo-grounded, versioned game facts across all repositories: GDDs, mechanics, lore, architecture docs, `workflow/project.yaml:asset_profile`, and `docs/art/asset-manifest.yaml` records. | Rebuilt/synced deterministically from Git repositories; never edited manually in the vector store. |

---

## 2. Atomic Chunking & Document Identity

Every repository emits two cleanly typed document kinds with globally unique, deterministic primary keys:

1. **Asset Document (`doc_type: "game_asset"`):**
   - **Unit:** Exactly 1 entry from `docs/art/asset-manifest.yaml:assets[]`.
   - **Primary Key:** `asset.id` (`<project_id>:<medium>:<slug>`, validated unique and prefix-locked by `workflow/tools/check_project.py`).
2. **Game Asset Profile Document (`doc_type: "game_asset_profile"`):**
   - **Unit:** 1 per repository synthesized from `workflow/project.yaml:asset_profile` + optional summary of `asset_profile.art_bible_path`.
   - **Primary Key:** `<project_id>:asset_profile`.

---

## 3. Deterministic Embedding Text Composition

Embed **semantic, functional, and aesthetic fields only**. Exclude volatile operational fields (`status`, `estimated_cost_usd`, `estimated_effort`, `repo_paths`, `updated_at`, `price_usd`) from the embedding string and keep them in structured metadata filters so semantic similarity reflects *what an asset is and how it looks/sounds*, not whether it costs `$5` or is currently `missing`.

### Canonical Asset Embedding Template

```text
Game: {project_name} ({project_id}) | Universe: {universe or "standalone"} | Engine: {engine or "unspecified"}
Asset: {name} | Class: {asset_class} | Medium: {medium} | Tier: {milestone_tier}
Purpose: {summary}
Characteristics: format={characteristics.format}; budget={characteristics.dimensions_or_budget}; engine={characteristics.engine_notes}; rig_or_loop={characteristics.loop_or_rig}; accessibility={characteristics.accessibility_notes}
Style: mood={style.palette_mood}; tags={", ".join(style.style_tags)}; permanence={style.permanence_scope} ({style.permanence_ref or "none"})
Tier-0 Fallback: {tier0_fallback}
Tags: {", ".join(tags)}
```

*(Omit empty/null subfields cleanly during rendering — never insert `"None"` or `"N/A"` filler words.)*

---

## 4. Filterable Metadata Schema

Attach all 18 structured metadata fields to every `game_asset` vector record so hybrid queries combine exact SQL/metadata filtering with vector similarity:

| Field | Type | Source |
|---|---|---|
| `doc_type` | `string` | `"game_asset"` or `"game_asset_profile"` |
| `project_id` | `string` | `manifest.project_id` |
| `universe` | `string \| null` | `manifest.universe` (fallback: `asset_profile.universe_canon_ref`) |
| `engine` | `string \| null` | `asset_profile.engine` |
| `medium` | `string` | `asset.medium` |
| `asset_class` | `string` | `asset.asset_class` |
| `milestone_tier` | `string` | `asset.milestone_tier` (`M0`–`M4`) |
| `status` | `string` | `asset.status` (`missing` \| `tier0_placeholder` \| `candidate_found` \| `in_production` \| `ready` \| `deferred`) |
| `permanence_scope` | `string` | `asset.style.permanence_scope` (default `"none"`) |
| `permanence_ref` | `string \| null` | `asset.style.permanence_ref` |
| `selected_lane` | `string \| null` | `asset.selected_lane` |
| `license` | `string \| null` | `asset.provenance.license` (when acquired/produced) |
| `attribution_required` | `bool \| null` | `asset.provenance.attribution_required` |
| `has_repo_files` | `bool` | `len(asset.repo_paths) > 0` |
| `style_tags` | `list[string]` | `asset.style.style_tags` |
| `tags` | `list[string]` | `asset.tags` |
| `updated_at` | `string` | `manifest.updated_at` (ISO-8601 UTC) |
| `content_hash` | `string` | `sha256` hex digest of canonical sorted-key JSON serialization of the asset entry + merged `asset_profile` slice |

---

## 5. Portfolio Sync & Incremental Indexing Pipeline (Implemented)

1. **Discovery & Parsing:** `workflow/knowledge/indexer.py` (`index_repo`, `index_workspace`) scans `$SEPARATE_WORKSPACE_ROOT/{GameSeeds/*,Apps/*,CoreEngine,AgentWorkflowAdaptations}` reusing `workflow/config_loader.py` (`load_project_config`, `parse_yaml`) and `workflow/tools/check_project.py` (`validate_asset_manifest_dict`). Skips repos without a manifest; records repo-level manifest validation errors without aborting other repos.
2. **Idempotent Upserts & Tombstones:**
   - Compares each record's `content_hash` against stored chunks/vectors (`chunks`, `chunk_vectors`).
   - Re-embeds and upserts only changed or new `asset.id` records.
   - Tombstones canonical records for deleted files or removed asset entries while never touching episodic notes.
3. **Sync Triggers:**
   - CLI: `python3 workflow/cli.py kb index --workspace --workspace-root <Separate>` (or single-repo `--repo-root <repo>`).
   - Role-gated MCP trigger: `kb_sync` (`coordinator`, `designer`, `asset-planner`, `creative-producer`, `workflow-architect`).

---

## 6. Phase-2 Tooling & Query Interfaces (Live)

### A. `mcp/workspace_agent_mcp/server.py` Upgrades
- `workflow_project_info` returns `"asset_profile": cfg["asset_profile"]` and `"knowledge_memory": cfg["knowledge_memory"]`.
- `"asset-planner"` is included in `_KB_REBUILD_ROLES`, `_AUDIT_ROLES`, `_KB_SYNC_ROLES`, and `_KB_PROMOTE_MARK_ROLES`.

### B. Deterministic Asset & KB CLI (`workflow/cli.py`)
- `workflow/cli.py check-project` — validates `workflow/project.yaml` and `docs/art/asset-manifest.yaml`.
- `workflow/cli.py kb index` / `kb toc` / `kb search` / `kb fetch` / `kb status` — stdlib-only hybrid SQLite + FTS5 + edge + episodic retrieval and indexing.
- `workflow/cli.py kb asset-search` / `kb match-bundle` / `kb check-reuse` — CLI interfaces for cross-game asset queries, bundle matching, and permanence/license reuse checks.

### C. Semantic Cross-Game Vector & Asset MCP Tools (`workspace-agent`)
- `kb_asset_search(agent_role, query?, ...)` — hybrid semantic + metadata search across all indexed games (e.g., *"find existing CC0 dark-fantasy UI frames across GameSeeds"*).
- `kb_match_bundle(agent_role, bundle_summary, license_name?, engine?, ...)` — matches an external bundle's contents against `status IN ("missing", "tier0_placeholder")` entries across one game or the full portfolio, enforcing `disallowed_licenses` and engine compatibility.
- `kb_check_reuse(agent_role, asset_id, direction="auto", ...)` — bidirectional cross-game or shared-universe reuse check enforcing `universe`, Dual-Level Permanence (`permanence_scope`, `permanence_ref` with `adaptation_warning`), and license terms.
