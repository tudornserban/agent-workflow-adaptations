---
name: audio-and-cutscene-assets
description: SFX, ambient, adaptive music stems, expressive voice, Stylised 2D Cutscene Patterns A-G, and modern image-to-video workflows.
---

# Audio & Cutscene Assets

## When to Use
Load when `creative-producer` produces SFX, ambient beds, adaptive BGM stems, voice lines, trailers, or in-game cutscenes.

## Audio Production
- **SFX & Foley:** Layer transient + body + tail; export mono WAV/OGG for 3D positional SFX with zero leading silence and 3+ pitch/variation variants for frequent combat actions.
- **Adaptive Music & Stems:** Generate or compose loop-clean stems (e.g., *exploration*, *tension*, *combat*) at identical BPM and bar length so engines crossfade seamlessly.
- **Voice:** Use expressive TTS/voice synthesis with consistent character voice profiles; keep clean dry stems before applying radio/helmet EQ.
- **Loudness & Mastering:** Normalize BGM to `-14` to `-16 LUFS`, true peak `<= -1 dBTP`; verify via FFmpeg `loudnorm` / `ebur128`.

## Stylised 2D Cutscene Patterns (A–G) & Modern Video
Select the cheapest pattern that hits the emotional beat:
- **Pattern A — Stills + Ken Burns:** High-impact painted stills with slow pan/zoom and VO/captions.
- **Pattern B — Multi-Layer Parallax:** Foreground/midground/background separated for 2.5D camera drift.
- **Pattern C — Comic / Graphic Novel Panels:** Sequential panel reveals with ink wipes and SFX punch-ins.
- **Pattern D — Motion-Rigged Dialogue Portraits:** Expressive portrait swaps + subtle breathing/blink rigs over UI dialogue boxes.
- **Pattern E — In-Engine Sprite / Camera Choreo:** Real gameplay actors scripted on deterministic timelines (zero video bloat).
- **Pattern F — Hybrid Video-to-Stylised:** Short clips from image-to-video models **or live-action footage** (reference, mocap, traced/propagated 2D) posterized/style-transferred to match the art bible; consent, cloud gates, and rotoscope manifest fields live in [`rotoscope-and-video-assets`](../rotoscope-and-video-assets/SKILL.md).
- **Pattern G — Full Animated Sequence:** Reserved for key trailers or milestone beats where class cost analysis justifies the budget.
