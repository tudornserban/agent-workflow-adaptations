---
name: asset-cost-optimization
description: Cost tracking, budget tiering, and optimization framework for game asset production. Ensures every acquisition decision documents cost and zero-cost alternatives. Use when planning asset production batches or auditing asset spend.
---

# Asset Cost Optimization

This skill provides the framework for cost-aware asset production. Every asset decision must be defensible — if money is spent, the zero-cost alternative and its trade-offs must be documented.

## Cost Tier Definitions

| Tier | Monthly budget | Per-asset range | Target phase |
|------|---------------|-----------------|-------------|
| **Tier 0 — Zero** | $0 | $0 | Prototype, early development |
| **Tier 1 — Subscription** | $10–$50/month | $0–$0.50 amortised | Pre-production, style exploration |
| **Tier 2 — Per-Asset** | $50–$200/month | $0.02–$5 per asset | Production |
| **Tier 3 — Production** | $200+/month | $5–$500+ per batch | Polish, marketing, launch |

---

## The Zero-Cost Mandate (Asset Class Level)

**For every asset CLASS at Tier 1+, document the Tier 0 alternative.**

Cost analysis happens at the **class level** — during the ACPP (Asset Class Production Plan)
phase of the creative workflow — not per individual asset. This avoids micro-documentation
overhead while ensuring every spending decision is deliberate.

The Creative Production Coordinator performs this analysis as part of the ACPP. Format:

```markdown
## Class Cost Analysis: <class_id>

**Class:** <e.g., "Faction Unit Sprites (12 sprites)">
**Method chosen:** <method> at Tier <N>
**Estimated class cost:** $<total>
**Budget ceiling (from ARB):** $<amount>

### Tier 0 Alternative
**Method:** <zero-cost method>
**Tools:** <specific tools>
**What Tier 0 sacrifices:**
  - <quality trade-off — be specific about what looks/sounds worse>
  - <time trade-off — how much longer>
  - <capability trade-off — what's impossible at Tier 0>
**Is Tier 0 acceptable for this class?** YES / NO
**If NO, why:** <specific reason>

### Tier comparison for this class
| Tier | Method | Est. cost | Quality | Time | Recommended? |
|------|--------|-----------|---------|------|-------------|
| 0 | <method> | $0 | <quality> | <time> | <yes/no + why> |
| 1 | <method> | $X | <quality> | <time> | <yes/no + why> |
| 2 | <method> | $X | <quality> | <time> | <yes/no + why> |
```

**Individual asset costs** are still recorded in the ADR (Asset Delivery Record) after
production, but the planning and justification happens at the class level.

Example:
```markdown
## Class Cost Analysis: faction-unit-sprites

**Class:** Faction Unit Sprites (12 sprites, 3 states each = 36 animation sets)
**Method chosen:** Godot (or target engine) procedural export at Tier 0
**Estimated class cost:** $0
**Budget ceiling (from ARB):** $20

### Tier 0 Alternative
This IS the Tier 0 approach. Engine-native procedural generation + `save_png` / texture capture — no paid APIs.

### Tier comparison for this class
| Tier | Method | Est. cost | Quality | Time | Recommended? |
|------|--------|-----------|---------|------|-------------|
| 0 | Engine procedural batch export (e.g. Godot) | $0 | Medium-high (procedural) | 2-3hr | ✅ Preferred for Godot games |
| 0 | Stable Diffusion local | $0 | High (if GPU available) | 4hr + setup | Only if GPU available |
| 2 | Stability AI API | $0.96 (12×$0.08) | High | 1hr | Unnecessary — Tier 0 sufficient |
```

---

## Cost-Per-Category Benchmarks

Reference costs to evaluate whether spending is reasonable:

