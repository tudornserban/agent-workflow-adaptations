# Asset Production Workflow — Multi-Agent Game Development

> **Document type:** Workflow architecture for asset creation, generation, and retrieval  
> **Author:** Game Dev Workflow Architect  
> **Scope:** All visual, audio, animation, video, and GUI assets across game projects  
> **Companion to:** `GAME_DEV_CPP_WORKFLOW.md` (code production workflow)

---

## 0. Orientation

`GAME_DEV_CPP_WORKFLOW.md` defines the Art Direction Agent as a *reviewer* — it validates assets but does not produce them. This document extends the architecture to cover **asset production**: how assets are created, sourced, validated, and maintained across games.

The core tension: game assets span wildly different styles (noir hand-painted, SMAC military sci-fi, 90s grunge, etc.) but share structural needs (permanence, format compliance, cost management). This workflow provides **generic infrastructure** that each game specialises through its own style guide and agent configuration.

---

## 1. Architecture Overview

The creative side has its own coordination system — the **Creative Production Pipeline** —
running in parallel with (and feeding into) the code loop.

```
┌──────────────────────────────────────────────────────────────────┐
│  GAME DESIGN DEPARTMENT                                          │
│  Game Design Agent  ·  Lore Agent  ·  Feature Planner            │
│  Produces: Asset Requirement Briefs (ARBs)                       │
│  "What we need and why"                                          │
└──────────────────────┬───────────────────────────────────────────┘
                       │ ARBs ↓                        ↑ SCBs
┌──────────────────────▼─────────┐  ┌──────────────────┴───────────┐
│  CREATIVE PRODUCTION           │  │  ART DIRECTION DEPARTMENT    │
│  COORDINATOR                   │  │  Art Direction Agent          │
│                                │  │  UX/UI Design Agent           │
│  Merges ARBs + SCBs into      │  │                              │
│  Asset Class Production Plans  │  │  Produces: Style Constraint  │
│  (ACPPs)                       │  │  Briefs (SCBs)               │
│  Routes to production agents   │  │  "How it should look/sound"  │
│  Manages iteration loops       │  │                              │
└──────────────┬─────────────────┘  └──────────────────────────────┘
               │ ACPPs
┌──────────────▼─────────────────────────────────────────────────┐
│  ASSET PRODUCTION LAYER                                        │
│  Visual Agent  ·  Audio Agent  ·  Animation Agent              │
│  GUI Agent  ·  Cutscene Agent  ·  3D Agent                     │
│  (use acquisition methods from the Acquisition Skill)          │
└──────────────┬─────────────────────────────────────────────────┘
               │ Raw assets + ADRs (Asset Delivery Records)
┌──────────────▼─────────────────────────────────────────────────┐
│  VALIDATION LAYER                                              │
│  Style Compliance Gate  ·  Character Permanence Check          │
│  Art Direction Review  ·  Design Fit Review                    │
│  (iteration loop back to Production if fail)                   │
└──────────────┬─────────────────────────────────────────────────┘
               │ Approved assets
┌──────────────▼─────────────────────────────────────────────────┐
│  INTEGRATION LAYER                                             │
│  Asset Pipeline Agent  ·  Engine Import  ·  Asset Catalog      │
│  (from GAME_DEV_CPP_WORKFLOW.md §4.2)                          │
└────────────────────────────────────────────────────────────────┘
```

### The Inter-Department Data Format Layer

Communication between departments is regulated through three document types:

| Document | Direction | Purpose |
|----------|-----------|---------|
| **Asset Requirement Brief (ARB)** | Game Design → Coordinator | What assets we need and why |
| **Style Constraint Brief (SCB)** | Art Direction → Coordinator | How assets should look/sound |
| **Asset Delivery Record (ADR)** | Production → Validation | What was delivered and how |

Full schemas for these documents are defined in the `creative-asset-workflow` skill.

### Relationship to Code Loop

The creative workflow runs **in parallel** with or **ahead of** the code loop.
Asset production agents operate outside the MVP code loop. They produce prerequisites:

- `visual_assets_ready` — before rendering implementation
- `audio_assets_ready` — before audio integration
- `animation_assets_ready` — before animation system wiring
- `gui_assets_ready` — before UI implementation
- `cutscene_assets_ready` — before cutscene playback implementation

