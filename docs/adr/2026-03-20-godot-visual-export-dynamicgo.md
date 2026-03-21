# ADR: Godot-native visual PNG export (DynamicGO)

**Date:** 2026-03-20  
**Status:** accepted  
**Scope:** DynamicGO + generic agent/skills guidance for Godot 4.x projects

## Context

Browser HTML/Canvas concept pages relied on `canvas.toBlob` / multi-file downloads. That path was brittle (`file://`, embedded previews, async gesture rules).

## Decision

1. **Production PNGs** for the Godot client are generated from **`godot-client/tools/visual_asset_export/`** (CLI: `--export-visual-assets`).
2. Legacy HTML lives under **`GameSeeds/DynamicGO/docs/art/_deprecated_browser_canvas/`** (reference only).
3. **AgentWorkflowAdaptations** skills and agents now describe **engine procedural / viewport export** as the Tier-0 default for Godot games; HTML/Canvas is explicitly non-canonical for that case.

## Consequences

- Visual Asset / Animation agents point to repo export tooling, not browser workflows.
- Headless CI can run the exporter when using `Image`-based placeholders; GPU `SubViewport` capture may require a non-headless Godot run.
