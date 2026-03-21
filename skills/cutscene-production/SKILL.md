---
name: cutscene-production
description: Production skill for game cutscenes and cinematics — in-engine cutscenes, pre-rendered video, story sequences, trailers. Use by the Cutscene Agent.
---

# Cutscene Production

This skill covers production of cinematic content for games: in-engine cutscenes, pre-rendered video, visual novel-style story sequences, and marketing trailers.

## Prerequisites

Before producing cutscene content:
1. **Load** the game's style guide and narrative design documents
2. **Load** character sheets for all entities appearing in the cutscene
3. **Review** the cutscene brief or script
4. **Determine** the cutscene type (in-engine, pre-rendered, story sequence)
5. **Check** cost tier — video generation is the most expensive asset category

---

## Cutscene Types

### In-Engine Cutscenes (Tier 0)

**What:** Cutscenes that play using the game's own rendering engine, with camera scripting and animation.

**Cost:** $0 — uses existing game assets and engine capabilities.

**When to use:**
- Most cutscenes in indie games should be in-engine
- Consistent visual quality with gameplay (no jarring quality shift)
- Can adapt to player choices (dynamic cutscenes)
- Easiest to iterate on

**Godot in-engine cutscene pipeline:**
1. Create a dedicated cutscene scene (`.tscn`)
2. Place characters/entities using existing game nodes
3. Add `Camera2D`/`Camera3D` for cinematographic framing
4. Use `AnimationPlayer` to orchestrate:
   - Camera movement (pans, zooms, cuts)
   - Character animation triggers
   - Dialogue display (custom UI or dialogue system)
   - Audio cue triggers
   - Post-processing effects (fade, colour grade)
5. Create a `CutsceneManager` script to handle:
   - Skip functionality
   - Pause/resume
   - Transition back to gameplay
6. Test playback flow and pacing

**Camera language for in-engine cutscenes:**
| Shot | When | Camera setup |
|------|------|-------------|
| Establishing | Scene introduction | Wide, slow pan or static |
| Medium | Dialogue, interaction | Character waist-up, slight offset |
| Close-up | Emotion, detail | Face or key object, minimal movement |
| Over-shoulder | Two-character dialogue | One character foreground, other mid |
| Action | Combat, movement | Tracking or dynamic, wider angle |

### Pre-Rendered Video (Tier 2–3)

**What:** Video files rendered separately and played back in-engine as video textures.

**When to use:**
- Opening cinematics / title sequences
- Marketing trailers
- Quality that exceeds real-time rendering capability
- Stylistic contrast with gameplay (e.g., anime cutscenes in a pixel art game)

**Method ranking:**
1. **In-engine capture** — Record gameplay/cutscene at high quality → post-process → re-import as video
2. **API (Method 1)** — Runway Gen-3, Kling for AI-generated cinematic shots
3. **Local AI (Method 2)** — CogVideoX for zero-cost video generation (requires 24GB+ VRAM)
4. **Composition** — Composite 2D art + camera moves + effects in Kdenlive/DaVinci Resolve
5. **Paid (Method 6)** — Commission a studio or freelance animator

**AI video generation workflow:**

```
Script → Storyboard (key frames) → Generate shots → Edit → Encode → Import
```

1. **Script:** Write shot-by-shot description with timing
2. **Storyboard:** Generate key frames as still images (use visual-asset-production)
3. **Generate shots:**
   - Runway Gen-3: upload key frame → describe motion → generate 4–10s clip
   - CogVideoX (local): text-to-video or image-to-video
   - Kling: character-aware generation, better motion consistency
4. **Edit:** Assemble shots in Kdenlive or DaVinci Resolve (both free)
   - Add transitions (cuts, fades, dissolves)
   - Overlay text/titles if needed
   - Add audio track (music + SFX from audio pipeline)
   - Colour grade to match game's visual tone
