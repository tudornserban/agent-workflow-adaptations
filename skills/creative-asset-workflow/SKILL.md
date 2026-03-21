---
name: creative-asset-workflow
description: >
  The creative production workflow — a separate coordination system for the art/audio/animation
  side. Defines the inter-department communication protocol between Game Design (requirements)
  and Creative Production (style constraints + deliverables), the asset class planning phase,
  and the creative iteration loops. Use when orchestrating asset production across departments.
---

# Creative Asset Workflow

The code loop has its own state machine (SPEC_ACCEPTED → FEATURE_READY). The creative side
needs its own coordination system — not a copy of the code loop, but a workflow designed for
the fundamentally different rhythm of creative production.

This skill defines that workflow, including the **data format layer** for regulated
inter-department communication.

---

## 1. Why a Separate Creative Workflow

Creative asset production differs from code production:

| Code production | Creative production |
|----------------|-------------------|
| Deterministic tests (pass/fail) | Subjective quality (does it *feel* right?) |
| Single correct implementation | Multiple valid interpretations of a brief |
| Fast iteration (compile, run, verify) | Slow iteration (generate, review, regenerate) |
| One department (engineering) | Two departments talking (design ↔ art) |
| Linear state machine | Iterative convergence with feedback loops |

The code loop's state machine doesn't fit. Creative production needs:
- A **planning phase** where asset classes are defined and costed before any production
- A **regulated communication channel** between departments
- **Iteration loops** with clear convergence criteria
- **Batch production** after a class is approved, not one asset at a time

---

## 2. The Creative Production Pipeline

```
┌─────────────────────────────────────────────────────────────────┐
│  GAME DESIGN DEPARTMENT                                         │
│  Game Design Agent  ·  Lore Agent  ·  Feature Planner           │
│                                                                 │
│  Produces: Asset Requirement Briefs (ARBs)                      │
│  "We need these assets to make the game work"                   │
└──────────────────────┬──────────────────────────────────────────┘
                       │ ARBs (downstream)
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  CREATIVE PRODUCTION COORDINATOR                                │
│  Receives ARBs from Design + SCBs from Art Direction            │
│  Merges them into Asset Class Production Plans (ACPPs)          │
│  Routes plans to the right production agents                    │
│  Manages iteration loops and convergence                        │
└──────────────────────┬──────────────────┬───────────────────────┘
                       │                  ▲
                       │ ACPPs            │ SCBs (upstream)
                       ▼                  │
┌──────────────────────────────┐  ┌───────┴───────────────────────┐
│  PRODUCTION AGENTS           │  │  ART DIRECTION DEPARTMENT     │
│  Visual · Audio · Animation  │  │  Art Direction Agent           │
│  GUI · Cutscene · 3D         │  │  UX/UI Design Agent            │
│                              │  │                               │
│  Execute ACPPs               │  │  Produces: Style Constraint   │
│  Deliver via ADRs            │  │  Briefs (SCBs)                │
└──────────────────────┬───────┘  │  "Here's how it should        │
                       │          │   look/sound given our style"  │
                       │ ADRs     └───────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  VALIDATION                                                     │
│  Style Compliance Gate  ·  Character Permanence Check            │
│  Art Direction Review  ·  Design Fit Review                     │
│                                                                 │
│  Pass → Asset Catalog + assets_ready flag                       │
│  Fail → Iteration loop (back to Production with feedback)       │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3. The Data Format Layer

Three document types regulate inter-department communication. Each has a defined schema
so agents know exactly what to produce and consume.

### 3.1 Asset Requirement Brief (ARB)

**Direction:** Game Design → Creative Production  
**Author:** Game Design Agent, Feature Planner, or Lore Agent  
**Purpose:** "Here's what we need and why"

**Location:** `docs/asset-briefs/requirements/<class_id>-arb.md`

```markdown
# Asset Requirement Brief: <class_id>

> **Author:** <agent or human>
> **Date:** <date>
> **Priority:** critical | high | medium | low
> **Blocks:** <feature_id or epic_id that needs these assets>

## 1. Gameplay Context

<Why do we need these assets? What gameplay purpose do they serve?
What player experience are we trying to create?>

## 2. Asset Class Definition