### Visual Assets (2D)
| Asset type | Tier 0 approach | Tier 0 time | Tier 2 cost | Tier 3 cost |
|-----------|-----------------|-------------|-------------|-------------|
| Concept art | SD local / Krita | 30min–2hr | $0.04–$0.20 (API) | $50–$200 (commission) |
| Sprite | SD local + LoRA | 15min | $0.02–$0.08 (API) | $20–$100 (artist) |
| Portrait | SD local + IP-Adapter | 20min | $0.04–$0.20 (API) | $50–$150 (artist) |
| Texture (tiling) | SD local + tiling workflow | 15min | $0.02–$0.05 (API) | $10–$30 (texture pack) |
| Icon | game-icons.net + recolour | 10min | $0.02 (API) | $5–$15 (icon pack) |

### Audio
| Asset type | Tier 0 approach | Tier 0 time | Tier 2 cost | Tier 3 cost |
|-----------|-----------------|-------------|-------------|-------------|
| SFX (single) | Freesound.org + Audacity | 15min | $0.01–$0.05 (API) | $1–$10 (AudioJungle) |
| Ambient loop | Freesound.org layering | 30min | $0.05–$0.20 (API) | $5–$20 (pack) |
| Music track | MusicGen local / LMMS | 1–4hr | $0.05–$0.50 (Suno) | $50–$500 (composer) |
| Voice line | Bark/Coqui TTS local | 10min | $0.02–$0.18/1Kchars (ElevenLabs) | $100+ (voice actor) |

### 3D
| Asset type | Tier 0 approach | Tier 0 time | Tier 2 cost | Tier 3 cost |
|-----------|-----------------|-------------|-------------|-------------|
| Simple prop | Blender + Poly Haven base | 1hr | $5–$20 (marketplace) | $50–$200 (modeller) |
| Character model | Blender + Mixamo rig | 4–8hr | $20–$100 (marketplace) | $200–$1000 (modeller) |
| Environment | Blender + Poly Haven assets | 2–8hr | $15–$50 (pack) | $100–$500 (artist) |

### Animation
| Asset type | Tier 0 approach | Tier 0 time | Tier 2 cost | Tier 3 cost |
|-----------|-----------------|-------------|-------------|-------------|
| Sprite animation | Krita/Aseprite frame-by-frame | 1–4hr | N/A (usually manual) | $50–$200 (animator) |
| Skeletal animation | Mixamo + Blender | 30min–2hr | $10–$30 (pack) | $100–$300 (animator) |
| Particle effect | Godot GPUParticles | 15–30min | N/A (engine built-in) | N/A |

### Video / Cutscene
| Asset type | Tier 0 approach | Tier 0 time | Tier 2 cost | Tier 3 cost |
|-----------|-----------------|-------------|-------------|-------------|
| In-engine cutscene | Godot AnimationPlayer | 2–8hr | N/A (engine) | N/A |
| Pre-rendered (10s) | CogVideoX local (24GB GPU) | 30min | $0.50–$5 (Runway) | $500+ (studio) |
| Story sequence | 2D art slideshow + text | 1hr per scene | $0.20–$1 per frame (API) | $200+ (artist) |

---

## Budget Planning Template

At the start of each project phase, fill in:

```markdown
# Asset Budget: <game> — <phase>

**Phase:** Prototype | Pre-Production | Production | Polish
**Duration:** <weeks/months>
**Total budget:** $<amount>

## Allocation

| Category | Asset count (est.) | Method | Tier | Est. cost |
|----------|-------------------|--------|------|-----------|
| **LoRA training** | — | Rented GPU (RunPod) | 1 | $2.00 (compute) |
| LoRA training data | 30 images | Existing assets + AI-generated | 0–1 | $0–$1.50 (curation only) |
| Sprites | 12 | SD + game LoRA (rented GPU) | 1 | $0.70 (1hr session) |
| Portraits | 12 | SD + game LoRA + IP-Adapter | 1 | $0.70 (same session) |
| SFX | 30 | Freesound.org | 0 | $0 |
| Music | 4 tracks | Suno | 1 | $8/month |
| UI kit | 1 | Godot Theme + free icons | 0 | $0 |
| **Total** | | | | **$12.90** |

## LoRA break-even
- LoRA investment: ~$3.50 (compute + data curation)
- API alternative for 24 images (sprites + portraits): 24 × $0.08 = $1.92
- LoRA is more expensive for THIS batch, but pays off on iteration + future classes
- After LoRA exists, generating 100 more images costs ~$0.70 (one rented GPU session)

## Risk
- If LoRA quality insufficient after first training, budget $2 for retrain with adjusted data
- Music may need professional mixing at Tier 3 ($200) for launch
```

