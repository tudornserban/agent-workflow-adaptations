---
name: audio-asset-production
description: Production skill for game audio assets — SFX, ambient soundscapes, music tracks, dynamic music stems, voice lines. Covers the full pipeline from audio brief to validated asset using any acquisition method. Use by the Audio Asset Agent.
---

# Audio Asset Production

This skill covers all audio asset production: sound effects, ambient soundscapes, music tracks, dynamic music stems, and voice lines/narration.

## Prerequisites

Before producing any audio asset:
1. **Load** the game's audio style guide (`docs/art/AUDIO_STYLE_GUIDE.md` or equivalent section in design docs)
2. **Load** the asset brief or audio spec (if one exists)
3. **Check** if a faction/character audio identity exists in the character sheet
4. **Check** the cost tier for the current project phase
5. **Select** the acquisition method using `asset-acquisition-methods` skill

---

## Audio Categories and Workflows

### Sound Effects (SFX)

**Typical specs:** Mono or stereo, 44.1kHz/16-bit minimum, OGG Vorbis for Godot, WAV for source

**Method ranking by suitability:**
1. **Free (Method 5)** — Freesound.org is the best starting point for most SFX. Huge CC0/CC-BY library.
2. **Local AI (Method 2)** — AudioCraft/Stable Audio for unique/custom SFX that don't exist in libraries
3. **API (Method 1)** — ElevenLabs Sound Effects, Stability Audio for quick generation
4. **Record + process** — Record real sounds, process in Audacity (Tier 0 if you have a mic)
5. **Paid (Method 6)** — AudioJungle, Sonniss GDC packs for professional bundles

**SFX categories for games:**

| Category | Examples | Recommended method |
|----------|---------|-------------------|
| UI interaction | Click, hover, confirm, cancel, error | Free (Freesound) or synthesise in Audacity |
| Combat | Hit, slash, explosion, projectile, impact | Free + layered processing |
| Movement | Footsteps, engine, flying, swimming | Free (Freesound has extensive foley) |
| Environment | Wind, rain, fire, machinery, crowd | Free (ambient loops from Freesound) |
| Abstract/magic | Energy, power-up, teleport, status effect | Local AI (AudioCraft) or synthesise |
| Faction-specific | Per-faction deploy, attack, death | Local AI with style constraints from audio guide |

**SFX production pipeline:**

```
Audio brief → Source selection → Acquire raw → Process → 
Layer/mix → Normalise → Format convert → Validate → Catalog
```

**Processing steps (Audacity):**
1. **Trim** silence from start and end
2. **Noise reduction** if sourced from recording or noisy library
3. **EQ** to match game's tonal range (dark game = roll off highs, bright game = boost presence)
4. **Compression** for consistent loudness
5. **Effects** to match game's audio aesthetic:
   - Grunge games (RI/DynamicGO): tape saturation, bit-crush, vinyl crackle
   - Sci-fi games (ZW/AE): reverb with long tail, pitch shift, granular effects
   - Noir games (SwordDistrict): room reverb, jazz-club ambience, analog warmth
6. **Normalise** to -1dB peak (leave headroom)
7. **Export** WAV (source archive) + OGG (game delivery)

### Ambient Soundscapes

**Typical specs:** Stereo, seamless loop (3-5 minutes), OGG Vorbis, low CPU on decode

**Method ranking:**
1. **Free (Method 5)** — Freesound.org ambient loops; layer 3–5 for richness
2. **Composition** — Layer individual sounds in Audacity/Ardour for custom soundscapes
3. **Local AI (Method 2)** — MusicGen or AudioCraft for atmospheric textures
4. **API (Method 1)** — Suno instrumental with "ambient" tags

**Ambient layering technique (Tier 0):**
1. Select 3–5 complementary ambient clips from Freesound (CC0)
2. Import into Audacity as separate tracks
3. Set volume levels: base drone (0dB), texture layers (-6 to -12dB), occasional events (-3dB)
4. Crossfade at loop points for seamless looping
5. Export as single OGG file
6. Test loop in Godot `AudioStreamPlayer` with loop enabled

### Music Tracks

**Typical specs:** Stereo, 44.1kHz/16-bit minimum, variable length, OGG Vorbis

