# Cross-Game Asset Memory & Vector DB Integration Roadmap

Implementation blueprint for indexing `docs/art/asset-manifest.yaml` and `workflow/project.yaml:asset_profile` across all `GameSeeds` and app repositories into a future cross-game vector database integrated with Tudor's memory ecosystem.

> **Status:** Phase 1 (Data Contract & Conversational `asset-planner`) is live. Phase 2 (Deterministic CLI/MCP + Vector Ingestion Pipeline) is specified below so zero manifest migration is required when implemented.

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

## 5. Portfolio Sync & Incremental Indexing Pipeline (To Implement Later)

1. **Discovery & Parsing:** Scan `$SEPARATE_WORKSPACE_ROOT/{GameSeeds/*,Apps/*}` reusing `workflow/config_loader.py` (`load_project_config`, `parse_yaml`) and `workflow/tools/check_project.py` (`validate_asset_manifest_dict`) — mirroring `workflow/tools/evaluate_runs.py --workspace-root`. Skip repos without a manifest; abort ingestion for any repo failing hard manifest validation.
2. **Idempotent Upserts & Tombstones:**
   - Compare each record's `content_hash` against the stored vector-DB metadata for `asset.id`.
   - Re-embed and upsert only changed or new `asset.id` records.
   - Delete (or mark tombstoned) any stored `doc_type == "game_asset"` ID for a scanned `project_id` that no longer exists in that repo's `docs/art/asset-manifest.yaml`.
3. **Sync Triggers:**
   - Manual / CI CLI: `python3 workflow/cli.py assets index --workspace-root <Separate>` (or single-repo `--repo-root <repo>`).
   - Optional Git post-commit / CI job hook whenever `docs/art/asset-manifest.yaml` or `workflow/project.yaml` changes.
   - Role-gated MCP re-index trigger (`asset-planner`, `creative-producer`, `coordinator`, `workflow-architect`).

---

## 6. Planned Phase-2 Tooling & Query Interfaces

### A. `mcp/workspace_agent_mcp/server.py` Upgrades
- Add `"asset_profile": cfg["asset_profile"]` to `workflow_project_info` (left strictly unchanged in Phase 1).
- Optionally add `"asset-planner"` to `_KB_REBUILD_ROLES` and `_AUDIT_ROLES` so `asset-planner` can refresh KB manifests and log audit events when MCP-driven automation begins.

### B. Deterministic CLI / MCP Tools (Zero Vector Search Needed)
- `workflow/cli.py assets validate` — standalone manifest validation outside full `check-project`.
- `workflow/cli.py assets missing [--tier M1] [--medium sfx]` — deterministic gap report grouped by milestone and `asset_class`.
- `workflow/cli.py assets sync-disk` — diffs `repo_paths[]` against actual files under `assets/`, flagging stale `ready` entries and unindexed binaries.

### C. Semantic Cross-Game Vector MCP Tools
- `game_kb_asset_search(query, filters?)` — semantic + metadata search across all games (e.g., *"find existing CC0 dark-fantasy UI frames across GameSeeds"*).
- `game_kb_match_bundle(bundle_summary, license, engine, project_id?)` — vector-match an external bundle's contents against `status == "missing"` entries in one game or across the entire portfolio, filtered by license and engine compatibility.
- `game_kb_check_reuse(asset_id)` — find cross-game or shared-universe reuse candidates respecting `universe`, `permanence_scope`, `permanence_ref`, and license terms.
