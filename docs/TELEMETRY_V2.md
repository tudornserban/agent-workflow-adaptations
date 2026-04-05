# Telemetry schema v2

**JSON Schema:** [`schemas/telemetry-run-v2.schema.json`](../schemas/telemetry-run-v2.schema.json)  
**Price estimates:** [`tools/model-price-table.json`](../tools/model-price-table.json)  
**Routing rubric:** [`docs/model-routing-policy.md`](model-routing-policy.md)

## Changes from v1

- `telemetry_schema_version: 2` (required for v2 validators).
- `task_difficulty`, `routing_decision`, optional `task_id`.
- `estimated_input_tokens`, `estimated_output_tokens`, `estimated_cost_usd` (nullable).

Legacy files without `telemetry_schema_version` are still ingested by `aggregate-telemetry.py` as version `1`.

## Cost estimation

The aggregator can compute `estimated_cost_usd` from tokens × `model-price-table.json` when tokens are present. Cursor does not expose billing to agents; figures are **estimates** only.
