---
name: style-compliance-gate
description: Generic validation framework for ensuring all game assets comply with the game's art direction, audio style guide, and technical specifications. Use as a quality gate before any asset enters the pipeline. Games specialise this with their own style guides and anti-pattern lists.
---

# Style Compliance Gate

This skill is the universal quality gate for asset production. Every asset — generated, sourced, or modified — must pass this gate before entering the asset pipeline or being marked as approved.

## When to Run

Run the style compliance gate:
- After producing any asset (all 6 acquisition methods)
- After modifying any existing asset
- Before marking any `*_assets_ready` flag
- During asset catalog audits

---

## Gate Structure

The gate has three tiers. An asset must pass all applicable tiers.

### Tier 1: Technical Compliance (Automated)

These checks can be automated in CI or run by the agent:

```
Visual assets:
  - [ ] Resolution matches spec (e.g., 512×512, 1024×1024)
  - [ ] File format correct (PNG for sprites, WebP for web, SVG for icons)
  - [ ] Colour space correct (sRGB for 2D game assets)
  - [ ] File size within budget (per asset type limit)
  - [ ] Naming convention followed (<entity>-<type>-<variant>.<ext>)
  - [ ] Transparency/alpha channel present where required
  - [ ] No embedded metadata leaking generation params (strip EXIF if needed)

3D assets:
  - [ ] Polygon count within budget
  - [ ] UV mapping present and non-overlapping
  - [ ] Materials use engine-compatible shader model
  - [ ] Scale correct (1 unit = 1 meter or game convention)
  - [ ] No n-gons or degenerate faces

Audio assets:
  - [ ] Sample rate matches spec (44.1kHz or 48kHz)
  - [ ] Bit depth correct (16-bit or 24-bit)
  - [ ] Format correct (OGG for Godot, WAV for source)
  - [ ] Duration within expected range
  - [ ] No clipping (peak < -1dB)
  - [ ] Silence trimmed from start/end

Animation assets:
  - [ ] Frame count matches spec
  - [ ] Loop point clean (first frame ≈ last frame for loops)
  - [ ] Frame rate matches engine target (usually 60fps or 30fps)

GUI assets:
  - [ ] Nine-patch margins correct (if NinePatchRect)
  - [ ] Theme resource compatible with engine version
  - [ ] Font files included and license-compliant
  - [ ] Responsive at target resolutions (test at min and max)
```

### Tier 2: Style Compliance (Agent + Human)

The agent checks these against the game's style authority documents. Requires reading the game's style guide.

**Before running Tier 2, the agent MUST load:**
1. The game's primary style guide (`docs/art/ART_DIRECTION.md` or equivalent)
2. The game's anti-pattern list (usually a section in the style guide)
3. The specific asset brief (if one exists at `docs/art/briefs/<asset_id>.md`)

**Universal style checks:**

```
Palette compliance:
  - [ ] Primary colours match game's canonical palette (within ΔE < 15)
  - [ ] Accent colours from approved palette only
  - [ ] No colours from the forbidden list (per game — e.g., "no pure black/white" in ZodiacWars)
  - [ ] Saturation level matches game's mood (desaturated for grunge, vivid for cartoon, etc.)

Shape language:
  - [ ] Shapes follow game's grammar (angular/organic/geometric per faction or entity type)
  - [ ] Silhouette is distinct and readable at target display size
  - [ ] No shape-language violations (e.g., rounded shapes for a faction that uses angular)

Mood and tone:
  - [ ] Asset mood matches game's atmospheric direction
  - [ ] Lighting/contrast matches game's tonal register
  - [ ] Nothing "breaks" the world — no anachronistic elements

Typography (if text present):
  - [ ] Font family matches game's design system
  - [ ] Text styling (case, spacing, weight) per design system
  - [ ] No unapproved fonts introduced

Anti-pattern scan:
  - [ ] None of the game's listed anti-patterns present
  (Each game defines specific anti-patterns. Examples:
   - ZodiacWars: no faces, no magic glow, no cartoon shapes
   - DynamicGO: no clean lines, no polished surfaces, no "hero" imagery
   - SwordDistrict: no anime-style proportions, no bright backgrounds)
```

**Audio-specific style checks:**

