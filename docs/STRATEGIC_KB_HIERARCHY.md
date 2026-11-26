# Strategic Knowledge Base Hierarchy (L0–L3) & V2 Index Builder

## Hierarchy

| Level | Location | Purpose |
|-------|----------|---------|
| **L0** | `docs/strategic/INDEX.md` | Navigation hub with one-line pointers to pillars and active epics. |
| **L1** | `docs/strategic/pillars/*.md` | Vision, core loop, art/audio pillars, non-negotiable architectural rules. |
| **L2** | `docs/strategic/topics/*.md` | Deep topic pages (lore canon, faction identity, economy, user-profile summaries). |
| **L3** | `specs/`, `docs/adr/`, `docs/epics/`, `docs/design/` | Execution artifacts linked from L0–L2 rather than duplicated. |

## V2 Index Builder (`workflow/tools/build_knowledge_index.py`)

Run from any consumer repo via:
```bash
python3 scripts/workflow.py kb-index
python3 scripts/workflow.py kb-index --dry-run
```

- Reads `knowledge_index` from `workflow/project.yaml` (`enabled`, `output_path`, `scan_roots`).
- Default output: `docs/strategic/_index/manifest.json`.
- **Opt-out repos:** Setting `knowledge_index: { enabled: false }` (e.g., `RationalInsanity`) causes `kb-index`, `check-project`, and MCP `kb_search` / `kb_rebuild_index` to skip cleanly with exit code `0` without recreating `docs/strategic/`.
