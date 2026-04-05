# Agent access matrix

**Purpose:** Document what each role may read/write. **Enforcement** is via agent prompts, optional MCP tool allowlists, and code review—not OS-level sandboxing.

**Canonical machine format:** [`tools/agent-access-policy.yaml`](../tools/agent-access-policy.yaml) (`profiles.*`).

## How to use

1. Each agent file should set `access_profile: <profile_id>` in front matter (where the template allows) and link this doc.
2. Before broad `docs/` reads at **T2+**, load the knowledge index (`docs/strategic/_index/manifest.json` or workspace index path from `agentic-profile.yaml`).
3. Sensitive operations (deploy secrets) should not live in paths that coding agents can write; keep secrets outside repo or in excluded paths.

## Summary table

| Profile | Write focus | Must not write |
|---------|-------------|----------------|
| coordinator | `docs/specs/`, `docs/epics/`, handoffs | `src/`, `client/`, `godot-client/` |
| feature_planner | `docs/specs/` | `docs/strategic/` (strategic agent owns) |
| tdd_planner | `docs/specs/`, tests | production lore GDD (design agent) |
| review_agent | review notes under `docs/specs/` | — |
| game_coding_agent | `src/`, tests, clients as per project | `docs/strategic/` |
| game_dev_strategic_agent | `docs/strategic/` | `docs/design/specs/`, `src/` |
| user_profiler_agent | `docs/strategic/user-profile/` | implementation trees |
| game_dev_workflow_architect | `AgentWorkflowAdaptations/`, `.cursor/`, `docs/agents/` | game production code |
| game_design_agent | `docs/design/`, specs | engine code |
| documentation_agent | `docs/` | — (still respect GIT_ENABLED) |
| infra_agent | deploy/infra/scripts as per project | game logic |

**Git:** All profiles use `defer_to_flags` — mutating Git only when `GIT_ENABLED` is true per workspace policy.

## MCP tool mapping

See `mcp_tools_allow` per profile in `agent-access-policy.yaml`. Write-capable tools (`profiler_update`, `audit_append`) should receive `agent_role` from the caller convention documented in MCP server README.
