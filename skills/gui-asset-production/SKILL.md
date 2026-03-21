---
name: gui-asset-production
description: Production skill for game GUI/UI assets — HUD elements, menus, buttons, panels, fonts, theme resources, icons. Use by the GUI Asset Agent.
---

# GUI Asset Production

This skill covers production of all user interface assets: HUD elements, menu components, buttons, panels, dialogue boxes, fonts, theme resources, and UI icons.

## Prerequisites

Before producing GUI assets:
1. **Load** the game's UI design system (`docs/ui/DESIGN_SYSTEM.md` or equivalent)
2. **Load** the game's style guide (UI must match the game's visual identity)
3. **Review** the screen spec or UI flow document (if one exists)
4. **Identify** the engine's UI system (Godot Theme, Unreal UMG, etc.)
5. **Check** cost tier and select acquisition method

---

## GUI Asset Categories

### Theme Resources (Engine-Level)

**What:** The foundational UI styling system — colours, fonts, margins, component styles.

**Method:** Engine (Method 4) — always Tier 0. Godot's Theme system is the primary tool.

**Godot Theme production:**
1. Create a `Theme` resource (`.tres`)
2. Define `StyleBox` variants for each control state:
   - `StyleBoxFlat`: solid backgrounds with rounded corners, borders
   - `StyleBoxTexture`: textured panels from art pipeline
   - `StyleBoxEmpty`: invisible (for custom-drawn controls)
3. Set font overrides per control type
4. Set colour overrides per control type and state (normal, hover, pressed, disabled, focused)
5. Save theme; apply to root Control node for global effect

**Per-game theme personality:**

| Game style | Theme characteristics |
|-----------|---------------------|
| Sci-fi (ZW/AE) | Dark backgrounds, monospace fonts, faction-colour accents, sharp corners, thin borders |
| Grunge (RI/DynamicGO) | Distressed textures, organic fonts, high contrast, torn/rough edges, analog feel |
| Noir (SwordDistrict) | Dark with warm accent, jazz-club elegance, serif fonts, subtle gradients |
| Generic prototype | Godot default theme with colour overrides only |

### Buttons and Interactive Elements

**What:** Clickable/touchable UI elements with multiple visual states.

**Required states:** Normal, Hover, Pressed, Disabled, Focused

**Production approach per style:**

**Flat/geometric (sci-fi, modern):**
- Use `StyleBoxFlat` — no external assets needed (Tier 0)
- Configure: background colour, border colour, border width, corner radius
- Per-state variations: darken on hover, invert on press, desaturate on disable
- Add `AudioStreamPlayer` for click SFX

**Textured (grunge, hand-painted, ornate):**
1. Create button art at 3× display size (for quality)
2. Export as `NinePatchRect`-compatible PNG (define stretch margins)
3. Create one PNG per state (or one sheet with state regions)
4. Import into Godot as `StyleBoxTexture`
5. Set margin/padding in theme

**Icon buttons:**
- Button background (as above) + icon overlay
- Icon should be separate asset for reuse
- Use `TextureButton` in Godot for image-only buttons

### Panels and Containers

**What:** Background containers for grouping UI elements — dialogue boxes, inventory panels, stat sheets.

**Production approach:**

**NinePatch panels (most common):**
1. Design the panel art with clear corner and edge regions
2. Export as PNG
3. Import as `NinePatchRect` — set axis stretch margins
4. The center stretches; corners and edges stay fixed
5. This allows one asset to work at any size

**Panel art guidelines per style:**
- Sci-fi: dark metallic plate with subtle scan-line texture, thin luminous border
- Grunge: torn paper, cardboard, photocopied texture, hand-drawn border
- Noir: smoky glass, dark wood, brass trim, art deco frames

### Fonts

**What:** Typography for all UI text — headings, body, HUD numbers, dialogue.

**Method ranking:**
1. **Free (Method 5)** — Google Fonts (OFL licensed, huge selection) — always start here
2. **Engine (Method 4)** — System fonts or Godot-bundled fallbacks
3. **Paid (Method 6)** — Commercial foundries for distinctive fonts; check game embedding license

**Font selection per game style:**

| Style | Heading font | Body font | HUD/numbers |
|-------|-------------|-----------|-------------|
| Sci-fi military | Monospace, condensed (Share Tech Mono, JetBrains Mono) | Same or clean sans (Inter) | Tabular monospace |
| 90s grunge | Distressed/hand-written (Permanent Marker, Special Elite) | Typewriter (Courier Prime) | Industrial stencil (Stencil, Oswald) |
| Noir/jazz | Art deco serif (Playfair Display, Cinzel) | Readable serif (Lora, Crimson Text) | Clean serif or monospace |
| Fantasy | Decorative serif (MedievalSharp, UnifrakturMaguntia) | Readable serif (EB Garamond) | Clean serif |
| Pixel art | Pixel font (Press Start 2P, Silkscreen) | Same | Same |

