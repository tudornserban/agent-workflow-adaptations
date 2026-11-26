# ADR 2026-11-26: Unified V2 Agentic Workflow Engine & Removal of Legacy V1

**Status:** Accepted  
**Date:** 2026-11-26  
**Spec:** [`docs/superpowers/specs/2026-11-26-unified-v2-agent-workflow-design.md`](../superpowers/specs/2026-11-26-unified-v2-agent-workflow-design.md)

## Context
Nine `GameSeeds` repos and `CoreEngine` drifted across three incompatible workflow generations: 5 forked copy-pasted V2 Python `workflow/` engines, 3 legacy V1 Cursor-only setups with 15–22 agent files, 1 custom GitHub PR builder/validator loop (`RationalInsanity`), and `CoreEngine`'s standalone module-by-module workflow. Meanwhile `AgentWorkflowAdaptations` still hosted only legacy V1 Cursor sync templates.

## Decision
1. **Scrap V1 cleanly:** Remove `AGENT_SYNC.md`, `GAME_DEV_CPP_WORKFLOW.md`, `agents/`, `tools/`, `schemas/`, legacy V1 docs, and 11 redundant granular asset skill folders.
2. **Canonical stdlib V2 kernel in `workflow/`:** Consolidate all generic V2 improvements (parameterized FSM, case-insensitive protected paths, dynamic review invariants, portfolio telemetry evaluator, GitLab/GitHub `git_mr.py`, generalized upstream divergence watcher, `module_workflow` gating, `check_project.py`, and stdlib YAML parser) into Python 3.10+ stdlib-only code.
3. **CoreEngine-style consumer discovery:** Consumer repos store only `AGENTS.md`, `workflow/project.yaml`, and a thin `scripts/workflow.py` launcher resolving `AgentWorkflowAdaptations` via `--workflow-root` / `$AGENT_WORKFLOW_ROOT` / `external/AgentWorkflowAdaptations` / `../../AgentWorkflowAdaptations` / `../AgentWorkflowAdaptations` (plus optional `--bootstrap` against the public GitHub mirror `https://github.com/tudornserban/agent-workflow-adaptations.git`).
4. **Late-2026 skills, playbooks & live `memory` MCP integration:** Consolidate 13 skills into 8 capability-first skills, align `mcp/workspace_agent_mcp/server.py` directly onto `workflow/`, and embed Tudor's live `memory` MCP server rule across all templates, role prompts, `recommendation-with-confidence`, and migration plans.

## Consequences
- Zero duplicated workflow Python code or JSON schemas in consumer repos.
- One test suite (`python3 -m unittest discover -s workflow/tests -v`) guards all workflow behavior across macOS, Linux, Windows, GitLab CI, and GitHub Actions.
- Each consumer repo migrates independently using its dedicated guide under `docs/migrations/`.