5. **Encode:** Export as WebM/VP9 (Godot native) or MP4/H.264 (universal)
6. **Import:** Add as `VideoStreamPlayer` node in Godot

**Character permanence in video:**
- Use img2img with character sheet reference for key frames
- Use character reference features in video APIs (`--cref` in Runway, subject_reference in Kling)
- Review every shot for identity consistency before final edit
- If character drifts across shots, reshoot the drifted shot with stronger reference

### Stylised 2D/2.5D Cinematic Patterns

For 2D and 2.5D games, pre-rendered 3D video is rarely the right answer. Instead, lean into
the game's existing art style and use **creative cinematographic techniques** that work
*with* the aesthetic rather than breaking it. These patterns are cheap, distinctive, and — when
done well — more memorable than generic 3D cinematics.

**The principle:** Your game's art style IS the cinematic style. Don't escape it; amplify it.

---

#### Pattern A: Narrated Slideshow (Fallout 1/2, Disco Elysium intros)

**What:** Static or subtly animated art frames, narrated by a voice-over, with text overlays. Slow, deliberate, atmospheric. The narrator carries the storytelling weight.

**Why it works:** Maximises art quality per frame (no animation budget). The narrator voice becomes iconic. Creates a sense of history and weight.

**Cost:** Tier 0–1 (art generation + TTS/voice)

**Production:**
1. Write narration script (paced for ~10s per art frame)
2. Generate 5–12 high-quality scene paintings per cutscene (visual-asset-production)
3. Apply subtle Ken Burns effect (slow pan/zoom — Godot `Tween` on `Camera2D`)
4. Record or generate narration (ElevenLabs Tier 2, or Bark/Coqui Tier 0)
5. Add ambient audio under narration
6. Fade between frames with 1–2s dissolve

**Godot implementation:**
- `TextureRect` per frame, `AnimationPlayer` orchestrates transitions
- `Camera2D` with `Tween` for Ken Burns pans (offset + zoom over 8–15 seconds)
- `AudioStreamPlayer` for narration, `AudioStreamPlayer` for ambient
- `RichTextLabel` with `[fade]` BBCode for text overlays

**Best for:** World-building, lore dumps, time skips, epilogues, opening cinematics

---

#### Pattern B: Illustrated Storybook (Songs of Conquest, Banner Saga dialogues)

**What:** Hand-painted or stylised scene illustrations with animated character elements. Characters may sway, blink, or gesture minimally. Text/dialogue appears in themed panels. The art does the work.

**Why it works:** Feels authored and intentional. The art style bleeds into the storytelling. Minimal animation overhead but feels alive.

**Cost:** Tier 0–1 (art + minimal animation)

