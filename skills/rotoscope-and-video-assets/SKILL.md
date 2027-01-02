---
name: rotoscope-and-video-assets
description: Filmed-footage capture, consent, video-to-mocap and stylised 2D rotoscope pipelines, human checkpoints and review waivers, UE5/Godot export, and rotoscope quality gates.
---

# Rotoscope & Footage-Derived Assets

## When to Use
Load when `creative-producer`, `asset-planner`, or `art-director` plan or produce assets from **filmed footage**, **engine renders**, or **video-derived motion** (reference, mocap, traced/propagated 2D, vignettes, portraits, VFX plates, UI motion). Pair with `asset-quality-and-permanence` for gates.

Register footprint in `docs/art/asset-manifest.yaml` via optional `rotoscope:` block and `tags: [rotoscope]`. Suggested free-form `asset_class` values: `rotoscope_reference`, `rotoscope_motion`, `rotoscope_sprites`, `rotoscope_portraits`, `rotoscope_vignettes`, `rotoscope_vfx`, `rotoscope_ui` (no new `medium` enum required).

## Capture Guide (Generic)
- **Camera:** Phone or camera on a tripod; landscape; 1080p or 4K; 60 fps; lock focus, exposure, and white balance; HDR off; prefer main lens from ~3–4 m to limit distortion.
- **Scene:** Soft even light; plain contrasting backdrop; body-width margin around performer; plain fitted clothes that separate limbs; hide logos; no bystanders.
- **Takes:** 3–5 s per take; start with an A-pose; clap or hand signal for sync; safe stand-in props only.
- **Angles:** Side or ¾ for 2D tracing; level full-body for 3D mocap; match game camera only when tracing directly into that perspective.
- **Templates:** [`workflow/templates/rotoscope-shot-list.md`](../../workflow/templates/rotoscope-shot-list.md) and [`workflow/templates/rotoscope-capture-consent.md`](../../workflow/templates/rotoscope-capture-consent.md).

## Consent & Likeness (Git-Safe)
- **Who may be filmed:** Any willing adult (owner, family, collaborators). Never film without written consent before processing.
- **Minors:** If `subject_is_minor: true`, require `guardian_consent_ref` (opaque ID) in addition to `consent_ref`. Prefer private motion reference only.
- **Separate opt-ins** (recorded in private storage; manifest holds only opaque IDs): commercial game use, trailers, cross-project reuse, **cloud processing**, and **model training**.
- **Git rule:** Store only opaque `consent_ref` / `guardian_consent_ref` in YAML; signed releases and names live in private storage keyed by those IDs.
- **`cloud_processing_allowed`:** Must be `true` and opt-in granted before any paid or cloud lane runs. **Never silent cloud fallback** if local processing fails.
- **Engine renders:** `source_type: engine_render` may use `consent_status: not_required`.

## Pipeline Branches
| Branch | Best for | Typical tools ($0 local default) |
|---|---|---|
| **Reference only** | Timing/silhouette for hand keying | FFmpeg trim + contact sheets |
| **Video-to-mocap (3D)** | Humanoid gameplay cycles on shared rigs | MediaPipe / DWPose landmarks; GEM-X-class local solvers; Blender retarget; optional **paid** Rokoko Vision / Move AI / DeepMotion (infrastructure only — `qualification: untested` until benchmarked) |
| **Traced / propagated 2D** | Sprites, vignettes, UI motion | OpenCV contours, VTracer, Blender Grease Pencil; optional EbSynth (browser uploads — gated by consent + `cloud_processing_allowed`) |
| **Generative video** | Short stylised clips after hand cleanup | Local ComfyUI graphs (pinned API JSON); weights recorded in `tools[]` |
| **Fully automated 2D** | Explicitly waived human passes (rare) | Deterministic ink/palette pass + automatic gates only; set `mode: fully_automated_2d` and `review.human_review_policy: waived` with `waiver_ref` |

**Stage order (2D):** intake/rights → prepare frames → segmentation (SAM 2-class local) → pose/keyframes → automatic stylize pass → **human keyframe pass** (unless waived) → propagate (optional) → consistency cleanup → **final human pass** (unless waived) → export/import.