- **Class name:** <e.g., "Faction Unit Sprites", "Combat SFX Pack", "Main Menu UI Kit">
- **Medium:** visual | audio | animation | gui | cutscene | 3d
- **Count:** <how many individual assets in this class>
- **Enumeration:**
  - <asset_1>: <brief description>
  - <asset_2>: <brief description>
  - ...

## 3. Functional Requirements

<What must each asset DO from a gameplay perspective?>

- **States/variants required:** <e.g., idle, attack, death for sprites>
- **Interactivity:** <does the player interact with this? how?>
- **Information conveyed:** <what must the player understand from seeing/hearing this?>
- **Gameplay constraints:** <size on screen, audio mix priority, response time>

## 4. Narrative/Lore Constraints

<What narrative or lore elements must be respected?>

- **Faction identity:** <which faction(s), what should they convey>
- **Tone:** <serious, humorous, ominous, triumphant>
- **Lore references:** <specific lore elements that must be represented>
- **Character permanence:** <entity IDs from character sheets, if applicable>

## 5. Technical Constraints

- **Format:** <PNG, OGG, glTF, etc.>
- **Resolution/dimensions:** <target size>
- **Performance budget:** <memory, file size, polygon count>
- **Engine target:** <Godot 4.4, Unreal 5, etc.> — use **browser HTML/Canvas** only for non-shipping prototypes, not as the Godot PNG delivery path

## 6. Acceptance Criteria

<How will we know these assets are correct from a gameplay perspective?>

- [ ] <criterion 1>
- [ ] <criterion 2>
- [ ] <criterion 3>

## 7. Budget Allocation

- **Cost tier:** 0 | 1 | 2 | 3
- **Budget ceiling for this class:** $<amount>
- **Flexibility:** <can we go one tier higher if quality insufficient at this tier?>
```

### 3.2 Style Constraint Brief (SCB)

**Direction:** Art Direction → Creative Production  
**Author:** Art Direction Agent, UX/UI Design Agent, or Audio Style Agent  
**Purpose:** "Here's how it should look/sound given our style"

**Location:** `docs/asset-briefs/style/<class_id>-scb.md`

```markdown
# Style Constraint Brief: <class_id>

> **Author:** <agent or human>
> **Date:** <date>
> **Responds to ARB:** <class_id>-arb.md

## 1. Style Guide Reference

- **Primary style doc:** <path to ART_DIRECTION.md or AUDIO_STYLE_GUIDE.md>
- **Relevant sections:** <specific sections of the style guide that apply>

## 2. Palette and Materials

### Visual
- **Primary colours:** [hex codes from style guide]
- **Accent colours:** [hex codes]
- **Forbidden colours:** [hex codes]
- **Texture treatment:** <smooth, gritty, pixelated, hand-painted, etc.>
- **Line quality:** <clean, rough, sketchy, absent, etc.>

### Audio
- **Sonic palette:** <instruments, synths, processing>
- **Frequency emphasis:** <bass-heavy, mid-focused, bright, etc.>
- **Processing style:** <clean, distorted, reverberant, lo-fi, etc.>

## 3. Shape Language / Motion Language

- **Shape grammar:** <angular, organic, geometric — per faction if applicable>
- **Motion quality:** <for animations: snappy, flowing, mechanical, erratic>
- **Timing:** <fast, slow, rhythmic, irregular>

## 4. Mood and Atmosphere

- **Emotional target:** <what should the player feel when seeing/hearing this>
- **Reference touchstones:** <other games, films, music that capture the mood>
- **What this is NOT:** <common misinterpretations to avoid>

## 5. Anti-Patterns (MUST NOT)

- ❌ <specific thing that violates the style>
- ❌ <another violation>
- ❌ <another violation>

## 6. Per-Item Style Notes

<For each item enumerated in the ARB, any specific style guidance:>

| Asset | Style notes |
|-------|------------|
| <asset_1> | <specific visual/audio direction> |
| <asset_2> | <specific notes> |

## 7. Reference Assets

- **Existing approved assets in this style:** <paths to assets that are "correct">
- **External references:** <URLs or descriptions of external reference material>
- **Character sheets:** <paths to character sheets for persistent entities>

## 8. Prompt Guidance (for AI generation)

<If AI generation is likely, provide prompt scaffolding:>

