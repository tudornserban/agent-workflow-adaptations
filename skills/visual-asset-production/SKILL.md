---
name: visual-asset-production
description: Production skill for 2D visual game assets — sprites, portraits, concept art, textures, icons, background art. Covers the full pipeline from brief to validated asset using any acquisition method. Use by the Visual Asset Agent.
---

# Visual Asset Production

This skill covers the production of all 2D visual assets for games: sprites, portraits, concept art, textures, background art, faction emblems, and icons.

## Prerequisites

Before producing any visual asset:
1. **Load** the game's style guide (`docs/art/ART_DIRECTION.md` or equivalent)
2. **Load** the asset brief (if one exists at `docs/art/briefs/<asset_id>.md`)
3. **Load** the character sheet (if the asset depicts a persistent entity)
4. **Check** the cost tier for the current project phase
5. **Select** the acquisition method using `asset-acquisition-methods` skill

---

## Asset Type Workflows

### Sprites (Game Units, Items, Props)

**Typical specs:** 32×32 to 256×256, PNG with alpha, sRGB, sprite sheet format

**Method ranking by suitability:**
1. **Local AI (Method 2)** — Best for production: LoRA-locked style, bulk batches, no per-asset cost
2. **API (Method 1)** — Good for exploration and one-offs: higher quality per attempt
3. **Manual (Krita/Aseprite)** — Best for pixel art styles; hand-crafted precision
4. **Free assets (Method 5)** — Prototyping: Kenney.nl, OpenGameArt.org; modify to match
5. **Engine (Method 4)** — Placeholder: Godot primitives or simple shapes

**Production pipeline:**

```
Brief → Style check → Generate/Source → Post-process → Validate → Catalog
```

**Post-processing checklist:**
- [ ] Background removed / alpha channel correct
- [ ] Colour-corrected to match game palette (use GIMP/Krita colour curves)
- [ ] Scaled to target resolution (nearest-neighbour for pixel art, bicubic for painted)
- [ ] Sprite sheet packed (if multiple frames — use TexturePacker or Godot import)
- [ ] Edge artifacts cleaned (no white fringe from alpha, no generation artifacts)

**Godot integration:**
- Import as `Sprite2D` or `AnimatedSprite2D`
- Set import preset: 2D pixel (for pixel art) or 2D (for painted)
- Configure `AtlasTexture` for sprite sheet regions
- Set filter mode: Nearest (pixel art) or Linear (painted)

**Godot-first procedural delivery (DynamicGO pattern):**
- Author procedural or scene-based art in the **same repo** and batch-write PNGs via a **documented export scene/script** (e.g. `godot-client/tools/visual_asset_export/`, CLI: `--export-visual-assets`).
- Prefer `Image`/`fill` or `_draw` for **headless CI**; use `SubViewport` capture when a GPU-backed render is required (run without `--headless` dummy renderer).
- **Do not** rely on browser `<canvas>` → manual download as the production step for Godot games.

### Portraits (Character/Faction Identity)

**Typical specs:** 256×256 to 1024×1024, PNG, sRGB

**Method ranking:**
1. **API (Method 1)** — Highest quality for detailed portraits
2. **Local AI (Method 2)** — IP-Adapter + LoRA for character permanence
3. **Manual prompts (Method 3)** — Midjourney with `--cref` for character reference
4. **Manual painting** — Krita/Photopea for custom art

**Permanence priority:** HIGH — portraits are the canonical medium for character identity. The portrait is often the first canonical depiction created and becomes the reference for all other mediums.

**Production pipeline:**

```
Character sheet → Prompt anchor → Generate with reference → 
Side-by-side verify → Style gate → Approve → Update sheet
```

**For faction portraits (no faces, symbol-based — e.g., ZodiacWars):**
- Use the zodiac/faction symbol as the primary element
- Background must follow element/faction colour palette
- Compositional template: symbol dominant, atmospheric background, text overlay
- Anti-face check: verify no pareidolia (accidental face-like features)

### Concept Art

**Typical specs:** 1024×1024 to 2048×2048, PNG or PSD, sRGB

**Method ranking:**
1. **API (Method 1)** — Fast exploration of visual ideas
2. **Manual prompts (Method 3)** — Midjourney for highest visual quality
3. **Local AI (Method 2)** — Good for iteration without cost
4. **Manual painting** — For final polished concepts

**Concept art is exploratory** — style compliance is softer here. The goal is to discover the visual direction, not produce ship-ready assets. However:
- Palette should be "in the neighbourhood" of the game's colour system
- Mood must match the game's atmospheric direction
- Anti-patterns still apply (no faces on machines, no fantasy glow, etc.)

### Textures (Tiling, Materials)

**Typical specs:** 512×512 to 2048×2048, PNG (with optional normal/roughness maps), tiling

**Method ranking:**
1. **Local AI (Method 2)** — Stable Diffusion with tiling workflow (seamless generation)
2. **Free (Method 5)** — Poly Haven textures (CC0, production quality)
3. **Engine (Method 4)** — Godot Material Maker, procedural noise
4. **Paid (Method 6)** — Texture packs from marketplaces

**Tiling validation:**
- [ ] Tile test: place 3×3 grid; no visible seams
- [ ] Scale test: texture readable at intended view distance
- [ ] Palette test: colours within game's tonal range

**Stable Diffusion tiling workflow (ComfyUI):**
1. Use `seamless_tiling` custom node or set Tiling mode in KSampler
2. Generate at target resolution
3. Test tiling in GIMP (Filters → Map → Tile)
4. If seams visible, use inpainting on seam lines

### Icons

**Typical specs:** 16×16 to 64×64, PNG with alpha or SVG

