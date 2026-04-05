# Agentic maturity tiers (T0–T3)

**Purpose:** Scale agentic structure with project complexity. Each **game repo** declares its tier in `docs/agents/agentic-profile.yaml`.

## Tier summary

| Tier | Typical triggers | Capabilities |
|------|------------------|--------------|
| **T0** | Spikes, one-off tasks | Single-agent use; skills ad hoc; no audit aggregation |
| **T1** | Repeating features, coordinator loop | Full loop docs; **telemetry v1/v2** on loop agents |
| **T2** | Creative gates, multi-surface, preference data | Handoff JSON DTOs; strategic **hierarchy + index**; **recommendation-with-confidence**; access matrix |
| **T3** | Cost governance, many features | **MCP** workspace server; **aggregate-telemetry** reviews; **model-routing-policy** tuning |

## Promotion heuristics

- **T0 → T1:** Coordinator-led features become the default workflow.
- **T1 → T2:** Two or more concurrent feature branches **or** stable creative pre-loop gates **or** `preference-model` / profiler in use.
- **T2 → T3:** Monthly spend review **or** need for automated handoff validation / KB search via MCP **or** 5+ GameSeeds sharing the same playbook.

## Demotion

If a repo pauses active development, tier may drop for documentation purposes (telemetry optional); do not delete historical audit logs.

## References

- [`skills-registry.yaml`](../skills-registry.yaml) — `tier_min` per skill
- [`docs/model-routing-policy.md`](model-routing-policy.md)
- [`mcp/workspace_agent_mcp/README.md`](../mcp/workspace_agent_mcp/README.md)
