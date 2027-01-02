# Migration: Asset Manifest `rotoscope` Block (schema_version 1)

**Workflow repo change:** Optional `rotoscope` object on manifest asset entries (`workflow/schemas/asset-manifest.schema.json`). `schema_version` stays **1**; manifests without `rotoscope` remain valid.

## What Changed
- New skill: `skills/rotoscope-and-video-assets/SKILL.md` (registered in `skills-registry.yaml`).
- `ASSET_PRODUCTION_WORKFLOW.md` §6 documents footage-derived production.
- `workflow/tools/check_project.py` validates `rotoscope` structure and **errors** when `status: ready` on rotoscope assets lack cleared consent (when required), `style_lock`, or required human review (unless `human_review_policy: waived` with `waiver_ref`).
- Templates: `workflow/templates/rotoscope-capture-consent.md`, `workflow/templates/rotoscope-shot-list.md`; example entry in `workflow/templates/asset-manifest.yaml`.

**Unchanged:** `ArtDirectionHandoff` and `AgentRunTelemetry` schemas; no new `medium` enum values.

## Consumer Actions
1. Bump workflow pin / submodule to a revision containing this change (`workflow/tools/check_upstream_divergence.py` may flag drift until updated).
2. Run `python3 scripts/workflow.py check-project` — expect clean pass if you have not added `rotoscope` entries yet.
3. When adopting footage-derived assets, copy consent and shot-list templates into private ops docs; use opaque consent IDs only in `docs/art/asset-manifest.yaml`.
4. Paid cloud adapters (Rokoko, Move AI, DeepMotion, EbSynth Pro/Studio, etc.) may be declared with `service.tier: paid` and `qualification: untested` but should not be treated as qualified until benchmarked in the portfolio.

## Tudor 2026-01-02 Policy (Encoded in Validator)
- Paid services: infrastructure supported; tests exercise **$0 local** tools only.
- Filming: any willing adult; minors need `guardian_consent_ref`; separate opt-ins for commercial, trailers, reuse, cloud, training.
- Generative AI allowed; `review.human_review_policy` (`required` | `sampled` | `waived`) controls mandatory human passes; waivers must cite `waiver_ref`.