The Feature Planner declares which asset flags a feature needs. The code loop's Coordinator
checks these flags before allowing IMPLEMENTATION to proceed.

---

## 2. The Six Acquisition Methods

Every asset production agent can use any of these methods. The choice depends on cost budget, quality requirements, style complexity, and available infrastructure.

### Method 1: AI Generation via APIs (Cloud)

| Property | Detail |
|----------|--------|
| **What** | Generate assets using commercial AI APIs (DALL-E 3, Midjourney, Stability AI, Suno, ElevenLabs, Runway, etc.) |
| **Requires** | API keys, usage budget |
| **Cost** | $0.02–$5.00 per asset (varies by API and resolution) |
| **Quality** | High for generic styles; struggles with strict style guides without heavy prompting and iteration |
| **Best for** | Concept art exploration, placeholder generation, voice-over, music stems |
| **Weakness** | Style drift without careful prompt engineering; character permanence requires reference images and consistent seeds |

### Method 2: AI Generation via Local or Rented GPU

| Property | Detail |
|----------|--------|
| **What** | Run open-source models on local or rented GPU (Stable Diffusion XL, Flux, ComfyUI, Bark, MusicGen, etc.) |
| **Requires** | Local GPU (8GB+ VRAM) OR cloud GPU rental (RunPod, Vast.ai, Lambda — $0.20–$1.10/hr) |
| **Cost** | $0 marginal (local) or $0.50–$2.00 per batch session (rented). LoRA training: $0.50–$3.00 per run. |
| **Quality** | Comparable to APIs with fine-tuning; superior for style consistency via LoRA/DreamBooth |
| **Best for** | Bulk generation, style-locked production (trained LoRA), character permanence, iteration |
| **Weakness** | Setup complexity; rented GPU requires batch planning; LoRA training data curation is the real cost |

### Method 3: Manual AI Generation via Crafted Prompts

| Property | Detail |
|----------|--------|
| **What** | Agent generates detailed prompts; human uses them in online tools (Midjourney Discord, DALL-E web, Leonardo.ai, Suno web, etc.) |
| **Requires** | Human in the loop; free or subscription tier on the tool |
| **Cost** | $0 (free tiers) to $10–$30/month (subscriptions) |
| **Quality** | High — human selects best output from multiple generations |
| **Best for** | When API access is unavailable; when human curation is desired; small batch production |
| **Weakness** | Not automatable; throughput limited by human availability |

### Method 4: Engine and Tool Assets

| Property | Detail |
|----------|--------|
| **What** | Use and modify built-in assets from Godot Asset Library, Unreal Marketplace (free tier), Blender built-ins, GIMP/Krita brushes, etc. |
| **Requires** | Engine/tool installation |
| **Cost** | $0 |
| **Quality** | Variable — often generic; needs modification to match game style |
| **Best for** | Prototyping, placeholder assets, UI framework elements, particle effects |
| **Weakness** | Generic look; may not match art direction; modification skill needed |

### Method 5: Free Third-Party Assets

| Property | Detail |
|----------|--------|
| **What** | Source from OpenGameArt.org, Freesound.org, itch.io free assets, Kenney.nl, Mixamo, Poly Haven, CC0 music libraries |
| **Requires** | License verification (CC0, CC-BY, CC-BY-SA — check compatibility) |
| **Cost** | $0 |
| **Quality** | Highly variable — gems exist but require curation |
| **Best for** | SFX, ambient audio, basic UI elements, prototype sprites, 3D base meshes |
| **Weakness** | Style inconsistency; license compliance overhead; may need heavy modification |

### Method 6: Paid Third-Party Assets

| Property | Detail |
|----------|--------|
| **What** | Purchase from Unreal Marketplace, Unity Asset Store, Humble Bundle, ArtStation Marketplace, AudioJungle, Pond5, etc. |
| **Requires** | Budget; license review |
| **Cost** | $5–$500+ per asset pack |
| **Quality** | Generally high; often production-ready |
| **Best for** | Complex 3D models, professional music, comprehensive UI kits, animation packs |
| **Weakness** | Cost; may still need modification for style compliance; license restrictions on redistribution |

