---
name: asset-needs-cataloging
description: Game-wide M0-M4 milestone asset cataloging, generation feasibility & cost analysis, missing-asset gap audits, and handoff to creative-producer.
---

# Asset Needs Cataloging & Gap Audits

## When to Use
Load when `asset-planner` (or `designer` / `creative-producer`) builds or refreshes `docs/art/asset-manifest.yaml`, estimates multi-option asset acquisition costs, audits missing assets by milestone, or prepares an `asset_class` batch handoff to `creative-producer`.

## 1. Milestone Tiers (`M0`–`M4`)
Assign every asset to the earliest milestone where it becomes required:

| Tier | Milestone Name | Meaning |
|---|---|---|
| `M0` | **Prototype / Greybox** | Minimum placeholders, silhouettes, or basic SFX needed to test mechanics and feel. |
| `M1` | **Vertical Slice** | Representative final-bar art/audio for one complete playable slice proving visual & audio identity. |
| `M2` | **Production / MVP** | Full required content set to ship a complete game (every unit, level, UI screen, core SFX/BGM). |
| `M3` | **Polish** | High-value juice: extra animation/SFX variants, adaptive stems, ambient layers, VFX polish. |
| `M4` | **Stretch** | Optional post-launch or nice-to-have additions: cosmetics, alternate skins, bonus cutscenes, DLC. |

## 2. Media Taxonomy (`medium`)
Use only the 12 canonical schema values:
`2d_sprite`, `2d_illustration`, `gui_hud`, `3d_model`, `animation`, `vfx`, `sfx`, `music`, `ambient`, `voice`, `cutscene`, `font_shader_misc`.

## 3. Manifest & Dossier Rules (`docs/art/asset-manifest.yaml`)
- Conform strictly to `workflow/schemas/asset-manifest.schema.json` and run `python3 scripts/workflow.py check-project` after edits.
- **Stdlib YAML subset:** Use single-line quoted strings (never `|` or `>` block scalars) so `workflow/config_loader.py:parse_yaml()` parses cleanly.
- **Single source of truth:** `target_milestone`, `updated_at`, and `assets[]` live in `docs/art/asset-manifest.yaml`; static project art settings (`art_bible_path`, `engine`, `preferred_formats`, `style_pillars`, licenses, `budget_posture`) live in `workflow/project.yaml:asset_profile`.
- **Stable cross-game ID:** Format every ID as `<project_id>:<medium>:<slug>` (matching top-level `project_id` and `asset.medium`, unique across the manifest) so future cross-game vector-DB upserts never collide.
- **Minimal required core (8 fields) — no `"N/A"` padding:** Always populate `id`, `name`, `asset_class`, `medium`, `milestone_tier`, `status`, `summary`, and `tier0_fallback`. Populate optional detail blocks (`characteristics`, `style`, `generation_options`, `ready_made_candidates`, `provenance`, `tags`, `feature_refs`, `rotoscope`) only with real data; omit irrelevant subfields (e.g., omit `loop_or_rig` on static UI icons) rather than writing `"N/A"`.
- **Footage-derived assets:** Use free-form `asset_class` values such as `rotoscope_motion` and tag `rotoscope`; when filming is involved, add `rotoscope:` with opaque `consent_ref` only (see [`rotoscope-and-video-assets`](../rotoscope-and-video-assets/SKILL.md)).
- **Always define `tier0_fallback`:** Every entry must carry a zero-cost placeholder strategy (procedural export, geometric primitive, synth beep) so engineering is never blocked on art.
- **Dual-Level Character Permanence:** When an asset depicts a shared-universe entity, set `style.permanence_scope: "universe"` and populate `style.permanence_ref` with the canonical universe anchor ID/doc.

## 4. Generation Feasibility & Multi-Option Cost Analysis
For `M1`+ assets (and `M0` assets moving beyond placeholders), evaluate at least **two** relevant capability lanes in `generation_options[]`:
- Lanes: `tier0_procedural`, `local_open_weight`, `cloud_ai_api`, `hybrid_3d_cleanup`, `ready_made_store`, `human_outsource`.
- For each option record: `feasibility` (`high` | `medium` | `low` | `not_recommended`), honest `estimated_cost_usd` range (e.g. `"$0 (local GPU)"`, `"$5-$15"` — never fabricated exact quotes), `estimated_effort` (e.g. `"2-4h"`), `consistency_risk` (`low` | `medium` | `high`), and brief `notes`.
- Honor `asset_profile.budget_posture` (`zero_cost_first` → prioritize `tier0_procedural` / CC0 / local open-weight; `indie_lean` → balance low-cost packs & targeted AI; `commercial_custom` → include bespoke/outsource options where style fidelity demands it).

## 5. Missing-Asset Gap Audit Protocol
When asked *"What assets are we still missing (for milestone X)?"*:
1. Read `<repo>/workflow/project.yaml` (`asset_profile`), optional `<repo>/workflow/agents/asset-planner.md`, and `docs/art/asset-manifest.yaml`.
2. Scan recent `docs/design/`, `docs/epics/`, and `specs/` files for newly introduced entities, screens, or audio cues not yet listed in the manifest.
3. Verify disk reality for entries with `repo_paths` or `status: ready`: flag any `ready` entry whose `repo_paths` are missing on disk, and note unindexed files sitting in `assets/`.
4. Report gaps grouped by **milestone tier (`M0` → `M4`)** and **`asset_class`**, separating **blockers (`<= target_milestone`)** from later tiers, with the recommended next action (`produce via creative-producer`, `source ready-made`, or `use tier0_fallback`).

## 6. Handoff to `creative-producer`
When Tudor approves moving a set of assets into production:
- Group manifest entries by `asset_class`, verify `status` is `missing` / `tier0_placeholder` / `candidate_found`, and hand off the exact manifest IDs + `characteristics` + `style` + `selected_lane` to `creative-producer`.
- After `creative-producer` passes Tier-1/Tier-2 QA and writes files to `assets/`, update the manifest entries' `status` (`tier0_placeholder` or `ready`), `repo_paths`, `provenance`, and top-level `updated_at`.
