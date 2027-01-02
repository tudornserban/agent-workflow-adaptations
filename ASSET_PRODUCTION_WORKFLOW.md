# Asset Production Workflow (V2 — Late-2026)

Streamlined, capability-first V2 playbook for game and app assets (**outside the automated coding loop**). Preserves every proven pillar — parallel pre-loop gates, Style Compliance, Dual-Level Character Permanence, Class-Level Cost Analysis with Tier-0 fallback, Stylised 2D Cutscene Patterns A–G, and engine-native export — using **two complementary upstream roles** (`asset-planner` for strategy/cataloging/scouting and `creative-producer` for hands-on production/QA), a **schema-backed YAML asset manifest**, and **on-demand skills**.

## 1. Two-Role Upstream Architecture (Outside the 6+2 Coding Loop)

```text
[designer]                                   GDD, mechanics, balance, KB
     │                                       gate: mechanic_spec_accepted
     ▼
[asset-planner]  (docs-only)                 Living Asset Manifest (docs/art/asset-manifest.yaml):
     │  ▲                                    M0–M4 tiers, specs, style, gen cost,
     │  │  Direct chat queries anytime:      ready-made recs, gap audits & bundle vetting
     │  │   • "What's still missing?"        optional gate: asset_manifest_ready
     ▼  │  (status/paths updated on delivery)
[creative-producer]                          Batch production (3 streamlined artifacts):
     │                                       1. Asset Brief -> 2. Class Plan & Cost Analysis
     │                                       -> Pilot (1-3) -> [Style & Permanence Gate]
     │                                       -> Batch -> 3. Delivery & Gate Record (assets/)
     │                                       gates: visual_assets_ready, audio_assets_ready,
     │                                              anim_brief_accepted
     ▼
ENGINEERING LOOP (6+2 FSM: coordinator -> planner -> implementer -> reviewer)
```

- **`asset-planner`** ([role prompt](workflow/agents/asset-planner.md)) is strictly docs-only (`docs/art/`, `docs/asset-briefs/`) and loads on-demand skills:
  - [`asset-needs-cataloging`](skills/asset-needs-cataloging/SKILL.md) — `M0`–`M4` milestone tiers, manifest dossier rules, multi-option generation feasibility & cost estimates, missing-asset gap audits, and handoffs to `creative-producer`.
  - [`asset-sourcing-and-vetting`](skills/asset-sourcing-and-vetting/SKILL.md) — ready-made/stock asset landscape, license & engine-lock risk matrix, and 6-step ad-hoc bundle vetting rubric.
- **`creative-producer`** ([role prompt](workflow/agents/creative-producer.md)) pulls scoped `asset_class` batches from `docs/art/asset-manifest.yaml` (or runs standalone on fast-path single assets) and loads:
  - [`creative-asset-production`](skills/creative-asset-production/SKILL.md) + [`asset-quality-and-permanence`](skills/asset-quality-and-permanence/SKILL.md) plus only the needed medium skill:
    - [`visual-and-gui-assets`](skills/visual-and-gui-assets/SKILL.md)
    - [`3d-and-animation-assets`](skills/3d-and-animation-assets/SKILL.md)
    - [`audio-and-cutscene-assets`](skills/audio-and-cutscene-assets/SKILL.md)
  - [`rotoscope-and-video-assets`](skills/rotoscope-and-video-assets/SKILL.md) when footage, video reference, mocap, or rotoscoped plates are in scope
- **Fast-path shortcut:** Single small assets (e.g., 1 icon, 1 SFX, 1 UI patch) may combine Brief + Class Plan into a single short note while still passing Tier-1 technical checks and Tier-2 style checks.

### Standard Milestone Tiers (`M0`–`M4`)
- **`M0` — Prototype / Greybox:** Minimal placeholders/silhouettes so engineering proves mechanics immediately.
- **`M1` — Vertical Slice:** Representative final-bar assets for one complete playable loop.
- **`M2` — Production / MVP:** Full required content set to ship the game.
- **`M3` — Polish:** Optional high-value juice (extra animation/SFX variants, adaptive stems, VFX).
- **`M4` — Stretch:** Nice-to-have / post-launch extras (cosmetics, skins, bonus cutscenes, DLC).

## 2. Adapting to a Specific Game (4-Step Checklist)

Consumer game repositories specialize `asset-planner` declaratively with **zero duplicated engine code**:

1. **Add `asset_profile:` to `<repo>/workflow/project.yaml`** (see [`workflow/templates/project.game.yaml`](workflow/templates/project.game.yaml)): configure `manifest_path`, `art_bible_path`, `universe_canon_ref`, `engine`, `preferred_formats`, `style_pillars`, `allowed_licenses`, `disallowed_licenses`, `budget_posture`, and optional `custom_asset_classes`. *(Keep `target_milestone` exclusively in `docs/art/asset-manifest.yaml` so `asset-planner` never drifts against read-only `project.yaml`.)*
2. **Initialize `<repo>/docs/art/asset-manifest.yaml`** by copying [`workflow/templates/asset-manifest.yaml`](workflow/templates/asset-manifest.yaml) and setting `project_id`, `project_name`, `universe`, and `target_milestone` (validated against [`workflow/schemas/asset-manifest.schema.json`](workflow/schemas/asset-manifest.schema.json)).
3. **Optional per-game role addendum (`<repo>/workflow/agents/asset-planner.md`):** Add only when a title has specialized rules beyond YAML (e.g., faction visual taxonomies, custom engine import quirks, or shared-universe anchor links).
4. **Enable direct chat access & verify:** Include the `## Direct Asset Planning Access` block from [`workflow/templates/AGENTS.game.md`](workflow/templates/AGENTS.game.md) in `<repo>/AGENTS.md` and run `python3 scripts/workflow.py check-project` (optionally add `"asset_manifest_ready"` to `creative_gates`).

## 3. Direct Conversational Access (Any IDE)

In Antigravity, Claude Code, Codex, Cursor, or Windsurf, summon `asset-planner` directly in chat whenever needed:
- **Catalog / refresh:** *"As `asset-planner`, audit our design docs and update `docs/art/asset-manifest.yaml`."*
- **Gap check:** *"As `asset-planner`, what assets are we still missing for M1 (Vertical Slice)?"*
- **External pack / bundle vetting:** *"As `asset-planner`, is this asset/bundle usable in our project? [URL / pack description / local folder]"*

For future cross-game vector DB & memory-system ingestion of these manifests, see [`docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`](docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md).

## 4. Capability-First Acquisition Lanes (Late-2026)

Choose acquisition by **capability lane**, not vendor lock-in. Tools listed below are late-2026 examples that evolve over time:

| Capability Lane | Best For | Late-2026 Examples (Non-Binding) |
|---|---|---|
| **Tier-0 Engine-Native / Procedural** | Prototypes, UI themes, deterministic silhouettes, Godot viewport export (see [ADR 2026-03-20](docs/adr/2026-03-20-godot-visual-export-dynamicgo.md)) | Godot 4 `SubViewport` / shader export, SVG/Canvas, Blender procedural nodes |
| **Ready-Made / Stock Libraries** | Fast commercial-safe UI, props, PBR materials, SFX/foley, modular kits | CC0 libraries (Kenney, Poly Haven, AmbientCG, Quaternius, Freesound CC0), verified commercial packs (itch.io, Fab, Godot Asset Library, Ovani, Sonniss) |
| **Multimodal Image Gen & Multi-Reference Editing** | Style-locked 2D sprites, portraits, tilesets, consistent character turnarounds | Native multi-reference multimodal frontier image models, Flux / ComfyUI open-weight local LoRA pipelines |
| **Image-to-3D + Automated Cleanup** | Props, vehicles, modular environments, rigged characters | Modern image-to-3D generators + auto-rigging + Blender CLI / MCP retopology & UV bake |
| **Modern Audio, Stems & Expressive Voice** | Looping BGM stems, procedural/layered SFX, expressive dialogue | Stem-aware music generators, foley/SFX models, expressive TTS + DAW/FFmpeg loudness normalization |
| **Stylised 2D Cutscenes (Patterns A–G) & Video** | Narrative beats, trailers, animated splash screens | Patterns A–G (Ken Burns, parallax layers, comic panels, motion-rigged portraits, animated sprites, hybrid video-to-stylised) + modern image-to-video (e.g. Wan/Veo-class) |
| **Footage & Rotoscoping** | Performance reference, video-to-mocap, traced/propagated 2D, short vignettes, motion portraits | Local FFmpeg/OpenCV/MediaPipe/SAM-class pipelines; Blender Grease Pencil; optional paid mocap/cloud stylisation (**infrastructure only** — gated by consent, budget, `cloud_processing_allowed`, and `qualification: untested` until benchmarked; no silent cloud fallback) — see [`rotoscope-and-video-assets`](skills/rotoscope-and-video-assets/SKILL.md) |

