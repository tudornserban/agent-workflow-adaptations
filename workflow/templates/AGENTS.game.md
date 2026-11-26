# AGENTS.md — <Project Name> (Game)

IDE-agnostic operating instructions for all AI agents (Antigravity, Claude Code, Codex, Cursor, Windsurf, CLI runners).

## Personal memory (MCP server "memory")

You have access to Tudor's personal memory through the `memory` MCP server. Use it like this:

1. At the start of each new task or conversation, call `memory_core` once and follow any instructions it returns. They are Tudor's standing preferences.
2. Before making a choice that depends on Tudor's preferences, setup, projects, tools, or past decisions, call `memory_search` with a short natural-language query. Use `memory_get` for a specific fact ID.
3. When you learn something durable about Tudor that would still be true in a month (a preference, an instruction, a decision, a tool or project fact), call `memory_propose` with:
   - one atomic statement in English, in the third person ("Tudor prefers ..."), under 280 characters
   - the right `store`, `kind`, `scope`, `topic` and, when it replaces something, a `slot` or `target_fact_id` with `action: "update"`
   - `confidence`: 0.9+ if Tudor said it explicitly, 0.6–0.8 if strongly implied, below 0.6 if it's a guess
   - `evidence`: a short quote or a description of where it came from
4. Don't propose temporary task details, secrets, tokens, passwords, or anything about other people's health.
5. If Tudor corrects a remembered fact, propose an update or a retraction that points to the old fact's ID.
6. Never claim something was remembered until `memory_propose` returns a proposal ID. The curator merges proposals later.

## Shared V2 Workflow Engine

This repository consumes the canonical V2 workflow engine from `AgentWorkflowAdaptations` (resolved via `AGENT_WORKFLOW_ROOT` → `external/AgentWorkflowAdaptations` → `../../AgentWorkflowAdaptations` → `../AgentWorkflowAdaptations`) and configures project-specific rules in [`workflow/project.yaml`](workflow/project.yaml).

- Run workflow commands via `python3 scripts/workflow.py <subcommand>` (e.g., `check-project`, `state dry-run`, `validate`, `kb-index`, `git-mr check`).
- Follow the 6+2 FSM (`PREFLIGHT → SPEC_READY → IMPLEMENTING → VERIFYING → REVIEWING → FEATURE_READY`, with `DEBUGGING` / `ESCALATED`).
- **Lightweight tasks** (single-file doc/typo/config fixes outside protected/high-confirmation paths) may bypass full FSM ceremony while still running relevant checks and honoring Git safety flags.
- **Honesty rules:** Never fabricate token/cost telemetry; omit unmeasured fields. Never self-approve reviews; report unrun checks honestly.

## Golden Architectural Rules

1. Keep core simulation deterministic and free of rendering/UI/OS headers.
2. Never modify protected dependency trees listed in `workflow/project.yaml:protected_write_prefixes`.
3. Honor `GIT_ENABLED` (env + global `AgentWorkflowAdaptations/workflow-flags.yaml` + `workflow/project.yaml:flags`) before any mutating Git command.
