# Workspace agent MCP server

Stdio MCP server exposing KB search/read, handoff validation, audit append, and profiler read/update for the **Separate** workspace.

## Prerequisites

- **Python 3.10+** (tested with 3.12)
- `pip install -r requirements.txt` from this directory (or use a venv)

## Environment

| Variable | Purpose |
|----------|---------|
| `SEPARATE_WORKSPACE_ROOT` | Absolute path to `Separate/` (parent of `AgentWorkflowAdaptations/`). Default: auto-detected from this file location. |

## Cursor registration

Add to Cursor MCP settings (JSON), adjusting paths to your machine:

```json
{
  "mcpServers": {
    "workspace-agent": {
      "command": "/opt/homebrew/Caskroom/miniconda/base/bin/python3.12",
      "args": ["/ABS/PATH/TO/Separate/AgentWorkflowAdaptations/mcp/workspace_agent_mcp/server.py"],
      "env": {
        "SEPARATE_WORKSPACE_ROOT": "/ABS/PATH/TO/Separate"
      }
    }
  }
}
```

If you use a venv, set `command` to `.venv/bin/python` and the same `args`.

## Tools

| Tool | Roles (policy) | Description |
|------|----------------|-------------|
| `kb_search` | read | Search `manifest.json` for a game root (e.g. `GameSeeds/DynamicGO`) |
| `kb_get` | read | Read a file under any `docs/strategic/` tree |
| `handoff_validate` | read | Validate JSON against workspace handoff DTO rules |
| `audit_append` | coordinator, user_profiler_agent, game_dev_workflow_architect, game_dev_strategic_agent | Append JSON line to `AgentWorkflowAdaptations/logs/agent-audit/events.jsonl` |
| `profiler_get` | read | Read `user-profile/projects/<slug>/summary.json` |
| `profiler_update` | user_profiler_agent, coordinator | Write profiler `summary.json` |

**Note:** `agent_role` is caller-supplied; this is **soft** enforcement. Sensitive workflows should still rely on human review.

## Run locally

```bash
export SEPARATE_WORKSPACE_ROOT=/path/to/Separate
python3.12 server.py
```

The process speaks MCP over stdio (used by Cursor).
