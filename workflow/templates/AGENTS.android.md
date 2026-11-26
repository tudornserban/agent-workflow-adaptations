# AGENTS.md — <App Name> (Android)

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

## Shared V2 Workflow Engine (Android)

This repository uses `project_type: android` configured in [`workflow/project.yaml`](workflow/project.yaml) and powered by `AgentWorkflowAdaptations`.

- Follow the V2 6+2 FSM via `python3 scripts/workflow.py` (`check-project`, `state`, `validate`, `git-mr`).
- Keep UI (Compose), ViewModel/domain, and data layers cleanly separated; verify WCAG AA accessibility, privacy/permissions, and R8/ProGuard rules in `ReviewHandoff.invariants`.
- Never commit `local.properties`, keystores, or signing secrets (`protected_write_prefixes`).
- Honor `GIT_ENABLED` before any mutating Git command; never fabricate telemetry or self-approve reviews.
