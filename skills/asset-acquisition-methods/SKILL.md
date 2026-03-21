---
name: asset-acquisition-methods
description: Decision framework for choosing how to create, generate, or source game assets. Covers 6 methods from AI APIs to paid marketplaces, with cost/quality/permanence trade-offs. Use when any asset production agent needs to decide HOW to produce an asset.
---

# Asset Acquisition Methods

This skill provides the decision framework and operational procedures for all six asset acquisition methods. Every asset production agent must use this skill to select and execute the appropriate method.

## Method Selection Algorithm

Method selection happens at the **asset class level** during the ACPP phase (see
`creative-asset-workflow` skill). The Creative Production Coordinator runs this decision
tree for each asset class, not per individual asset.

```
1. Does a Character Sheet exist for entities in this class?
   YES → permanence constraints active (see character-permanence skill)
   NO  → skip permanence; proceed to style compliance only

2. What is the cost tier allocated for this class? (from the ARB)
   Tier 0 ($0)    → Methods 2 (local GPU or rented), 3 (free tier), 4, 5 only
   Tier 1 (sub)   → Methods 1 (free tier), 2, 3, 4, 5, 6 (budget)
   Tier 2 (per)   → All methods
   Tier 3 (prod)  → All methods; prefer highest quality

3. Is automation required (bulk production, CI pipeline)?
   YES → Methods 1, 2 only (API/local programmatic)
   NO  → All methods available

4. Is a game-style LoRA/checkpoint available?
   YES → Method 2 strongly preferred for style consistency
   NO  → Is a suitable pre-made LoRA available? (Civitai, HuggingFace)
         YES → Evaluate and test; may need fine-tuning
         NO  → LoRA training is a planned investment (see LoRA Strategy below)

5. GPU access assessment:
   Local GPU (8GB+ VRAM)  → Method 2 at near-zero marginal cost
   No local GPU            → Rent GPU for generation runs (RunPod, Vast.ai, Lambda)
                             Typical cost: $0.20–$0.80/hr; plan batch runs to minimise idle
   Neither viable          → Methods 1, 3, 4, 5 only

6. Select method for the class. Document in the ACPP: method, cost tier, class-level
   alternative, and what the alternative sacrifices.
```

**GPU access is not binary.** Cloud GPU rental (RunPod, Vast.ai, Lambda Labs) makes Method 2
accessible without hardware ownership. A typical generation session costs $0.50–$2.00 for a
batch of 50+ images. LoRA training costs $0.50–$3.00 per training run on rented hardware.
Factor these into the ACPP cost estimate rather than treating Method 2 as hardware-gated.

---

## Method 1: AI Generation via Cloud APIs

### When to Use
- Concept exploration before style lock
- High-quality one-off assets (cover art, trailer frames)
- Voice generation (ElevenLabs)
- Music generation (Suno, Udio)
- Video generation (Runway, Kling)
- When local GPU is insufficient

### API Reference

#### Visual
| API | Best for | Cost | Quality | Permanence support |
|-----|----------|------|---------|-------------------|
| DALL-E 3 (OpenAI) | Concept art, illustrations | ~$0.04/image (1024×1024) | High | Limited — no seed control, use img2img for consistency |
| Midjourney API | Stylised art, concept exploration | $10–$60/month sub | Very high | `--sref` style reference; `--cref` character reference |
| Stability AI (SDXL API) | Sprites, textures, bulk | ~$0.002–$0.02/image | High | Seed + prompt anchor; img2img for permanence |
| Leonardo.ai API | Game art, concept art | Subscription tiers | High | Consistent character via Alchemy + reference |
| Flux Pro (BFL) | Photorealistic, text in images | ~$0.05/image | Very high | Seed + prompt; img2img via API |

#### Audio
| API | Best for | Cost | Quality |
|-----|----------|------|---------|
| Suno v4 API | Music tracks, stems | $0.01–$0.05/generation | High — stylistic range |
| ElevenLabs | Voice lines, narration | $0.18/1K chars (basic) | Very high — voice cloning available |
| Stability Audio | SFX, ambient | $0.01–$0.03/clip | Good for SFX |