### Positive prompt elements
```
<style keywords, mood keywords, technical keywords that work for this style>
```

### Negative prompt elements
```
<keywords to exclude>
```

### Tool-specific notes
- **Midjourney:** <--sref, --stylize, --no recommendations>
- **Stable Diffusion:** <LoRA, checkpoint, sampler recommendations>
- **Suno/music:** <genre tags, instrument tags, mood tags>
```

### 3.3 Asset Delivery Record (ADR)

**Direction:** Creative Production → Validation → Integration  
**Author:** Production agents  
**Purpose:** "Here's what we made, here's how it was made, here's how it checks out"

**Location:** `docs/asset-briefs/delivery/<class_id>-adr.md`

```markdown
# Asset Delivery Record: <class_id>

> **Date:** <date>
> **Responding to ARB:** <class_id>-arb.md
> **Constrained by SCB:** <class_id>-scb.md
> **Production agent:** <agent name>

## 1. Delivery Summary

| Asset | File path | Method | Cost | License |
|-------|-----------|--------|------|---------|
| <asset_1> | `assets/...` | <method> | $X.XX | <license> |
| <asset_2> | `assets/...` | <method> | $X.XX | <license> |
| ... | | | | |

**Total class cost:** $X.XX  
**Budget ceiling was:** $X.XX  
**Cost tier used:** <tier>

## 2. Method Rationale

<Why this acquisition method was chosen for this class.
What alternatives were considered at the class level.>

### Alternative considered
- **Method:** <alternative>
- **Estimated cost:** $X.XX
- **Quality trade-off:** <what would be sacrificed>
- **Why rejected:** <specific reason>

## 3. Compliance Summary

| Asset | Technical | Style | Permanence | Overall |
|-------|-----------|-------|------------|---------|
| <asset_1> | ✅ | ✅ | ✅ | PASS |
| <asset_2> | ✅ | ⚠️ minor | N/A | PASS |

<Detail any warnings or known limitations.>

## 4. Iteration History

<How many iteration cycles were needed? What changed?>

- **Iteration 1:** <what was produced, what failed>
- **Iteration 2:** <adjustments, result>
- **Final:** <what shipped>

## 5. Character Sheet Updates

<If character sheets were created or modified during production:>

- Created: <entity_id> — <path>
- Updated: <entity_id> — <what changed>

## 6. Feedback Requested

<Any unresolved questions for Game Design or Art Direction:>

- For Game Design: <question about gameplay fit>
- For Art Direction: <question about style interpretation>
```

---

## 4. The Creative Production Coordinator

The coordinator is the agent that orchestrates the creative workflow. It does not produce
assets itself — it merges inputs, plans production, routes work, and manages iteration.

### Coordinator Responsibilities

1. **Receive** ARBs from Game Design and SCBs from Art Direction
2. **Merge** them into Asset Class Production Plans (ACPPs)
3. **Cost-analyse** the ACPP at the class level (not per-asset)
4. **Route** the ACPP to the appropriate production agent(s)
5. **Monitor** production progress
6. **Manage** iteration loops when validation fails
7. **Declare** asset class complete and set `*_assets_ready` flag

### The Asset Class Production Plan (ACPP)

The coordinator produces this internal document that combines the ARB and SCB:

```markdown
# Asset Class Production Plan: <class_id>

## Inputs
- ARB: <path>
- SCB: <path>

## Production Assignment
- **Agent:** <which production agent>
- **Method:** <acquisition method chosen>
- **Rationale:** <why this method for this class>

## Cost Plan
- **Tier:** <tier>
- **Estimated per-asset cost:** $X.XX
- **Estimated class total:** $X.XX
- **Budget ceiling:** $X.XX (from ARB)
- **Alternative method:** <what we'd do if budget were different>
- **Alternative sacrifice:** <what we'd lose>

## Production Sequence
1. <First batch or pilot asset>
2. <Review pilot against both ARB acceptance criteria and SCB style>
3. <Produce remaining assets using validated approach>
4. <Final batch validation>

## Convergence Criteria
- Max iterations: <N> (escalate to human after this)
- Style compliance: all Tier 2 checks pass
- Design acceptance: ARB acceptance criteria met
- Permanence: all character sheets consulted and verified
```

### Coordinator Decision Tree

```
1. ARB arrives from Game Design
   ↓
