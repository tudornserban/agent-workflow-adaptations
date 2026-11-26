# Asset Production Workflow (V2 — Late-2026)

Streamlined, capability-first V2 playbook for game and app assets (**outside the automated coding loop**). Preserves every proven pillar — parallel pre-loop gates, Style Compliance, Dual-Level Character Permanence, Class-Level Cost Analysis with Tier-0 fallback, Stylised 2D Cutscene Patterns A–G, and engine-native export — while collapsing legacy micro-agent bureaucracy into **one `creative-producer` role**, **3 streamlined artifacts**, and **on-demand medium skills**.

## 1. Parallel Pre-Loop Architecture

Asset production runs in parallel with engineering and unlocks `workflow/project.yaml:creative_gates` (`visual_assets_ready`, `audio_assets_ready`, `anim_brief_accepted`):

```text
1. Asset Brief  ──►  2. Class Plan & Cost Analysis  ──►  Pilot (1-3 assets)
                                                               │
                                                [Style & Permanence Gate]
                                                               │
                                                               ▼
                     3. Delivery & Gate Record  ◄──  Batch Production
```

- **Fast-path shortcut:** Single small assets (e.g., 1 icon, 1 SFX, 1 UI patch) may combine Brief + Class Plan into a single short note while still passing Tier-1 technical checks and Tier-2 style checks.
- **Role & Skills:** `creative-producer` loads [`creative-asset-production`](skills/creative-asset-production/SKILL.md) + [`asset-quality-and-permanence`](skills/asset-quality-and-permanence/SKILL.md) plus only the needed medium skill:
  - [`visual-and-gui-assets`](skills/visual-and-gui-assets/SKILL.md)
  - [`3d-and-animation-assets`](skills/3d-and-animation-assets/SKILL.md)
  - [`audio-and-cutscene-assets`](skills/audio-and-cutscene-assets/SKILL.md)

## 2. Capability-First Acquisition Lanes (Late-2026)

Choose acquisition by **capability lane**, not vendor lock-in. Tools listed below are late-2026 examples that evolve over time:

| Capability Lane | Best For | Late-2026 Examples (Non-Binding) |
|-----------------|----------|----------------------------------|
| **Tier-0 Engine-Native / Procedural** | Prototypes, UI themes, deterministic silhouettes, Godot viewport export (see [ADR 2026-03-20](docs/adr/2026-03-20-godot-visual-export-dynamicgo.md)) | Godot 4 `SubViewport` / shader export, SVG/Canvas, Blender procedural nodes |
| **Multimodal Image Gen & Multi-Reference Editing** | Style-locked 2D sprites, portraits, tilesets, consistent character turnarounds | Native multi-reference multimodal frontier image models, Flux / ComfyUI open-weight local LoRA pipelines |
| **Image-to-3D + Automated Cleanup** | Props, vehicles, modular environments, rigged characters | Modern image-to-3D generators + auto-rigging + Blender CLI / MCP retopology & UV bake |
| **Modern Audio, Stems & Expressive Voice** | Looping BGM stems, procedural/layered SFX, expressive dialogue | Stem-aware music generators, foley/SFX models, expressive TTS + DAW/FFmpeg loudness normalization |
| **Stylised 2D Cutscenes (Patterns A–G) & Video** | Narrative beats, trailers, animated splash screens | Patterns A–G (Ken Burns, parallax layers, comic panels, motion-rigged portraits, animated sprites, hybrid video-to-stylised) + modern image-to-video (e.g. Wan/Veo-class) |

## 3. Core Quality Pillars

1. **Class-Level Cost Analysis & Tier-0 Fallback:** Group assets by class (e.g., *24 unit portraits*, *12 combat SFX*). Estimate time/API cost per class before batching; always define a **Tier-0 zero-cost fallback** so engineering is never blocked on art.
2. **Tier-1 Technical Gate (Automated):** Format, dimensions/power-of-two, alpha cleanliness, polycount/LODs, LUFS loudness (`-14` to `-16 LUFS` music, `-1 dBTP` ceiling), naming conventions, and license provenance.
3. **Tier-2 Style Compliance (Multimodal LLM + Human Pilot):** Use multimodal visual self-inspection against the style bible & palette before human sign-off on the pilot batch.
4. **Dual-Level Character Permanence:**
   - **Universe Level (Shared Canon):** Immutable visual/silhouette/palette anchors for shared-universe characters (e.g., *Zodiac Military* across `ZodiacWars` & `AscendantExpanse`).
   - **Game Level (Local Adaptation):** Resolution, perspective, shader, and rig adaptations specific to one title's engine without breaking Universe anchors.
5. **Personal Memory (`memory` MCP):** Query `taste_profile("VIS")` / `taste_profile("AUDIO")` and `memory_search` before locking art/audio direction; record durable aesthetic decisions via `memory_propose`.
