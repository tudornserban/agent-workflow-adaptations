# Design Spec: `asset-planner` Agent, Asset Manifest Schema & Future Vector-DB Contract

**Date:** 2026-12-03  
**Scope:** `AgentWorkflowAdaptations` — new upstream `asset-planner` role, two on-demand asset planning/sourcing skills, schema-backed YAML asset manifest format, declarative per-game adaptation pattern, direct conversational invocation, and future cross-game vector DB / memory integration roadmap.  
**Status:** Ready for Approval (Builder Check Completed & Incorporated)

---

## 1. Intent & Why

The V2 workflow in `AgentWorkflowAdaptations` already includes an upstream `creative-producer` role (`workflow/agents/creative-producer.md`) and five medium/quality skills (`ASSET_PRODUCTION_WORKFLOW.md`) that handle **hands-on batch production** (`Asset Brief → Class Plan → Pilot → Tier-1/2 QA & Permanence → Batch → assets/`).

However, when designing and building games across the `GameSeeds` portfolio, a distinct upstream planning and scouting layer is missing:
1. **No game-wide, milestone-tiered asset inventory:** There is no living single source of truth tracking every asset a game needs from greybox prototype through stretch polish, along with technical specs, style alignment, generation feasibility/cost options, ready-made store alternatives, and live completion status.
2. **No ready-made / stock asset sourcing & ad-hoc bundle vetting:** Existing skills focus on procedural and AI generation. There is no structured capability to recommend ready-made/stock assets or evaluate an external pack/bundle Tudor finds online (e.g., itch.io, Fab, Kenney, Humble Bundle) for license clearance, engine compatibility, style/permanence fit, manifest coverage, and buy-vs-generate ROI.
3. **No direct on-demand query workflow:** Tudor needs to summon an asset strategist directly in IDE chat (Antigravity, Claude Code, Codex, Cursor) to ask *"what assets are we still missing?"* or *"is this asset/bundle usable in our project?"* without mixing discovery/scouting context into hands-on generation/QA runs.
4. **No per-game adaptation recipe:** The canonical V2 role prompts are generic-only; there is no standardized declarative way for each game repository to bind its engine, art bible, shared-universe canon, license constraints, and budget posture to asset planning.
5. **No vector-DB-ready schema contract:** Tudor plans to build a cross-game vector database integrated with his memory system to store and query structured knowledge across all games. Defining a clean, schema-backed manifest format now prevents brittle Markdown scraping and avoids rewriting game manifests later.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
1. **Add `asset-planner` as the 9th canonical V2 role** — complementary to `creative-producer`, strictly docs-only (`docs/art/`, `docs/asset-briefs/`), operating upstream outside the 6+2 coding loop.
2. **Standardize milestone-based asset tiering (`M0`–`M4`)** mapping directly to game production milestones and answering *"what's missing for our current stage?"*:
   - `M0` — Prototype / Greybox *(prototype necessary)*
   - `M1` — Vertical Slice *(core game necessary)*
   - `M2` — Production / MVP *(shipping essential)*
   - `M3` — Polish *(optional / high-value)*
   - `M4` — Stretch *(nice-to-have / post-launch)*
3. **Add two focused, on-demand skills** (keeping always-on role prompt overhead tiny):
   - `asset-needs-cataloging` — M0–M4 cataloging, per-asset dossier structure, generation feasibility + multi-option cost ranges, gap audits, and handoff to `creative-producer`.
   - `asset-sourcing-and-vetting` — ready-made/stock asset source landscape, license & engine-lock risk matrix, and ad-hoc bundle/pack vetting rubric.
4. **Define a machine-readable, stdlib-parseable Asset Manifest format** (`docs/art/asset-manifest.yaml` + `workflow/schemas/asset-manifest.schema.json` + starter `workflow/templates/asset-manifest.yaml`) with lightweight structural validation wired into `check_project.py`.
5. **Define the per-game adaptation method** using an optional declarative `asset_profile:` section in consumer `workflow/project.yaml` plus an optional thin `workflow/agents/asset-planner.md` addendum — zero duplicated engine code.
6. **Enable direct conversational invocation across IDEs** via explicit triggers in `workflow/templates/AGENTS.game.md`, `skills-registry.yaml`, and `ASSET_PRODUCTION_WORKFLOW.md`.
7. **Document the future Vector DB & Memory System Integration Contract** (`docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`) covering atomic chunking, embedding text composition, metadata filtering, incremental sync, boundary with personal `memory` MCP, and planned MCP/CLI tools.

### Non-Goals
- **Building the vector database or embedding pipeline now.** This spec defines the durable data contract and documents the future implementation blueprint only.
- **Adding new `workflow/cli.py assets` subcommands or new `workspace-agent` MCP tools now.** Direct access is conversational in chat for Phase 1; deterministic CLI/MCP asset query tools are explicitly deferred and documented in the roadmap.
- **Modifying any consumer game repository (`GameSeeds/*`) now.** All edits in this work occur strictly inside `AgentWorkflowAdaptations`.
- **Replacing `creative-producer` or duplicating its production/QA/medium skills.** `creative-producer` remains the sole hands-on asset producer writing into `assets/` and flipping production `creative_gates`.

