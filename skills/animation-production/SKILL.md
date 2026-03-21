---
name: animation-production
description: Production skill for game animation assets — sprite sheet animation, skeletal animation, particle effects, engine (Godot) preview/export animations, legacy browser concept previews, procedural animation. Use by the Animation Asset Agent.
---

# Animation Production

This skill covers all animation asset production for games: sprite sheet animation, skeletal/bone animation, particle effects, engine-native preview/export animations (Godot, etc.), legacy browser concept previews, and procedural animation guidance.

## Prerequisites

Before producing any animation asset:
1. **Load** the game's style guide for movement and animation rules
2. **Load** the character sheet (if animating a persistent entity — movement signature is part of identity)
3. **Identify** the animation type and target engine (Godot, Unreal, etc. — browser canvas only for non-shipping prototypes)
4. **Check** cost tier and select acquisition method

---

## Animation Types

### Sprite Sheet Animation

**What:** Sequential frames arranged in a grid, played back at fixed FPS.

**Typical specs:** Individual frames at sprite resolution (32×32 to 256×256), 4–12 frames per animation, PNG sprite sheet

**Method ranking:**
1. **Manual (Aseprite/Krita)** — Best control for pixel art; frame-by-frame
2. **Local AI (Method 2)** — AnimateDiff for painted-style sprite animation from a single frame
3. **Engine (Method 4)** — Godot `AnimatedSprite2D` with imported sprite sheet
4. **Free (Method 5)** — OpenGameArt.org sprite sheets; modify to match style
5. **Paid (Method 6)** — itch.io animation packs

**Sprite sheet production pipeline:**

```
1. Create/generate KEY FRAMES (first, last, extreme poses)
2. Create IN-BETWEEN frames (manual or AnimateDiff)
3. Arrange into sprite sheet grid
4. Export as single PNG with JSON frame data
5. Import into engine (Godot: AnimatedSprite2D or AnimationPlayer)
6. Test timing at target FPS
7. Adjust frame duration for feel
```

**AnimateDiff workflow (from single sprite):**
1. Generate or create the idle pose sprite
2. Use AnimateDiff (via ComfyUI) with the sprite as input
3. Set motion parameters: frames=8, motion_scale=0.3–0.6
4. Describe the motion in prompt: "breathing idle animation", "attack swing motion"
5. Extract frames from the generated video
6. Post-process: match palette, clean artifacts, ensure loop continuity
7. Pack into sprite sheet

**Key frame approach (manual):**
1. Draw contact pose (frame 1)
2. Draw extreme pose (frame 3 or 4)
3. Draw return pose (frame 6 or 8)
4. Fill in-betweens
5. For loops: frame 1 and last frame must be identical or near-identical

### Skeletal / Bone Animation

**What:** Bones rigged to a mesh, animated via keyframe transforms. More memory-efficient than sprite sheets for complex characters.

**Typical specs:** Skeleton definition + animation clips in engine-native format

**Method ranking:**
1. **Free (Method 5)** — Mixamo for humanoid characters (free with Adobe account)
2. **Engine (Method 4)** — Godot Skeleton2D for 2D bone animation; AnimationPlayer for all types
3. **Manual (Blender)** — Full control; rigging + keyframe animation
4. **Paid (Method 6)** — Pre-rigged character packs with animation libraries

**Godot 2D skeletal animation pipeline:**
1. Create character parts as separate sprites (head, torso, arms, legs)
2. Set up `Skeleton2D` with `Bone2D` hierarchy
3. Bind sprite parts to bones via `RemoteTransform2D` or polygon deformation
4. Animate bone transforms in `AnimationPlayer`
5. Use `AnimationTree` for state machine blending (idle → walk → attack → death)

**Blender 3D animation pipeline:**
1. Import/create character mesh
2. Add armature (skeleton)
3. Weight-paint mesh to bones
4. Animate in Action editor (one Action per animation clip)
5. Export as glTF 2.0 with animations embedded
6. Import into Godot — animations auto-detected

**Mixamo pipeline (Tier 0 for humanoid):**
1. Upload character mesh to Mixamo
2. Auto-rig
3. Browse/search animation library (2000+ free animations)
4. Download as FBX with "In Place" for locomotion without root motion
5. Import into Blender → re-export as glTF for Godot
6. Retarget if skeleton names differ from game's convention

### Particle Effects

**What:** GPU-driven particle systems for visual effects (explosions, trails, auras, weather).

**Method ranking:**
1. **Engine (Method 4)** — Godot GPUParticles2D/3D is the primary tool; always Tier 0
2. **Free (Method 5)** — Godot Asset Library particle presets; modify parameters
3. **Manual** — Configure Godot particle systems from scratch per game's VFX needs

**Particle effect production in Godot:**
1. Add `GPUParticles2D` (or 3D) node
2. Create `ParticleProcessMaterial`
3. Configure: emission shape, velocity, gravity, colour gradient, texture
4. Match game's style guide:
   - Grunge games: gritty, large particles, low count, erratic motion
   - Sci-fi games: clean, geometric particles, precise emission patterns
   - Noir games: smoke, light beams, dust motes
5. Save as scene (`.tscn`) for reuse
6. Test performance: keep particle count within frame budget

