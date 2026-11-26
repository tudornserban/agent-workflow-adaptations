# Workspace Agent MCP Server (V2)

IDE-agnostic MCP server exposing the canonical V2 workflow engine (`workflow/`), Strategic Knowledge Base, audit log, and profiler seams across **Antigravity, Claude Code, Codex, Cursor, and Windsurf**.

## Tools Exposed

### Read-Only Tools
- `workflow_project_info(project_relative)` — Merged V2 project config summary.
- `workflow_status(project_relative, feature_id)` — Read current feature state (`state.json`).
- `handoff_validate(json_payload, project_relative?)` — Delegates directly to `workflow/tools/validate_handoff.py`.
- `telemetry_evaluate(project_relative?)` — Single-repo or full portfolio (`""`) telemetry evaluation.
- `kb_search(project_relative, query)` — Searches `manifest.json` (cleanly skips when `knowledge_index.enabled: false`).
- `kb_get(path_relative_to_workspace)` — Reads a file strictly under `docs/strategic/` with path-traversal containment.
- `profiler_get(project_relative, project_slug)` — Reads project profiler summary JSON.

### Role-Gated Mutating Tools
- `workflow_transition(agent_role, ...)` — `coordinator` only (`init`, `advance`, `fail`, `dry_run`).
- `kb_rebuild_index(agent_role, project_relative, dry_run?)` — `designer`, `coordinator`, `workflow-architect`.
- `audit_append(agent_role, event_json)` — `coordinator`, `designer`, `workflow-architect`, `reviewer`.
- `profiler_update(agent_role, project_relative, project_slug, summary_json)` — `designer`, `coordinator`.

## Installation

```bash
cd /path/to/Separate/AgentWorkflowAdaptations/mcp/workspace_agent_mcp
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Client Configuration (JSON / TOML)

Use the same stdio command in **Antigravity**, **Claude Code** (`claude mcp add`), **Cursor** (`.cursor/mcp.json`), **Windsurf**, or **Codex**:

```json
{
  "mcpServers": {
    "workspace-agent": {
      "command": "/path/to/Separate/AgentWorkflowAdaptations/mcp/workspace_agent_mcp/.venv/bin/python",
      "args": ["/path/to/Separate/AgentWorkflowAdaptations/mcp/workspace_agent_mcp/server.py"],
      "env": {
        "SEPARATE_WORKSPACE_ROOT": "/path/to/Separate"
      }
    }
  }
}
```