**Production:**
1. Create scene backgrounds as full art pieces (visual-asset-production)
2. Create character cut-outs as separate layers with 2–3 animation states (idle sway, speaking, reacting)
3. Animate character layers with simple `Tween` oscillation (±2px vertical bob, ±1° rotation)
4. Dialogue as styled text panels (themed to game's UI design system)
5. Scene transitions: book-page turn, ink bleed, parchment fade — match the game's metaphor

**Godot implementation:**
- Background: `TextureRect` or `ParallaxBackground`
- Characters: `Sprite2D` with `AnimationPlayer` (2–3 frame breathing, blinking, gesture)
- Dialogue: `RichTextLabel` in a styled `PanelContainer` (NinePatch matching game UI)
- Transitions: custom shader or `Tween` with easing

**Best for:** Story dialogues, quest briefings, character introductions, lore reveals

---

#### Pattern C: Narrator + Moody Vignette (Darkest Dungeon, Hades death sequences)

**What:** Strong narrator voice delivers exposition over atmospheric art with dramatic lighting effects. Art is semi-static but uses light, shadow, and particle effects to create mood. The narrator's voice IS the experience.

**Why it works:** The narrator becomes the game's identity. Minimal art assets needed per scene — mood does the heavy lifting. Extremely cost-effective for high narrative impact.

**Cost:** Tier 0–1 (art + voice generation)

**Production:**
1. Commission/generate atmospheric scene art (dark, moody, high contrast)
2. Add real-time lighting effects: flickering torchlight, ambient particles, lens glow
3. Record/generate narrator voice with strong character (deep, sardonic, weary, etc.)
4. Sound design: heavy ambient layer, reverb on voice, punctuation SFX on key words
5. Text appears as stylised overlay, fading in with narration cadence

**Godot implementation:**
- Background: `TextureRect` with `CanvasModulate` for lighting
- Lighting: `PointLight2D` with animated energy/scale for flicker
- Particles: `GPUParticles2D` for dust, embers, fog
- Voice: `AudioStreamPlayer` with `AudioEffectReverb` on bus
- Text: `RichTextLabel` with per-character reveal (typewriter shader or `visible_characters`)

**Character permanence note:** The narrator voice is a persistent entity. Create a character sheet for the narrator with voice characteristics, speech patterns, and — if AI-generated — the exact voice model and settings.

**Best for:** Intro/outro sequences, boss introductions, death/failure screens, chapter transitions

---

#### Pattern D: Comic Panel Sequences (Max Payne, Comix Zone, XIII)

**What:** Sequential art panels laid out on screen, with speech bubbles, sound effect text, and panel-by-panel reveal. Captures the feeling of reading a graphic novel.

**Why it works:** Natural fit for games with strong visual identities. Each panel is a standalone art piece — you can allocate quality budget per-panel. The frame-by-frame reveal creates pacing.

**Cost:** Tier 0–1 (art generation per panel)

**Production:**
1. Write the sequence as a comic script (panel descriptions, dialogue, SFX text)
2. Generate/create panel art (visual-asset-production — one image per panel)
3. Add speech bubbles and SFX text as overlays (styled to game's font system)
4. Reveal panels sequentially with animation (slide in, pop, fade)
5. Add per-panel SFX hits (whoosh, impact, ambient)

**Godot implementation:**
- Grid of `TextureRect` panels, initially hidden
- `AnimationPlayer` reveals panels in sequence (fade, scale, slide)
- Speech bubbles: `RichTextLabel` inside `PanelContainer` with tail sprite
- SFX text: `Label` with bold font, scale animation on reveal
- Page turn: composite transition when grid is full

**Best for:** Action sequences, backstory reveals, tutorial sequences, recap/previously-on

---

#### Pattern E: Puppet Theater / Paper-Cut Animation (Paper Mario, Octopath Traveler HD-2D moments)

**What:** 2D character sprites and props animated with simple transforms (move, rotate, scale, bob) against layered backgrounds. The characters are visibly flat — the "puppet" quality is the style, not a limitation.

**Why it works:** Repurposes game sprites for storytelling — minimal new art needed. The deliberate flatness can be charming. Works exceptionally well for comedic or whimsical games.

**Cost:** Tier 0 (reuses game assets)

**Production:**
1. Place game character sprites in a cutscene scene
2. Animate with transforms only: position, rotation, scale (via `Tween` or `AnimationPlayer`)
3. Add simple expression changes (swap sprite frames)
4. Use exaggerated motion for comedy (overshoot, squash-stretch, anticipation)
5. Background: game environment or simplified backdrop
6. Dialogue: speech bubbles or text bar at bottom

**Godot implementation:**
- Existing game `Sprite2D` or `AnimatedSprite2D` nodes
- `AnimationPlayer` with transform tracks + sprite frame tracks
- `Tween` for one-off motions (character walks across screen, item bounces)
- Optional: basic squash-stretch via scale animation

**Best for:** Comedy beats, inter-mission dialogue, tutorial sequences, low-stakes story moments

---

#### Pattern F: Parallax Scrolling Revelation (Limbo, Inside, Hollow Knight dream sequences)

**What:** Layered parallax art that scrolls to reveal a story. The player (or auto-scroll) moves through a visual narrative. Environmental storytelling through art composition.

**Cost:** Tier 0–1 (parallax layer art)

**Production:**
1. Create 3–5 parallax layers per scene (foreground, mid, background, sky, overlay)
2. Embed narrative elements in the art (scenes of events, characters, symbols)
3. Configure `ParallaxBackground` with scroll ratios per layer
4. Auto-scroll or player-controlled scroll through the sequence
5. Audio: ambient + narrative music that evolves with scroll position
6. Optional: trigger events at scroll positions (particle effects, text reveals, audio stings)

**Godot implementation:**
- `ParallaxBackground` with `ParallaxLayer` nodes
- `Tween` or `AnimationPlayer` drives the scroll position
- `Area2D` trigger zones for audio/visual events at specific positions
- Optional: `ShaderMaterial` for post-processing per layer (blur distant layers, grain)

**Best for:** Dream sequences, memory flashbacks, world-building montages, title sequences

---

#### Pattern G: Text + Vignette (Sunless Sea, 80 Days, classic RPG interludes)

**What:** Rich, evocative text does the storytelling heavy lifting, accompanied by a single atmospheric illustration or vignette. The player's imagination fills in the rest.

**Cost:** Tier 0 (text is free; one illustration per scene)

**Production:**
1. Write evocative prose (Game Design Agent or Lore Agent)
2. Generate/create one atmospheric vignette per scene (visual-asset-production)
3. Display text with careful typography (game's narrative font, generous line spacing)
4. Vignette as background or sidebar illustration
5. Audio: ambient that matches the text's mood
6. Interaction: choice buttons if branching, or "continue" to advance

**Godot implementation:**
- `RichTextLabel` with BBCode for emphasis, colour, and effects
- `TextureRect` for vignette (with `ShaderMaterial` for vignette border effect)
- `AnimationPlayer` for text reveal timing
- `Button` or `InputEventAction` for player advancement

**Best for:** Narrative-heavy games, branching story moments, lore codex entries, epistolary storytelling

---

### Choosing a Pattern for Your Game

| Game style | Recommended patterns | Why |
|-----------|---------------------|-----|
| Noir hand-painted (SwordDistrict) | C (Narrator + Vignette), B (Illustrated), G (Text + Vignette) | Strong atmosphere; narrator suits noir; text-heavy storytelling fits |
| Military sci-fi (ZW/AE) | A (Narrated Slideshow), D (Comic Panels), F (Parallax Revelation) | Briefing/debriefing as slideshow; tactical reports as comics; faction lore as parallax |
| 90s grunge fantasy (RI/DGO) | C (Narrator + Moody), D (Comic Panels), E (Puppet Theater) | Darkest-Dungeon-style narrator fits grunge tone; comics fit zine aesthetic; puppet theater for dark comedy |
| Pixel art | E (Puppet Theater), D (Comic Panels), G (Text + Vignette) | Puppet theater leverages existing sprites; pixel art panels are iconic |
| Abstract/minimal | G (Text + Vignette), F (Parallax), A (Narrated Slideshow) | Let imagination and atmosphere do the work |

**Cost comparison (per 30-second cutscene):**

| Pattern | Art assets needed | Animation complexity | Voice needed? | Total Tier 0 cost |
|---------|------------------|---------------------|--------------|-------------------|
| A: Narrated Slideshow | 3–5 paintings | None (Ken Burns only) | Yes (TTS OK) | $0 |
| B: Illustrated Storybook | 1–2 backgrounds + character layers | Minimal (bob, blink) | Optional | $0 |
| C: Narrator + Vignette | 1–2 atmospheric scenes | Particles + lighting | Yes (defining) | $0 |
| D: Comic Panels | 4–8 panel illustrations | Reveal animation only | No | $0 |
| E: Puppet Theater | 0 (reuses game sprites) | Transform animation | Optional | $0 |
| F: Parallax Revelation | 3–5 parallax layers | Scroll only | No | $0 |
| G: Text + Vignette | 0–1 illustration | Text reveal only | No | $0 |

All patterns are achievable at Tier 0. The quality scaling comes from art quality (which
scales with the method used to produce it) and voice quality (which scales from Bark at Tier 0
to professional voice actors at Tier 3).

### Trailers

**What:** Marketing video combining gameplay footage, pre-rendered shots, text overlays, and music.

**Production pipeline:**
1. **Capture** gameplay footage (Godot's built-in movie maker or OBS)
2. **Generate** cinematic shots (if needed) using pre-rendered pipeline above
3. **Edit** in Kdenlive or DaVinci Resolve:
   - Hook shot (first 5 seconds — the attention grab)
   - Gameplay montage (best moments, variety of mechanics)
   - Title card / logo
   - Call to action (wishlist, download, etc.)
4. **Music:** use the game's most impactful music track or commission a trailer edit
5. **Export:** 1080p minimum, 4K preferred for marketing; MP4/H.264 + H.265

---

## Storyboard Template

Before producing any cutscene (in-engine or pre-rendered):

```markdown
# Storyboard: <cutscene_id>

## Context
<Where in the game does this play? What just happened? What happens after?>

## Tone
<Emotional target — triumphant, ominous, melancholic, comedic>

## Duration
<Target length in seconds>

## Shots

### Shot 1
- **Duration:** Xs
- **Type:** Establishing / Medium / Close-up / Action
- **Camera:** <movement description>
- **Subject:** <what's on screen>
- **Audio:** <music cue, SFX, dialogue>
- **Key frame ref:** <path to reference image, if generated>

### Shot 2
- **Duration:** Xs
- ...

## Transitions
- Shot 1 → Shot 2: <cut / fade / dissolve / wipe>
- ...
```

---

## Video Format Reference

| Format | Codec | Use case | Godot support |
|--------|-------|----------|--------------|
| WebM | VP9 | In-game video playback | Native `VideoStreamPlayer` |
| MP4 | H.264 | Marketing, distribution | Not native (use GDExtension or convert to WebM) |
| OGV | Theora | Legacy Godot support | Native (lower quality than VP9) |

**Encoding with FFmpeg:**
```bash
# Convert MP4 to WebM for Godot
ffmpeg -i input.mp4 -c:v libvpx-vp9 -crf 30 -b:v 0 -c:a libvorbis output.webm

# Extract frames from video (for sprite sheet or storyboard)
ffmpeg -i input.mp4 -vf "fps=12" frame_%04d.png
```

---

## Cost Awareness for Cutscenes

Cutscenes can be the most expensive asset category — or they can be nearly free. The
stylised 2D/2.5D patterns above prove that cost scales with approach, not with quality.

| Approach | Cost | Impact | When |
|----------|------|--------|------|
| Stylised 2D patterns (A–G above) | $0 | High — distinctive, memorable | **Default for 2D/2.5D games** |
| In-engine cutscene | $0 | Medium — matches gameplay | When existing assets and engine can tell the story |
| AI-generated video (API) | $2–$20 per 10s | High but inconsistent | When nothing else works; short clips only |
| Professional production | $500+ per minute | Very high | Launch trailer, opening cinematic |

**The hierarchy:**
1. Can a stylised 2D pattern tell this story? → Use it. (Tier 0, distinctive)
2. Can the in-engine scene tell this story? → Use it. (Tier 0, consistent)
3. Neither works? → Pre-rendered video, but justify the cost at the class level.

The most memorable cutscenes in gaming history are often the cheapest: Fallout 1's
narrated slideshow, Darkest Dungeon's narrator vignettes, Banner Saga's illustrated
conversations. Style conviction beats production budget.
