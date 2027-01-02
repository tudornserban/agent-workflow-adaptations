---
name: asset-quality-and-permanence
description: Automated Tier-1 technical gate, Tier-2 multimodal LLM style compliance inspection, and Dual-Level Universe<->Game character permanence.
---

# Asset Quality & Character Permanence

## When to Use
Run on every Pilot (mandatory) and Batch delivery before `creative-producer` marks any asset gate ready.

## Tier-1 Technical Gate (Automated / Objective)
- **2D / GUI:** Exact target dimensions (or power-of-two where required), clean alpha channel (no fringe/halo), sRGB/linear color space consistency, crisp pixel/vector edges, naming convention match.
- **3D / Animation:** Polycount within LOD budget, clean non-manifold/normal check, consistent scale & +Z/+Y engine forward axis, UV unwrap without unintended overlaps, clean skeletal weights & root motion.
- **Audio:** Clean loop points (zero clicks/pops), target loudness (`-14` to `-16 LUFS` BGM, `-1 dBTP` true-peak ceiling), mono for 3D positional SFX, stereo for BGM/UI.
- **Provenance:** Recorded source/license/generation method; zero uncleared third-party IP.
- **Rotoscope (when `rotoscope:` present):** Consent cleared for declared uses; temporal consistency flags resolved; silhouette and anti–AI-look Tier-2 checks per [`rotoscope-and-video-assets`](../rotoscope-and-video-assets/SKILL.md); human passes per `review.human_review_policy` unless an explicit waiver is recorded.

## Tier-2 Style Compliance (Multimodal Inspection + Human Pilot)
1. Inspect pilot renders alongside the title's style bible and palette swatches using a multimodal LLM to catch palette drift, line-weight mismatch, lighting inconsistency, and unreadable silhouettes at gameplay zoom.
2. Check faction/team readability independent of color alone (shape, silhouette, iconography).
3. Present pilot + defects fixed to the human director before scaling to batch.

## Dual-Level Character Permanence
- **Universe Level (Shared Canon):** Immutable visual DNA for shared-universe characters (e.g., *Zodiac Military* shared between `ZodiacWars` and `AscendantExpanse`) — silhouette, signature markings, age/proportions, core color anchors.
- **Game Level (Title Adaptation):** Engine-specific perspective, shader, pixel/paint treatment, and rig adapted to one title without contradicting Universe canon. Never silently alter Universe canon inside a single game's asset batch.
