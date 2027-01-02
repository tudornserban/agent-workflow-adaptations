---
name: 3d-and-animation-assets
description: Modern image-to-3D generation, automated Blender CLI/MCP retopology and baking, rigging, 2D/3D animation, and particle/VFX guidelines.
---

# 3D & Animation Assets

## When to Use
Load when `creative-producer` produces 3D models, props, vehicles, rigs, 2D/3D animations, or VFX/particles (Godot 4, UE 5.8, Raylib).

## 3D Production Pipeline (Late-2026)
1. **Multi-view reference → Image-to-3D:** Start from clean orthographic/multi-view concept art (or engine-native kitbash) fed into modern image-to-3D generators.
2. **Automated Blender CLI / MCP Cleanup:** Run scripted Blender cleanup for quad/game-ready retopology, LOD generation, UV unwrapping, PBR texture baking (albedo, normal, roughness/metallic/ORM), origin/pivot alignment, and engine scale normalization.
3. **Export format:** Prefer `glTF 2.0` (`.glb`) for Godot/Raylib and `FBX`/`glTF` matching UE 5.8 import settings; verify axis orientation and material slot names in-engine.

## 2D & 3D Animation + Particles
- **Anticipation, readability, and hit-stop:** Prioritize clear silhouette keyframes at gameplay camera distance over micro-detail.
- **Auto-rigging + retargeting:** Use modern auto-rigging for humanoid/mech skeletons, then verify deformation at extreme poses (crouch, overhead swing, recoil).
- **2D animation:** Choose between clean sprite sheets (deterministic frame indices for simulation sync) or skeletal 2D rigs (`Skeleton2D`/Spine-style) based on class cost analysis.
- **Footage-derived motion:** For performance-captured timing or video-to-mocap on shared humanoid rigs, follow [`rotoscope-and-video-assets`](../rotoscope-and-video-assets/SKILL.md) (reference-only vs FBX/GLB export, retarget cleanup, stepped keys).
- **VFX / Particles:** Keep particle emitters GPU-friendly with explicit max particle counts and clean alpha fade so combat clarity never degrades.
