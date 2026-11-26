---
name: recommendation-with-confidence
description: Calibrated, evidence-backed recommendations using Tudor's live memory MCP server (memory_search, taste_profile, taste_rank, taste_log_choice) to reduce unnecessary human escalations.
---

# Recommendation With Confidence (T2+)

## When to Use
Use whenever an agent (`designer`, `planner`, `coordinator`, `creative-producer`, `workflow-architect`) faces a meaningful design, UX, visual, audio, scope, or architecture choice with multiple viable options.

## Personal Memory (`memory` MCP) Workflow
1. **Recall Standing Context:** Ensure `memory_core` was called at session start.
2. **Query Preferences & Taste:**
   - Call `memory_search("<short query>")` for relevant past decisions or setup facts.
   - For taste-sensitive domains (`"VIS"`, `"UX"`, `"ARCH"`, `"AUDIO"`, `"SCOPE"`), call `taste_profile(domain, context?)` and `taste_rank(domain, candidates, context?)` to rank options against Tudor's recorded tastes with cited `MEM-*` IDs.
3. **Escalation-Reduction Rule (`preference_memory.enabled: true`):**
   - If the top option has confidence **≥ `auto_resolve_confidence_threshold` (`0.85`)** AND the decision is **outside `escalate_domains`** (`security`, `breaking_api`, `destructive_git`), **adopt it without blocking on human escalation**.
   - Record all cited `MEM-*` IDs in `ResultHandoff.preference_citations` and `assumptions`.
   - In headless CI or isolated subagents without MCP access, rely on `MEM-*` citations passed by `coordinator` in `TaskHandoff.objective` / `scope`.
4. **When Escalation IS Needed (confidence < 0.85 or inside `escalate_domains`):**
   - Log the predicted choice first via `taste_log_choice(offer_id, domain, options, predicted, predicted_confidence)`.
   - Present a crisp recommendation containing:
     - **Recommended option** + numeric confidence (`0.0–1.0`)
     - **Evidence & cited `MEM-*` IDs** (or repo facts)
     - **Disconfirming test** (what would flip the recommendation)
     - **Clear override prompt** for the human director
   - After Tudor chooses, update calibration via `taste_log_choice(..., chosen=...)` and call `memory_propose` if a durable new preference emerged.
