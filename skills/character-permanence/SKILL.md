---
name: character-permanence
description: System for maintaining visual and audio identity consistency for characters, factions, and entities across mediums (sprite, portrait, animation, cutscene, voice) and across games in the same universe. Use when producing any asset depicting a persistent entity.
---

# Character Permanence System

This skill ensures that persistent entities (characters, factions, locations, vehicles) are visually and audibly recognisable across every medium and every game in their universe.

## When This Skill Applies

**Always check before producing any asset:**

```
Does this asset depict a named/persistent entity?
  YES → This skill is MANDATORY
  NO  → Skip (generic terrain, generic SFX, abstract UI elements)
```

Persistent entities include:
- Named characters (Pax Vexla, faction leaders, pilots)
- Factions (Aries, Taurus, Elven, Dwarven)
- Named locations (The Static Zone, The Sap Veins)
- Vehicle/unit types with faction identity (Claim Engine, Anchor Tree)
- Musical motifs tied to characters or factions

---

## The Character Sheet

Every persistent entity has a canonical Character Sheet. If one doesn't exist yet, **create it before producing the asset**.

### Sheet Location — Dual-Level System

Character sheets exist at **two levels**, not one. Both are authoritative for their scope.

```
Game-level (game-specific entities + game-specific adaptations):
  <game>/docs/art/character-sheets/<entity_id>.md

Universe-level (shared entities — canonical across games):
  <universe_registry>/character-sheets/<entity_id>.md
```

**When an entity appears in only one game:** the game-level sheet is the sole authority.

**When an entity is shared across games in a universe:**
- The **universe-level sheet** defines core identity (silhouette, colour signature, distinguishing features, prompt anchor)
- Each game has a **game-level sheet** that inherits from the universe sheet and adds game-specific adaptations (style translation, constraints, approved deviations)
- The universe sheet's core identity section **always wins** over game-level deviations
- The game-level sheet's adaptation section **always wins** over the universe sheet's generic rendering guidance

**Conflict resolution:**
```
Core identity (silhouette, colour, features) → Universe sheet wins
Surface treatment (texture, rendering style) → Game sheet wins
New medium not covered by universe sheet    → Game sheet creates, then proposes upstream
```

**Promotion flow:** When a game-only entity becomes shared (e.g., a character from one game appears in another), the game-level sheet is promoted to universe-level, and the originating game gets a game-level adaptation sheet that references it.

### Sheet Template

```markdown
# Character Sheet: <Entity Name>

> **Entity ID:** <snake_case unique ID, e.g., aries_faction, pax_vexla, claim_engine>
> **Universe:** <Zodiac Military | Grunge Fantasy | Standalone>
> **Games:** [<game1>, <game2>, ...]
> **Type:** character | faction | location | vehicle | creature | motif
> **Canonical version:** <version number>
> **Last updated:** <date>

---

## 1. Core Visual Identity

### Silhouette
<2-3 sentences describing the recognisable outline. This is the MINIMUM
for recognition — if only the silhouette is visible, the entity must be
identifiable.>

### Colour Signature
| Role | Hex | Name | Usage |
|------|-----|------|-------|
| Primary | #XXXXXX | <name> | Dominant surface colour |
| Accent | #XXXXXX | <name> | Highlights, glyphs, energy effects |
| Shadow | #XXXXXX | <name> | Underside, depth, ambient occlusion |

### Distinguishing Features
1. <Feature 1 — the single most recognisable element>
2. <Feature 2>
3. <Feature 3>
(Ordered by recognition priority — feature 1 must survive even at icon scale)

### Scale Reference
<Relative size to other entities. E.g., "2x the height of a standard unit",
"occupies a 64x64 sprite cell at standard zoom">

### Reference Images
- Canonical render: `<path to approved reference image>`
- Alternate angles: `<paths>`
- Minimum-detail icon: `<path to icon-scale reference>`

---

## 2. Medium Adaptation Rules

### Sprite (low resolution, 32–128px)
- **Preserve:** <what MUST survive at this scale — usually silhouette + primary colour + feature 1>
- **Simplify:** <what can be dropped — fine detail, secondary features, texture>
- **Pixel art note:** <if applicable, how the colour signature maps to limited palette>

### Portrait (medium resolution, 256–512px)
- **Preserve:** All distinguishing features
- **Emphasize:** <what to make MORE prominent at this scale>
- **Background:** <expected background treatment for portraits>

### Animation (sprite sheet or skeletal)
- **Movement signature:** <how this entity MOVES — e.g., "aggressive forward lean",
  "mechanical, rhythmic", "erratic, unpredictable">
- **Key poses:** <2-3 required poses — idle, action, defeat>
- **Timing:** <animation speed characteristics — fast/slow, smooth/jerky>

### Cutscene / High Resolution
- **Additional detail:** <what extra detail appears at high res that isn't in sprite>
- **Lighting:** <how this entity interacts with dramatic lighting>
- **Camera affinity:** <close-up works? only wide shots? silhouette shots?>

### Icon / UI (16–48px)
- **Minimum recognisable features:** <the absolute minimum for identification>
- **Colour override:** <if the icon needs stronger saturation or outline for UI clarity>

### Audio Identity
- **Voice (if applicable):** <pitch range, timbre, accent, speech cadence, catchphrases>
- **Musical motif:** <melodic phrase, instrument, key, tempo>
- **SFX signature:** <characteristic sounds associated with this entity>

---

## 3. Cross-Game Adaptation

### <Game A> Adaptation
- **Style translation:** <how this entity's identity maps to Game A's art style>
- **Constraints:** <Game A specific limitations — e.g., "no faces" in ZodiacWars>
- **Approved deviations:** <deliberate differences from canonical, with justification>

### <Game B> Adaptation
- <same structure>

---

## 4. Generation Reference

### Prompt Anchor (for AI generation)
```
<The core prompt fragment that reliably produces this entity.
This should be tested and validated across multiple generation runs.
Include style modifiers but NOT tool-specific syntax.>
```

### Negative Prompt
```
<Elements that must be EXCLUDED to prevent identity drift.
E.g., "humanoid, face, cartoon, bright colours, fantasy glow">
```

### Reference-Based Generation
- **img2img reference:** `<path to the image used as generation reference>`
- **IP-Adapter weight:** <recommended weight, e.g., 0.6–0.8>
- **LoRA:** `<model name>` at weight `<0.5–1.0>`
- **Seed (if deterministic):** `<seed value>` (note: only valid for specific model+prompt)

### Consistency Verification
After generating a new depiction, verify:
- [ ] Silhouette matches (overlay test against reference)
- [ ] Colour signature within ΔE < 10 of canonical hex values
- [ ] All "Preserve" features from the target medium are present
- [ ] No anti-pattern violations from game's style guide
- [ ] Side-by-side comparison with existing approved depictions passes human review
```

