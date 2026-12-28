# AgentWorkflowAdaptations (V2)

Canonical, IDE-agnostic **V2 agentic workflow engine**, reusable late-2026 skills, domain playbooks, workspace MCP server, and consumer migration plans for the **GameSeeds** portfolio, **CoreEngine**, and Android apps.

Works identically across **Antigravity, Claude Code, Codex, Cursor, Windsurf**, and headless **GitLab CI / GitHub Actions** runners.

## Architecture at a Glance

- **Zero-dependency V2 Engine (`workflow/`):** Python 3.10+ standard library only.
  - `workflow/cli.py` — Unified CLI (`state`, `lifecycle`, `decide`, `feedback`, `bot-manifest`, `validate`, `eval`, `kb-index`, `kb`, `git-mr`, `divergence`, `check-project`, `playtest`, `route`).
  - `workflow/config_loader.py` — Stdlib YAML/JSON parser, path discovery, `project_type` presets (`game`, `library`, `android`), `knowledge_memory` defaults, and fail-safe `GIT_ENABLED` AND-gate.
  - `workflow/knowledge/` — Stdlib SQLite WAL + FTS5 + `VectorBackend` + `chunk_edges` hybrid knowledge engine (`schema.py`, `chunkers.py`, `vector_backend.py`, `policy.py`, `episodic.py`, `indexer.py`, `query.py`, `promotion.py`) with role-scoped 3-stage retrieval, HMAC `scope_token`s, `[EPISODIC — unverified]` learning capture, hybrid promotion-to-Git, and a multimodal-ready `embedding_spaces` seam.
  - `workflow/orchestrator/state_machine.py` — Deterministic 6+2 FSM (`PREFLIGHT → SPEC_READY → IMPLEMENTING → VERIFYING → REVIEWING → FEATURE_READY`, plus `DEBUGGING` and `ESCALATED`), `module_workflow` gating, automatic `high_confirmation_paths` tier escalation, and non-blocking `episodic_promotion_summary` hooks on `FEATURE_READY` and `ESCALATED`.
  - `workflow/tools/` — `validate_handoff.py`, `evaluate_runs.py` (single-repo & portfolio `--workspace-root`, per `role:tier` and `model:task_type`), `build_knowledge_index.py`, `kb_cli.py`, `git_mr.py` (GitLab & GitHub), `check_upstream_divergence.py`, `check_project.py`.
  - `workflow/routing/` — Difficulty-aware, origin-scoped, eval-qualified model router (`difficulty.py`, `registry.py`, `router.py`, `local_offload.py`, `eval_probes.py`, `probes/core_probes.json`, `cli.py`) combining telemetry, benchmark snapshots, safe non-executing active probes, and default-enabled Ollama local offload with a sticky failure-mode circuit breaker.
  - `workflow/agents/` — 15 lean, IDE-agnostic canonical role prompts (5 global portfolio roles + 4 local creative/QA + 6 engineering/platform).
  - `workflow/feedback/` — Feedback hub adapters, append-only ledger, and `FeedbackDigestHandoff` builder (`playtest-lead`).
  - `workflow/schemas/` & `workflow/policies/` — V2 JSON schemas (`TaskHandoff`, `ResultHandoff`, `ReviewHandoff`, `AgentRunTelemetry`, `project-config`, `asset-manifest`) and abstract capability-tier routing/pricing/knowledge-read policies.
  - `workflow/templates/` — Ready-to-copy `workflow_run.py` launcher, `AGENTS.{game,library,android}.md`, `project.{game,library,android}.yaml`, and `asset-manifest.yaml`.
- **Domain Playbooks:** [`GAME_DEV_WORKFLOW.md`](GAME_DEV_WORKFLOW.md), [`ANDROID_APP_WORKFLOW.md`](ANDROID_APP_WORKFLOW.md), [`ASSET_PRODUCTION_WORKFLOW.md`](ASSET_PRODUCTION_WORKFLOW.md), [`docs/COMPLETE_GAME_DEV_WORKFLOW_SPEC.md`](docs/COMPLETE_GAME_DEV_WORKFLOW_SPEC.md) (full lifecycle + global/local roles — implementation roadmap), and [`docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`](docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md) (Phase 2 hybrid engine live).
- **10 Late-2026 Skills (`skills/` + `skills-registry.yaml`):** Composable engineering, asset cataloging/sourcing, asset production, quality/permanence, KB management, and `memory`-MCP-backed confidence recommendations.
- **V2 MCP Server (`mcp/workspace_agent_mcp/`):** Exposes 11 legacy workflow/KB/profiler tools, 14 scoped hybrid KB/asset/episodic tools, 5 model-routing/eval/local-offload tools, plus `lifecycle_status`, `feedback_status`, and `feedback_ingest` on top of `workflow/` (with optional `requirements-vectors.txt` for `sqlite-vec` + `fastembed`).
- **Consumer Migration Plans (`docs/migrations/`):** Concrete migration guides and ready-to-copy `workflow/project.yaml` configs for `CoreEngine` and all 9 `GameSeeds` games (plus an Android pointer for `Apps/MouthPiece`).

## Quick Start (Onboarding a Consumer Repo)

1. Copy `workflow/templates/workflow_run.py` into `<repo>/scripts/workflow.py`.
2. Copy `workflow/templates/project.<type>.yaml` to `<repo>/workflow/project.yaml` and customize stack, protected paths, review invariants, and verification commands.
3. Copy `workflow/templates/AGENTS.<type>.md` to `<repo>/AGENTS.md` and add the repo's golden architectural rules.
4. For standalone CI or single-repo clones, add the canonical GitHub repository as a submodule or lockfile:
   ```bash
   git submodule add https://github.com/tudornserban/agent-workflow-adaptations.git external/AgentWorkflowAdaptations
   ```
5. Verify:
   ```bash
   python3 scripts/workflow.py check-project
   python3 scripts/workflow.py state dry-run
   ```

## Running Engine Tests

```bash
python3 -m unittest discover -s workflow/tests -v
python3 workflow/cli.py state dry-run
```

## Git Safety Flag (`GIT_ENABLED`)

Mutating Git operations honor strict fail-safe AND semantics across:
`env(AGENT_WORKFLOW_GIT_ENABLED)` AND `AgentWorkflowAdaptations/workflow-flags.yaml` AND `<repo>/workflow/project.yaml:flags`.
See [`docs/GIT_WORKFLOW_POLICY.md`](docs/GIT_WORKFLOW_POLICY.md).
