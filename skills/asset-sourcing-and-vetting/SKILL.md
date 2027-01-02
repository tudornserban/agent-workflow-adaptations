---
name: asset-sourcing-and-vetting
description: Ready-made/stock asset source directory, license and engine-lock risk matrix, and ad-hoc pack/bundle usability vetting rubric.
---

# Ready-Made Asset Sourcing & Bundle Vetting

## When to Use
Load when `asset-planner` (or `creative-producer`) recommends ready-made/stock assets for entries in `docs/art/asset-manifest.yaml`, or evaluates an external asset, store pack, or bundle supplied by Tudor (*"Is this pack usable in our project?"*).

## 1. Curated Source Landscape (Non-Binding Reference)
Catalogs, pricing, and license terms evolve — **never fabricate URLs, prices, or clearance**. Mark unverified external links/terms explicitly as `"unverified"` until checked live.

- **Zero-Cost / Public Domain & CC0 First:**
  - *2D / UI / Modular 3D / Basic SFX:* Kenney (CC0), OpenGameArt (filter strictly to CC0 / CC-BY), Quaternius (CC0 3D)
  - *PBR Textures & HDRIs:* Poly Haven (CC0), AmbientCG (CC0)
  - *Audio / SFX / Music:* Freesound (filter strictly to CC0 / CC-BY — verify per clip!), Sonniss GDC Audio Bundles (royalty-free commercial, check bundle terms)
  - *Fonts:* Google Fonts / Open Font License (OFL)
- **Commercial / Indie Storefronts & Bundles:**
  - *2D / Pixel / Illustrated / Audio:* itch.io (check creator license per pack — terms vary wildly), Ovani Sound, Humble Game Dev Bundles
  - *3D / Modular Environments / Rigged:* Godot Asset Library (MIT/CC0/per-repo), Fab / Quixel, Synty Studios, Unity Asset Store, Mixamo (animation retargeting; verify current Adobe commercial terms)

## 2. License & Engine-Lock Risk Matrix
Always check candidates against `<repo>/workflow/project.yaml:asset_profile.allowed_licenses` and `disallowed_licenses`:

| License Category | Commercial Posture | Required Action |
|---|---|---|
| `CC0`, `MIT`, `OFL` | **Safe default** | Record in `provenance` (`attribution_required: false`). |
| `Royalty-Free Commercial` (itch.io, Synty, Ovani, etc.) | **Safe (verify terms)** | Check seat limits, revenue caps, and redistribution clauses; record exact terms in `provenance`. |
| `CC-BY-4.0` | **Conditional (safe with credit)** | Allowed only when attribution is tracked; MUST set `provenance.attribution_required: true` and populate `credit_text`. |
| `CC-BY-NC`, `CC-BY-ND`, `CC-BY-SA`, `Editorial Only`, `Unknown` | **Reject for commercial shipping** | Never mark `direct_fit` for `M1`–`M4` commercial games (`CC-BY-NC` bans commercial use; `CC-BY-SA` imposes copyleft share-alike). At most `prototype_only` if explicitly allowed locally and never shipped. |

**Engine-Lock Trap (Mandatory Check):**
- Flag **Fab / Quixel / Epic-owned Unreal-Engine-only** assets whenever `asset_profile.engine` is NOT Unreal (`godot4`, `raylib`, `web`, etc.) — many free/Epic-licensed packs legally prohibit non-UE engines.
- Flag **Unity Asset Store** packages whose EULA restricts Standard/Extension assets or whose shaders rely on Unity URP/HDRP ShaderGraph without clean PBR texture exports (`glTF`/`FBX` + PNG textures).

## 3. Six-Step Ad-Hoc Asset / Bundle Vetting Rubric
When Tudor shares a link, pack description, or local folder to evaluate for a game:

1. **Legal & License Clearance:** Verify commercial rights, attribution rules, AI/modification clauses, and engine-lock compatibility against `asset_profile.allowed_licenses` / `disallowed_licenses`. Any hard license violation short-circuits to `REJECT` (or `PROTOTYPE_ONLY` if strictly non-shipping local testing).
2. **Engine & Technical Compatibility:** Check file formats against `asset_profile.preferred_formats` (e.g., PNG/SVG, `glTF`/`.glb`, mono OGG/WAV), scale/axis conventions, skeleton/rig retargeting cost, resolution/texel density, loop cleanliness, and accessibility readability (WCAG contrast / dual-coded silhouettes).
2b. **Footage & Model-Weight Vetting:** For rotoscope entries, verify consent scope, `rotoscope.tools[]` licenses (code vs weights), paid-service `qualification` state, and `cloud_processing_allowed` before recommending any cloud lane — see [`rotoscope-and-video-assets`](../rotoscope-and-video-assets/SKILL.md).
3. **Art Style & Character Permanence Fit:** Compare against `asset_profile.art_bible_path`, `style_pillars`, and `memory` MCP (`taste_profile("VIS")` / `taste_profile("AUDIO")`). For shared-universe titles (`universe_canon_ref`), verify the pack never contradicts Universe-level character canon.
4. **Manifest Gap Coverage:** Map bundle contents onto concrete `docs/art/asset-manifest.yaml` IDs, separating:
   - *Direct fits* (usable as-is after standard Tier-1 import checks)
   - *Needs adaptation* (palette remap, Blender retopo/bake, loudness normalization, slicing)
   - *Unneeded / redundant* (already `ready` or outside scope)
5. **Economic & Effort ROI:** Compare `bundle price + adaptation effort` against the manifest's existing `generation_options[]` and `asset_profile.budget_posture`. Use `recommendation-with-confidence` when weighing close buy-vs-generate tradeoffs.
6. **Structured Verdict & Manifest Update:** Deliver one clear verdict:
   - **`RECOMMEND_USE`** — Clears license, engine, style, and beats alternatives on cost/effort.
   - **`USE_WITH_ADAPTATION`** — Legally/technically viable, worth using once specific adaptation work is done (list exact steps for `creative-producer`).
   - **`PROTOTYPE_ONLY`** — Useful only for `M0` greybox/testing (style mismatch or non-shipping placeholder); do not ship.
   - **`REJECT`** — License conflict, engine-lock violation, incompatible tech, or poor ROI.
   - Offer (or immediately apply when requested) the exact `ready_made_candidates[]` entries and `selected_lane` updates in `docs/art/asset-manifest.yaml`.