**Method ranking:**
1. **Free (Method 5)** — game-icons.net (3000+ game icons, CC-BY 3.0)
2. **Engine (Method 4)** — Simple geometric shapes via Godot draw
3. **Local AI (Method 2)** — Icon-specific prompt with constrained resolution
4. **Manual** — Inkscape SVG for custom icons

**Icon clarity rule:** An icon must be recognisable at its smallest intended display size. Test at actual UI scale before approving.

### Background Art

**Typical specs:** Resolution matches game viewport; often parallax layers

**Method ranking:**
1. **API (Method 1)** — DALL-E/Midjourney for atmospheric backgrounds
2. **Local AI (Method 2)** — Wide-format generation with outpainting for panoramas
3. **Free (Method 5)** — CC0 photography/paintings modified with filters
4. **Manual painting** — Krita for custom parallax layers

**Parallax layer production:**
1. Generate or paint the full scene
2. Separate into depth layers (foreground, midground, background, sky)
3. Export each layer as separate PNG with alpha
4. Configure Godot `ParallaxBackground` with appropriate scroll ratios

---

## AI Generation Best Practices for Visual Assets

### Prompt Engineering for Games

**Structure:** `[medium] [subject] [style] [mood] [technical] [negative]`

```
Medium:    "game sprite", "character portrait", "concept art", "tileable texture"
Subject:   Specific description from asset brief or character sheet
Style:     From game's style guide — art movement references, texture quality, line quality
Mood:      From game's atmospheric direction — dark, gritty, cold, warm, psychedelic
Technical: Resolution, background (transparent/dark/white), view angle, lighting
Negative:  From game's anti-pattern list
```

### img2img for Style Refinement

When an initial generation is close but not style-compliant:
1. Use the initial generation as img2img input
2. Adjust the prompt to address specific style violations
3. Set denoising strength 0.3–0.5 (lower = more faithful to input)
4. Iterate until style gate passes

### Inpainting for Targeted Fixes

When most of the image is correct but a specific area violates style:
1. Mask the problem area
2. Prompt specifically for the correction
3. Set denoising strength 0.5–0.7 for masked area
4. Verify surrounding area wasn't affected

### Upscaling Pipeline

For assets that need higher resolution than the initial generation:
1. Generate at comfortable resolution (512×512 or 768×768)
2. Run through Real-ESRGAN or ESRGAN upscaler (2× or 4×)
3. Post-process: sharpen slightly, colour-correct if upscaler shifted palette
4. Validate at target resolution

---

## Manual Production Workflows

### Krita (Free, Open Source)

**Best for:** Painted sprites, custom icons, concept art, texture painting

Setup for game art:
- Canvas: game's target resolution with guides for sprite boundaries
- Colour palette: import game's hex colours as a palette file (`.kpl`)
- Brush presets: configure 2–3 brushes matching game's texture feel
- Layer structure: sketch → flats → detail → effects → overlay

### Aseprite (Paid, $20)

**Best for:** Pixel art sprites, sprite sheet animation, indexed colour

Setup for game art:
- Canvas: game's pixel grid (e.g., 32×32 per frame)
- Palette: import game's colour system (limited to 16–64 colours for pixel art)
- Export: sprite sheet with JSON data (compatible with Godot `AnimatedSprite2D`)

### GIMP (Free, Open Source)

**Best for:** Photo manipulation, texture modification, batch processing with Script-Fu

Key operations:
- Colour curve adjustment to match game palette
- Alpha channel manipulation for sprite extraction
- Batch resize/reformat using Script-Fu or Python-Fu
- Seamless tiling (Filters → Map → Make Seamless)

### Inkscape (Free, Open Source)

**Best for:** Vector icons, UI elements, scalable assets

Export for game:
- SVG for web/HTML canvas assets
- PNG at target resolution for engine import
- Batch export multiple icons from a single SVG file

---

## Post-Production Pipeline

Regardless of acquisition method, every visual asset runs through:

```
1. RAW ASSET (any method output)
   ↓
2. COLOUR CORRECTION
   - Match game palette using curves/levels
   - Adjust saturation to game's tonal range
   ↓
3. RESOLUTION ADJUSTMENT
   - Scale to target (nearest-neighbour for pixel art)
   - Crop/pad to exact dimensions
   ↓
4. ALPHA/TRANSPARENCY
   - Remove background or set correct alpha
   - Clean alpha edges (no fringe)
   ↓
5. FORMAT CONVERSION
   - PNG for sprites/portraits (lossless + alpha)
   - WebP for web delivery (lossy OK)
   - SVG for scalable icons
   ↓
6. METADATA STRIP
   - Remove EXIF data (especially AI generation metadata if privacy needed)
   - Set correct colour profile (sRGB)
   ↓
7. NAMING
   - <entity_id>-<type>-<variant>.<ext>
   - e.g., aries-sprite-idle.png, pax-portrait-v2.png
   ↓
8. STYLE COMPLIANCE GATE
   - Run style-compliance-gate skill
   ↓
9. ASSET CATALOG ENTRY
   - Record in docs/art/ASSET_CATALOG.md
```

---

## Batch Production Checklist

When producing a set of related assets (e.g., all 12 faction sprites):

- [ ] All character sheets loaded for persistent entities
- [ ] Prompt template written and tested with first asset
- [ ] LoRA/style checkpoint selected and validated
- [ ] Batch naming convention confirmed
- [ ] First asset approved as reference for the batch
- [ ] Remaining assets generated using same params as approved reference
- [ ] Post-production pipeline applied uniformly
- [ ] Style compliance gate run on entire batch
- [ ] Asset catalog updated with all entries
- [ ] Cost recorded for entire batch