2. Does an SCB exist for this class?
   NO  → Request SCB from Art Direction Agent
   YES → Proceed
   ↓
3. Merge ARB + SCB → ACPP
   ↓
4. Cost analysis at class level:
   - Can we meet quality at Tier 0?
     YES → Plan Tier 0 production
     NO  → What's the minimum tier for acceptable quality?
           Document what Tier 0 sacrifices
   ↓
5. Human review of ACPP (for Tier 2+ or high-priority classes)
   ↓
6. Route to production agent
   ↓
7. Production agent delivers pilot asset(s)
   ↓
8. Validation:
   a. Style compliance gate → pass/fail
   b. ARB acceptance criteria → pass/fail
   c. If character permanence applies → pass/fail
   ↓
9. All pass?
   YES → Production agent completes the class batch
   NO  → Generate feedback:
         - Style failure → feedback to Production (with SCB reference)
         - Design failure → feedback to Game Design (ARB may need revision)
         - Permanence failure → feedback to Production (with character sheet)
         - Iteration count++
         - If iteration count > max → escalate to human
   ↓
10. Batch complete → ADR produced → assets_ready flag set
```

---

## 5. Feedback Loops

The creative workflow has explicit feedback channels. Each feedback type has a defined format.

### 5.1 Production → Art Direction: Style Clarification Request

When the production agent encounters ambiguity in the SCB:

```markdown
# Style Clarification Request: <class_id>

**From:** <production agent>
**To:** Art Direction Agent
**Regarding SCB:** <class_id>-scb.md

## Question
<Specific question about style interpretation>

## Context
<What we tried and why it was ambiguous>

## Options
A. <Interpretation A — with example>
B. <Interpretation B — with example>

## Our recommendation: <A or B, with reasoning>
```

### 5.2 Production → Game Design: Requirement Clarification Request

When the production agent encounters ambiguity in the ARB:

```markdown
# Requirement Clarification Request: <class_id>

**From:** <production agent>
**To:** Game Design Agent
**Regarding ARB:** <class_id>-arb.md

## Question
<Specific question about gameplay requirements>

## Impact
<How the answer changes what we produce>
```

### 5.3 Art Direction → Production: Style Feedback

After reviewing a delivered asset or pilot:

```markdown
# Style Feedback: <class_id> — Iteration <N>

**From:** Art Direction Agent
**To:** <production agent>

## Overall assessment: APPROVE | REVISE | REJECT

## Per-asset notes
| Asset | Verdict | Issue | Fix guidance |
|-------|---------|-------|-------------|
| <asset_1> | ✅ | — | — |
| <asset_2> | ⚠️ | <issue> | <how to fix> |

## Style drift detected
<If applicable — where the asset diverges from the SCB>

## Updated prompt guidance
<If AI generation, revised prompt elements to try>
```

### 5.4 Game Design → Production: Design Fit Feedback

After reviewing delivered assets for gameplay suitability:

```markdown
# Design Fit Feedback: <class_id> — Iteration <N>

**From:** Game Design Agent
**To:** <production agent>

## Gameplay assessment: APPROVE | REVISE | REJECT

## Per-asset notes
| Asset | Fits gameplay? | Issue | Suggestion |
|-------|---------------|-------|------------|
| <asset_1> | ✅ | — | — |
| <asset_2> | ❌ | <issue> | <what to change> |

## Requirement adjustment
<If the ARB itself needs revision based on what we learned>
```

---

## 6. Workflow States

The creative workflow does not use a linear state machine. It uses a **convergence loop**
per asset class:

```
          ┌──────────────────────────────────┐
          │                                  │
ARB + SCB → PLAN → PILOT → REVIEW → BATCH → DELIVER
                     ↑        │
                     └────────┘
                   (iteration loop)