## Human Checkpoints & Review Policy
Per asset or project, set `review.human_review_policy`:
- **`required` (default):** `human_keyframe_pass` and `final_human_pass` (or equivalent review fields) must reach `pass` before `status: ready`.
- **`sampled`:** Document sampling plan in private production notes; still run all **automated** Tier-1 gates.
- **`waived`:** Allowed only when explicitly approved; record opaque `review.waiver_ref`. **Tier-2 AI-look and rights gates still run automatically**; multimodal models may flag but cannot approve.

Emit `ArtDirectionHandoff` with `directive_type: style_lock` (palette, line weight, cadence, boil) and `silhouette` for fixes. Do not change `ArtDirectionHandoff` or `AgentRunTelemetry` schemas.

## Export (Engine Adapters)
Keep exporters separate per engine; verify axis and scale in-engine.
- **UE5:** FBX animation sequences + IK Retargeter; sprite atlases or short MP4 via Media Framework; batch import via Editor Python where scripted.
- **Godot 4:** GLB/FBX animation; `AnimatedSprite2D` / atlas materials; respect engine-native PNG export ADR for UI where applicable.
- **Sidecar JSON:** fps, frame count, pivot, loop points, gameplay events alongside binaries.

## Quality Gates (Rotoscope-Specific)
| Gate | Tier | Check |
|---|---|---|
| Rights / consent | Tier-1 | Cleared consent for intended uses; tool + weight licenses recorded; cross-project reuse only if opt-in allows. Blocks delivery. |
| Temporal consistency | Tier-1 flag + human | Optical-flow spike detection on masks/palette; flag breaks; intentional stepped frames exempt via unique-drawing compare. |
| Technical | Tier-1 | Clean alpha, pivot, fps/frame match sidecar, atlas budget, skeleton/loop/root motion. |
| Silhouette readability | Tier-2 | Solid silhouette at gameplay scale + grayscale on representative background; dual-coded cues survive. |
| Anti–AI look | Tier-2 human | Side-by-side with approved references; reject photoreal skin, morphing features, off-palette drift; at least one human redraw unless policy waived. |
| Permanence | Tier-2 | Universe/game permanence unchanged. |

Feeds existing `visual_assets_ready` and `anim_brief_accepted` gates.

## Tools & Licenses (Reference — Verify Before Shipping)
| Tool / service | Role | License / cost notes |
|---|---|---|
| FFmpeg, Pillow, OpenCV | Frame prep, QA | Apache-2.0 / PIL / Apache-2.0 — $0 local |
| MediaPipe, DWPose/rtmlib | Pose | Apache-2.0 code — verify DWPose weights |
| SAM 2 | Video segmentation | Apache-2.0 — preferred default |
| BiRefNet | Matting edges | MIT weights |
| VTracer | Vectorize | MIT |
| Blender GP | Trace / interpolate | GPL authoring tool; commercial output OK per Blender license FAQ |
| GEM-X-class local mocap | Single-video 3D motion | Check model card (NVIDIA Open Model License, etc.) |
| EbSynth | Keyframe propagation | Free tier browser; Pro/Studio paid; cloud upload — gate with consent |
| ComfyUI | Generative graphs | GPL; exclude paid Partner Nodes from local-only graphs |
| Rokoko Vision, Move AI, DeepMotion | Paid mocap cloud | Model as `service.tier: paid`, `qualification: untested` until qualified; requires budget + consent |
| Paid cloud video editors | Optional stylisation | Same paid-service rules; never default lane |

Record every run in `rotoscope.tools[]` with `name`, pinned `version`, `license`, optional `weights_sha256`, and `service: { tier: local|paid, qualification: qualified|untested|rejected }`.

## Manifest Fields
See `workflow/schemas/asset-manifest.schema.json` and [`ASSET_PRODUCTION_WORKFLOW.md`](../../ASSET_PRODUCTION_WORKFLOW.md) §6. Run `python3 scripts/workflow.py check-project` after edits.