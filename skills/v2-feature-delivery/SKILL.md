---
name: v2-feature-delivery
description: Core V2 engineering loop (6+2 FSM, micro-TDD, lightweight bypass, CoreEngine module rules, Git MR/PR, and honesty guardrails).
---

# V2 Feature Delivery

## When to Use
Use for any engineering task in a GameSeeds title (`project_type: game`), `CoreEngine` (`project_type: library`), or Android app (`project_type: android`).

## Core 6+2 FSM
```text
PREFLIGHT -> SPEC_READY -> IMPLEMENTING -> VERIFYING -> REVIEWING -> FEATURE_READY
                                ▲              │            │
                                └── DEBUGGING ◄┘            │ (fail / conditional)
                                └───────────────────────────┘
                                               └──► ESCALATED
```

1. **Preflight (`coordinator`):** Check `workflow/project.yaml`, verify prerequisite `creative_gates`, and initialize via `python3 scripts/workflow.py state init <feature_id> [--module <id> | --cross-cutting]`.
2. **Lightweight Bypass:** Single-file doc, typo, or non-protected config edits outside `high_confirmation_paths` may skip full FSM ceremony while still running relevant checks and honoring `GIT_ENABLED`.
3. **Spec (`planner`):** Produce `<specs_dir>/<feature_id>/spec.md`, narrow `allowed_write_paths`, and exact `verification_commands`.
4. **Implement (`implementer`):** Micro-TDD strictly inside `allowed_write_paths`. Run every verification command and record real exit codes in `ResultHandoff`.
5. **Module-by-Module Rule (`module_workflow.enabled: true`):** Touch only the target module (plus `core/interfaces/` if approved), bump module semver, update `core/interfaces/CHANGELOG.md` for interface changes, and run `dependency_checker`.
6. **Isolated Review (`reviewer`):** Audit diff + real command evidence against every key in `project.yaml:review_invariants`; emit `ReviewHandoff`. Never self-approve.
7. **Delivery (`git-mr`):** Verify branch and `GIT_ENABLED` via `python3 scripts/workflow.py git-mr check` before pushing or opening an MR/PR.

## Honesty & Memory Rules
- Omit unavailable token/cost/model telemetry fields; never fabricate numbers.
- Call `memory_core` at session start and `memory_search` for preference-sensitive choices; cite `MEM-*` IDs in `ResultHandoff.preference_citations`.
