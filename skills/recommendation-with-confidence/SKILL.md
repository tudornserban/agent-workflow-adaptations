---
name: recommendation-with-confidence
description: Standard format for recommendations with calibrated confidence, evidence links, and user override prompts. Use when proposing design, UX, scope, or architecture options at agentic tier T2+ or when preference-model / user-profile data exists.
---

# Recommendation with confidence

## Invocation

**If and only if** one of the following holds:

- The project’s `docs/agents/agentic-profile.yaml` declares `tier: T2` or higher, **or**
- `docs/strategic/preference-model.md` or `docs/strategic/user-profile/projects/*/summary.json` exists and is non-empty, **or**
- The user asked for a recommendation between alternatives.

…then every **actionable recommendation** MUST use the output block below (in addition to normal prose).

## Before recommending

1. Read `docs/strategic/preference-model.md` (if present).
2. Read `docs/strategic/user-profile/projects/<slug>/summary.json` (if present; ask Coordinator for `project_slug` when unclear).
3. Map legacy Confirmed / Tentative / Hypothesis patterns to numeric confidence (see table).

## Confidence mapping

| Narrative (preference model) | `confidence_0_1` band |
|------------------------------|----------------------|
| Confirmed (≥3 consistent signals) | 0.85–1.0 |
| Tentative (1–2 signals) | 0.55–0.84 |
| Hypothesis / no data | 0.0–0.54 |

Also set `confidence_band`: `high` | `medium` | `low` aligned with Coordinator thresholds (High ≥90%, Medium 70–89%, Low <70%).

## Required output block

```text
---recommendation-block---
recommendation: <one primary action or choice>
confidence_band: high | medium | low
confidence_0_1: <number 0..1>
basis:
  - path: <docs/...>
  - path: <docs/...>
  - profiler_domain: <VIS|UX|...>  # optional
alternatives_considered: <brief>
disconfirming_evidence: <what would change the answer; "none known" ok>
user_override_prompt: <single question if confidence_band is low or user should validate>
---end-recommendation-block---
```

## Rules

- If evidence is thin, **lower** `confidence_0_1` and widen `disconfirming_evidence`.
- Never fabricate profiler data; if `summary.json` is empty, state that explicitly in `basis`.
- File handoffs SHOULD use `AgentWorkflowAdaptations/schemas/handoffs/` DTOs when crossing agent boundaries.
