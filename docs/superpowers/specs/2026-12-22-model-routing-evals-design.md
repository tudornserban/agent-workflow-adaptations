# Design: Difficulty-Aware, Origin-Scoped, Eval-Qualified Model Routing

- **Date:** 2026-12-22
- **Status:** Implemented on `feat/model-routing-evals`
- **Scope:** `workflow/routing/`, `workflow/policies/`, `workflow/schemas/`, `workflow/tools/evaluate_runs.py`, `workflow/tools/validate_handoff.py`, `workflow/cli.py`, `mcp/workspace_agent_mcp/server.py`

## Intent & Problem

Previously, `model-routing.yaml` and `state_machine.py` only mapped a manually supplied `difficulty` + `role` + retry risk into 5 abstract tiers (`nano` → `frontier`), while `evaluate_runs.py` only summarized telemetry by `role:tier`.

Tudor requested that the router:
1. Judge task difficulty automatically from task signals.
2. Select concrete models from the initiating agent's origin/subscription pool (e.g., Gemini/Antigravity, Claude, GPT/Codex, Grok, Cursor, local), using the runtime model list supplied by the initiating agent.
3. Require models to pass periodic evals for the assigned `task_type` (`coordination`, `planning`, `coding`, `debugging`, `review`, `design`).

## Quota Finding (No Programmatic Subscription Quota %)

Initiating agents across Antigravity, Claude Code, Codex, Cursor, and Grok do not expose live subscription quota percentages over a standard API. Rather than inventing fake quota figures, quota tracking is omitted. Instead, `select_model` accepts `excluded_models` so an initiating agent that hits a runtime limit can immediately request the next qualified fallback candidate from `fallback_chain`.

## Approaches Considered

- **A. Active custom probe suite only:** High signal, but blocks subscription-only harnesses without API keys or CLI runners.
- **B. Passive telemetry + benchmark snapshots only:** Zero extra API spend, but cannot actively probe newly released or untested models.
- **C. Hybrid (Chosen):** Always-available baseline combining `AgentRunTelemetry` v2 (per `model:task_type`) + importable benchmark snapshots, plus an optional self-verifying active probe suite runnable via stdlib HTTP API adapters, headless CLI runner (`shell=False`), or `--dry-run`.

## Architecture & Key Decisions

1. **Zero external dependencies:** Everything under `workflow/routing/` uses Python 3.10+ stdlib only.
2. **Canonical registry vs. runtime overlay:**
   - Git-tracked baseline: `workflow/policies/model-registry.json` (canonical IDs, aliases, tiers, origin families, seeded `benchmark` baselines).
   - Runtime overlay: `<kb_dir>/model-evals.json` (or `--eval-store`), updated by `route sync-telemetry`, `route eval`, and `route import-benchmarks` without dirtying Git unless `--update-registry` is passed.
   - Newest `updated_at` timestamp wins per channel (`probe`, `telemetry`, `benchmark`).
3. **Qualification lifecycle:**
   - Composite score weights default to `probe: 0.50`, `telemetry: 0.35`, `benchmark: 0.15` (normalized over available channels).
   - Telemetry demotion: `>= 4` runs with `pass_rate < 0.70` or `wrong_assumption_rate >= 0.20` immediately marks `(model, task_type)` as `unqualified`, overriding optimistic benchmarks.
   - Evidence older than `eval_ttl_days` (default 30) transitions to `stale` and appears in `due_for_reeval`.
4. **Safe non-executing probes (`workflow/routing/probes/core_probes.json`):**
   - 12 deterministic probes (2 per `task_type`), scored strictly by `passed / total` (keeping `check_pass_rate` diagnostic only) with `<think>...</think>` stripping before JSON extraction.
   - Verified solely via JSON parsing, required/exact/acceptable field checks, list lengths, keyword groups, forbidden substrings, and Python `ast.parse()` function checks — never `eval()` or `exec()`.
   - Supports `--provider` override (and infers `local` for unlisted `name:tag` Ollama models).
5. **Default-enabled Ollama local offload & automatic circuit breaker (`workflow/routing/local_offload.py`):**
   - `local_offload.enabled: true` by default (env killswitch `AGENT_WORKFLOW_LOCAL_OFFLOAD_ENABLED=false`), gated to `max_difficulty: "low"` and `allowed_task_types: ["coordination", "coding", "design"]`.
   - Fail-open discovery via `GET http://127.0.0.1:11434/api/tags` (skipping embedding-only models); only **qualified** discovered local models meeting `recommended_tier` are preferred over cloud models, with cloud models kept in `fallback_chain`.
   - Sticky failure-mode circuit breaker stored in `<kb_dir>/model-evals.json:local_offload_state` automatically flips `enabled: false` on: immediate `oom`, `>= 2` consecutive runtime/timeout/invalid-output/unreachable failures, telemetry degradation (`>= 4` runs with `pass_rate < 0.70` or `wrong_assumption_rate >= 0.20`), or probe regression (repeated invocation errors or failing all evaluated `allowed_task_types`).
   - Explicit recovery via `workflow/cli.py route local-reset`.
6. **Backwards-compatible schemas:**
   - Optional `task_type`, `selected_model`, `origin` added to `TaskHandoff`.
   - Optional `task_type`, `origin` added to `AgentRunTelemetry`.
   - `evaluate_runs.py` preserves `by_role_tier` and adds `by_model_task`.
7. **Interfaces:**
   - CLI: `workflow/cli.py route {judge|select|status|eval|sync-telemetry|import-benchmarks|local-status|local-fail|local-reset}`
   - MCP: `route_select_model`, `route_eval_status`, `route_sync_telemetry`, `route_local_status`, `route_report_local_failure`