#### Video
| API | Best for | Cost | Quality |
|-----|----------|------|---------|
| Runway Gen-3 Alpha | Short cinematics, transitions | $0.05–$0.50/second | High |
| Kling API | Character animation, motion | Variable | High |
| Luma Dream Machine | Environment shots | Variable | Good |

### Operational Procedure (Method 1)

1. **Read** the game's style guide and (if applicable) the character sheet
2. **Compose** the prompt using the style-locked prompt template (see below)
3. **Generate** via API call
4. **Validate** against style compliance gate
5. **Iterate** if validation fails (adjust prompt, use img2img refinement)
6. **Record** in asset catalog: API used, prompt, cost, generation params

### Style-Locked Prompt Template

```
[STYLE CONTEXT] {game_style_description from style guide}
[SUBJECT] {what to generate}
[CHARACTER REF] {from character sheet, if applicable}
[TECHNICAL] {resolution, format, aspect ratio}
[NEGATIVE] {from game's anti-pattern list}
```

Example for ZodiacWars:
```
[STYLE] Military sci-fi tactical asset. SMAC-inspired. Dark background,
high contrast. No faces, no humanoid features. Machine/drone only.
Zodiac glyph engraved on chassis, not glowing.
[SUBJECT] Aries faction unit — forward-swept angular circle chassis,
burnished orange (#FF6B35), gold accent (#FFD700), multiple leading-edge fins.
[TECHNICAL] 512x512, transparent background, game sprite style
[NEGATIVE] fantasy, magic, glowing runes, cartoon, faces, eyes,
humanoid, bright background, flat colours
```

---

## Method 2: AI Generation via Local or Rented GPU

### When to Use
- Bulk production after style lock (trained LoRA available)
- Style consistency via LoRA is critical (character permanence, faction identity)
- Iteration without per-generation cost anxiety
- Privacy-sensitive content
- Texture generation (tiling textures)

### GPU Access Options

| Option | Cost | Latency | Best for |
|--------|------|---------|---------|
| Local GPU (own hardware) | $0 marginal | Instant | Daily iteration, experimentation |
| Cloud GPU rental (RunPod, Vast.ai, Lambda) | $0.20–$1.10/hr | Minutes to spin up | Batch generation, LoRA training, no local hardware |
| Google Colab Pro | $10/month flat | Seconds | Light usage, training, prototyping |

**Cloud GPU is the recommended path when no local GPU exists.** Plan batch generation
sessions (50–200 images per session) to amortise spin-up time. A typical 1-hour session
on RunPod A100 costs ~$0.70 and can generate hundreds of images or train a LoRA.

### Tool Stack

#### Visual
| Tool | Purpose | GPU requirement |
|------|---------|----------------|
| Stable Diffusion XL + ComfyUI | Primary generation pipeline | 8GB VRAM min, 12GB+ recommended |
| Flux (dev/schnell) | High quality, text rendering | 12GB+ VRAM |
| LoRA training (kohya_ss / ai-toolkit) | Style-lock and character-lock training | 12GB+ VRAM (local or rented) |
| IP-Adapter | Character permanence via reference image | Same as base model |
| Pre-made LoRAs (Civitai, HuggingFace) | Approximating game style without training | Same as base model |

#### Audio
| Tool | Purpose | Requirements |
|------|---------|-------------|
| MusicGen (Meta) | Music generation | 8GB+ VRAM |
| AudioCraft | SFX and music | 8GB+ VRAM |
| Bark (Suno open source) | Voice / TTS | 4GB+ VRAM |
| Coqui TTS | Voice synthesis | CPU or GPU |

#### Video
| Tool | Purpose | Requirements |
|------|---------|-------------|
| CogVideoX | Short video clips | 24GB+ VRAM |
| AnimateDiff | Image-to-animation | 12GB+ VRAM |
| Deforum (SD) | Camera motion + style | 8GB+ VRAM |

### ComfyUI Workflow Pattern

For production pipelines, create a saved ComfyUI workflow per asset type:

```
workflows/
  <game>/
    sprite-generation.json      — Unit sprites with LoRA
    portrait-generation.json    — Character/faction portraits
    texture-tiling.json         — Tileable textures
    icon-generation.json        — UI icons batch
```

Each workflow should include:
- LoRA loader node (game-style LoRA)
- IP-Adapter node (for character permanence, loads reference from character sheet)
- Resolution/aspect ratio locked to game's spec
- Negative prompt embedded from game's anti-pattern list
- Batch output node with naming convention

