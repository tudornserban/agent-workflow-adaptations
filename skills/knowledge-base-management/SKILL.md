---
name: knowledge-base-management
description: Read/write contract for the hierarchical strategic knowledge store under docs/strategic/. Use whenever the Game Dev Strategic Agent (or delegated maintainer) loads, updates, or reconciles KB docs, gaps, or index manifests.
---

# Knowledge base management

## Invocation

**If and only if** you are the **Game Dev Strategic Agent** (or explicitly maintaining strategic KB) **and** you will read or write under `docs/strategic/`, follow this skill before editing files.

## Before writes

1. Read `docs/strategic/README.md` if it exists (L0 navigation).
2. Read `docs/strategic/_index/manifest.json` if present (T2+ projects).
3. Prefer **citations** to `docs/design/`, `docs/specs/`, and ADRs instead of copying long passages into KB.

## Hierarchy rules

- **L0:** Single README with pillar links and “how to update”.
- **L1 pillars:** `game_design`, `technical`, `production`, `workflow`, `user_model` (user_model links to `user-profile/` and `preference-model.md` where used).
- **L2:** One topic per file where possible; cross-link siblings.
- **L3:** Evidence paths only in tables or bullet lists.

## Gap tracker

- All structural changes to “what we believe is true” must update `knowledge_gaps.json` (resolve, split, or add gaps).
- Never delete gap history; set `resolved_at` and optional `superseded_by`.

## Index refresh

After adding or moving multiple KB files:

```bash
python AgentWorkflowAdaptations/tools/build-knowledge-index.py --project-root <PATH_TO_GAME_REPO>
```

## What not to do

- Do not write authoritative **design specs** in `docs/strategic/` — those live under `docs/design/` (Game Design Agent).
- Do not duplicate `preference-model.md` prose; link to it from `user_model` pillar.
