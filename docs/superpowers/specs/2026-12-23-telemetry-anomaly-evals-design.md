# Telemetry Separation, Anomaly Wisdom Extraction, and Expanded Model Evals

- **Date:** 2026-12-23
- **Status:** Approved
- **Scope:** `AgentWorkflowAdaptations` canonical V2 workflow engine (Python 3.10+ stdlib only)

## Intent & Problem

Portfolio telemetry auditing revealed three concrete gaps:
1. **Playtest pollution & silent failures:** `workflow/tools/evaluate_runs.py` mixes automated playtest harness runs (`workflow/logs/playtest/*-telemetry.json`) into engineering `by_role_tier` / `by_model_task` buckets, and ignores `workflow/logs/events.jsonl` failures (dropping repos with `fail` events and zero telemetry files).
2. **Zero extracted anomaly wisdom:** Concrete engineering lessons recorded in `wrong_assumptions` and `events.jsonl` `fail` / `ESCALATED` events are never ingested into the hybrid knowledge base (`episodic_notes`), and agent role docs do not instruct capturing failure postmortems.
3. **Coarse probe signal & missing eval overlay:** `workflow/routing/probes/core_probes.json` contains only 2 binary probes per task type (12 total), and no runtime `.workflow-kb/model-evals.json` overlay has been populated via `route sync-telemetry` / `route eval`.

## Goals & Non-Goals

- **Goals:**
  - Isolate playtest telemetry into a dedicated `playtest` summary section while keeping engineering `by_role_tier` and `by_model_task` clean.
  - Cross-check `events.jsonl` `fail` / `ESCALATED` transitions against telemetry runs and surface untraced failures and `wrong_assumptions` under `anomalies` in both single-repo and portfolio reports.
  - Provide an idempotent anomaly harvester (`workflow/knowledge/anomalies.py`, CLI `kb harvest-anomalies`, MCP `kb_harvest_anomalies`) plus a fail-open `fail_feature()` capture hook and updated agent role instructions.
  - Expand `core_probes.json` to 30 deterministic self-verifying probes (5 per task type), preserving all 12 existing probe IDs.
  - Populate live `logs/agent-audit/summary-2026-12-23.json`, harvest existing portfolio anomalies into `.workflow-kb`, sync engineering telemetry, and run live Ollama-only `route eval` (`qwen2.5-coder:14b`, `llama3.2:latest`) into `.workflow-kb/model-evals.json`.
- **Non-Goals:**
  - Invoking cloud APIs or cloud CLIs for live probe runs (Ollama-only approved for this run).
  - Executing untrusted model-generated code (all probes remain deterministic JSON/AST/substring checks).
  - Mutating Git history/commits automatically.

## Approaches Considered

1. **Idempotent harvester + fail-open FSM hook + agent role guidance (Selected):**
   - Deterministic `anomaly_key:<sha256[:16]>` tags prevent duplicate episodic notes across re-runs, promotions, and retractions.
   - Immediately backfills stranded telemetry/event anomalies while capturing future FSM failures live when a KB is active.
2. **Batch-only harvester (Rejected):**
   - Leaves live failures uncaptured until someone remembers to invoke the batch harvest CLI.
3. **Prompt-only agent instructions (Rejected):**
   - Leaves existing anomalies stranded and depends purely on agent compliance.

## Architecture Summary

1. **`workflow/tools/evaluate_runs.py`:**
   - Partition discovered telemetry files into engineering vs. playtest (`workflow/logs/playtest/` or `run_id` starting with `pt-a1-`/`pt-a2-`).
   - Emit `playtest: {total_runs, illustrative_estimated_cost_usd, by_role_tier, by_model_task}` and `anomalies: {failed_events_count, escalated_events_count, untraced_failures, wrong_assumption_events}`.
   - Include repos in `evaluate_workspace()` whenever engineering runs, playtest runs, or `failed_events_count` is non-zero.
2. **`workflow/knowledge/anomalies.py` + `workflow/tools/kb_cli.py` + `workflow/orchestrator/state_machine.py` + `mcp/workspace_agent_mcp/server.py`:**
   - Extract `wrong_assumptions` (`kind="debugging_lesson"`), telemetry `errors`/`status=="fail"` (`kind="failure_postmortem"`), and `events.jsonl` `fail`/`ESCALATED` entries (`kind="failure_postmortem"`).
   - Deduplicate against all `episodic_notes` (active, promoted, retracted) by `anomaly_key:<hash>`.
   - Hook `fail_feature()` fail-open when a KB exists (or `kb_dir` is explicitly provided) and `knowledge_memory.enabled` is not `false`.
   - Expose CLI `workflow/cli.py kb harvest-anomalies` and steward-gated MCP `kb_harvest_anomalies`.
   - Update `workflow/agents/{coordinator,implementer,reviewer}.md` with failure/gotcha capture rules.
3. **`workflow/routing/probes/core_probes.json` (`core_probes_v2`):**
   - 30 probes (5 per task type: `coordination`, `planning`, `coding`, `debugging`, `review`, `design`), including false-positive review discipline and realistic lifetime/timezone/JSONL debugging scenarios.