### LoRA Strategy

LoRA is the strongest tool for style consistency and character permanence. The compute cost
is low ($0.50–$3.00 per training run on rented GPU). The real investment is **training data
curation** — collecting, cleaning, and captioning the reference images that define the style.

#### Option A: Pre-Made LoRAs (cheapest, fastest)

Before training from scratch, search for existing LoRAs that approximate the game's style:

| Source | What to look for | Cost |
|--------|-----------------|------|
| Civitai.com | Style LoRAs (art movements, game aesthetics, texture styles) | Free (most) |
| HuggingFace | SDXL/Flux LoRAs in model repos | Free |
| LoRA communities | Reddit r/StableDiffusion, Discord communities | Free |

**Evaluation protocol:**
1. Download candidate LoRA
2. Generate 10 test images with game-relevant prompts
3. Run style compliance gate against game's style guide
4. Score: does it get us 60%+ of the way to our style?
5. If yes → use as-is or fine-tune further (much cheaper than training from scratch)
6. If no → proceed to Option B or C

**Pre-made LoRAs for character permanence:**
- Search for character-type LoRAs (e.g., "mech design", "faction emblem", "sci-fi HUD")
- These won't match your specific characters, but can establish a visual register
- Combine with IP-Adapter for character-specific permanence

#### Option B: Custom LoRA Training (style lock)

Train a game-specific LoRA when the visual style is locked and pre-made LoRAs are insufficient.

**Training data — this is the real cost:**

| Training data source | Effort | Cost | Quality |
|---------------------|--------|------|---------|
| Existing approved game assets | Low — already created | $0 | Best — directly represents the style |
| AI-generated + human-curated set | Medium — generate, curate, caption | $0–$5 (API generation) | Good — iterative refinement |
| Hand-drawn reference set | High — artist time | $0 (if in-house) to $50+ | Excellent — fully controlled |
| Modified free/paid asset set | Medium — source, modify, caption | $0–$30 | Good — real-world base |

**Training data requirements:**
- **Minimum:** 15 images for a style LoRA; 5–10 images for a character LoRA
- **Recommended:** 30–50 images for a robust style LoRA
- **Captioning:** every image needs a descriptive caption with consistent style tags
- **Diversity:** vary the content while keeping the style constant (different subjects, same aesthetic)
- **License compliance:** all training data must be original, CC0, or properly licensed

**Compute cost (rented GPU):**

| Platform | GPU | Cost/hr | Typical training time | Total cost |
|----------|-----|---------|-----------------------|-----------|
| RunPod | A100 40GB | $0.69/hr | 30–60 min | $0.35–$0.70 |
| Vast.ai | A100/A6000 | $0.30–$0.80/hr | 30–60 min | $0.15–$0.80 |
| Lambda Labs | A100 | $1.10/hr | 30–60 min | $0.55–$1.10 |
| Google Colab Pro | T4/A100 | $10/month | 60–90 min | ~$0.50 amortised |

**Training procedure:**
1. Prepare training data (15–50 captioned images)
2. Spin up rented GPU instance with kohya_ss or ai-toolkit pre-installed
3. Upload training data
4. Configure training:
   - Base model: SDXL or Flux-dev
   - Steps: 1500–3000
   - Learning rate: 1e-4
   - Rank: 32–64 (higher rank = more style capacity, more VRAM)
   - Resolution: match game's target asset resolution
5. Train (30–60 minutes)
6. Download LoRA file (`.safetensors`, typically 50–200MB)
7. Validate: generate 20 test images; run style compliance gate
8. If validation fails: adjust training data or parameters; re-train ($0.50–$1 per retry)
9. Store at `models/lora/<game>-style-v<N>.safetensors`
10. Document: training data sources, license compliance, parameters, validation results

#### Option C: Character-Specific LoRA

For persistent entities that need strong permanence across many assets:

1. Collect 5–15 approved depictions of the character/entity
2. Caption with character-specific tags (e.g., "aries_unit, orange chassis, forward-swept fins, zodiac glyph")
3. Train a dedicated LoRA for this entity (same compute cost as style LoRA)
4. Use in combination with the game's style LoRA for double consistency
5. Update the character sheet's generation reference with the LoRA name and weight