---

## Cost Audit Checklist

Run periodically (monthly or per milestone):

- [ ] Every asset in the catalog has a recorded cost tier and actual cost
- [ ] Every Tier 1+ asset has a documented zero-cost alternative
- [ ] Total spend is within phase budget
- [ ] No duplicate purchases (same asset bought twice)
- [ ] Subscription services still in use (cancel unused subscriptions)
- [ ] LoRA investment amortised across enough assets to justify training data + compute cost
- [ ] Pre-made LoRA search was performed before custom training (cheaper if suitable one exists)
- [ ] Rented GPU sessions were batch-planned (no idle rental time)
- [ ] Free asset licenses are all compliant (no CC-NC in commercial project)

---

## Cost Optimization Strategies

### Strategy 1: Batch Generation
Generate multiple variants in a single API session or ComfyUI batch. Per-asset cost drops significantly.
- SD local: generate 50 sprites in one batch instead of 1-at-a-time
- API: use batch endpoints where available (Stability AI batch, Suno extend)

### Strategy 2: LoRA as a Class-Level Investment

A style LoRA is the single best investment for style consistency and character permanence.
The costs:

| Component | Cost | One-time? |
|-----------|------|-----------|
| Training data curation (15–50 images) | 2–8 hours of effort | Yes |
| Compute (rented GPU) | $0.50–$3.00 per training run | Per training attempt |
| Pre-made LoRA (Civitai/HuggingFace) | $0 (most are free) | Yes |
| Total typical investment | $1–$10 + curation time | Yes |

**Break-even analysis:** If API generation costs $0.04/image, a $3 LoRA training run
breaks even at 75 images. Most asset classes exceed this easily.

**When to invest in LoRA:**
- The game's visual style is locked (don't train before style decisions are final)
- You need 20+ assets in the same style (comfortable ROI)
- Character permanence is critical (LoRA >> prompt-only for consistency)
- You plan to iterate (marginal generation cost drops to near zero after training)

**When NOT to invest:**
- Style is still being explored (waste of training data curation effort)
- Asset class is < 10 items (API generation may be cheaper)
- The asset class is audio (LoRA is visual; audio uses different techniques)

The ACPP should include the LoRA cost estimation template from the `asset-acquisition-methods`
skill whenever LoRA is part of the plan.

### Strategy 3: Source-and-Modify over Generate
For assets where style compliance requires heavy modification anyway:
- Free base + modification is often faster than generating from scratch
- E.g., Poly Haven 3D model + retexture is faster than Meshy generation + cleanup

### Strategy 4: Tier Escalation by Quality Band
```
Placeholder assets → Tier 0 (always)
Development assets → Tier 0–1 (save money for iteration)
Ship assets → Tier 1–2 (quality matters)
Marketing/trailer → Tier 2–3 (public-facing, justify spend)
```

### Strategy 5: Cross-Game Asset Sharing
In shared universes, produce assets once at the universe level:
- Zodiac Military: faction palettes, glyph assets, base chassis shapes shared between AE and ZW
- Grunge Fantasy: faction colour definitions, atmospheric textures shared between RI and DynamicGO
- Per-game adaptations are modifications, not full re-generations

---

## Spend Tracking Format

Maintain a running spend log at `docs/assets/SPEND_LOG.md`:

```markdown
# Asset Spend Log

| Date | Asset ID | Method | Tool | Tier | Cost | Running total |
|------|----------|--------|------|------|------|---------------|
| 2026-03-19 | aries-sprite | API | Stability AI | 2 | $0.04 | $0.04 |
| 2026-03-19 | taurus-sprite | API | Stability AI | 2 | $0.04 | $0.08 |
| 2026-03-20 | combat-sfx-pack | Free | Freesound.org | 0 | $0.00 | $0.08 |
| 2026-03-21 | suno-subscription | Sub | Suno | 1 | $8.00 | $8.08 |
```