### Anti-Goals (Failure Modes to Avoid)
- **Prompt bloat:** Do not stuff long store lists, rubrics, or schemas into `workflow/agents/asset-planner.md` or `creative-producer.md`. Role prompts stay lean (~25–35 lines); detailed procedures live in on-demand skills.
- **Unstructured Markdown-only manifests:** Do not store asset inventories only in freeform Markdown tables that drift across LLM edits and require fragile parsers when the vector DB is built.
- **Fabricated pricing or cleared licenses:** Never invent exact API prices, fake store links, or assume commercial license clearance without verifying or explicitly marking `unverified`.
- **Silent breaking changes for existing V2 games:** Existing consumer `workflow/project.yaml` files without `asset_profile` or `docs/art/asset-manifest.yaml` must continue to pass `check-project` and all unit tests cleanly.
- **External Python dependencies in `workflow/`:** All schema/config/validation additions must use Python 3.10+ stdlib only, and YAML formats must stay strictly inside `workflow/config_loader.py:parse_yaml()`'s supported YAML subset (no multiline `|`/`>` block scalars).

---

## 3. Constraints

1. **Workspace scope:** Only files inside `/Users/tudorserban/Work/Separate/AgentWorkflowAdaptations` are modified.
2. **Runtime & YAML subset compatibility:** Python 3.10+ stdlib only under `workflow/`. Every YAML file (`project.game.yaml`, `asset-manifest.yaml`, `access-policy.yaml`, `model-routing.yaml`, `skills-registry.yaml`) must parse cleanly with `workflow/config_loader.py:parse_yaml()` (single-line quoted strings for multi-clause descriptions, clean mappings and sequences, no `|` or `>` multiline scalars).
3. **IDE-agnostic design:** Works identically across Antigravity, Claude Code, Codex, Cursor, and Windsurf without vendor-specific slash-command lock-in.
4. **Personal memory (`memory` MCP) alignment:** `asset-planner.md` must embed the standing `memory` MCP rule (`memory_core`, `memory_search`, `taste_profile("VIS")` / `taste_profile("AUDIO")`, `taste_rank`, `taste_log_choice`, `memory_propose`).
5. **Global Git safety flag:** Honor `workflow-flags.yaml` (`GIT_ENABLED`) and `AGENT_WORKFLOW_GIT_ENABLED` before any mutating Git command.
6. **Backward compatibility:** All existing tests under `python3 -m unittest discover -s workflow/tests -v` must continue to pass, expanded with tests covering the new role, `asset_profile`, and manifest validation.

---

## 4. Approaches Considered

| Approach | Summary | Tradeoffs | Verdict |
|---|---|---|---|
| **1. Markdown-First Manifest + Pure Prompt/Skill Layer** | Add `asset-planner` + 2 skills + Markdown manifest templates (`docs/art/asset-manifest.md` with YAML frontmatter), no JSON Schema or validator hook. | Fastest to sketch and edit by hand, but Markdown tables/prose drift quickly across sessions and force brittle parsing when building the future cross-game vector DB. | Rejected |
| **2. Schema-Backed YAML Manifest + Declarative Per-Game Profile + Vector-DB Contract** | Add `asset-planner` (9th docs-only V2 role) + 2 on-demand skills + `docs/art/asset-manifest.yaml` governed by `workflow/schemas/asset-manifest.schema.json` + optional `asset_profile:` in `workflow/project.yaml` + lightweight validation in `check_project.py` + chat-invocation convention + dedicated Vector-DB Roadmap doc. | Slightly more upfront schema/template work than pure Markdown, but stays purely conversational today with zero premature CLI/MCP sprawl while guaranteeing zero-drift structured records that ingest 1-to-1 into the future cross-game vector DB. Uses existing stdlib YAML parser. | **Selected by user** |
| **3. Full End-to-End Tooling Now (Approach 2 + CLI & MCP Asset Tools)** | Everything in Approach 2 plus immediate `workflow/cli.py assets {missing\|validate\|sync-disk}` subcommands and new `workspace-agent` MCP read/write tools. | Provides instant zero-token gap queries and disk-vs-manifest sync today, but adds Python CLI + MCP maintenance before field-testing the manifest schema on real games. | Deferred to Phase 2 (documented in roadmap) |

---

## 5. Architecture & Component Design

### 5.1 Workflow Placement & Complementary Role Split

Both `asset-planner` and `creative-producer` sit **upstream, outside the 6+2 deterministic coding FSM**, mirroring the `planner` → `implementer` separation:

```text
UPSTREAM (outside the 6+2 coding loop)
──────────────────────────────────────────────────────────────────────────
[designer]                                   GDD, mechanics, balance, KB
     │                                       gate: mechanic_spec_accepted
     ▼
[asset-planner]  (NEW — docs-only)           Living Asset Manifest:
     │  ▲                                    M0–M4 tiers, specs, style,
     │  │  Direct user queries anytime:      gen feasibility/cost, ready-made
     │  │   • "What's still missing?"        recs, status & bundle vetting
     │  │   • "Is this pack usable?"         optional gate: asset_manifest_ready
     ▼  │  (status/paths updated on delivery)
[creative-producer]                          Batch execution:
     │                                       Brief → Class Plan → Pilot →
     │                                       Tier-1/2 QA & Permanence → assets/
     │                                       gates: visual_assets_ready,
     │                                              audio_assets_ready,
     │                                              anim_brief_accepted
     ▼
ENGINEERING LOOP (6+2 FSM: coordinator → planner → implementer → reviewer)
```

- **Handoff `designer` → `asset-planner`:** `designer` authors GDDs, mechanics, entities, levels, UI flows, and audio beats. `asset-planner` extracts all required assets into `docs/art/asset-manifest.yaml`, assigns `M0`–`M4` tiers, evaluates generation vs. ready-made options, and tracks gaps.
- **Direct access to `asset-planner`:** Tudor can summon `asset-planner` directly at any point to (a) build/refresh the game's asset manifest, (b) run a missing-asset gap audit for any milestone, or (c) evaluate an external asset or bundle for usability in the current game.
- **Handoff `asset-planner` → `creative-producer`:** When ready to produce or integrate a class of assets, `creative-producer` reads the target manifest entries (grouped by `asset_class`), runs its streamlined 3-artifact pipeline (`Asset Brief → Class Plan → Pilot → Tier-1/2 QA & Permanence → Batch → Delivery & Gate Record`), writes actual binaries into `assets/`, and updates (or triggers `asset-planner` to update) the corresponding manifest entries' `status`, `repo_paths`, and `provenance`.
- **Non-blocking engineering:** `M0` (Prototype/Greybox) Tier-0 fallbacks allow the 6+2 coding loop to proceed immediately while `M1`–`M3` assets run in parallel.

### 5.2 Role Definition & V2 Policy Wiring (`asset-planner`)

1. **New role prompt:** `workflow/agents/asset-planner.md` (~25–35 lines, matching the concise style of existing `workflow/agents/*.md`):
   - **Mission:** Own game-wide asset needs cataloging (`M0`–`M4`), multi-option acquisition/cost analysis, ready-made/stock asset scouting, gap audits, and ad-hoc pack/bundle usability vetting **outside the automated coding loop** (docs-only).
   - **Default Capability Tier:** `balanced`.
   - **On-Demand Skills:** `asset-needs-cataloging`, `asset-sourcing-and-vetting`, `recommendation-with-confidence` (and read-only awareness of `asset-quality-and-permanence` for permanence/tech constraints).
   - **Write Boundaries:**
     - Allowed: `docs/art/`, `docs/asset-briefs/`.
     - Forbidden: `src/`, `tests/`, `core/`, `client/`, `Source/`, `app/src/`, `assets/`, `data/`, `CMakeLists.txt`, protected prefixes.
   - **Personal Memory (`memory` MCP):** Standard 6-point rule + query `taste_profile("VIS")` / `taste_profile("AUDIO")` and `memory_search` before recommending art styles or ready-made packs; propose durable aesthetic/licensing decisions via `memory_propose`.
   - **Honesty Guardrails:** Never invent prices, URLs, or license terms; distinguish verified pricing/licenses from estimates/unverified claims; report missing disk files or uninspected bundles honestly.
