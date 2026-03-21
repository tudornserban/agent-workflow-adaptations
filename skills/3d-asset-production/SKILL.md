---
name: 3d-asset-production
description: Production skill for 3D game assets — models, meshes, materials, textures, environments, props. Covers the pipeline from brief to engine-ready asset using any acquisition method. Use by the 3D Asset Agent.
---

# 3D Asset Production

This skill covers production of 3D assets: character models, environment meshes, props, materials, and textures for 3D or 2.5D games.

**Note:** Several games in the current portfolio are 2D (Godot 2D, HTML/Canvas). This skill is most relevant for 3D games, 2.5D games, and the Unreal 5 migration path described in `GAME_DEV_CPP_WORKFLOW.md` §11.

## Prerequisites

Before producing 3D assets:
1. **Load** the game's style guide for 3D art direction
2. **Load** the asset brief with polygon budget, texture resolution, and material requirements
3. **Load** the character sheet (if the model depicts a persistent entity)
4. **Identify** the target engine and format (Godot/glTF, Unreal/FBX)
5. **Check** cost tier and select acquisition method

---

## 3D Asset Categories

### Character/Entity Models

**Method ranking:**
1. **Free (Method 5)** — Base meshes from Mixamo (humanoid), Poly Haven, Sketchfab CC0; modify
2. **AI generation (Method 1/2)** — Meshy, InstantMesh, TripoSR for text/image-to-3D
3. **Manual (Blender)** — Full creative control; highest quality; most time-intensive
4. **Paid (Method 6)** — Pre-made models from CGTrader, TurboSquid, Sketchfab paid

**AI 3D generation pipeline:**
1. Generate a reference image using visual-asset-production (2D concept art)
2. Feed the reference image to an image-to-3D model:
   - **Meshy** (API/web): Image → 3D with texture; $0.05–$0.50 per model
   - **TripoSR** (local, open source): Image → 3D mesh; free; requires GPU
   - **InstantMesh** (local, open source): Multi-view to mesh; free
3. Import into Blender for cleanup:
   - Fix topology (remesh if needed)
   - Clean UV mapping
   - Re-apply materials to match game's material system
   - Reduce polygon count to budget
4. Rig (add skeleton) if animation needed
5. Export as glTF 2.0 (Godot) or FBX (Unreal)

**Blender manual modelling pipeline:**
1. Reference: load concept art as background image
2. Block out basic shape (low-poly first)
3. Refine: add detail, maintain quad topology
4. UV unwrap
5. Material assignment
6. Texture paint or apply generated textures (from visual-asset-production)
7. Rig if needed (armature + weight painting)
8. Export

### Environment Models

**Method ranking:**
1. **Free (Method 5)** — Poly Haven assets (CC0, high quality): rocks, trees, buildings
2. **Engine (Method 4)** — Godot CSG for blocking out; Gridmap for tile-based
3. **Manual (Blender)** — Custom architecture, terrain, set pieces
4. **Paid (Method 6)** — Environment packs from marketplaces
5. **AI (Method 1/2)** — Experimental; current AI 3D gen is better for individual objects than scenes

