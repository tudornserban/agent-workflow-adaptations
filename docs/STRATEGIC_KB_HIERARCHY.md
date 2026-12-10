# Strategic Knowledge Base Hierarchy (L0–L3) & Hybrid Knowledge Memory

## Hierarchy

| Level | Location | Purpose |
|-------|----------|---------|
| **L0** | `docs/strategic/INDEX.md` | Navigation hub with one-line pointers to pillars and active epics. |
| **L1** | `docs/strategic/pillars/*.md` | Vision, core loop, art/audio pillars, non-negotiable architectural rules. |
| **L2** | `docs/strategic/topics/*.md` | Deep topic pages (lore canon, faction identity, economy, user-profile summaries). |
| **L3** | `specs/`, `docs/adr/`, `docs/epics/`, `docs/design/` | Execution artifacts linked from L0–L2 rather than duplicated. |

## Hybrid Knowledge Memory Engine (`workflow/knowledge/`)

Alongside the legacy `manifest.json` builder, V2 includes a stdlib-only SQLite-first hybrid engine (`.workflow-kb/knowledge.db` + `.workflow-kb/episodic.jsonl`, gitignored):

- **Structure-Aware Chunking:** Markdown heading trees (`L0`–`L3`), `docs/art/asset-manifest.yaml` (`game_asset` + `game_asset_profile`), and interface contracts (`src/interfaces/`, `core/interfaces/`, `ffi/`, `workflow/schemas/`, `module_workflow`).
- **3-Stage Progressive Retrieval:** `kb_toc` → `kb_query` (`FTS5 + VectorBackend + RRF` + `chunk_edges`) → `kb_fetch` (IDOR-checked, `token_budget`-bounded, optional `parent`/`edges_1hop` neighbors).
- **Hard Role Read Scoping:** Configured per role via `workflow/policies/access-policy.yaml:roles.<role>.knowledge_read` (and per-repo `access_overrides.<role>.knowledge_read`), with optional HMAC-SHA256 `coordinator`-minted `scope_token`s (`kb_mint_scope_token`).
- **Episodic Memory & Promotion-to-Git:** Runtime learnings written via `kb_note_write` / `kb note write` are tagged `[EPISODIC — unverified]` with TTL, auto-cited on fetch, surfaced non-blockingly on `FEATURE_READY` and `ESCALATED` FSM transitions, and promoted back to Git via `kb_promote_queue` → `kb_promote_draft` (`append` | `new_version` for Markdown; draft-only for `.yaml`) → `kb_promote_mark`.
- **Multi-Machine / Remote-Agent Episodic Sync:** Optional sharded private Git state repo (`python3 workflow/cli.py kb sync init <private-repo-url>`) writes per-machine shards under `.workflow-kb/sync/episodic/<writer_id>.jsonl`, auto-pulling (TTL-gated) on reads/sync and auto-pushing offline-safely on episodic writes/citations/promotions with conflict-free CRDT replay.
- **Multimodal & Vector Upgrade Seam:** Configured per repo via `workflow/project.yaml:knowledge_memory` (`enabled`, `vector_backend`, `modalities`, `index_interfaces`, `interface_roots`, `episodic_ttl_days`), using named `embedding_spaces` + `VectorBackend` Protocol (`NoopVectorBackend`, `SqliteBlobVectorBackend`, optional MCP `SqliteVecBackend` + `FastEmbedTextEmbedder`, and future `image`/`audio` or `lancedb` extensions).

```bash
# Hybrid CLI
python3 workflow/cli.py --repo-root . kb index
python3 workflow/cli.py --repo-root . kb toc --role coordinator
python3 workflow/cli.py --repo-root . kb search "status effects" --role planner
python3 workflow/cli.py --repo-root . kb sync status
python3 workflow/cli.py --repo-root . kb status
```

## Legacy V2 Index Builder (`workflow/tools/build_knowledge_index.py`)

Run from any consumer repo via:
```bash
python3 scripts/workflow.py kb-index
python3 scripts/workflow.py kb-index --dry-run
```

- Reads `knowledge_index` from `workflow/project.yaml` (`enabled`, `output_path`, `scan_roots`).
- Default output: `docs/strategic/_index/manifest.json`.
- **Opt-out repos:** Setting `knowledge_index: { enabled: false }` (e.g., `RationalInsanity`) causes `kb-index`, `kb index` / `kb_sync` (unless `knowledge_memory.enabled: true` is explicitly set), `check-project`, and MCP `kb_search` / `kb_rebuild_index` to skip cleanly with exit code `0` without recreating `docs/strategic/`.
