# Workspace Agent MCP Server (V2)

IDE-agnostic MCP server exposing the canonical V2 workflow engine (`workflow/`), Strategic Knowledge Base, Hybrid Knowledge Memory (`SQLite + FTS5 + VectorBackend + edges + episodic promotion`), cross-game asset reuse, audit log, and profiler seams across **Antigravity, Claude Code, Codex, Cursor, and Windsurf**.

## Tools Exposed (31 Total)

### Legacy Workflow & KB Tools (11 — Preserved)
- `workflow_project_info(project_relative)` — Merged V2 project config summary (includes `asset_profile` and `knowledge_memory`).
- `workflow_status(project_relative, feature_id)` — Read current feature state (`state.json`).
- `handoff_validate(json_payload, project_relative?)` — Delegates directly to `workflow/tools/validate_handoff.py`.
- `telemetry_evaluate(project_relative?)` — Single-repo or full portfolio (`""`) telemetry evaluation.
- `kb_search(project_relative, query)` — Searches legacy `manifest.json` (cleanly skips when `knowledge_index.enabled: false`).
- `kb_get(path_relative_to_workspace)` — Reads a file strictly under `docs/strategic/` with path-traversal containment.
- `profiler_get(project_relative, project_slug)` — Reads project profiler summary JSON.
- `workflow_transition(agent_role, ...)` — `coordinator` only (`init`, `advance`, `fail`, `dry_run`; passes `self.kb_dir` so `FEATURE_READY`/`ESCALATED` attach `episodic_promotion_summary` when notes exist).
- `kb_rebuild_index(agent_role, project_relative, dry_run?)` — `designer`, `coordinator`, `asset-planner`, `workflow-architect`.
- `audit_append(agent_role, event_json)` — `coordinator`, `designer`, `asset-planner`, `workflow-architect`, `reviewer`.
- `profiler_update(agent_role, project_relative, project_slug, summary_json)` — `designer`, `coordinator`.

### Hybrid Knowledge Memory Read Tools (8 — Scope & Optional `scope_token` Enforced)
- `kb_toc(agent_role, project_relative?, project_id?, ...)` — Stage 1 compact structural map of accessible projects, counts, and L0/L1 pointers.
- `kb_query(agent_role, query, ...)` — Stage 2 scoped hybrid (`FTS5 + VectorBackend + RRF`) search returning compact cards.
- `kb_fetch(agent_role, chunk_ids, token_budget?, include_neighbors?, ...)` — Stage 3 IDOR-verified full chunk fetch with token budget, optional `parent`/`edges_1hop` expansion, and automatic episodic citation tracking.
- `kb_asset_search(agent_role, query?, ...)` — Cross-game semantic + metadata search over `game_asset` chunks.
- `kb_match_bundle(agent_role, bundle_summary, license_name?, engine?, ...)` — Match external bundles against `missing`/`tier0_placeholder` assets respecting `disallowed_licenses` and engine compatibility.
- `kb_check_reuse(agent_role, asset_id, direction?, ...)` — Bidirectional cross-game asset reuse check enforcing Dual-Level Permanence (`universe` vs `game`) and license rules.
- `kb_promote_queue(agent_role, ...)` — Scoped portfolio/project queue of active unpromoted episodic notes ranked by priority score.
- `kb_status(agent_role?, ...)` — Scoped store health, chunk/vector counts, episodic counts, and active vector runtime status.