```
  - [ ] Sonic palette matches game's audio style guide
  - [ ] Instrument/synth choices from approved set
  - [ ] Tempo/BPM within game's range
  - [ ] No genre violations (e.g., no EDM in a 90s grunge game)
  - [ ] Dynamic range appropriate for game context (combat vs. ambient)
  - [ ] Faction/element audio signature maintained (if applicable)
```

### Tier 3: Character Permanence (If Applicable)

Only for assets depicting persistent entities. Invokes the `character-permanence` skill.

```
  - [ ] Character sheet loaded and referenced
  - [ ] Silhouette overlay test passed
  - [ ] Colour signature within tolerance
  - [ ] All "Preserve" features present for target medium
  - [ ] Side-by-side comparison with canonical reference approved
```

---

## Game-Specific Style Guide Integration

Each game must provide a machine-readable style summary that the agent can load. Recommended format:

```yaml
# docs/art/STYLE_SUMMARY.yaml (or embedded in ART_DIRECTION.md frontmatter)

game: ZodiacWars
universe: Zodiac Military
aesthetic: military-sci-fi
mood: dark, atmospheric, high-contrast
saturation: medium-high with dark backgrounds
shape_grammar:
  cardinal: circle, pentagon (directed leading edge)
  fixed: hexagon, square (planted stability)
  mutable: diamond, triangle (unstable, sharp)
colour_system:
  fire: ["#FF6B35", "#DAA520", "#D4A017"]
  earth: ["#708090", "#5C5C5C", "#6B8E6B"]
  air: ["#C0C0C0", "#5A5A6E", "#2A2A3E"]
  water: ["#008B8B", "#2A0A0A", "#1E3A5F"]
forbidden_colours: ["#000000", "#FFFFFF"]
typography:
  primary: "Courier New, monospace"
  style: uppercase, letter-spacing 3-4px
anti_patterns:
  - faces or eyes on units
  - magic/supernatural glow effects
  - cartoon/rounded shapes
  - pure black or white as faction colour
  - decorative/fantasy fonts
  - humanoid proportions on machines
```

This YAML summary allows agents to programmatically verify palette and shape compliance without parsing prose.

---

## Validation Report Format

After running the gate, produce a validation report:

```markdown
# Style Compliance Report: <asset_id>

**Date:** <date>
**Asset:** <path>
**Game:** <game name>
**Agent:** <agent that ran the gate>

## Tier 1: Technical ✅|❌
- Resolution: ✅ 512×512
- Format: ✅ PNG
- File size: ✅ 48KB (budget: 100KB)
...

## Tier 2: Style ✅|❌
- Palette: ✅ Primary #FF6B35 matches Aries canonical
- Shape language: ✅ Circle chassis, angular fins
- Anti-patterns: ✅ No faces, no glow, no cartoon
...

## Tier 3: Permanence ✅|❌|N/A
- Character sheet: aries_faction v1.0
- Silhouette overlay: ✅ match within tolerance
- Colour ΔE: ✅ 4.2 (threshold: 15)
...

## Result: PASS | FAIL
**Failure reasons (if any):**
- <specific failure with remediation suggestion>
```

---

## Batch Validation

For bulk asset production (e.g., generating all 12 faction sprites), run the gate as a batch:

1. Load all assets in the batch
2. Run Tier 1 checks in parallel (automated)
3. Run Tier 2 checks per asset (agent reviews each)
4. Run Tier 3 checks only for assets depicting persistent entities
5. Produce a batch report summarising pass/fail per asset
6. Flag the batch as ready only if ALL assets pass

---

## Escalation Rules

| Situation | Action |
|-----------|--------|
| Tier 1 failure | Agent fixes automatically (resize, reformat, trim) and re-validates |
| Tier 2 failure — minor (colour slightly off) | Agent adjusts and re-validates (recolour, adjust saturation) |
| Tier 2 failure — major (wrong style entirely) | Regenerate from scratch with corrected prompt/reference |
| Tier 3 failure — permanence drift | Reload character sheet; use img2img with canonical reference; iterate |
| Repeated failures (3+ iterations) | Escalate to human with report and failed attempts |
| Style guide ambiguity | Flag the ambiguity; propose interpretation; human decides |