---

## Permanence Enforcement Procedures

### Procedure 1: New Asset for Existing Entity

1. **Load** the character sheet for the entity
2. **Identify** the target medium (sprite/portrait/animation/cutscene/icon/audio)
3. **Read** the medium adaptation rules
4. **If AI-generating:** use the prompt anchor + reference image + LoRA from the sheet
5. **Produce** the asset
6. **Run consistency verification** checklist from the sheet
7. **If verification fails:** iterate (adjust prompt/reference weight) or escalate to human
8. **Update** the character sheet if this is a new approved medium depiction

### Procedure 2: New Entity (Character Sheet Creation)

1. **Gather** design intent from game design docs, lore, human direction
2. **Create** the character sheet using the template above
3. **Generate** the first canonical depiction (usually a portrait or concept art)
4. **Human approves** the canonical depiction
5. **Store** the approved image as the canonical reference
6. **Update** the generation reference section with the prompt/params that produced it
7. **Derive** medium adaptation rules from the canonical depiction

### Procedure 3: Cross-Game Entity Extension

When a shared-universe entity needs to appear in a new game:

1. **Read** the universe-level character sheet
2. **Read** the new game's style guide
3. **Write** the cross-game adaptation section for the new game
4. **Generate** using the canonical prompt anchor, modified by the new game's style constraints
5. **Verify** the result is recognisable as the same entity (overlay test with canonical)
6. **Verify** the result matches the new game's style guide
7. **If conflict:** the character sheet's core identity wins; the game's style guide constrains surface treatment only

### Procedure 4: Entity Evolution (Canonical Update)

When an entity's canonical identity needs to change (story progression, design revision):

1. **Version** the current character sheet (increment canonical version)
2. **Document** what changed and why
3. **Update** the canonical reference image
4. **Regenerate** all medium adaptations with the new reference
5. **Cross-check** all games that use this entity — notify their asset agents
6. **Update** the universe registry's cross-reference map

---

## Permanence Tools by Acquisition Method

| Method | Permanence technique | Reliability |
|--------|---------------------|-------------|
| API (Method 1) | img2img with canonical reference; `--cref` in Midjourney; consistent prompt anchor | Medium — style drift possible across sessions |
| Local (Method 2) | LoRA trained on entity; IP-Adapter with canonical reference; fixed seed + prompt | High — reproducible with same model version |
| Prompts (Method 3) | Reference image attachment; detailed prompt with canonical features | Medium — depends on human selection |
| Engine (Method 4) | Direct copy/modification of canonical asset files | High — deterministic |
| Free/Paid (Method 5/6) | Modification guide: recolour to canonical palette, reshape to match silhouette | Medium — requires skilled modification |

---

## Cross-Medium Identity Matrix

For each entity, maintain a matrix showing which mediums have approved depictions:

```
Entity: aries_faction
┌──────────┬────────┬──────────┬───────────┬──────────┬──────┬───────┐
│          │ Sprite │ Portrait │ Animation │ Cutscene │ Icon │ Audio │
├──────────┼────────┼──────────┼───────────┼──────────┼──────┼───────┤
│ ZodiacWars│   ✅   │    ✅    │    ✅     │    ❌    │  ❌  │  ❌   │
│ AscExpanse│   ❌   │    ❌    │    ❌     │    ❌    │  ❌  │  ❌   │
└──────────┴────────┴──────────┴───────────┴──────────┴──────┴───────┘
```

This matrix lives in the universe registry and tracks production coverage.

---

## Anti-Patterns

### ❌ Generating without loading the character sheet
Every depiction of a persistent entity must reference the character sheet. "I know what Aries looks like" is not sufficient — load the sheet, use the prompt anchor, run the verification.

### ❌ Updating a cross-game entity in one game without notifying others
If ZodiacWars updates the Aries colour palette, AscendantExpanse must be notified. The universe registry's character sheet is the single source of truth.

### ❌ Allowing style guide to override core identity
The game's style guide constrains *surface treatment* (texture, rendering style, level of detail). It must NOT override *core identity* (silhouette, colour signature, distinguishing features). If there's a conflict, escalate to human.

### ❌ Using different prompt anchors for the same entity across sessions
The prompt anchor in the character sheet is canonical. Ad-hoc prompt variations cause identity drift. If the anchor needs updating, update the sheet and regenerate.

### ❌ Skipping the overlay/side-by-side verification
Subjective "looks right" is not sufficient. Place the new depiction next to the canonical reference. If the silhouette doesn't match, iterate.