### Decision Matrix

```
                    Cost:$0    Cost:Low    Cost:Med    Quality:Low  Quality:Med  Quality:High
Method 1 (API)                   ●            ●                        ●            ●
Method 2 (Local)      ●                                               ●            ●
Method 3 (Prompts)    ●         ●                                     ●            ●
Method 4 (Engine)     ●                                  ●            ●
Method 5 (Free)       ●                                  ●            ●
Method 6 (Paid)                  ●            ●                        ●            ●
```

---

## 3. The Three Invariant Rules

Every asset, regardless of acquisition method, must satisfy these rules. Violation blocks the asset from entering the pipeline.

### Rule 1: Style Compliance

Every game maintains a **canonical style authority document** (e.g., `docs/art/ART_DIRECTION.md`, `docs/art/STYLE_GUIDE.md`, `docs/art/AUDIO_STYLE_GUIDE.md`). All produced assets must pass the **Style Compliance Gate** skill before integration.

**What this means per acquisition method:**

| Method | Style enforcement mechanism |
|--------|---------------------------|
| API generation | Style-locked prompt templates; negative prompts for anti-patterns; iterative regeneration |
| Local models | LoRA/DreamBooth fine-tuned to game style; ComfyUI workflows with style checkpoints |
| Manual prompts | Prompt templates include style constraints; human selects style-conforming outputs |
| Engine assets | Modification guide specifying required style transforms (palette swap, texture overlay, etc.) |
| Free assets | Modification pipeline: recolour → retexture → reshape to match style guide |
| Paid assets | Same modification pipeline; document original vs. modified in asset catalog |

