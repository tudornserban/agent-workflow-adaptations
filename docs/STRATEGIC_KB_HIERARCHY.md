# Hierarchical strategic knowledge base

**Maintainer:** Game Dev Strategic Agent (see [`agents/game-dev-strategic-agent.md`](../agents/game-dev-strategic-agent.md)).  
**Skill:** [`skills/knowledge-base-management/SKILL.md`](../skills/knowledge-base-management/SKILL.md).

## Layers

| Layer | Location | Purpose |
|-------|----------|---------|
| **L0** | `docs/strategic/README.md` | Navigation, links to pillars, index path, maintenance rules |
| **L1** | `docs/strategic/pillars/` (optional dir) or named pillar files | `game_design`, `technical`, `production`, `workflow`, `user_model` |
| **L2** | Topic pages under each pillar (e.g. `pillars/game_design/core_loop.md`) or legacy flat files at `docs/strategic/*.md` | Detailed synthesis |
| **L3** | Links only | Evidence in `docs/design/`, `docs/specs/`, ADRs, `decision-log.md` — do not duplicate long excerpts |

## Legacy flat files (still valid)

Games may keep `game_design_understanding.md`, `technical_understanding.md`, etc. at `docs/strategic/` root. The strategic agent should:

1. Add `docs/strategic/README.md` if missing (L0).
2. Prefer linking L2 topics from README rather than merging everything into one giant file.
3. Run `python AgentWorkflowAdaptations/tools/build-knowledge-index.py --project-root <repo>` after large doc moves.

## Index

Generated manifest: `docs/strategic/_index/manifest.json` (git-tracked or CI-generated).

Agents at **T2+** should read the manifest first, then open only listed paths for the current `context_pack` (see handoff DTOs).
