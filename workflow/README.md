# V2 Workflow Engine Manual (`workflow/`)

Zero-dependency Python 3.10+ stdlib workflow kernel shared across all GameSeeds titles, `CoreEngine`, and Android apps.

## Discovery & Consumer Wiring

Consumer repos keep only `AGENTS.md`, `workflow/project.yaml`, and a thin copy of `workflow/templates/workflow_run.py` as `scripts/workflow.py`. Engine discovery order:

1. `--workflow-root <dir>`
2. `$AGENT_WORKFLOW_ROOT`
3. `<repo>/external/AgentWorkflowAdaptations` (or `external/agent-workflow-adaptations`)
4. `<repo>/../../AgentWorkflowAdaptations` (umbrella `GameSeeds/<game>` layout)
5. `<repo>/../AgentWorkflowAdaptations` (sibling / `CoreEngine` layout)

For standalone CI checkouts without submodules, pass `--bootstrap` with `workflow/workflow.lock.json` pointing to `https://github.com/tudornserban/agent-workflow-adaptations.git`.

## 6+2 Deterministic FSM

```text
PREFLIGHT -> SPEC_READY -> IMPLEMENTING -> VERIFYING -> REVIEWING -> FEATURE_READY
                                ▲              │            │
                                └── DEBUGGING ◄┘            │ (fail / conditional)
                                └───────────────────────────┘
                                               └──► ESCALATED (retries exhausted)
```

## CLI Quick Reference

```bash
# Game lifecycle FSM (M0–M5) when lifecycle.enabled in project.yaml
python3 workflow/cli.py --repo-root <repo> lifecycle init
python3 workflow/cli.py --repo-root <repo> lifecycle status
python3 workflow/cli.py --repo-root <repo> lifecycle advance --mark-gate mechanic_spec_accepted

# Director proxy decision log
python3 workflow/cli.py --repo-root <repo> decide propose --json path/to/director-decision.json

# Feedback hub (playtest-lead)
python3 workflow/cli.py --repo-root <repo> feedback status
python3 workflow/cli.py --repo-root <repo> feedback ingest
python3 workflow/cli.py --repo-root <repo> feedback digest --out workflow/feedback/digests/latest.json

# External bot manifest export (CI: --check)
python3 workflow/cli.py bot-manifest --workflow-root . --out bot-manifest.json --check

# Dry-run the 6+2 FSM without writing to the repo
python3 workflow/cli.py --repo-root <repo> state dry-run

# Initialize a feature (pass --module <id> or --cross-cutting when module_workflow.enabled: true)
python3 workflow/cli.py --repo-root <repo> state init feat-001 --difficulty medium

# Advance / fail / check status
python3 workflow/cli.py --repo-root <repo> state advance feat-001 --handoff path/to/handoff.json
python3 workflow/cli.py --repo-root <repo> state fail feat-001 --reason "ctest failed"
python3 workflow/cli.py --repo-root <repo> state status feat-001

# Validate TaskHandoff, ResultHandoff, ReviewHandoff, PlaytestVerdictHandoff, or AgentRunTelemetry JSON
python3 workflow/cli.py --repo-root <repo> validate handoff.json

# Two-tier Automated AI Playtesting (Aspect 1 deterministic gate & Aspect 2 qualitative panel)
python3 workflow/cli.py --repo-root <repo> playtest verify
python3 workflow/cli.py --repo-root <repo> playtest critique --milestone M1 --tier budget --dry-run

# Evaluate telemetry (single repo or portfolio, by role:tier and model:task_type)
python3 workflow/cli.py --repo-root <repo> eval --write-report
python3 workflow/cli.py eval --workspace-root /path/to/Separate --write-report

# Difficulty-aware, origin-scoped, eval-qualified model routing
python3 workflow/cli.py --repo-root <repo> route judge --role reviewer --objective "Audit cross-cutting FFI safety"
python3 workflow/cli.py --repo-root <repo> route select --origin gemini --role implementer --objective "Fix typo" --available-models "Gemini Flash,Gemini Neon (High),claude-sonnet-4-5"
python3 workflow/cli.py --repo-root <repo> route status --origin gemini
python3 workflow/cli.py --repo-root <repo> route sync-telemetry
python3 workflow/cli.py --repo-root <repo> route import-benchmarks benchmarks.json
python3 workflow/cli.py --repo-root <repo> route eval --models gemini-2.5-pro --task-types coding,review --dry-run
python3 workflow/cli.py --repo-root <repo> route eval --models qwen2.5-coder:14b --provider local --adapter api
python3 workflow/cli.py --repo-root <repo> route local-status
python3 workflow/cli.py --repo-root <repo> route local-reset

# Build Knowledge Base manifest (skips cleanly if knowledge_index.enabled: false)
python3 workflow/cli.py --repo-root <repo> kb-index

# Check branch & GIT_ENABLED policy / push MR or PR
python3 workflow/cli.py --repo-root <repo> git-mr check
python3 workflow/cli.py --repo-root <repo> git-mr push-mr --title "feat: ..." --dry-run

# Upstream parity/divergence check
python3 workflow/cli.py --repo-root <repo> divergence --manifest workflow/sync/watch.yaml --upstream-dir ../Upstream

# Audit consumer project.yaml & AGENTS.md
python3 workflow/cli.py --repo-root <repo> check-project
```

