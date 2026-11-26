---
name: knowledge-base-management
description: Maintain the L0-L3 Strategic Knowledge Base hierarchy and refresh manifest.json via the V2 kb-index CLI.
---

# Knowledge Base Management (L0–L3)

## When to Use
Use when `designer`, `coordinator`, or `workflow-architect` adds, reorganizes, or queries strategic docs in a consumer repo where `knowledge_index.enabled: true`.

*(Note: Skip KB creation/indexing completely in repos that set `knowledge_index.enabled: false`, such as `RationalInsanity`.)*

## L0–L3 Hierarchy
- **L0 (`docs/strategic/INDEX.md`):** Navigation map — one-line pointers to pillars and active epics.
- **L1 (Pillars):** Vision, core loop, art/audio pillars, non-negotiable constraints.
- **L2 (Topic Pages):** Deep dives on factions, economy, lore canon, UI guidelines, user-profile summaries.
- **L3 (Execution Artifacts):** Links out to `specs/`, `docs/adr/`, `docs/epics/`, and `docs/design/` (never duplicate specs inside L1/L2).

## Refreshing the Index
Run after adding, renaming, or removing strategic/architecture docs:
```bash
python3 scripts/workflow.py kb-index
# Dry-run without writing:
python3 scripts/workflow.py kb-index --dry-run
```
Agents load targeted files from `docs/strategic/_index/manifest.json` (or via `workspace-agent` MCP `kb_search` / `kb_get`) instead of scanning the entire repository.
