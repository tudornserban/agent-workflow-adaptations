# Generic Agentic Workflows (V2)

Architectural thesis for the canonical, IDE-agnostic V2 workflow kernel in `AgentWorkflowAdaptations`. Domain playbooks (`GAME_DEV_WORKFLOW.md`, `ANDROID_APP_WORKFLOW.md`, `ASSET_PRODUCTION_WORKFLOW.md`) specialize invariants, verification commands, and creative gates without inventing separate state machines or duplicating engine code.

## Core Thesis

LLM agents fail in production when they share one unbounded context, improvise handoffs, and mix open-ended creative judgment with deterministic engineering gates. The V2 kernel enforces:

1. **One shared stdlib engine (`workflow/`):** Zero-dependency Python 3.10+ CLI consumed via path discovery (`AGENT_WORKFLOW_ROOT` → `external/AgentWorkflowAdaptations` → `../../AgentWorkflowAdaptations` → `../AgentWorkflowAdaptations`) plus declarative `workflow/project.yaml` in each consumer repo.
2. **9 lean, IDE-agnostic roles:** Upstream (`designer`, `asset-planner`, `creative-producer`), engineering loop (`coordinator`, `planner`, `implementer`, `reviewer`), and platform/meta (`infra`, `workflow-architect`).
3. **6+2 Deterministic FSM:** `PREFLIGHT → SPEC_READY → IMPLEMENTING → VERIFYING → REVIEWING → FEATURE_READY`, with bounded `DEBUGGING` / review retry loops and honest `ESCALATED` exits.
4. **Typed V2 Handoffs & Honesty:** `TaskHandoff`, `ResultHandoff`, `ReviewHandoff`, and `AgentRunTelemetry` (`schema_version: 2`) validated against per-repo `protected_write_prefixes`, role `forbidden_write`, and dynamic `review_invariants`. Unmeasured token/cost/model fields are omitted rather than fabricated.
5. **Personal Memory (`memory` MCP):** Live `memory_core`, `memory_search`, `taste_profile`, `taste_rank`, `taste_log_choice`, and `memory_propose` integration enables high-confidence preference lookups (`>= 0.85` outside `escalate_domains`) to reduce unnecessary human escalations.
6. **Earned Complexity (T0–T3 + Lightweight Bypass):** Single-file doc/typo/config fixes outside `high_confirmation_paths` bypass full FSM ceremony while preserving verification and `GIT_ENABLED` safety.
