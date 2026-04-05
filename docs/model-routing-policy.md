# Model routing policy (cost vs quality)

**Audience:** Humans, Coordinator, Workflow Architect.  
**Data source:** Aggregated telemetry (`AgentWorkflowAdaptations/tools/aggregate-telemetry.py` → `AgentWorkflowAdaptations/logs/agent-audit/`).  
**Limitation:** Provider billing is not exposed in Cursor; use `estimated_cost_usd` from telemetry v2 + [`tools/model-price-table.json`](../tools/model-price-table.json).

## Task difficulty rubric

Assign `task_difficulty` on each handoff / telemetry run:

| Level | Signals |
|-------|--------|
| **trivial** | Docs-only, typo, single-file config |
| **low** | Small change, narrow tests, no creative gate |
| **medium** | Multi-file, gameplay or cross-surface touch, standard tests |
| **high** | New subsystem, security-sensitive, heavy creative dependency |
| **critical** | Release blocker, data migration, ambiguous spec |

Also consider: prior `wrong_assumptions_count` for similar `feature_id` prefixes (from audit summaries).

## Risk modifiers

- **+1 tier** if last 3 runs on this feature had `review_fail_count` increases or `wrong_assumptions_count > 0`.
- **+1 tier** if mutating production deploy paths (`infra_agent` profile).
- **−1 tier** (floor at fast) only when audit shows stable pass rate for the same agent_key + difficulty for 30+ days.

## Recommended model tier (default table)

Map your actual Cursor model IDs in project docs; tiers are conceptual:

| Difficulty | Default tier |
|------------|----------------|
| trivial | fast / smallest |
| low | fast |
| medium | default balanced |
| high | thinking / large context |
| critical | strongest available + human checkpoint |

## Feedback loop

1. Weekly: run `aggregate-telemetry.py` and scan percentiles for `duration_seconds`, `wrong_assumptions_count`, `estimated_cost_usd`.
2. If **low** difficulty shows high wrong-assumption rate → route **low** as **medium** next sprint.
3. If **high** difficulty shows no wrong-assumptions and low duration → trial down-tier for non-security tasks.

Document changes to this table in `AgentWorkflowAdaptations/docs/adr/` when thresholds shift.