**Modular environment approach:**
1. Create a tileset of modular pieces (walls, floors, corners, doors, props)
2. Each piece snaps to a grid (1m × 1m or game's grid unit)
3. Build levels by arranging modules in Godot `GridMap` or manual placement
4. Shared materials across modules for batching efficiency

### Props

**Method ranking:**
1. **Free (Method 5)** — Poly Haven, Sketchfab CC0 (huge prop libraries)
2. **AI (Method 1/2)** — Meshy for simple props from text prompt
3. **Engine (Method 4)** — Godot primitives (box, sphere, cylinder) for placeholders
4. **Manual (Blender)** — Custom props matching game style
5. **Paid (Method 6)** — Prop packs from marketplaces

### Materials and Textures

**Method ranking:**
1. **Free (Method 5)** — Poly Haven textures (CC0, PBR-ready, tiling)
2. **Local AI (Method 2)** — Stable Diffusion for custom textures; use tiling workflow
3. **Engine (Method 4)** — Godot Material Maker, procedural noise textures
4. **Manual** — Substance Painter (paid) or Armor Paint (free, open source)

**PBR material components:**
| Map | Purpose | Generation |
|-----|---------|-----------|
| Albedo/Base colour | Surface colour | SD generation or Poly Haven |
| Normal | Surface detail/bumps | Generate from albedo (GIMP/xNormal) or Poly Haven |
| Roughness | Surface smoothness | Generate or paint manually |
| Metallic | Metal/non-metal | Usually binary; paint manually or derive |
| Ambient Occlusion | Crevice darkening | Bake in Blender or generate from normal |

**Stable Diffusion tiling texture workflow:**
1. Generate base texture with tiling mode enabled (ComfyUI `seamless_tiling` node)
2. Check tiling: render a 3×3 grid, inspect seams
3. Generate normal map: `sobel` filter on grayscale version, or use `NormalMap Online`
4. Generate roughness: desaturate and adjust levels
5. Package as Godot `StandardMaterial3D` resource

---

## Technical Budgets

### Polygon Budgets (Reference)

These are reference ranges — each game's art brief should specify exact budgets:

| Asset type | Low-end (mobile/web) | Mid-range (desktop) | High-end (Unreal 5) |
|-----------|---------------------|--------------------|--------------------|
| Hero character | 2K–5K tris | 10K–30K tris | 50K–100K+ tris |
| NPC/enemy | 1K–3K tris | 5K–15K tris | 20K–50K tris |
| Prop (small) | 100–500 tris | 500–2K tris | 2K–10K tris |
| Environment module | 500–2K tris | 2K–10K tris | 10K–50K tris |
| Vehicle | 1K–5K tris | 5K–20K tris | 20K–80K tris |

### Texture Resolution Budgets

| Asset type | Low-end | Mid-range | High-end |
|-----------|---------|-----------|---------|
| Character | 512×512 | 1024×1024 | 2048×2048 |
| Prop | 256×256 | 512×512 | 1024×1024 |
| Environment tile | 512×512 | 1024×1024 | 2048×2048 |
| Terrain | 1024×1024 | 2048×2048 | 4096×4096 |

### LOD (Level of Detail) Strategy

For models that appear at varying distances:
1. **LOD0:** Full detail — used when close to camera
2. **LOD1:** 50% polygon reduction — medium distance
3. **LOD2:** 25% of original — far distance
4. **Billboard:** 2D sprite — very far distance (impostor)

**Blender LOD generation:**
1. Duplicate mesh for each LOD level
2. Use Decimate modifier with target ratio
3. Re-bake normals from LOD0 onto lower LODs
4. Export all LODs in single glTF file

**Godot LOD setup:**
- Use `GeometryInstance3D.lod_bias` for per-instance LOD control
- Use `MeshInstance3D` with multiple mesh LODs
- Or use Godot's automatic mesh LOD (Godot 4+)

---

## Blender Workflow Reference

### Import/Export Settings

**glTF 2.0 export (Godot target):**
- Format: glTF Binary (`.glb`) for single file or glTF Separate (`.gltf` + `.bin` + textures)
- Include: mesh, materials, animations, skeleton
- Transform: +Y up (Godot convention)
- Apply modifiers: yes
- Export only selected: use for individual asset export

**FBX export (Unreal target):**
- Forward: -Y Forward
- Up: Z Up
- Apply unit scale: yes
- Bake animation: yes

### Naming Conventions

```
Models:     <entity>_<type>_<variant>.glb
            e.g., aries_unit_lod0.glb, claim_engine_damaged.glb
Textures:   <entity>_<map_type>.png
            e.g., aries_unit_albedo.png, aries_unit_normal.png
Materials:  <entity>_<material>.tres
            e.g., aries_unit_hull.tres
```

---

## AI 3D Generation State of the Art

Current AI 3D generation (2026) is improving rapidly but has limitations:

**What works well:**
- Single isolated objects from clear reference images
- Organic shapes (characters, creatures, plants)
- Stylised/low-poly output

**What struggles:**
- Complex mechanical assemblies
- Precise hard-surface modelling
- Consistent topology for animation
- Multi-material assignment
- Exact polygon budget compliance

**Recommendation:** Use AI 3D generation for initial blockout or concept exploration, then refine in Blender. Don't expect production-ready output without manual cleanup.

---

## Post-Production Pipeline

```
1. RAW 3D ASSET (any method output)
   ↓
2. TOPOLOGY CLEANUP
   - Fix non-manifold geometry
   - Remove interior faces
   - Ensure quad-dominant topology for animation
   - Reduce to polygon budget (Decimate if needed)
   ↓
3. UV UNWRAP
   - Minimise stretching
   - Pack UV islands efficiently
   - Consistent texel density across the model
   ↓
4. MATERIAL ASSIGNMENT
   - Apply game's material system
   - Assign PBR maps (albedo, normal, roughness, metallic)
   - Verify materials render correctly in engine
   ↓
5. STYLE COMPLIANCE
   - Colour matches game palette
   - Proportions match art direction
   - Material look matches game's rendering style
   ↓
6. RIG + ANIMATION (if applicable)
   - Skeleton hierarchy follows engine convention
   - Weight painting clean (no stray influences)
   - Animation clips named per convention
   ↓
7. LOD GENERATION
   - Create LOD chain
   - Bake normal details from LOD0 to lower LODs
   ↓
8. ENGINE IMPORT TEST
   - Import into Godot/Unreal
   - Verify: scale, orientation, materials, animations
   - Check performance: draw calls, vertex count, texture memory
   ↓
9. STYLE COMPLIANCE GATE
   ↓
10. ASSET CATALOG ENTRY
```