## Maturity Tiers (T0–T3)

| Tier | Scope | Required Machinery |
|------|-------|--------------------|
| **T0** | Spike / prototype | `AGENTS.md` + `workflow/project.yaml` |
| **T1** | Active single-dev repo | + 6+2 FSM (`state_machine.py`) + truthful telemetry |
| **T2** | Production game / library (default) | + strict JSON handoffs (`validate_handoff.py`), KB index, `recommendation-with-confidence` |
| **T3** | Multi-repo studio automation | + `workspace-agent` MCP server, portfolio `eval --workspace-root`, routing reviews |

## Testing

```bash
python3 -m unittest discover -s workflow/tests -v
```

## Asset production preview planner

Run from the framework checkout with Python 3.10+.

~~~sh
python3 workflow/cli.py assets probe
python3 workflow/cli.py assets plan request.json
python3 workflow/cli.py assets qualify measurements.json
~~~

Probe reports the current host and executable visibility. Confirm available accelerator memory and runtime compatibility independently. The planner consumes a trusted snapshot, prints JSON and performs no generation, remote discovery, spending, publication or lifecycle transition. Exit 2 means blocked or overrun, 1 means invalid input. Keep these records private.

~~~json
{
  "job": {"class":"badge", "format":"png", "controls":["outline"], "local_only":true,
          "memory_mb":512, "budget":0, "deadline_s":10},
  "inventory": {"profiles":[
    {"id":"vector", "host":"desktop", "runtime":"svg-1", "revision":"r1", "profile":"64px",
     "class":"badge", "formats":["png"], "controls":["outline"], "local":true,
     "available":true, "rights_ok":true, "qualified":true, "fresh":true,
     "memory_mb":40, "cost":0, "seconds":2}
  ]},
  "events":[]
}
~~~

The trusted caller owns policy, approval, profile health and qualifications. Do not accept those fields from generated briefs. Encode size, duration and other required capabilities as exact controls. Rank by expected cost per accepted output, then time and ID. Positive cost requires job.paid_approved true. Local-only defaults on. An optional job.role and job.brief invoke AW design routing using inventory.agents keyed by origin, inventory.origin for nonprivate jobs, and optional inventory.excluded. The agent pool must be pre-discovered. Keep local-only inputs local throughout review.

Persist the input and append events in order. Send the returned pin and selected ID as pin and adapter on the worker event with actual cost, seconds and status (failed, timeout, oom or produced). Produced requires an output sha256. Submit a separate review with matching pin and sha256 and status accepted or rejected. Re-run plan after each event. The caller verifies bytes and authenticates reviewer decisions. At most one alternate is offered. Carry returned failures into the next job's inventory, never mutate an in-flight snapshot. Two consecutive worker failures open a breaker per ID, host, runtime, revision and profile. Clear only after a healthy probe. A changed input or selected agent invalidates old events. The final accepted_preview state is internal only.

Qualify takes an array of ten unique paired briefs per class. Each row has brief, policy_ok, memory_ok, control_s and three attempts with distinct seed, accepted and total_s including repairs and review. Count all trial seconds per accepted output within each brief, adding the control for a wholly failed brief. Require 24 of 30, lower median time and no policy or memory failures for manual review. This command never grants approval. See workflow/tests/test_asset_production.py for replay and rejection examples.
