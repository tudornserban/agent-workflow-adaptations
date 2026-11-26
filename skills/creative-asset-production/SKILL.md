---
name: creative-asset-production
description: Streamlined 3-artifact asset production pipeline (Asset Brief -> Class Plan & Cost Analysis -> Pilot -> Batch -> Delivery & Gate Record) with late-2026 capability-first acquisition.
---

# Creative Asset Production (Late-2026)

## When to Use
Use when `creative-producer` plans or executes any batch of 2D, 3D, GUI, animation, audio, or cutscene assets outside the automated coding loop.

## 3 Streamlined Artifacts
1. **Asset Brief:** Target game/universe, gameplay purpose, engine constraints (resolution, format, rig, loudness), style bible anchors, and `creative_gates` unlocked.
2. **Class Plan & Cost Analysis:** Group assets into classes (e.g., *unit portraits*, *combat SFX*). For each class specify:
   - **Capability lane** (Tier-0 engine-native/procedural, open-weight local ComfyUI/Flux/Wan, multimodal image/editing API, image-to-3D + Blender CLI/MCP, modern audio/stems/voice, or stylised 2D cutscene pattern A–G).
   - **Estimated time & API/compute cost** (honest ranges, no fabricated budgets).
   - **Tier-0 zero-cost fallback** so engineering can proceed immediately if art is deferred.
3. **Delivery & Gate Record:** Pilot sign-off notes, batch inventory with paths & license provenance, Tier-1/Tier-2 gate results, and gate flip (`visual_assets_ready`, `audio_assets_ready`, `anim_brief_accepted`).

## Fast-Path Rule
For a single small asset (1 icon, 1 SFX, 1 UI patch), merge Brief + Class Plan into one compact note; never skip Tier-1 technical checks or Tier-2 style inspection.

## Execution Order
`Brief -> Class Plan -> Pilot (1-3 assets) -> [asset-quality-and-permanence gate] -> Batch -> Delivery & Gate Record`.
Query `memory_search` and `taste_profile("VIS")` / `taste_profile("AUDIO")` before locking aesthetic direction.