**Method ranking:**
1. **API (Method 1)** — Suno/Udio for full track generation; specify genre, mood, tempo
2. **Local AI (Method 2)** — MusicGen for shorter pieces; less control over structure
3. **Manual prompts (Method 3)** — Suno web with detailed genre/mood instructions
4. **Composition (LMMS/Ardour)** — Full creative control; highest quality potential; requires skill
5. **Free (Method 5)** — Kevin MacLeod (Incompetech), Free Music Archive; recognisable/generic
6. **Paid (Method 6)** — AudioJungle, Pond5 for professional tracks; one-time purchase

**Music generation with Suno (Method 1/3):**

Prompt structure:
```
[GENRE] <from game's audio style guide>
[MOOD] <emotional target — tense, melancholic, aggressive, triumphant>
[TEMPO] <BPM range>
[INSTRUMENTS] <from game's approved instrument palette>
[STRUCTURE] [Intro] [Verse] [Chorus] [Bridge] [Outro] — or game-specific structure
[NEGATIVE] <what to avoid — e.g., "no vocals", "no modern electronic">
```

Example for RationalInsanity (90s grunge):
```
[GENRE] 90s grunge, sludge metal, lo-fi
[MOOD] Dark, oppressive, slightly unhinged
[TEMPO] 80-110 BPM
[INSTRUMENTS] Drop-tuned guitar, distorted bass, live drums, feedback
[STRUCTURE] [Intro] [Heavy riff] [Breakdown] [Build] [Outro]
[NEGATIVE] No clean vocals, no electronic beats, no orchestral
```

Example for ZodiacWars/AscendantExpanse (sci-fi ambient):
```
[GENRE] Dark ambient, industrial, space ambient
[MOOD] Cold, vast, tactical, ominous
[TEMPO] 60-80 BPM (slow, deliberate)
[INSTRUMENTS] Synthesiser pads, metallic percussion, sub-bass drone, electronic pulses
[STRUCTURE] [Atmospheric intro] [Slow build] [Tension plateau] [Fade]
[NEGATIVE] No acoustic instruments, no vocals, no major key resolution
```

### Dynamic Music Stems

**Typical specs:** Individual stems (melody, bass, drums, pad, fx) as separate OGG files; same length, aligned

**This is the most complex audio production task.** Dynamic music layers stems based on gameplay state.

**Production approach:**

1. **Compose or generate the full track** first (using any method above)
2. **Separate into stems:**
   - If AI-generated: use stem separation tools (Demucs, Spleeter)
   - If composed: export stems from DAW
   - If sourced: may not be possible — generate from scratch
3. **Align stems:** all stems must be exactly the same duration and start at the same beat
4. **Loop points:** each stem must loop seamlessly at the same bar
5. **Mixing rules:** document which stems activate for which game states

**Stem mapping template:**
```yaml
track: combat_theme
stems:
  - file: combat_pad.ogg
    layer: base
    active_when: always_during_combat
    volume: -6dB
  - file: combat_drums.ogg
    layer: intensity
    active_when: unit_count > 4
    volume: 0dB
  - file: combat_melody.ogg
    layer: climax
    active_when: health_critical or final_minutes
    volume: -3dB
  - file: combat_faction_aries.ogg
    layer: faction
    active_when: player_faction == aries
    volume: -9dB
loop_bars: 8
bpm: 90
```

### Voice Lines / Narration

**Typical specs:** Mono, 44.1kHz/16-bit, WAV source + OGG delivery, normalised

**Method ranking:**
1. **API (Method 1)** — ElevenLabs for highest quality TTS; voice cloning for character permanence
2. **Local AI (Method 2)** — Bark/Coqui TTS for zero-cost; lower quality but usable
3. **Manual prompts (Method 3)** — ElevenLabs web interface for free-tier generation
4. **Human recording** — Best quality; requires voice actor (Tier 3)

**Character permanence for voice:**
- The character sheet must define voice characteristics (pitch, timbre, accent, cadence)
- For AI voice: create a custom voice model per character (ElevenLabs voice cloning or Bark voice prompts)
- Store the voice model/configuration in the character sheet's generation reference section
- Every voice line for that character must use the same voice model

**Voice processing pipeline:**
1. Generate raw voice line
2. **De-noise** if needed (Audacity noise reduction)
3. **EQ** to match game's audio aesthetic (radio effect for military, tape effect for grunge)
4. **Compression** for consistent loudness
5. **Room reverb** to match intended environment
6. **Normalise** to game's dialogue standard (-3dB typical)

---

## Audio Middleware Integration

### Godot Native (Tier 0)

