---
name: visual-and-gui-assets
description: 2D art, multi-reference multimodal generation, Godot/engine-native procedural export, GUI/HUD themes, and WCAG AA accessibility.
---

# Visual & GUI Assets

## When to Use
Load when `creative-producer` produces 2D sprites, portraits, tilesets, backgrounds, icons, or GUI/HUD themes for games or Android apps.

## 2D Art & Engine-Native Export
- **Engine-native / procedural first (Tier-0 & clean UI):** Prefer Godot 4 `SubViewport` / shader export (see `docs/adr/2026-03-20-godot-visual-export-dynamicgo.md`), SVG/vector exports, or procedural geometry when deterministic sharp silhouettes beat raster generation.
- **Multimodal multi-reference generation:** Supply character sheets, palette swatches, and lighting references directly to multi-reference image models or local open-weight ComfyUI/Flux LoRA pipelines to hold style across batches.
- **Gameplay readability check:** Always inspect sprites and icons at actual gameplay/screen scale (1x zoom) and against busy gameplay backgrounds.

## GUI, HUD & Accessibility (WCAG AA)
- **Contrast:** ≥ 4.5:1 for normal text, ≥ 3:1 for large text and interactive UI controls.
- **Targets & Scaling:** Minimum 48dp touch targets on Android; support font/HUD scaling without overlapping or clipped labels.
- **Colorblind safety:** Pair faction/status colors with distinct shapes, patterns, or icons.
- **9-slice & theme tokens:** Deliver modular 9-slice panels, font hierarchy, and hover/focus/disabled states as structured theme resources rather than baked text-on-image buttons.