**Godot font setup:**
1. Download `.ttf` or `.otf` from Google Fonts
2. Place in `assets/fonts/`
3. Create `FontFile` resource in Godot (`.tres`)
4. Set size, antialiasing, hinting
5. Assign to Theme font overrides
6. For pixel fonts: disable antialiasing and hinting; set font size to exact pixel multiple

### HUD Elements

**What:** In-game overlay — health bars, minimaps, score displays, status indicators.

**Design principles:**
- **Readability over style.** HUD must be instantly legible during gameplay.
- **Minimal footprint.** HUD should not obscure gameplay.
- **Consistent position.** Players build spatial memory for HUD elements.
- **Style-appropriate chrome.** The HUD frame/border matches the game's visual identity; the data content is always clear.

**Common HUD components:**
| Component | Godot implementation | Art needed |
|-----------|---------------------|-----------|
| Health bar | `ProgressBar` or custom `Control` | Bar texture, fill texture, frame texture |
| Minimap | `SubViewport` + `TextureRect` | Frame texture, icon sprites |
| Score/timer | `Label` with font | None (font only) |
| Status icons | `TextureRect` in `HBoxContainer` | Icon sprites per status effect |
| Resource bar | `ProgressBar` with custom style | Bar textures per resource type |

**Health bar art production:**
1. Design three layers: background (empty), fill (health), frame (border)
2. Export as separate PNGs
3. Use `TextureProgressBar` in Godot:
   - `texture_under`: background
   - `texture_progress`: fill (stretches/fills)
   - `texture_over`: frame
4. Alternative: custom shader for animated/textured fill

### Icons (UI)

**What:** Small pictographic elements for items, abilities, status effects, navigation.

**Method ranking:**
1. **Free (Method 5)** — game-icons.net (3800+ CC-BY 3.0 game icons)
2. **Manual (Inkscape)** — SVG creation for custom icons
3. **API/Local AI** — Generate icon sets in batch; post-process to consistent size/palette
4. **Engine** — Simple geometric icons drawn in code

**game-icons.net workflow (Tier 0):**
1. Browse by category or search
2. Download SVG
3. Customise in Inkscape: recolour to match game palette, adjust stroke weight
4. Export as PNG at target resolution (32×32, 48×48, 64×64)
5. Record attribution in `docs/ATTRIBUTIONS.md` (CC-BY 3.0 requires credit)

**Icon consistency rules:**
- All icons in a set must share the same: line weight, padding, colour treatment
- Use a common template/artboard in Inkscape for consistency
- Test at smallest display size — icon must be recognisable at 24×24 or 32×32

---

## Responsive Design Considerations

Games may run at different resolutions. UI assets must handle scaling:

**Stretch modes in Godot:**
| Mode | Use case |
|------|---------|
| `canvas_items` | 2D pixel art games — integer scaling, crisp pixels |
| `viewport` | Consistent look regardless of window size |
| Custom anchors | Responsive layout — elements anchor to screen edges/corners |

**Asset resolution strategy:**
- Design at the highest target resolution
- Use `NinePatchRect` for all stretchable elements
- Use `AspectRatioContainer` for elements that must maintain proportions
- Test at: minimum resolution, target resolution, ultrawide

---

## Accessibility in GUI Design

Even if the game's style guide calls for low contrast or small text:

- [ ] Text has minimum 4.5:1 contrast ratio against background (WCAG AA)
- [ ] Interactive elements have minimum 44×44 pixel touch target
- [ ] Colour is not the ONLY indicator of state (add shape, icon, or text)
- [ ] Font size is legible at target viewing distance
- [ ] Focus indicators are visible for keyboard/controller navigation

If the style guide conflicts with accessibility, create an "accessibility mode" toggle that overrides:
- Higher contrast
- Larger fonts
- Additional state indicators

---

## Post-Production Pipeline

```
1. RAW GUI ASSET (any method output)
   ↓
2. PALETTE ALIGNMENT
   - Match exact hex values from game's UI colour system
   - Verify against both light and dark backgrounds
   ↓
3. SLICING (for NinePatch)
   - Define stretch margins
   - Test at minimum and maximum expected sizes
   ↓
4. STATE VARIANTS
   - Create all required states (normal, hover, pressed, disabled, focused)
   - Verify visual distinction between states
   ↓
5. ENGINE INTEGRATION
   - Import into Godot Theme
   - Apply to test scene with all control types
   - Verify at target resolution(s)
   ↓
6. ACCESSIBILITY CHECK
   - Contrast ratios
   - Touch targets
   - Colour-independence
   ↓
7. STYLE COMPLIANCE GATE
   ↓
8. ASSET CATALOG ENTRY
```

---

## Prototyping vs. Ship UI

### Prototype (Tier 0)
- Godot default theme with colour overrides
- Google Fonts for typography
- Placeholder rectangles for panels
- Coloured rectangles for buttons
- Text labels for everything else
- **Goal:** functional, not pretty

### Ship (Tier 1-2)
- Custom Theme with `StyleBox` variants per state
- NinePatch panels matching game's visual identity
- Custom health bars, progress indicators
- Polished icon set
- Animated transitions (fade, slide, bounce)
- SFX on all interactions
- **Goal:** immersive, consistent with game world
