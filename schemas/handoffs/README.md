# Handoff DTOs (JSON Schema)

Validated handoff files keep agent-to-agent transfers small and machine-checkable.

## Convention

- Path (per feature): `docs/specs/<feature_id>/handoffs/<state>_<to_agent_key>.json`
- Validate locally: MCP tool `handoff_validate` or `python -m jsonschema` (if installed) against the matching schema.
- Always set `handoff_schema` to the DTO title (`FeatureHandoff`, `ReviewHandoff`, `StrategicQuery`, `ProfilerSignal`).

## Files

| Schema | Use |
|--------|-----|
| `feature-handoff.json` | Coordinator → Feature Planner / loop specialists |
| `review-handoff.json` | Review Agent → Coordinator |
| `strategic-query.json` | Any agent → Strategic Agent |
| `profiler-signal.json` | Agents or human → User Profiler ingestion |

`common-definitions.json` holds shared `$defs` (referenced by relative `$ref`).