**Character LoRA + Style LoRA stacking:**
In ComfyUI or A1111, load both LoRAs simultaneously:
- Style LoRA at weight 0.7–1.0 (overall aesthetic)
- Character LoRA at weight 0.5–0.8 (entity-specific features)
- This gives style-consistent character-permanent output

#### LoRA Cost Estimation Template (for ACPP)

Include this in the ACPP when LoRA training is part of the plan:

```markdown
## LoRA Investment: <game> style LoRA

### Training data
- Source: <existing assets / AI-generated / hand-drawn / modified free>
- Image count: <N>
- Curation effort: <hours estimate>
- Curation cost: $<X> (artist time or generation cost)

### Compute
- Platform: <RunPod / Vast.ai / Lambda / local>
- Estimated training runs: <N> (including validation retries)
- Cost per run: $<X>
- Total compute cost: $<X>

### Pre-made LoRA search
- Searched: <Civitai, HuggingFace, etc.>
- Best candidate: <name or "none suitable">
- Gap assessment: <what's missing vs. our style>

### Total LoRA investment: $<X>
### Amortised across <N> assets in this class: $<X> per asset
### Break-even vs. API generation: <N> assets
  (LoRA investment / per-asset API cost = break-even point)
```

---

## Method 3: Manual AI Generation via Crafted Prompts

### When to Use
- No API access or budget for API
- Human curation desired (pick best of N)
- Complex assets that benefit from human judgment
- When the online tool has better UI than API (Midjourney Discord, Leonardo web)

### Operational Procedure

1. **Agent writes** a detailed prompt document at `docs/art/prompts/<asset_id>-prompt.md`:
   ```markdown
   # Prompt for: <asset description>
   
   ## Target tool: Midjourney / DALL-E / Leonardo / Suno / etc.
   
   ## Prompt
   <full prompt text, ready to paste>
   
   ## Negative prompt (if supported)
   <negative prompt text>
   
   ## Parameters
   - Aspect ratio: X:Y
   - Style reference: <path to reference image>
   - Character reference: <path to character sheet reference>
   
   ## Iteration guidance
   - If output is too [X], adjust [Y]
   - Key features to verify: [list]
   
   ## Style compliance checklist
   - [ ] Palette matches
   - [ ] Shape language correct
   - [ ] No anti-pattern violations
   ```

2. **Human executes** the prompt in the online tool
3. **Human selects** best output(s)
4. **Agent validates** selected output against style compliance gate
5. **Record** in asset catalog with `method: prompt`, tool used, and prompt document reference

### Prompt Libraries per Tool

Maintain tool-specific prompt guidance:

**Midjourney:**
- Use `--ar` for aspect ratio
- Use `--sref <url>` for style reference (game's style guide reference images)
- Use `--cref <url>` for character reference (from character sheet)
- Use `--no` for negative elements
- Use `--stylize 50-100` for controlled stylisation (lower = more prompt-faithful)

**DALL-E (ChatGPT):**
- Be explicit about what NOT to include
- Reference art movements/styles by name
- Specify "game asset" or "sprite" for format awareness

**Suno (music):**
- Specify genre, tempo BPM, mood, instruments
- Use `[Verse]`, `[Chorus]`, `[Bridge]` structure tags
- Reference game's audio style guide for genre constraints

---

## Method 4: Engine and Tool Assets

### When to Use
- Prototyping phase (Tier 0)
- UI framework elements (buttons, panels, sliders)
- Particle effects (modify built-in emitters)
- Placeholder assets during development
- Font selection (engine-bundled or system fonts)

### Source Catalogs

**Godot Asset Library** (asset-library.godotengine.org):
- Search by category: 2D, 3D, UI, shaders, audio
- All assets use MIT or similar permissive licenses
- Quality varies — always run style compliance gate after modification

**Blender Built-ins:**
- Primitives, modifiers, material nodes
- Grease Pencil for 2D in 3D pipeline
- Free add-ons from Blender Extensions platform

**Unreal Marketplace (free section):**
- Monthly free assets
- Megascans (free with Unreal license)
- For Unreal migration path projects only

### Modification Pipeline

Every engine/tool asset must be modified to match the game's style:

1. **Import** raw asset
2. **Audit** against style guide (palette, shape, mood)
3. **Modify:** recolour → retexture → reshape → resize
4. **Validate** via style compliance gate
5. **Document** original source and modifications in asset catalog

---

## Method 5: Free Third-Party Assets

### When to Use
- SFX and ambient audio (Freesound.org is excellent)
- Base meshes for modification (Poly Haven, Sketchfab CC0)
- Placeholder and prototype sprites (Kenney.nl, OpenGameArt.org)
- Icon sets (game-icons.net)
- Fonts (Google Fonts, FontSquirrel)

### Source Directory

| Source | Category | License | Quality |
|--------|----------|---------|---------|
| Freesound.org | SFX, ambient | CC0, CC-BY (varies per clip) | High — large library |
| OpenGameArt.org | 2D sprites, tilesets | CC0, CC-BY, GPL (varies) | Variable |
| Kenney.nl | 2D/3D game assets | CC0 | Medium — clean but generic |
| Poly Haven | 3D models, HDRIs, textures | CC0 | High — production quality |
| Sketchfab | 3D models | CC0, CC-BY (filter) | Variable to high |
| game-icons.net | Vector icons | CC-BY 3.0 | High for UI |
| Mixamo | 3D character animation | Free with Adobe account | High for humanoid animation |
| Google Fonts | Typography | OFL (open font license) | High |
| FontSquirrel | Typography | Various open licenses | High |
| Incompetech | Music | CC-BY (Kevin MacLeod) | Medium — recognisable |
| Free Music Archive | Music | CC variants | Variable |

### License Compliance Checklist

Before using any free asset:

- [ ] License identified and recorded
- [ ] Attribution requirements noted (CC-BY requires credit)
- [ ] Share-alike implications checked (CC-BY-SA may restrict your license)
- [ ] No non-commercial restriction (CC-BY-NC cannot be used in commercial games)
- [ ] License compatible with game's distribution model
- [ ] Attribution file updated (`docs/ATTRIBUTIONS.md`)

---

## Method 6: Paid Third-Party Assets

### When to Use
- Production-quality assets that would cost more to create than buy
- Complex 3D models with animations
- Professional music tracks / audio packs
- Comprehensive UI kits
- When time-to-ship is more important than cost

### Source Directory

| Source | Category | Typical cost | Quality |
|--------|----------|-------------|---------|
| Unreal Marketplace | 3D, VFX, audio, UI | $5–$100+ | High |
| Unity Asset Store | 3D, 2D, audio, tools | $5–$200+ | High |
| Humble Bundle | Game dev bundles | $15–$30/bundle | Variable |
| ArtStation Marketplace | 2D art, brushes | $5–$50 | High |
| AudioJungle (Envato) | Music, SFX | $1–$50 | High |
| Pond5 | Music, SFX, video | $5–$100 | Professional |
| Itch.io | Indie asset packs | $1–$30 | Variable |
| CGTrader / TurboSquid | 3D models | $10–$500+ | Professional |

### Purchase Decision Framework

Before purchasing:

1. **Verify license** allows use in your game type (commercial, indie, etc.)
2. **Check redistribution rights** — can you modify and ship? Can you include in open source?
3. **Compare with zero-cost alternative** — document what the free alternative sacrifices
4. **Assess modification effort** — if heavy modification needed, may be cheaper to generate
5. **Record** purchase, license, cost, and receipt in `docs/assets/PURCHASE_LOG.md`

---

## Asset Catalog Entry Format

Every asset, regardless of method, gets an entry in `docs/art/ASSET_CATALOG.md`:

```markdown
### <asset_id>

- **Description:** Brief description
- **Type:** sprite | portrait | model | texture | sfx | music | voice | animation | ui | video
- **Acquisition method:** api | local | prompt | engine | free | paid
- **Source:** Specific tool/site/API used
- **Cost tier:** 0 | 1 | 2 | 3
- **Actual cost:** $X.XX
- **License:** CC0 | CC-BY | MIT | Proprietary | Custom
- **Character sheet:** <entity_id> (if permanence applies)
- **Style compliance:** ✅ passed | ❌ failed (date, reviewer)
- **Zero-cost alternative:** "Could use [method] at [quality sacrifice]"
- **File path:** `assets/<category>/<filename>`
- **Generation params:** prompt, seed, model, LoRA (if AI-generated)
```