## 5. Core Quality Pillars

1. **Class-Level Cost Analysis & Tier-0 Fallback:** Group assets by class (e.g., *24 unit portraits*, *12 combat SFX*). Estimate time/API cost per class before batching; always define a **Tier-0 zero-cost fallback** so engineering is never blocked on art.
2. **Tier-1 Technical Gate (Automated):** Format, dimensions/power-of-two, alpha cleanliness, polycount/LODs, LUFS loudness (`-14` to `-16 LUFS` music, `-1 dBTP` ceiling), naming conventions, and license provenance.
3. **Tier-2 Style Compliance (Multimodal LLM + Human Pilot):** Use multimodal visual self-inspection against the style bible & palette before human sign-off on the pilot batch.
4. **Dual-Level Character Permanence:**
   - **Universe Level (Shared Canon):** Immutable visual/silhouette/palette anchors for shared-universe characters (e.g., *Zodiac Military* across `ZodiacWars` & `AscendantExpanse`).
   - **Game Level (Local Adaptation):** Resolution, perspective, shader, and rig adaptations specific to one title's engine without breaking Universe anchors.
5. **Personal Memory (`memory` MCP):** Query `taste_profile("VIS")` / `taste_profile("AUDIO")` and `memory_search` before locking art/audio direction; record durable aesthetic decisions via `memory_propose`.

## 6. Rotoscoping and Footage-Derived Assets

Footage-derived work stays **outside the coding loop**, uses the same Tier-0 / Tier-1 / Tier-2 pillars, and records state in optional `rotoscope:` blocks on manifest entries (`workflow/schemas/asset-manifest.schema.json`). Examples stay generic (`sample-game`); no consumer-specific recipes in this repo.

### Pilot → Approval Sequence
1. **`asset-planner`:** Catalog needs, group a capture session (shot list template), compare at least two acquisition lanes (local $0 vs deferred paid/cloud), define Tier-0 fallbacks, and record opaque consent ID references only.
2. **`art-director`:** Lock palette, line weight, cadence, and boil via `style_lock` paths/commits; review silhouettes and anti–AI-look comparisons; emit `ArtDirectionHandoff` (`style_lock`, `silhouette`) — schemas unchanged.
3. **Capture & intake:** Hash takes, strip location metadata from working copies, block cloud upload unless consent and `cloud_processing_allowed` allow it.
4. **`creative-producer` pilot (1–3 assets):** Run local deterministic stages first; optional generative/propagation stages only after human keyframe approval unless `human_review_policy` is explicitly `waived` (with `waiver_ref`). Paid adapters (Rokoko Vision, Move AI, DeepMotion, EbSynth Pro/Studio, paid cloud editors) may be declared with `service.tier: paid` and `qualification: untested` but are **not** exercised by workflow tests (stdlib $0 paths only).
5. **Gates:** Rights/consent, temporal consistency, technical, silhouette readability, anti–AI look, and permanence — see [`rotoscope-and-video-assets`](skills/rotoscope-and-video-assets/SKILL.md). Automated gates always run; human keyframe/final passes are **required by default** (`review.human_review_policy: required`).
6. **Delivery:** Update `status`, `repo_paths`, `provenance`, and rotoscope `review` fields; store gate records under `assets/` per creative-producer delivery practice.

### Fully Automated Exception
Some projects may waive human redraw passes for specific assets (`mode: fully_automated_2d`, `human_review_policy: waived`, recorded `waiver_ref`). Tier-1 rights/technical and Tier-2 automated style checks still apply; this path must never be the silent default.

### Consent & Minors
Anyone willing may be filmed. Minors require `subject_is_minor: true` and `guardian_consent_ref`. Separate opt-ins cover commercial use, trailers, cross-project reuse, cloud processing, and model training. Only opaque consent IDs belong in Git.

### Consumer Rollout
After pulling workflow updates, refresh `docs/art/asset-manifest.yaml` validation with `python3 scripts/workflow.py check-project`. See [`docs/migrations/asset-manifest-v1-rotoscope.md`](docs/migrations/asset-manifest-v1-rotoscope.md).
