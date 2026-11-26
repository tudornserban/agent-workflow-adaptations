# AGENTS.md — AgentWorkflowAdaptations

IDE-agnostic operating instructions for all AI agents (Antigravity, Claude Code, Codex, Cursor, Windsurf, or CLI runners) working in this repository.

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

## Repository Scope & Safety Flags

1. **Canonical Shared Workflow Engine:** This repository owns the shared IDE-agnostic V2 agentic workflow engine (`workflow/`), reusable skills (`skills/`), domain playbooks, workspace MCP server (`mcp/workspace_agent_mcp/`), and consumer migration plans (`docs/migrations/`).
2. **Zero External Runtime Dependencies in `workflow/`:** Keep all scripts and tests under `workflow/` strictly compatible with **Python 3.10+ standard library only**.
3. **Global Git Safety Flag (`GIT_ENABLED`):** Before running any mutating Git command (`commit`, `push`, `merge`, `rebase`, `tag`, `reset`, submodule update), read [`workflow-flags.yaml`](workflow-flags.yaml) (and honor `AGENT_WORKFLOW_GIT_ENABLED=false` if set in the environment). When `false`, skip the mutating command and append a deferral record to `logs/git-deferred-actions.log`.