### Engine-native previews and batch export (preferred for Godot shipping games)

**What:** Motion and stills authored in the **same engine** as the game (e.g. Godot `SubViewport`, `AnimationPlayer`, particles), then exported to PNG / sprite sheets via a **checked-in export script/scene** (headless-friendly `Image` fills where GPU readback is unavailable).

**When:** Default path for **DynamicGO** and similar Godot 4.x projects — avoids brittle browser `canvas.toBlob` / multi-download issues.

**Method:** Visual / Animation Asset Agent extends the project’s `tools/visual_asset_export/` (or equivalent) and documents the CLI in repo `README`.

### Legacy: HTML/Canvas concept animations (non-canonical for Godot)

**What:** Interactive HTML files using Canvas API — useful for **early prototypes** without an engine loop.

**Caveat:** Do **not** treat browser export as the production pipeline for Godot titles; archive HTML under `docs/art/_deprecated_browser_canvas/` (or similar) once engine export exists.

### Procedural Animation

**What:** Code-driven animation that reacts to game state (physics-based, IK, look-at, jiggle).

**This is handled by the Coding Agent, not the Animation Asset Agent.** However, the Animation Agent may provide:
- Animation curve presets (ease-in, ease-out, bounce, elastic)
- Timing specifications (how fast should X animate?)
- Reference animations (show the coder what the motion should look like)

---

## Character Permanence in Animation

A character's **movement signature** is part of their identity (from character sheet):

| Entity trait | Animation expression |
|-------------|---------------------|
| Aggressive (Aries, Cardinal) | Fast, forward-leaning, sharp movements |
| Stable (Taurus, Fixed) | Slow, planted, minimal unnecessary motion |
| Erratic (Gemini, Mutable) | Irregular timing, asymmetric, unpredictable |
| Fluid (Cancer, Water) | Smooth, flowing, organic curves |
| Mechanical (Dwarven) | Rhythmic, precise, industrial timing |
| Organic (Elven) | Irregular, breathing, growth-like |

When animating a persistent entity, the movement signature from the character sheet constrains:
- Animation speed (fast vs. slow default)
- Easing curves (snappy vs. smooth)
- Idle behaviour (still vs. fidgeting vs. swaying)
- Transition style (cut vs. blend vs. overshoot)

---

## Animation State Machine Template

Most game entities need these animation states:

```
IDLE ──▶ WALK ──▶ RUN
  │        │       │
  ├──▶ ATTACK ◀──┘
  │        │
  │        ▼
  ├──▶ HIT_REACT
  │        │
  │        ▼
  └──▶ DEATH
```

**Godot AnimationTree state machine setup:**
1. Create `AnimationTree` with `AnimationNodeStateMachine` root
2. Add states: Idle, Walk, Run, Attack, HitReact, Death
3. Configure transitions:
   - Idle → Walk: `speed > 0`
   - Walk → Run: `speed > walk_threshold`
   - Any → Attack: `attack_trigger` (auto-return to Idle)
   - Any → HitReact: `hit_trigger` (auto-return to Idle)
   - Any → Death: `health <= 0` (no return)
4. Set blend times per transition (from character sheet timing)

---

## Tool Reference

### Aseprite ($20, best pixel art animator)
- Frame-by-frame editing with onion skinning
- Sprite sheet export with JSON metadata
- Palette management and colour cycling
- Tag system for animation clips within one file

### Krita (Free)
- Animation workspace with timeline
- Onion skinning for frame-by-frame
- Less specialised than Aseprite but fully capable
- Export individual frames → pack with TexturePacker

### Blender (Free)
- Full 3D animation suite
- Action editor for animation clips
- NLA editor for animation layering
- glTF export with embedded animations
- Grease Pencil for 2D animation in 3D space

### AnimateDiff (Free, local, requires GPU)
- Stable Diffusion extension for video/animation generation
- Input: single image + motion prompt
- Output: short video clip (extractable as frames)
- Best with ComfyUI AnimateDiff node pack

### Mixamo (Free with Adobe account)
- 2000+ pre-made humanoid animations
- Auto-rigging for uploaded meshes
- FBX/glTF export
- Limitation: humanoid only; not for machines or abstract entities

---

## Post-Production Pipeline

```
1. RAW ANIMATION (frames, clips, or engine data)
   ↓
2. TIMING REVIEW
   - Play at target FPS
   - Verify pacing matches character's movement signature
   - Adjust frame durations if needed
   ↓
3. LOOP VALIDATION (for looping animations)
   - First frame ≈ last frame
   - No pop or hitch at loop point
   - Blend curve smooth across boundary
   ↓
4. PALETTE/STYLE CHECK
   - Frames match game's visual style
   - No off-model frames (character permanence)
   ↓
5. ENGINE INTEGRATION TEST
   - Import into Godot
   - Play in AnimationPlayer/AnimatedSprite2D
   - Verify transitions with AnimationTree
   ↓
6. PERFORMANCE CHECK
   - Sprite sheet memory: total pixels × 4 bytes ≤ budget
   - Particle count within frame budget
   - Skeletal animation bone count ≤ engine limit
   ↓
7. STYLE COMPLIANCE GATE
   ↓
8. ASSET CATALOG ENTRY
```
