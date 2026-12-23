---
name: knowledge-base-management
description: Maintain the L0-L3 Strategic Knowledge Base hierarchy, run scoped 3-stage hybrid retrieval (kb_toc -> kb_query -> kb_fetch), capture episodic learnings, and promote validated notes to Git.
---

# Knowledge Base Management (L0–L3 & Hybrid Knowledge Memory)

## When to Use
Use when any V2 role queries or updates project knowledge, when `designer`/`coordinator`/`asset-planner`/`creative-producer`/`workflow-architect` syncs indexes, or when reviewing and promoting `[EPISODIC — unverified]` learnings back to Git in repos where `knowledge_index.enabled` / `knowledge_memory.enabled` is `true`.

*(Note: Skip KB creation/indexing completely in repos that set `knowledge_index.enabled: false`, such as `RationalInsanity`, unless `knowledge_memory.enabled: true` is explicitly configured.)*

## L0–L3 Hierarchy
- **L0 (`docs/strategic/INDEX.md`):** Navigation map — one-line pointers to pillars and active epics.
- **L1 (Pillars):** Vision, core loop, art/audio pillars, non-negotiable constraints.
- **L2 (Topic Pages):** Deep dives on factions, economy, lore canon, UI guidelines, user-profile summaries.
- **L3 (Execution Artifacts):** Links out to `specs/`, `docs/adr/`, `docs/epics/`, and `docs/design/` (never duplicate specs inside L1/L2).

## 3-Stage Progressive Retrieval (MCP & CLI)
Prefer progressive disclosure over reading entire directories:
1. **Stage 1 (`kb_toc` / `python3 workflow/cli.py kb toc`):** Inspect accessible projects, `doc_type` counts, and L0/L1 entry points (~150–300 tokens).
2. **Stage 2 (`kb_query` / `python3 workflow/cli.py kb search "<query>"`):** Retrieve compact index cards scored via SQL pre-filtering + FTS5 + `VectorBackend` RRF.
3. **Stage 3 (`kb_fetch` / `python3 workflow/cli.py kb fetch <chunk_id>...`):** Fetch exact chunks bounded by role `max_fetch_tokens` and `token_budget`, optionally expanding `include_neighbors="parent"` or `"edges_1hop"`.

All queries enforce `workflow/policies/access-policy.yaml:roles.<role>.knowledge_read` (and optional `coordinator`-minted `scope_token`s).

## Episodic Memory & Promotion-to-Git
- **Capture runtime learnings:** Use `kb_note_write` (`workflow/cli.py kb note write`) with kind `gotcha`, `debugging_lesson`, `decision_candidate`, `interface_note`, `asset_note`, or `failure_postmortem`. Notes are stored in `.workflow-kb/episodic.jsonl` and immediately searchable as `[EPISODIC — unverified]` with TTL (30d default, 60d for `failure_postmortem`/`decision_candidate`).
- **Harvest stranded anomalies:** Run `kb_harvest_anomalies` (`workflow/cli.py kb harvest-anomalies [--workspace] [--dry-run]`) to idempotently ingest `wrong_assumptions`, telemetry `errors`, and `events.jsonl` `fail`/`ESCALATED` entries into `debugging_lesson`/`failure_postmortem` notes deduplicated by `anomaly_key:<hash>`.
- **Retract stale/wrong notes:** `kb_note_retract` (original author or `coordinator`/`designer`/`workflow-architect`).
- **Promote to canonical Git docs:**
  - Review `episodic_promotion_summary` emitted on `FEATURE_READY` / `ESCALATED` FSM transitions or inspect `kb_promote_queue` (`workflow/cli.py kb promote list`).
  - Synthesize a write-policy-checked draft with `kb_promote_draft` (`write_mode="append"` or `"new_version"` for `-v1.x.md` with `supersedes:`; `.yaml`/`.yml` targets are strictly draft-only with `apply=False`).
  - Once written to disk, run `kb_promote_mark` (`workflow/cli.py kb promote mark`) and refresh the index.

## Refreshing the Indexes
Run after adding, renaming, or removing strategic/architecture docs, interface contracts, or asset manifests:
```bash
# Hybrid SQLite KB sync (single repo or portfolio):
python3 workflow/cli.py --repo-root . kb index
python3 workflow/cli.py --workspace-root /path/to/Separate kb index --workspace

# Legacy manifest.json builder (backward compatible):
python3 scripts/workflow.py kb-index
python3 scripts/workflow.py kb-index --dry-run
```