```

**States per asset class:**

| State | Description |
|-------|-------------|
| `AWAITING_SCB` | ARB received, waiting for Art Direction to provide SCB |
| `PLANNING` | Coordinator merging ARB+SCB, cost analysis, method selection |
| `PLAN_REVIEW` | Human reviews ACPP (for high-tier or high-priority classes) |
| `PILOT_PRODUCTION` | Production agent creates first 1–3 assets as proof |
| `PILOT_REVIEW` | Art Direction + Game Design review the pilot |
| `BATCH_PRODUCTION` | Approved approach; producing remaining assets |
| `BATCH_VALIDATION` | Style compliance gate on full batch |
| `DELIVERED` | ADR filed, assets_ready flag set |
| `BLOCKED` | Waiting on clarification from Design or Art Direction |

---

## 7. Integration with the Code Loop

The creative workflow runs **in parallel** with or **ahead of** the code loop.
Communication points:

```
Creative Workflow                    Code Loop
─────────────────                    ─────────
                                     SPEC_ACCEPTED
ARB issued ←─────── Feature Planner identifies asset needs
SCB issued ←─────── Art Direction reads feature spec
PLANNING
PILOT
REVIEW
BATCH
DELIVERED ─────────→ assets_ready flag checked by Coordinator
                                     IMPLEMENTATION (assets available)
```

The Feature Planner should include an **asset dependency declaration** in the feature spec:

```markdown
## Asset Dependencies
- visual_assets_ready: Requires faction sprites (ARB: faction-sprites-arb)
- audio_assets_ready: Requires combat SFX (ARB: combat-sfx-arb)
- gui_assets_ready: None (using existing theme)
```

The coordinator checks these flags before allowing IMPLEMENTATION to proceed.

---

## 8. Example: Full Workflow Trace

**Scenario:** ZodiacWars needs 12 faction unit sprites.

1. **Game Design Agent** writes `faction-unit-sprites-arb.md`:
   - 12 sprites needed, one per zodiac sign
   - Must convey faction identity (element + modality)
   - Must have 3 states: idle, attack, death
   - Tier 1 budget ($20 ceiling)

2. **Art Direction Agent** writes `faction-unit-sprites-scb.md`:
   - References `ART_DIRECTION.md` (SMAC military sci-fi)
   - Shape grammar: Cardinal=circle, Fixed=hexagon, Mutable=diamond
   - Element colours from canonical palette
   - Anti-patterns: no faces, no magic glow, no cartoon
   - Provides prompt scaffolding for Stable Diffusion

3. **Creative Production Coordinator** merges into ACPP:
   - Method: **Engine-native procedural export** (e.g. Godot `Image` / `SubViewport` → PNG, Tier 0) when the game ships from that engine
   - Alternative: Stable Diffusion + post-process (Tier 0 with GPU, or Tier 2 via API)
   - Legacy note: browser HTML/Canvas was used on some prototypes; **do not** treat it as the canonical export path for Godot projects — use the engine batch exporter instead
   - Pilot: produce Aries (fire/cardinal) and Taurus (earth/fixed) first
   - Max 3 iterations before human escalation

4. **Visual Asset Agent** produces Aries and Taurus pilot sprites

5. **Art Direction Agent** reviews pilots:
   - Aries: ✅ — forward-swept chassis, orange palette, glyph present
   - Taurus: ⚠️ — hexagon too regular, needs more "planted" weight, rust accent undersaturated

6. **Visual Asset Agent** iterates on Taurus (iteration 2):
   - Wider base, visible stabiliser fins, deeper rust accent
   - Art Direction: ✅

7. **Visual Asset Agent** produces remaining 10 faction sprites using the validated approach

8. **Batch validation:** Style compliance gate on all 12

9. **ADR filed**, `visual_assets_ready: true` set

---

## 9. When to Skip the Full Workflow

Not every asset needs the full ARB→SCB→ACPP→pilot→review→batch cycle:

| Situation | Shortcut |
|-----------|----------|
| Single asset, low priority | Production agent reads style guide directly, delivers, runs gate |
| Existing approved pattern | Use previous ACPP as template, skip pilot phase |
| Placeholder/prototype assets | Skip SCB, skip style gate, mark as "placeholder" in catalog |
| Style guide is extremely detailed | SCB can reference style guide sections instead of duplicating |
| Asset class identical to previous game in universe | Reuse previous ACPP, adjust per-game adaptation section only |
| Godot 4.x game with procedural Tier-0 art | Use engine `tools/visual_asset_export/` (or equivalent); do not add browser canvas as the delivery step |

The coordinator decides when the full workflow is needed vs. when a shortcut suffices.