2. **Engine & policy files updated for the 9th role:**
   - `workflow/schemas/common.schema.json`: add `"asset-planner"` to `$defs.role_id.enum`.
   - `workflow/tools/validate_handoff.py`: add `"asset-planner"` to `ROLE_IDS`.
   - `workflow/policies/access-policy.yaml`: add `asset-planner` role entry with docs-only `can_write` and strict `forbidden_write` (blocking `assets/`, `data/`, and all code directories).
   - `workflow/policies/model-routing.yaml`: add `asset-planner: balanced` under `role_minimum_tier`.
   - `workflow/agents/creative-producer.md`: add concise cross-reference stating it consumes `docs/art/asset-manifest.yaml` entries prepared by `asset-planner` when present (still works standalone on fast-path small assets) and updates or reports `status`/`repo_paths`/`provenance` on delivery.
   - `ASSET_PRODUCTION_WORKFLOW.md`, `GAME_DEV_WORKFLOW.md`, `README.md`, `docs/GENERIC_AGENTIC_WORKFLOWS.md`: update roster from 8 → 9 roles and document the 2-role upstream asset split.
   - *(Builder's Call)* `asset_manifest_ready` is documented as an **opt-in** `creative_gates` entry per game rather than added to `project_type_presets.game.creative_gates`, so existing games and tests are unaffected unless they opt in.
   - *(Builder's Call)* `mcp/workspace_agent_mcp/server.py` is kept **strictly unchanged** in Phase 1 (`workflow_project_info` builds an explicit 11-key dict and will not be modified yet). Exposing `asset_profile` in `workflow_project_info` alongside asset query/re-index MCP tools is explicitly deferred to Phase 2 in `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`.

### 5.3 Two New On-Demand Skills

Registered in `skills-registry.yaml` (bringing the canonical skill count from 8 → 10):

#### Skill 1: `skills/asset-needs-cataloging/SKILL.md`
- **Metadata:** `id: asset-needs-cataloging`, `tier_min: T1`, `consumers: ["asset-planner", "designer", "creative-producer"]`, `triggers: ["asset manifest", "asset needs", "missing assets", "milestone asset tiers", "asset gap audit", "asset cost estimate"]`.
- **Core contents (~70–100 lines, crisp & actionable):**
  1. **M0–M4 Milestone Tier Definitions:**
     - `M0` — Prototype / Greybox (minimum silhouettes/primitives/placeholders to validate core mechanics)
     - `M1` — Vertical Slice (representative final-bar assets for one complete playable loop proving visual & audio identity)
     - `M2` — Production / MVP (full required content set to ship the complete game)
     - `M3` — Polish (high-value juice: animation variants, layered SFX/stems, extra VFX, ambient polish)
     - `M4` — Stretch (cosmetics, alternate skins, bonus cutscenes, DLC/post-launch candidates)
  2. **Media Taxonomy:** `2d_sprite`, `2d_illustration`, `gui_hud`, `3d_model`, `animation`, `vfx`, `sfx`, `music`, `ambient`, `voice`, `cutscene`, `font_shader_misc`.
  3. **Per-Asset Dossier Rules:** Required fields from `asset-manifest.schema.json`, strict single-line YAML formatting (no `|`/`>` scalars), always defining a zero-cost `tier0_fallback`, explicit `style` & `permanence_scope` alignment (`none` / `game` / `universe`).
  4. **Generation Feasibility & Multi-Option Cost Analysis:** Evaluate at least two relevant capability lanes per asset (`tier0_procedural`, `local_open_weight`, `cloud_ai_api`, `hybrid_3d_cleanup`, `ready_made_store`, `human_outsource`) with `feasibility` (`high` / `medium` / `low` / `not_recommended`), honest USD range + human effort estimate, and `consistency_risk` (`low` / `medium` / `high`).
  5. **Gap Audit Protocol ("What assets are we still missing?"):**
     - Load `docs/art/asset-manifest.yaml` + `workflow/project.yaml:asset_profile`.
     - Cross-check recent GDD/design/spec files for uncataloged asset needs.
     - Cross-check `repo_paths` against actual files in `assets/` to detect stale `ready` entries or unindexed delivered assets.
     - Report grouped by milestone tier (`M0` → `M4`) and `asset_class`, separating hard blockers (`<= target_milestone`) from later tiers, with recommended next action (`produce`, `source`, `use tier-0`).
  6. **Handoff to `creative-producer`:** Group ready-to-produce items by `asset_class` and pass manifest IDs so `creative-producer` can run `Brief → Class Plan → Pilot → Batch` without re-discovering requirements.

#### Skill 2: `skills/asset-sourcing-and-vetting/SKILL.md`
- **Metadata:** `id: asset-sourcing-and-vetting`, `tier_min: T1`, `consumers: ["asset-planner", "creative-producer"]`, `triggers: ["ready-made assets", "asset store", "bundle evaluation", "pack usability", "asset license", "stock assets"]`.
- **Core contents (~70–100 lines, crisp & actionable):**
  1. **Ready-Made Source Landscape (Non-Binding Reference):** Categorized by license/medium — CC0/public domain (Kenney, Poly Haven, AmbientCG, Quaternius, OpenGameArt CC0, Freesound CC0), commercial/indie stores (itch.io, Fab, Godot Asset Library, Unity Asset Store, Synty, Ovani Sound, Sonniss, Mixamo, Google Fonts / OFL). Explicit note to verify current URLs, prices, and license terms rather than relying on stale recall.
  2. **License & Engine-Lock Risk Matrix:**
     - Commercial-safe defaults: `CC0`, `MIT`, `OFL`, `Royalty-Free Commercial` (check revenue/seat thresholds).
     - Conditional: `CC-BY-4.0` (allowed if attribution tracking is enabled; must populate `provenance.attribution_required: true` and `credit_text`).
     - Reject / high-risk for commercial games: `CC-BY-NC`, `CC-BY-ND`, `CC-BY-SA` (copyleft), `Editorial Only`, `Unknown / Unstated`.
     - **Engine-Lock Check:** Explicitly flag store/ecosystem restrictions (e.g., Epic/Fab Unreal-Engine-only licenses when the game uses Godot 4 or Raylib; Unity-only shader graphs/EULA terms).
  3. **Ad-Hoc Asset / Bundle Vetting Rubric ("Is this asset or bundle usable in our project?"):**
     - **Step 1 — License & Legal Clearance:** Check against `asset_profile.allowed_licenses` and `disallowed_licenses` + engine-lock rules.
     - **Step 2 — Technical & Engine Compatibility:** Check formats (`preferred_formats`), scale/axis/rigging, resolution/texel density, loudness/looping, and shader assumptions against `asset_profile.engine`.
     - **Step 3 — Art Style & Character Permanence Fit:** Compare against `art_bible_path`, `style_pillars`, `taste_profile("VIS")` / `("AUDIO")`, and `universe_canon_ref` (never break shared-universe canon).
     - **Step 4 — Manifest Gap Coverage:** Map bundle contents directly onto `docs/art/asset-manifest.yaml` IDs (direct fit vs. needs adaptation such as palette shift/retopo/remaster vs. redundant/unneeded).
     - **Step 5 — Economic & Effort ROI:** Compare bundle price + adaptation effort against the manifest's `generation_options` and `budget_posture`.
     - **Step 6 — Structured Verdict:** Emit `RECOMMEND_USE`, `USE_WITH_ADAPTATION`, `PROTOTYPE_ONLY`, or `REJECT`, with rationale, required attribution/adaptation work, and exact manifest entries to update (`ready_made_candidates[]` / `selected_lane`).

### 5.4 Canonical Asset Manifest Schema & Starter Template

- **Location in consumer repos:** `docs/art/asset-manifest.yaml` (configurable via `workflow/project.yaml:asset_profile.manifest_path`).
- **Schema file:** `workflow/schemas/asset-manifest.schema.json` (JSON Schema Draft 2020-12, `additionalProperties: false`).
- **Starter template:** `workflow/templates/asset-manifest.yaml` (complete annotated starter with 2 realistic sample entries — one 2D/GUI and one audio — strictly parseable by `config_loader.parse_yaml()`).

#### Exact Manifest Data Contract

```yaml
schema_version: 1
project_id: sample-game
project_name: "Sample Game"
universe: null                    # Optional shared universe slug, e.g. "zodiac-military"
updated_at: "2026-12-03T00:00:00Z"
target_milestone: M1              # M0 | M1 | M2 | M3 | M4 (single source of truth, owned by asset-planner)
assets:
  - id: "sample-game:2d_sprite:player-avatar"
    name: "Player Avatar Sprite Sheet"
    asset_class: "character_sprites"
    medium: "2d_sprite"           # 2d_sprite | 2d_illustration | gui_hud | 3d_model | animation | vfx | sfx | music | ambient | voice | cutscene | font_shader_misc
    milestone_tier: "M1"          # M0 | M1 | M2 | M3 | M4
    status: "missing"             # missing | tier0_placeholder | candidate_found | in_production | ready | deferred
    quantity: 1
    summary: "Playable hero sprite sheet with idle, walk, cast, and hurt loops for top-down gameplay."
    characteristics:
      format: "PNG sprite sheet (power-of-two atlas)"
      dimensions_or_budget: "64x64 px per frame, 24 frames total"
      engine_notes: "Godot 4 AnimatedSprite2D, nearest-neighbor filter, clean alpha"
      loop_or_rig: "Deterministic frame indices synced to simulation ticks"
      accessibility_notes: "High-contrast silhouette readable over dark dungeon tiles"
    style:
      palette_mood: "Muted ink outlines with warm lantern highlights"
      style_tags: ["hand-inked", "dark-fantasy", "top-down", "readable-silhouette"]
      reference_paths: ["docs/art/art-bible.md"]
      permanence_scope: "game"    # none | game | universe
      permanence_ref: null        # Shared-universe canon ID/doc when permanence_scope == "universe"
    tier0_fallback: "Godot SubViewport procedural capsule + directional arrow exported to PNG"
    generation_options:
      - lane: "local_open_weight" # tier0_procedural | local_open_weight | cloud_ai_api | hybrid_3d_cleanup | ready_made_store | human_outsource
        feasibility: "medium"     # high | medium | low | not_recommended
        estimated_cost_usd: "$0 (local GPU)"
        estimated_effort: "3-5h (LoRA + manual frame cleanup)"
        consistency_risk: "medium" # low | medium | high
        notes: "Requires multi-reference character sheet and frame-to-frame alignment pass."
      - lane: "cloud_ai_api"
        feasibility: "medium"
        estimated_cost_usd: "$5-$15"
        estimated_effort: "2-4h"
        consistency_risk: "medium"
        notes: "Generate turnaround + key poses, then assemble clean atlas."
    ready_made_candidates:
      - title: "Example Indie Hero Pack"
        source: "itch.io"
        url: "unverified"
        license: "CC0"
        price_usd: "$0-$10"
        fit_verdict: "needs_adaptation" # direct_fit | needs_adaptation | prototype_only | rejected
        adaptation_notes: "Palette remap required to match warm-ink art bible."
    selected_lane: null           # null or one of the lane enum values
    repo_paths: []
    provenance: null              # Optional object once acquired/produced: { source, license, attribution_required, credit_text, cleared_at }
    tags: ["player", "core-loop", "character"]
    feature_refs: ["docs/design/core-loop.md"]
```

*(Builder's Calls — Schema Strictness, Ownership & Validation Rules)*:
1. **Single source of truth (zero cross-file drift):**
   - **Static project art config** lives exclusively in `workflow/project.yaml:asset_profile` (`manifest_path`, `art_bible_path`, `universe_canon_ref`, `engine`, `preferred_formats`, `style_pillars`, `allowed_licenses`, `disallowed_licenses`, `budget_posture`, `custom_asset_classes`). `target_milestone` does **not** appear in `asset_profile`.
   - **Living milestone & asset state** lives exclusively in `docs/art/asset-manifest.yaml` (`target_milestone`, `updated_at`, `assets[]`). `art_bible_ref` is **not** duplicated at manifest top level (per-asset references use `style.reference_paths[]`, and the game's art bible lives in `asset_profile.art_bible_path`).
   - Top-level `project_id` in `asset-manifest.yaml` must match `workflow/project.yaml:project_id` (**hard error** in `check_project.py` on mismatch). Optional top-level `universe` is retained for standalone cross-game vector-DB ingestion; if `asset_profile.universe_canon_ref` is also set and differs, `check_project.py` emits a **warning**.
2. **Minimal required core + optional/nullable detail blocks (zero `"N/A"` padding):**
   - **Required top-level manifest fields:** `schema_version` (`1`), `project_id`, `project_name`, `updated_at` (ISO-8601 UTC), `target_milestone` (`M0`–`M4`), `assets` (array). Optional top-level: `universe` (string or `null`).
   - **Required per-asset core fields (8 fields):** `id`, `name`, `asset_class`, `medium`, `milestone_tier`, `status`, `summary`, `tier0_fallback`. This allows low-friction early `M0` cataloging without forcing placeholder `"N/A"` strings (which would degrade future vector embeddings).
   - **Optional / nullable per-asset detail fields:** `quantity` (integer `>= 1`, default `1`), `characteristics` (object; all 5 subfields optional so audio/font items omit irrelevant fields like `loop_or_rig`), `style` (object; all subfields optional, `permanence_scope` defaults to `"none"`, `permanence_ref` nullable), `generation_options` (array of objects; required keys per item: `lane`, `feasibility`, `estimated_cost_usd`, `estimated_effort`, `consistency_risk`; `notes` optional), `ready_made_candidates` (array of objects; required keys per item: `title`, `source`, `license`, `fit_verdict`; `url`, `price_usd`, `adaptation_notes` optional), `selected_lane` (nullable lane enum), `repo_paths` (array of safe repo-relative strings), `provenance` (nullable object; when present requires `source`, `license`, `attribution_required`), `tags` (array of strings), `feature_refs` (array of strings).
3. **Hard validation errors vs. completeness warnings in `workflow/tools/check_project.py`:**
   - **Hard errors:** invalid YAML syntax (`parse_yaml()`), wrong `schema_version`, missing required top-level or per-asset core fields, unknown keys (strict `additionalProperties: false`), `project_id` mismatch against `workflow/project.yaml`, duplicate `asset.id`, `asset.id` not matching `<project_id>:<medium>:<slug>` (prefix must equal top-level `project_id` and middle segment must equal `asset.medium`), invalid enum values, unsafe paths in `repo_paths` or `style.reference_paths` (absolute or `..`), or `style.permanence_scope == "universe"` with null/empty `style.permanence_ref`.
   - **Warnings (non-blocking nudges):** `status == "ready"` with empty `repo_paths` or null `provenance`; `universe` differing from `asset_profile.universe_canon_ref`; or `asset_profile.manifest_path` explicitly configured in `project.yaml` when that file does not yet exist on disk.
   - If neither `asset_profile` nor `docs/art/asset-manifest.yaml` exists in a consumer repo, `check_project.py` passes cleanly with zero errors or warnings.
4. **No YAML multiline block scalars (`|` / `>`):** All string values stay single-line (quoted when containing colons or special punctuation) so `workflow/config_loader.py:parse_yaml()` parses every manifest cleanly with zero external dependencies.

### 5.5 Per-Game Adaptation Method

Each consumer game repository adapts `asset-planner` **declaratively** without copying any engine code or skills:

1. **Declarative `asset_profile` block in `<game>/workflow/project.yaml`** (added as an optional property to `workflow/schemas/project-config.schema.json`, loaded with sensible defaults in `workflow/config_loader.py`, validated in `workflow/tools/check_project.py`, and demonstrated in `workflow/templates/project.game.yaml`):
   ```yaml
   asset_profile:
     manifest_path: "docs/art/asset-manifest.yaml"
     art_bible_path: "docs/art/art-bible.md"
     universe_canon_ref: null
     engine: "godot4"
     preferred_formats:
       image: "png"
       model_3d: "glb"
       audio: "ogg"
       video: "ogv"
     style_pillars:
       - "high-contrast silhouette readability"
       - "dual-coded color and shape cues"
     allowed_licenses: ["CC0", "MIT", "OFL", "CC-BY-4.0", "Royalty-Free Commercial"]
     disallowed_licenses: ["CC-BY-NC", "CC-BY-SA", "Engine-Locked-Other"]
     budget_posture: "indie_lean"  # zero_cost_first | indie_lean | commercial_custom
     custom_asset_classes: []
   ```
2. **Optional per-game role addendum (`<game>/workflow/agents/asset-planner.md`):**
   - Only needed when a game has specialized rules that don't belong in YAML (e.g., faction color/shape rules, custom Godot/UE import pipeline caveats, dual-level shared-universe canon links, or custom asset-class conventions).
   - Appended mentally on top of canonical `<workflow_root>/workflow/agents/asset-planner.md`; never replaces global honesty or write-boundary rules.
3. **Adaptation checklist in `ASSET_PRODUCTION_WORKFLOW.md`:** A concise, 4-step recipe showing any game repo how to enable `asset-planner` in ~5 minutes (add `asset_profile` to `project.yaml`, copy `workflow/templates/asset-manifest.yaml` to `docs/art/asset-manifest.yaml`, optionally add `workflow/agents/asset-planner.md`, add the direct-access section to `AGENTS.md`, verify with `python3 scripts/workflow.py check-project`).

### 5.6 Direct Conversational Access (IDE-Agnostic)

Added as a concise **Direct Asset Planning Access** block in `workflow/templates/AGENTS.game.md` and documented in `ASSET_PRODUCTION_WORKFLOW.md`:
- When Tudor addresses `asset-planner` (or asks about game asset needs, missing assets, or evaluating an external asset/bundle) in **Antigravity, Claude Code, Codex, Cursor, or Windsurf**, the active agent immediately adopts the `asset-planner` role by loading:
  1. `<workflow_root>/workflow/agents/asset-planner.md`
  2. `<repo>/workflow/agents/asset-planner.md` (if present)
  3. `<repo>/workflow/project.yaml` (`asset_profile`) + `art_bible_path` (if present)
  4. `<repo>/docs/art/asset-manifest.yaml` (if present)
  5. Only the relevant skill(s): `asset-needs-cataloging` and/or `asset-sourcing-and-vetting`
  6. Personal memory via `memory` MCP (`memory_core`, `memory_search`, `taste_profile("VIS")` / `("AUDIO")`)
- Example direct chat triggers documented verbatim:
  - **Initial catalog / refresh:** *"As `asset-planner`, audit our design docs and update `docs/art/asset-manifest.yaml`."*
  - **Missing-asset gap check:** *"As `asset-planner`, what assets are we still missing for M1 (Vertical Slice)?"*
  - **External asset / bundle vetting:** *"As `asset-planner`, is this asset/bundle usable in our project? [URL / pack description / local folder]"*

### 5.7 Future Cross-Game Vector DB & Memory Integration Spec (`docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`)

A dedicated, implementation-ready roadmap document capturing everything needed when Tudor builds the cross-game vector database:
1. **System Boundary — Personal `memory` MCP vs. Game Knowledge Vector DB:**
   - Personal `memory` MCP (`MEM-*`, `PRF-*`, `taste_profile`): stores Tudor's durable cross-project tastes, aesthetic principles, and standing instructions.
   - Future Game Knowledge Vector DB (via `workspace-agent` MCP or dedicated `game-kb` MCP): stores repo-grounded, versioned project artifacts across all games (GDDs, mechanics, lore, architecture docs, AND `docs/art/asset-manifest.yaml` records). Both are queried together during planning and bundle vetting.
2. **Atomic Chunking & Document Identity:**
   - **Asset document:** 1 entry in `assets[]` = 1 vector document; primary key = `asset.id` (`<project_id>:<medium>:<slug>`).
   - **Game profile document:** 1 per repo from `workflow/project.yaml:asset_profile` + `art_bible` summary; primary key = `<project_id>:asset_profile`.
3. **Deterministic Embedding Text Template:**
   - Embed semantic/style fields only (`project_name`, `universe`, `name`, `asset_class`, `medium`, `summary`, `characteristics.*`, `style.palette_mood`, `style.style_tags`, `tags`, `tier0_fallback`).
   - Exclude volatile operational fields (`status`, `estimated_cost_usd`, `repo_paths`, `updated_at`) from the embedding vector — keep those in structured metadata filters so semantic similarity isn't polluted by pricing/status text.
4. **Filterable Metadata Schema:**
   - `doc_type` (`"game_asset"` | `"game_asset_profile"`), `project_id`, `universe`, `engine`, `medium`, `asset_class`, `milestone_tier`, `status`, `permanence_scope`, `permanence_ref`, `selected_lane`, `license`, `attribution_required`, `has_repo_files`, `style_tags`, `tags`, `updated_at`, `content_hash` (`sha256` of canonical JSON record).
5. **Ingestion & Incremental Sync Pipeline (To Implement Later):**
   - Portfolio scanner across `$SEPARATE_WORKSPACE_ROOT/{GameSeeds/*,Apps/*}` reusing `workflow/config_loader.py` discovery & `parse_yaml()`.
   - Per-record `content_hash` diffing for idempotent upserts and tombstone deletes when an `asset.id` is removed.
   - Sync hooks: CLI (`workflow/cli.py assets index --workspace-root ...`), optional post-commit/CI hook, and role-gated MCP re-index call.
6. **Planned Query Capabilities & Phase-2 Tooling:**
   - **MCP `workflow_project_info` upgrade:** Add `"asset_profile": cfg["asset_profile"]` to `mcp/workspace_agent_mcp/server.py:workflow_project_info` (plus optional `asset-planner` role access for `kb_rebuild_index` / `audit_append`).
   - **Deterministic CLI / MCP (no vector needed):** `assets missing --tier M1`, `assets sync-disk` (diff `repo_paths` vs `assets/`), `assets validate`.
   - **Semantic / Cross-Game Vector MCP Tools:**
     - `game_kb_asset_search(query, filters)` — find similar or reusable assets across all games (e.g., *"which of our games already has a CC0 medieval UI frame?"*).
     - `game_kb_match_bundle(bundle_summary, license, engine)` — vector-match a discovered external bundle against `status == "missing"` entries across one game or the entire portfolio.
     - `game_kb_check_reuse(asset_id)` — surface cross-game reuse opportunities respecting `universe`, `permanence_scope`, and license compatibility.

---

## 6. Decisions Made vs. Left to the Builder

### Decided by User
- Create a **complementary role** (`asset-planner`) alongside `creative-producer` (docs-only planning/scouting/gap-audits/bundle-vetting vs. hands-on production/QA/delivery).
- Adopt **M0–M4 milestone tiering** (`M0` Prototype/Greybox, `M1` Vertical Slice, `M2` Production/MVP, `M3` Polish, `M4` Stretch).
- **Approach 2:** Schema-backed YAML manifest (`docs/art/asset-manifest.yaml` + JSON Schema) + declarative per-game `asset_profile` + direct conversational access in chat for now (no new CLI/MCP asset query subcommands yet).
- Document everything needed to hook this manifest format into a future cross-game vector DB / memory system.
- Generic version implemented now in `AgentWorkflowAdaptations` + documented method for how each specific game adapts it.

### Builder's Calls (Check While Reviewing)
1. **Role ID & write boundaries:** Named `asset-planner` (default tier `balanced`), allowed to write only `docs/art/` and `docs/asset-briefs/`, strictly forbidden from writing `assets/`, `data/`, or code directories.
2. **Single source of truth between `project.yaml:asset_profile` and `docs/art/asset-manifest.yaml`:** Static project art settings (`art_bible_path`, `engine`, `preferred_formats`, `style_pillars`, licenses, `budget_posture`) live only in `asset_profile`; living state (`target_milestone`, `updated_at`, `assets[]`) lives only in `asset-manifest.yaml` so `asset-planner` never drifts against read-only `project.yaml`.
3. **Minimal required core + strict integrity invariants:** Every asset requires 8 core fields (`id`, `name`, `asset_class`, `medium`, `milestone_tier`, `status`, `summary`, `tier0_fallback`), while detail blocks (`characteristics`, `style`, `generation_options`, `ready_made_candidates`, `provenance`) stay optional/nullable to avoid `"N/A"` padding. `check_project.py` hard-errors on structural/ID/enum/path/universe-permanence violations and warns on completeness gaps (e.g., `status: ready` without `repo_paths` or `provenance`).
4. **Stdlib YAML subset constraint:** `docs/art/asset-manifest.yaml` (`schema_version: 1`) uses single-line quoted strings (no `|`/`>` scalars) and globally unique `<project_id>:<medium>:<slug>` IDs so `workflow/config_loader.py:parse_yaml()` parses it with zero external dependencies.
5. **Opt-in `asset_manifest_ready` gate:** Documented as an optional `creative_gates` entry rather than forced into `project_type_presets.game.creative_gates`, preserving 100% backward compatibility with existing games and tests.
6. **Two focused skills (`asset-needs-cataloging` + `asset-sourcing-and-vetting`):** Split cataloging/costing from ready-made store scouting/bundle vetting so each session only loads the skill it needs.
7. **MCP server strictly unchanged in Phase 1:** `mcp/workspace_agent_mcp/server.py` stays untouched for now; exposing `asset_profile` in `workflow_project_info` and adding asset query/vector MCP tools are documented for Phase 2 in `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`.

### Left to Implementation Planning (`writing-plans`)
- Exact prose, checklists, and examples inside `workflow/agents/asset-planner.md`, `skills/asset-needs-cataloging/SKILL.md`, `skills/asset-sourcing-and-vetting/SKILL.md`, and `docs/ASSET_MEMORY_VECTOR_DB_ROADMAP.md`.
- Exact Python validation helper structure in `workflow/tools/check_project.py` and `workflow/config_loader.py`, plus exact unit test cases across `workflow/tests/`.
- Exact file-by-file wording updates to `ASSET_PRODUCTION_WORKFLOW.md`, `GAME_DEV_WORKFLOW.md`, `README.md`, `docs/GENERIC_AGENTIC_WORKFLOWS.md`, `workflow/templates/AGENTS.game.md`, and `workflow/templates/project.game.yaml`.