```gdscript
# Simplest approach — AudioStreamPlayer nodes
# For each audio category, set up AudioBus with appropriate effects

# Bus layout:
# Master
#   ├── Music (compressor, limiter)
#   ├── SFX (reverb send, compressor)
#   ├── Ambient (low-pass filter, reverb)
#   └── Voice (EQ, compressor, limiter)
```

**Dynamic music in Godot (no middleware):**
- Use multiple `AudioStreamPlayer` nodes, one per stem
- Cross-fade between game states using `Tween`
- Synchronise start times by starting all stems simultaneously, muting inactive ones

### FMOD (Tier 2–3)

For production games with complex audio needs:
- Event-based sound system
- Proper dynamic music with transitions
- 3D spatial audio
- Adaptive mixing
- Costs: indie license free under $200K revenue

**When to use FMOD over Godot native:**
- 20+ simultaneous audio sources
- Complex dynamic music with multiple transition types
- 3D spatial audio with occlusion
- Professional mixing requirements

---

## Audio Style Guide Template

If the game doesn't have an audio style guide yet, create one:

```markdown
# Audio Style Guide: <Game Name>

## Sonic Identity
<1-2 paragraphs describing the overall sound of the game>

## Genre / Reference
- Primary genre: <e.g., dark ambient, 90s grunge, jazz noir>
- Reference tracks: [list of real-world tracks that capture the mood]
- Reference games: [list of games whose audio is a tonal north star]

## Instrument Palette
### Approved
- <instrument 1>: <when/how to use>
- <instrument 2>: <when/how to use>

### Forbidden
- <instrument>: <why it doesn't fit>

## Frequency Range
- Low end emphasis: <bass-heavy or clean?>
- High end treatment: <bright, rolled-off, crispy?>
- Dynamic range: <compressed or dynamic?>

## Per-Faction Audio Identity
(if applicable)
| Faction | Sonic palette | Instruments | Tempo feel |
|---------|-------------|-------------|------------|

## SFX Aesthetic
- Realism level: <realistic, stylised, abstract, 8-bit>
- Processing: <clean, distorted, reverberant, lo-fi>
- UI sound philosophy: <satisfying clicks, subtle, dramatic, themed>

## Anti-Patterns
- ❌ <sound type that doesn't fit>
- ❌ <production style that breaks immersion>
```

---

## Free Audio Source Curation Guide

### Freesound.org Best Practices

1. **Search strategy:** Use descriptive terms, not game-specific ("metal impact" not "sword hit")
2. **Filter by license:** CC0 first, CC-BY acceptable (with attribution), avoid CC-BY-NC
3. **Quality check:** Preview before download; check sample rate and bit depth
4. **Download format:** Prefer WAV or FLAC (lossless); avoid MP3 (lossy, worse for processing)
5. **Attribution log:** Record Freesound IDs and usernames in `docs/ATTRIBUTIONS.md`

### Building an SFX Library

Maintain a game-specific processed SFX library:
```
assets/audio/sfx/
  combat/
    hit-light-01.ogg
    hit-heavy-01.ogg
    explosion-small-01.ogg
  ui/
    click-01.ogg
    confirm-01.ogg
    error-01.ogg
  environment/
    wind-loop-01.ogg
    rain-loop-01.ogg
  faction/
    aries-deploy-01.ogg
    taurus-deploy-01.ogg
```

Naming convention: `<category>-<description>-<variant>.ogg`

---

## Post-Production Pipeline

```
1. RAW AUDIO (any method output)
   ↓
2. TRIM
   - Remove silence from start/end
   - Set exact loop points for loops
   ↓
3. NOISE REDUCTION
   - Remove background noise, hum, artifacts
   ↓
4. PROCESSING
   - EQ to match game's tonal aesthetic
   - Compression for consistent loudness
   - Game-specific effects (tape saturation, radio filter, reverb)
   ↓
5. NORMALISATION
   - Music: -6dB to -3dB peak
   - SFX: -3dB to -1dB peak
   - Voice: -3dB peak
   - Ambient: -9dB to -6dB peak (background level)
   ↓
6. FORMAT CONVERSION
   - WAV at 44.1kHz/16-bit (source archive)
   - OGG Vorbis quality 6-8 (game delivery for Godot)
   ↓
7. LOOP VALIDATION (for loops)
   - Play loop 3× consecutively — no click, pop, or audible seam
   ↓
8. STYLE COMPLIANCE GATE
   - Run style-compliance-gate skill (audio checks)
   ↓
9. ASSET CATALOG ENTRY
   - Record in asset catalog with all metadata
```
