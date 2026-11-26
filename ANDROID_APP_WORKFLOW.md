# Android App Development Workflow (V2 — Late-2026)

Canonical V2 playbook for Android apps (`project_type: android`), rebuilt on the exact same **6+2 FSM** and **8 roles** as [`GAME_DEV_WORKFLOW.md`](GAME_DEV_WORKFLOW.md) (collapsing legacy 22-agent ceremony into structured `ReviewHandoff` invariants and modern late-2026 Android tooling).

## 1. Control Loop & Roles

Uses the identical 6+2 FSM (`PREFLIGHT → SPEC_READY → IMPLEMENTING → VERIFYING → REVIEWING → FEATURE_READY`, plus `DEBUGGING` / `ESCALATED`) configured via `workflow/project.yaml` (`project_type: android`).

- **Upstream (outside loop):** `designer` (UX flows, Material 3 component specs, accessibility targets, `ux_accepted`) and `creative-producer` (icons, adaptive launcher assets, illustrations, `visual_assets_ready`). Play Store listing, signing, and release promotion stay outside the coding loop (`infra` + human gate).
- **Engineering loop:** `coordinator` → `planner` → `implementer` (micro-TDD) → `reviewer` (isolated read-only invariant check).
- **Lightweight tasks:** Single-file copy, string resource, or doc fixes outside `high_confirmation_paths` bypass full FSM ceremony while still running lint/unit tests.

## 2. Mandatory `ReviewHandoff` Invariants (`project_type: android`)

| Invariant | What `reviewer` verifies |
|-----------|--------------------------|
| `architecture_layer_hygiene` | Unidirectional data flow (Compose UI → ViewModel/state holder → Domain/UseCase → Repository/Data); no Android `Context`/DB/network leakage into pure domain logic; Gradle version catalog (`gradle/libs.versions.toml`) respected. |
| `security_and_privacy_checked` | Least-privilege permissions in `AndroidManifest.xml`, no hardcoded secrets/tokens, secure storage (`EncryptedSharedPreferences`/Keystore), explicit R8/ProGuard keep rules for reflection/serialization. |
| `accessibility_checked` | WCAG AA contrast (≥ 4.5:1 text, ≥ 3:1 large/UI), 48dp minimum touch targets, meaningful `contentDescription` / semantics for TalkBack, font scaling up to 200% without clipping. |
| `scope_respected` | Only `TaskHandoff.scope.allowed_write_paths` modified; `local.properties`, `keystore`, `.env` untouched (`protected_write_prefixes`). |
| `tests_cover_acceptance_criteria` | Real JVM/Robolectric unit tests and Compose UI tests (`createComposeRule`) pass with recorded command output. |

## 3. Late-2026 Android Tooling & Verification

- **Fast inner loop:** `./gradlew testDebugUnitTest` (JUnit5 + Robolectric) and `./gradlew lintDebug`.
- **Visual & UI verification:** Jetpack Compose `@Preview` screenshot/golden checks, Android CLI / `adb` / Device Hub captures, and multimodal LLM visual inspection of rendered screens for layout, dark-mode, and contrast defects before `REVIEWING`.
- **High-confirmation paths:** `app/build.gradle.kts`, `app/src/main/AndroidManifest.xml`, `gradle/libs.versions.toml` automatically trigger `high_confirmation_zone = true` (+1 model tier bump).

## 4. Personal Memory & Git Safety

- Follow the root `AGENTS.md` `memory` MCP rule (`memory_core`, `memory_search`, `taste_profile("UX")`, `memory_propose`) to align UI/UX defaults with Tudor's preferences without unnecessary escalations (auto-resolve at confidence `>= 0.85` outside `security` / `breaking_api` / `destructive_git`).
- Never commit `local.properties`, signing keystores, or `.env`; run `python3 scripts/workflow.py git-mr check` before pushing.