### Hybrid Knowledge Memory Write / Role-Gated Tools (7)
- `kb_sync(agent_role, project_relative?, full?)` — `coordinator`, `designer`, `asset-planner`, `creative-producer`, `workflow-architect` (single-repo or full portfolio sync).
- `kb_note_write(agent_role, kind, title, body, ...)` — Any valid V2 role (scoped to active project / `scope_token`), appending to `episodic.jsonl` and indexing immediately as `[EPISODIC — unverified]`.
- `kb_note_retract(agent_role, note_id, reason)` — Original `author_role` or steward (`coordinator`, `designer`, `workflow-architect`).
- `kb_promote_draft(agent_role, project_relative, note_ids, target_relative, apply?, write_mode?)` — Enforces `access-policy.yaml` `can_write`/`forbidden_write`; supports `append` and `new_version` (`-v1.x.md` + `supersedes:`) for Markdown and stays draft-only (`apply=False`) for `.yaml`/`.yml`.
- `kb_promote_mark(agent_role, project_relative, note_ids, promoted_to_relative)` — `coordinator`, `designer`, `planner`, `asset-planner`, `infra`, `workflow-architect`; requires target file to exist on disk.
- `kb_mint_scope_token(agent_role, target_role, ...)` — `coordinator` only; mints HMAC-SHA256 signed `scope_token`s capping subagent read scope.
- `kb_harvest_anomalies(agent_role, project_relative?, workspace_wide?, dry_run?)` — `coordinator`, `designer`, `planner`, `reviewer`, `infra`, `workflow-architect`; idempotently ingests telemetry `wrong_assumptions`/`errors` and `events.jsonl` `fail`/`ESCALATED` transitions into episodic `debugging_lesson` and `failure_postmortem` notes deduplicated by `anomaly_key:<hash>`.

### Model Routing & Periodic Eval Tools (5)
- `route_select_model(agent_role, origin, objective, available_models?, excluded_models?, allow_local_offload?, ...)` — Judges task difficulty, infers `task_type`, filters the origin pool (plus qualified local Ollama offload for `trivial`/`low` `coordination`/`coding`/`design` when enabled and healthy) by eval qualification, and returns `selected_model`, `selected_runtime_name`, `fallback_chain`, `local_offload`, and rationale.
- `route_eval_status(origin?, task_type?, project_relative?)` — Returns the merged qualification matrix and models `due_for_reeval`.
- `route_sync_telemetry(agent_role, workspace_wide?, project_relative?)` — `coordinator`, `workflow-architect`, `planner`; aggregates `AgentRunTelemetry` v2 by `(model, task_type)` into the runtime eval store (`<kb_dir>/model-evals.json`) and trips `local_offload` on local telemetry degradation.
- `route_local_status(project_relative?)` — Inspects `local_offload` policy, sticky circuit-breaker state, live Ollama `/api/tags` discovery, and per-task qualification of discovered local models.
- `route_report_local_failure(agent_role, model_id, reason, kind?, project_relative?)` — Records a local-model failure (`runtime_error`, `timeout`, `oom`, `invalid_output`, `unreachable`); trips `local_offload` to `enabled: false` immediately on `oom` or after `consecutive_failures_trip` (default 2).

## Installation

```bash
cd /path/to/Separate/AgentWorkflowAdaptations/mcp/workspace_agent_mcp
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Optional local vector acceleration (sqlite-vec + fastembed ONNX BAAI/bge-small-en-v1.5):
.venv/bin/pip install -r requirements-vectors.txt
```

If `sqlite-vec` or `fastembed` are not installed, `vector_runtime.py` gracefully falls back to stdlib `SqliteBlobVectorBackend` / lexical FTS5 without failing server startup.

## Multi-Machine & Remote Agent Sync (Option 2 — Sharded Private Git Repo)

Canonical knowledge (docs, specs, ADRs, `asset-manifest.yaml`, interfaces) syncs through each repository's Git remote. To automatically sync unpromoted episodic notes across multiple machines and remote agents without SQLite WAL conflicts or manual sync steps, bind a private Git state repository once per machine:

```bash
python3 workflow/cli.py --repo-root . kb sync init https://github.com/<user>/agent-kb-state.git
```

- Each machine/agent appends only to its own shard (`<kb_dir>/sync/episodic/<writer_id>.jsonl`), auto-commits + auto-pushes on episodic writes/citations/promotions (offline-safe: commits locally and flushes on the next online sync), and auto-pulls on reads/sync (`pull_ttl_seconds: 300`).
- Env overrides: `AGENT_WORKFLOW_KB_WRITER_ID`, `AGENT_WORKFLOW_KB_SYNC_ENABLED=false` (killswitch), `AGENT_WORKFLOW_KB_SYNC_PULL_TTL_SECONDS`, `AGENT_WORKFLOW_KB_SYNC_AUTO_PUSH`.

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