**Validation checklist (from `style-compliance-gate` skill):**
- [ ] Palette matches game colour system
- [ ] Shape language follows game's grammar (angular/organic/geometric per faction)
- [ ] No anti-pattern violations (per game's anti-pattern list)
- [ ] Typography matches game's font system
- [ ] Mood/tone matches game's atmospheric direction
- [ ] Technical specs met (resolution, polygon count, file format, audio bitrate)

### Rule 2: Character Permanence

Characters, factions, locations, and other **persistent visual/audio identities** must be recognisable across:
- **Mediums:** sprite, portrait, animation, cutscene, voice, UI icon
- **Games in the same universe:** AscendantExpanse ↔ ZodiacWars (shared factions), RationalInsanity ↔ DynamicGO (shared world)

**The Dual-Level Character Sheet System:**

Character sheets exist at **two levels**: universe-level (for shared entities) and game-level
(for game-specific entities and adaptations). When an entity is shared, the universe sheet
defines core identity; the game sheet defines style adaptation. See the `character-permanence`
skill for full resolution rules.

Every persistent entity gets a **Character Sheet**:

```markdown
# Character Sheet: <Entity Name>

## Identity
- Entity ID: <unique across universe>
- Universe: <universe name>
- Games: [list of games this entity appears in]
- Type: character | faction | location | vehicle | creature

## Visual Identity (Canonical)
- Silhouette description: <prose>
- Colour palette: [hex codes]
- Distinguishing features: [list]
- Scale reference: <relative to other entities>
- Reference images: [paths to canonical renders]

## Visual Adaptation Rules
- Sprite (low-res): <what to preserve, what to simplify>
- Portrait (mid-res): <what to emphasize>
- Animation: <key poses, movement signature>
- Cutscene (high-res): <additional detail allowed>
- Icon/UI: <minimum recognisable features>

## Audio Identity (if applicable)
- Voice characteristics: <pitch, timbre, accent, speech patterns>
- Theme/motif: <musical phrase or sound signature>
- SFX signature: <characteristic sounds>

## Cross-Game Adaptation
- <Game A>: <specific adaptations for this game's style>
- <Game B>: <specific adaptations for this game's style>

## Generation Reference
- Prompt anchor: <core prompt fragment that produces this character>
- Negative prompt: <what to exclude>
- LoRA/checkpoint: <if fine-tuned model exists>
- Seed: <if deterministic generation is used>
```

**Permanence enforcement per acquisition method:**

| Method | Permanence mechanism |
|--------|---------------------|
| API generation | img2img with reference; consistent prompt anchor; seed pinning where supported |
| Local models | LoRA trained on character; IP-Adapter with reference image; consistent seed + prompt |
| Manual prompts | Reference image attachment; detailed prompt anchor in character sheet |
| Engine/free/paid assets | Modification guide: recolour to match palette, reshape to match silhouette |

### Rule 3: Cost Awareness (Class Level)

Cost planning and justification happens at the **asset class level**, not per individual asset.
The Creative Production Coordinator analyses cost during the ACPP (Asset Class Production Plan)
phase and documents alternatives for the entire class.

**Cost Tier System:**

| Tier | Budget | Suitable methods | Quality sacrifice |
|------|--------|-----------------|-------------------|
| **Tier 0 — Zero Cost** | $0 | Methods 2 (local GPU), 3 (free tiers), 4, 5 | Setup time; generic starting points; human curation effort |
| **Tier 1 — Subscription** | $10–$50/month | Methods 1 (free tiers), 3 (subscriptions), 6 (budget packs) | Limited generation counts; lower resolution; smaller asset libraries |
| **Tier 2 — Per-Asset** | $0.02–$5 per asset | Methods 1 (API calls), 6 (individual purchases) | Full quality; cost scales with volume |
| **Tier 3 — Production** | $50–$500+ per asset batch | Methods 1 (high-res, video), 6 (premium packs), custom commissions | No sacrifice — full professional quality |

**Note on Method 2 (local/rented AI):** Requires GPU access — either local hardware (8GB+ VRAM)
or rented cloud GPU (RunPod, Vast.ai, Lambda at $0.20–$1.10/hr). Cloud GPU makes Method 2
accessible without hardware ownership. LoRA training on rented hardware costs $0.50–$3.00 per
run; the real investment is training data curation. Pre-made LoRAs from Civitai/HuggingFace
can reduce or eliminate training cost.

**Class-Level Cost Analysis:**

Every ACPP includes a tier comparison showing what each tier costs and sacrifices for
the entire asset class. The zero-cost alternative is always documented. Individual asset
costs are tracked in the ADR (Asset Delivery Record) after production, but the spending
decision is made at the class level. See `asset-cost-optimization` and `creative-asset-workflow`
skills for full formats.

---

## 4. Asset Categories and Production Agents

### 4.1 Visual Assets (2D)

**Scope:** Sprites, portraits, concept art, faction emblems, background art, texture art, icons

**Generic Agent:** `visual-asset-agent.md`  
**Skill:** `visual-asset-production/SKILL.md`

**Acquisition method suitability:**
- Concept art → API (Method 1) or Prompts (Method 3) for exploration; Local (Method 2) for production
- Sprites → Local (Method 2) with LoRA for style lock; Engine (Method 4) for prototypes
- Portraits → API (Method 1) for quality; Character Sheet + img2img for permanence
- Icons → Engine (Method 4) or Free (Method 5); modify to match style
- Textures → Local (Method 2) for tiling; Free (Method 5) for base; Paid (Method 6) for production

**Tool ecosystem:**
- Generation: Stable Diffusion XL, Flux, DALL-E 3, Midjourney
- Editing: GIMP, Krita, Photopea (browser-based)
- Pipeline: TexturePacker (sprite sheets), ImageMagick (batch processing)
- Godot: Sprite2D, AtlasTexture, AnimatedSprite2D resource format

### 4.2 3D Assets

**Scope:** Models, meshes, materials, textures, environments, props

**Generic Agent:** `3d-asset-agent.md`  
**Skill:** `3d-asset-production/SKILL.md`

**Acquisition method suitability:**
- Base meshes → Free (Method 5) from Poly Haven, Sketchfab CC0; Paid (Method 6) for complex models
- Characters → Local (Method 2) with Meshy/InstantMesh/TripoSR; Paid (Method 6) for production
- Environments → Engine (Method 4) for Godot/Unreal primitives; Paid (Method 6) for detail
- Materials/textures → Local (Method 2) with Stable Diffusion tiling; Free (Method 5) from Poly Haven
- LOD/optimization → Engine tools (Godot's LOD, Blender decimation)

**Tool ecosystem:**
- Generation: Meshy, InstantMesh, TripoSR, Point-E (open source)
- Modelling: Blender (free), Godot CSG
- Texturing: Material Maker (Godot), Stable Diffusion (texture generation)
- Pipeline: glTF 2.0 (Godot native), FBX (Unreal), Blender batch export

### 4.3 Animation

**Scope:** Sprite sheet animation, skeletal animation, particle effects, state machine animations

**Generic Agent:** `animation-asset-agent.md`  
**Skill:** `animation-production/SKILL.md`

**Acquisition method suitability:**
- Sprite sheet animation → Local (Method 2) with AnimateDiff; Manual frame-by-frame with Krita/Aseprite
- Skeletal animation → Free (Method 5) from Mixamo; Engine (Method 4) from Godot AnimationPlayer
- Procedural animation → Code-driven (handled by Coding Agent, not asset agent)
- Particle effects → Engine (Method 4) from Godot GPUParticles; tweaked per style guide
- Engine procedural / viewport capture → Code generation in **target engine** (e.g. Godot `tools/visual_asset_export/` — **DynamicGO**); legacy HTML/Canvas only for archived prototypes, not shipping export

**Tool ecosystem:**
- 2D: Aseprite (paid, excellent), Krita (free), Piskel (free browser)
- 3D: Blender (free), Mixamo (free with Adobe account)
- Engine: Godot AnimationPlayer, AnimationTree, GPUParticles2D/3D
- AI: AnimateDiff, Runway Gen-3 (API), Kling (video-to-animation)

### 4.4 Audio — Sound Effects and Music

**Scope:** SFX, ambient audio, music tracks, dynamic music stems, voice lines

**Generic Agent:** `audio-asset-agent.md`  
**Skill:** `audio-asset-production/SKILL.md`

**Acquisition method suitability:**
- SFX → Free (Method 5) from Freesound.org; Local (Method 2) with Bark/AudioCraft; record + process
- Ambient → Free (Method 5) from Freesound.org; API (Method 1) with ElevenLabs SFX; layered composition
- Music → API (Method 1) with Suno/Udio; Local (Method 2) with MusicGen; Prompts (Method 3) for Suno web
- Dynamic stems → Manual composition with LMMS/Ardour (free); API for base; manual for layers
- Voice → API (Method 1) with ElevenLabs/Bark; Local (Method 2) with Coqui TTS; human voice actor (Tier 3)

**Tool ecosystem:**
- Generation: Suno, Udio, MusicGen, AudioCraft, Bark, ElevenLabs
- Editing: Audacity (free), LMMS (free DAW), Ardour (free DAW)
- Pipeline: FFmpeg (format conversion), SoX (batch processing)
- Engine: Godot AudioStreamPlayer, AudioBus, FMOD (paid middleware)
- Formats: OGG Vorbis (Godot native), WAV (source), MP3 (fallback)

### 4.5 GUI / UI Assets

**Scope:** HUD elements, menu components, buttons, panels, fonts, theme resources

**Generic Agent:** `gui-asset-agent.md`  
**Skill:** `gui-asset-production/SKILL.md`

**Acquisition method suitability:**
- UI framework → Engine (Method 4) from Godot Theme system; Free (Method 5) UI kits
- Custom components → API/Local (Methods 1/2) for background art; hand-craft layout
- Fonts → Free (Method 5) from Google Fonts, FontSquirrel, DaFont (check licenses)
- Icons → Free (Method 5) from game-icons.net, Noun Project; API (Method 1) for custom
- Animated UI → Engine (Method 4) with Godot Tween/AnimationPlayer

**Tool ecosystem:**
- Design: Figma (free tier), Penpot (free, open source)
- Fonts: FontForge (free), Google Fonts API
- Icons: game-icons.net (CC-BY-3.0), SVG editing with Inkscape (free)
- Engine: Godot Theme, StyleBox, Control nodes, NinePatchRect

### 4.6 Cutscenes and Video

**Scope:** In-engine cutscenes, pre-rendered cinematics, story sequences, trailers

**Generic Agent:** `cutscene-asset-agent.md`  
**Skill:** `cutscene-production/SKILL.md`

**Acquisition method suitability:**
- In-engine cutscenes → Engine (Method 4) with Godot AnimationPlayer + Camera scripting; no external assets
- Pre-rendered video → API (Method 1) with Runway Gen-3/Kling; Local (Method 2) with CogVideoX
- Story sequences → Slide-show style with 2D art (use visual asset pipeline) + text overlay
- Trailers → Composite from gameplay capture + pre-rendered shots; edit with Kdenlive (free)

**Tool ecosystem:**
- Generation: Runway Gen-3 Alpha, Kling, CogVideoX (open source), Pika
- Editing: Kdenlive (free), DaVinci Resolve (free tier)
- In-engine: Godot AnimationPlayer, cutscene node trees
- Pipeline: FFmpeg (encoding), WebM/VP9 (Godot native video format)

---

## 5. Shared Universe Protocol

When games share a universe, assets must maintain coherence across titles. The shared universe protocol defines how.

### 5.1 Universe Registry

Each universe maintains a registry at `docs/universe/<universe_id>/`:

```
docs/universe/<universe_id>/
  UNIVERSE_BIBLE.md          — Canon lore, factions, characters
  SHARED_STYLE_GUIDE.md      — Shared visual constraints
  SHARED_AUDIO_GUIDE.md      — Shared audio identity
  character-sheets/          — Canonical character sheets (entity-level)
  faction-sheets/            — Canonical faction identities
  asset-crossref/            — Cross-game asset reference map
```

### 5.2 Known Universes

| Universe | Games | Shared elements |
|----------|-------|----------------|
| Zodiac Military | AscendantExpanse, ZodiacWars | 12 zodiac factions, unit shapes, element colour palette, military-sim register |
| Grunge Fantasy | RationalInsanity, DynamicGO | Fairy/Dwarf factions, 90s grunge aesthetic, lo-fi analog warmth, Sap/Iron duality |
| (Standalone) | SwordDistrict | Unique noir/hand-painted style; no shared universe (yet) |

### 5.3 Canonical Authority Chain (Dual-Level)

```
Universe Bible (shared)
  └─▶ Universe Character Sheet (core identity — silhouette, colour, features)
       └─▶ Game Style Guide (per-game specialisation)
            └─▶ Game Character Sheet (game-specific adaptation — style translation)
                 └─▶ Asset Instance (specific render/audio clip)
```

**Resolution rules:**
- **Core identity** (silhouette, colour signature, distinguishing features) → universe sheet wins
- **Surface treatment** (texture, rendering style, level of detail) → game sheet wins
- **New medium** not covered by universe sheet → game sheet creates, proposes upstream

When AE and ZW both need an Aries faction portrait:
1. **Universe Character Sheet** for Aries defines canonical identity (circle chassis, orange #FF6B35, gold accent, forward-swept fins)
2. **AE Game Sheet** adds AE adaptations (pilot portraits, vehicle schematics, module accents)
3. **ZW Game Sheet** adds ZW adaptations (unit sprites only, no faces, simpler animation set)
4. The production agent reads both sheets + the game's style guide, produces compliant output

---

## 6. Skills Map

| Skill | Path | Used by |
|-------|------|---------|
| `creative-asset-workflow` | `skills/creative-asset-workflow/SKILL.md` | **Creative Production Coordinator** (primary) |
| `asset-acquisition-methods` | `skills/asset-acquisition-methods/SKILL.md` | All asset production agents + coordinator |
| `character-permanence` | `skills/character-permanence/SKILL.md` | All asset production agents |
| `style-compliance-gate` | `skills/style-compliance-gate/SKILL.md` | All asset production agents + review agents |
| `asset-cost-optimization` | `skills/asset-cost-optimization/SKILL.md` | Coordinator (class-level planning) |
| `visual-asset-production` | `skills/visual-asset-production/SKILL.md` | Visual Asset Agent |
| `3d-asset-production` | `skills/3d-asset-production/SKILL.md` | 3D Asset Agent |
| `animation-production` | `skills/animation-production/SKILL.md` | Animation Asset Agent |
| `audio-asset-production` | `skills/audio-asset-production/SKILL.md` | Audio Asset Agent |
| `gui-asset-production` | `skills/gui-asset-production/SKILL.md` | GUI Asset Agent |
| `cutscene-production` | `skills/cutscene-production/SKILL.md` | Cutscene Agent |

---

## 7. Agent Templates

Generic agent templates live in `AgentWorkflowAdaptations/agents/`. Games copy these to `.cursor/agents/` and specialise by:
1. Setting the game's style guide as the primary reference document
2. Adding game-specific constraints and anti-patterns
3. Adjusting acquisition method preferences per budget
4. Adding character sheet references for persistent entities

### Coordination Agent
| Template agent | File | Role |
|----------------|------|------|
| Creative Production Coordinator | `creative-production-coordinator.md` | Orchestrates the creative workflow: merges ARBs + SCBs, plans at class level, routes to production agents, manages iteration |

### Production Agents
| Template agent | File | Produces |
|----------------|------|----------|
| Visual Asset Agent | `visual-asset-agent.md` | Sprites, portraits, concept art, textures, icons |
| 3D Asset Agent | `3d-asset-agent.md` | Models, meshes, materials, environments |
| Animation Asset Agent | `animation-asset-agent.md` | Sprite sheets, skeletal animation, particles |
| Audio Asset Agent | `audio-asset-agent.md` | SFX, ambient, music, voice |
| GUI Asset Agent | `gui-asset-agent.md` | UI components, HUD, menus, fonts |
| Cutscene Agent | `cutscene-asset-agent.md` | Cinematics, story sequences, trailers |

---

## 8. Integration with GAME_DEV_CPP_WORKFLOW.md

### 8.1 What Changes in the Code Workflow

The original workflow defines:
- Art Direction Agent → reviews assets, does not produce them
- Asset Pipeline Agent → ingests raw assets into engine format

This document **extends** the architecture by adding a production layer between art direction (which defines the style) and asset pipeline (which converts to engine format):

```
Art Direction Agent (defines style) ──────▶ STYLE GUIDE
                                                │
Asset Production Agents (this document) ◀───────┘
  │
  ▼ Raw assets (PNG, WAV, FBX, etc.)
Asset Pipeline Agent (ingests into engine) ◀────┘
```

### 8.2 New Pre-Loop Gates

Add to the coordinator's pre-loop checks:
- `visual_assets_ready` — for features that require new visual assets
- `audio_assets_ready` — for features that require new audio assets
- `animation_assets_ready` — for features that require new animations
- `gui_assets_ready` — for features that require new UI assets
- `cutscene_assets_ready` — for features that require cutscene content

These gates are optional — not every feature needs new assets. The Feature Planner's spec should declare which asset gates apply.

### 8.3 Agent Roster Update

Add to `GAME_DEV_CPP_WORKFLOW.md` Section 1.2 Correspondence Table:

| New agent | Layer | Role |
|-----------|-------|------|
| Creative Production Coordinator | Creative/Coordination | Orchestrates ARB→SCB→ACPP→Production→Validation |
| Visual Asset Agent | Creative/Production | 2D visual assets |
| 3D Asset Agent | Creative/Production | 3D models and materials |
| Animation Asset Agent | Creative/Production | Animations |
| Audio Asset Agent | Creative/Production | Sound and music |
| GUI Asset Agent | Creative/Production | UI assets |
| Cutscene Agent | Creative/Production | Video and cutscene content |

---

## 9. Cost-Aware Production Strategy

### 9.1 Recommended Progression

For most indie game projects, this progression minimises waste:

```
Phase 1: Prototype (Tier 0)
  → Engine assets + free assets + AI prompts (manual)
  → Establishes gameplay; no money spent on art

Phase 2: Visual Identity Lock (Tier 0–1)
  → AI generation (local or free-tier API) to explore styles
  → Human selects direction; style guide written
  → Character sheets created for persistent entities

Phase 3: Asset Production (Tier 1–2)
  → Local AI generation with fine-tuned LoRA for style-locked output
  → API generation for complex pieces (cutscenes, voice)
  → Free assets for SFX and ambient audio
  → Modification pipeline for all sourced assets

Phase 4: Polish (Tier 2–3)
  → Professional audio (paid or commissioned)
  → High-res renders for marketing
  → Cutscene production
  → Paid asset packs for remaining gaps
```

### 9.2 Zero-Cost Fallback for Every Category

| Category | No GPU at all | Local or rented GPU | What you sacrifice at Tier 0 |
|----------|--------------|--------------------|-----------------------------|
| 2D sprites | Krita hand-drawn or free assets + modify | SD + LoRA (local: $0; rented: ~$1/batch) | Time (manual); training data prep (SD) |
| 3D models | Blender + Poly Haven base meshes | Same + TripoSR for blockout | Modelling time |
| Animation | Godot AnimationPlayer + code-driven | Same + AnimateDiff for sprite sheets | Smoothness without AI assist |
| SFX | Freesound.org (CC0) + Audacity | Same + AudioCraft for custom | Curation time; style fit |
| Music | LMMS composition or free libraries | MusicGen local/rented | Composition skill; quality varies |
| Voice | Text-only (skip voice) | Bark/Coqui TTS local/rented | No voice (no GPU); robotic (with GPU) |
| UI | Godot Theme + game-icons.net | Same | Generic look; customisation time |
| Cutscenes | Stylised 2D patterns (A–G) | Same | All near-Tier-0; more distinctive than video |

---

## 10. Anti-Patterns

### ❌ Bypassing the inter-department communication protocol
Production agents do not talk directly to Game Design or Art Direction. All communication routes through the Creative Production Coordinator via ARBs, SCBs, and feedback documents. Ad-hoc requests create untracked work.

### ❌ Per-asset cost decisions instead of class-level planning
Cost analysis and method selection happen in the ACPP, for the entire asset class. Do not make per-asset acquisition decisions without a class-level plan.

### ❌ Generating assets without reading the style guide first
Every generation prompt or modification step must reference the game's style guide and the SCB. "Make it look cool" is not a valid art direction.

### ❌ Using AI-generated assets without the permanence check
If the asset depicts a persistent entity, the character sheet must be consulted. Generating a "new" version of an existing character without reference is a permanence violation.

### ❌ Mixing acquisition methods within a class without documenting why
Each asset class should use a consistent method. If a specific asset within the class needs a different method, document the exception in the ADR.

### ❌ Skipping the LoRA cost estimate
When the ACPP plans to use LoRA (training or pre-made), include the full cost estimate: training data curation effort, compute cost (local or rented), pre-made LoRA search results, and break-even analysis vs. API generation. "We'll train a LoRA" without costing it is not a plan.

### ❌ Skipping the pilot phase for new asset classes
The ACPP defines a pilot set (1–3 assets) that must be approved before batch production. Producing a full batch without pilot validation risks wasting effort on the wrong approach.

### ❌ Fine-tuning LoRAs on copyrighted material without license
All training data for local model fine-tuning must be original, CC0, or properly licensed. Document the training data source.

### ❌ Ignoring cross-game permanence in shared universes
When two games share a universe, producing an asset for one game that contradicts the universe-level character sheet is a permanence violation, even if it matches the game-level style guide.

### ❌ Defaulting to pre-rendered video for 2D/2.5D cutscenes
The stylised 2D patterns (narrated slideshow, illustrated storybook, narrator vignette, comic panels, puppet theater, parallax revelation, text + vignette) are almost always more distinctive AND cheaper than pre-rendered video. Use them.

---

## 11. Open Questions

1. **Asset version control:** Large binary assets (PSD, FBX, WAV source) don't work well in Git. Git LFS or Perforce for binary asset repos? Per-game decision or universal?
2. **LoRA training pipeline:** Should there be a generic "train a game style LoRA" skill, or is this too hardware-specific?
3. **Real-time AI generation:** Some games may want procedural AI-generated content at runtime (e.g., procedural textures, NPC dialogue). This is a different architectural pattern from pre-production asset generation.
4. **Asset marketplace:** Should games in the same universe share a common asset library (e.g., shared faction sprites)?
5. **Accessibility:** Audio descriptions, colour-blind palettes, high-contrast modes — these affect asset production constraints. When to add?
