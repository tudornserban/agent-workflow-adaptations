# Agentic Workflow Adaptation: Android App Development

> **Document type:** Workflow architecture analysis  
> **Author:** Workflow Architect (adapted from equinox-trading multi-agent framework)  
> **Target:** Native Android development (Kotlin / Java + Jetpack), full production pipeline  
> **Coverage:** Full production — app design, UX, UI, code, backend, infra, QA, Play Store

---

## 0. Orientation

### 0.1 Global workflow flags (`GIT_ENABLED`)

Mutating Git operations across this workspace are gated by **`AgentWorkflowAdaptations/workflow-flags.yaml`** (`GIT_ENABLED`). When `false`, agents must skip or defer commits, pushes, merges, submodule updates, and similar actions and append a line to **`AgentWorkflowAdaptations/logs/git-deferred-actions.log`**. Full rules: **`AgentWorkflowAdaptations/docs/GIT_WORKFLOW_POLICY.md`**. Cursor applies **`.cursor/rules/git-workflow-flags.mdc`** workspace-wide.

The equinox-trading workflow is a **multi-agent software factory** built on a Python orchestrator state machine and a coordinator agent that delegates to specialist agents. The code loop is:

```
SPEC_ACCEPTED → TEST_PLAN_READY → REVIEW_TESTS_PASSED → IMPLEMENTATION
  → REVIEW_CODE_PASSED → BUILD_PASSED → UNIT_TESTS_PASSED → BACKTEST_TESTS_PASSED
  → SIMULATED_LIVE_PASSED → FEATURE_READY
```

For Android app development, the **planning and coordination layer is structurally identical**. The implementation layer changes language (Kotlin/Java) and platform (Android SDK, Jetpack), and new agents appear for UX/UI design, app store operations, device compatibility, and security. The backend / infra integration is a significant new concern absent in the self-contained trading engine.

---

## 1. Architecture Overview

### 1.1 Layer Map

```
┌─────────────────────────────────────────────────────────────────┐
│  CREATIVE LAYER                                                 │
│  Product / UX Agent  ·  UI Design Agent  ·  Brand / Asset Agent │
└──────────────────────────────┬──────────────────────────────────┘
                               │ Approved design artifacts
┌──────────────────────────────▼──────────────────────────────────┐
│  PLANNING LAYER                                                 │
│  Epic Planner  ·  Feature Planner  ·  Coordinator              │
└──────────────────────────────┬──────────────────────────────────┘
                               │ SPEC_ACCEPTED
┌──────────────────────────────▼──────────────────────────────────┐
│  IMPLEMENTATION LAYER                                           │
│  Android Coding Agent (Kotlin)  ·  TDD Planner                 │
│  Backend Integration Agent  ·  Architecture Agent              │
└──────────────────────────────┬──────────────────────────────────┘
                               │ FEATURE_READY
┌──────────────────────────────▼──────────────────────────────────┐
│  QUALITY LAYER                                                  │
│  Review Agent  ·  QA / UI Test Agent  ·  Security Agent        │
│  Accessibility Agent  ·  Performance Agent                     │
└──────────────────────────────┬──────────────────────────────────┘
                               │
┌──────────────────────────────▼──────────────────────────────────┐
│  INFRA / RELEASE LAYER                                          │
│  Infrastructure Agent  ·  App Store Agent  ·  Device Matrix    │
└─────────────────────────────────────────────────────────────────┘
```

### 1.2 Correspondence Table

| equinox-trading agent | Android equivalent | Change required |
|-----------------------|--------------------|-----------------|
| Epic Planner | Epic Planner (Android) | Same pattern |
| Feature Planner | Feature Planner (Android) | Same pattern; specs describe user stories, not financial algorithms |
| Coordinator Agent | Coordinator Agent | **No change** — same state machine and delegation logic |
| C++ Coding Agent | Android Coding Agent (Kotlin) | Different language; different domain rules |
| TDD Planner | TDD Planner (Android) | Same structure; test categories change (unit, Espresso UI, integration) |
| Review Agent | Review Agent (Android) | Same pattern; review rules extended for Android patterns |
| Data Agent | Test Data / Mock Agent | Provides mock API responses and test fixtures |
| Documentation Agent | Documentation Agent | Same pattern; target docs change |
| Documentation Auditor | Documentation Auditor | **No change** |
| Infrastructure Agent | Infrastructure Agent (Android) | Same CI/CD pattern; adds Gradle, signing, Play Store deploy |
| User Clone Agent | User Clone Agent | Same; answers questions about product vision |
| Workflow Architect | Workflow Architect | **No change** |
| — | Product / UX Agent | **New** |
| — | UI Design Agent | **New** |
| — | Brand / Asset Agent | **New** |
| — | Architecture Agent | **New** |
| — | Backend Integration Agent | **New** |
| — | QA / UI Test Agent | **New** |
| — | Security Agent | **New** |
| — | Accessibility Agent | **New** |
| — | Performance Agent | **New** |
| — | App Store Agent | **New** |
| — | Device Matrix Agent | **New** |

---

## 2. Agents That Transfer Directly

### 2.1 Coordinator Agent
**Status: Identical**

Runs `orchestrator/mvp_orchestrator.py --local --auto`. Two state renames:
- `BACKTEST_TESTS_PASSED` → `INTEGRATION_TESTS_PASSED`
- `SIMULATED_LIVE_PASSED` → `UI_TESTS_PASSED`

All retry counters, failure routing, escalation logic, epic-run mode, and blocking-item checks are unchanged.

### 2.2 Epic Planner
**Status: Same pattern, different domain vocabulary**

Produces `docs/epics/<epic_id>/epic_understanding.md` and `feature_breakdown.md`. Domain vocabulary: epics map to product milestones (e.g. "Onboarding & Auth", "Core Feed Experience"), features map to user stories or capabilities (e.g. "Google Sign-In", "Infinite Scroll Feed").

The `epic-planner-discussion-rules` skill is reused. An `android-epic-discussion-rules` addendum covers: target API level range, Play Store policy compliance, user privacy impact, feature flag strategy for gradual rollout.

### 2.3 Feature Planner
**Status: Same pattern, different spec vocabulary**

Produces `specs/<feature_id>/feature_understanding.md`. Domain additions:
- `modules_affected`: e.g. `com.example.app.auth`, `com.example.app.feed`, `com.example.app.data.repository`
- `api_dependencies`: REST/GraphQL endpoints required (consumed or new)
- `minimum_api_level`: Android API level constraint
- `privacy_impact`: data collected, permissions required (CAMERA, LOCATION, etc.)
- `offline_behaviour`: how the feature behaves with no network

The discussion rules skill is reused; `android-feature-discussion-rules` is added for Android-specific discovery (permission rationale, background execution constraints, deep link requirements).

### 2.4 Android Coding Agent (Kotlin)
**Status: Structurally identical; language and domain rules replaced**

The micro-TDD cycle is **identical**: STEP_PLAN → STEP_UNIT_TEST → STEP_IMPLEMENT → STEP_BUILD → STEP_UNIT_TEST_RUN → STEP_REVIEW → STEP_COMMIT. Checkpoint and metrics artefacts are the same. Debug workflow is the same.

**Coding guidelines (replacing C++ rules):**
- **Language**: Kotlin preferred; Java interop where required
- **Architecture**: MVVM or MVI with Jetpack ViewModel + StateFlow / LiveData
- **Dependency injection**: Hilt
- **Async**: Kotlin coroutines + Flow; no raw threads or AsyncTask
- **Naming**: PascalCase classes, camelCase functions and properties, underscore-prefixed private members (or Kotlin idioms with `_` backing property convention), SCREAMING_SNAKE_CASE constants
- **Null safety**: leverage Kotlin nullability; no `!!` without explicit justification
- **Anti-patterns**: no God Activities, no business logic in Fragments/Activities, no SharedPreferences for complex state (use DataStore), no synchronous network calls on main thread

**Modification zones (Android equivalent):**
- Protected: third-party SDKs in `libs/`, generated Room/Hilt code
- High confirmation: core data layer (repositories, database schema), auth flows, payment integrations
- Medium confirmation: individual ViewModels, navigation graph, data source implementations
- Low confirmation: UI composables, string resources, layout files
- Free: tests, docs, comments, resource values

**Skills to use**: `kotlin-implementation` (new), `android-best-practices` (new), `android-build-and-runtime-errors` (new — ANRs, ProGuard mapping, R8 stripping issues, Compose recomposition traps).

### 2.5 TDD Planner (Android)
**Status: Same structure; test categories adapted**

- **Category 1 (Existing)**: Tests that must stay green — regression guard
- **Category 2 (Unit)**: JUnit 5 + Mockk / MockWebServer unit tests for ViewModel, UseCase, Repository logic; pure JVM, no Android framework
- **Category 3 (Integration)**: Room database tests, WorkManager tests, Hilt integration tests — analogous to backtester functional tests; these exercise real Android components with a test device or Robolectric
- **Category 4 (UI / E2E)**: Espresso or Compose UI tests running on emulator; analogous to simulated live tests

State machine renames:
```
BACKTEST_TESTS_PASSED  →  INTEGRATION_TESTS_PASSED
SIMULATED_LIVE_PASSED  →  UI_TESTS_PASSED
```

### 2.6 Review Agent (Android)
**Status: Same structure; review rules extended**

Same gate positions (Gate 1: TDD plan and test code; Gate 2: implementation). Additional review rules:
- No business logic in Activity / Fragment / Composable
- ViewModel must not hold references to Context, View, or Fragment
- All coroutines launched in viewModelScope or a DI-provided scope (not GlobalScope)
- Permissions requested at runtime with correct rationale (no silent requests)
- No cleartext HTTP in production manifest
- Room schema migrations versioned and tested
- ProGuard / R8 rules added for any new reflection-dependent library
- No blocking calls on Dispatchers.Main

### 2.7 Test Data / Mock Agent
**Status: Adapted from Data Agent**

Instead of synthetic financial market data, produces:
- Mock API response JSON fixtures (`test/fixtures/<endpoint>/`)
- MockWebServer configurations for integration tests
- Room pre-populated test databases
- Synthetic user profile data for UI tests

Follows the same workflow: read data requirements from TDD Planner, check existing fixture catalog, produce and validate, update catalog. Skills: `android-test-data-preparation` (new; analogous to `test-data-preparation`).

### 2.8 Documentation Agent
**Status: Same; target documents change**

Runs at DOCS_UPDATED. Updates:
- New Kotlin classes/modules → `docs/architecture/MODULES.md`
- New REST endpoints consumed → `docs/api/API_INTEGRATION.md`
- Permission changes → `docs/privacy/PERMISSIONS.md`
- Navigation changes → `docs/ui/NAVIGATION_GRAPH.md`
- Play Store metadata → `docs/release/STORE_LISTING.md`

Feature request promotion and progress tracking are identical.

### 2.9 Documentation Auditor
**Status: Identical**

Audit mode and document-from-implementation mode work without change.

### 2.10 Infrastructure Agent (Android)
**Status: Same pattern; build targets and packaging change**

Owns:
- Gradle build system (build.gradle.kts, version catalogs)
- CI/CD pipelines (GitHub Actions or GitLab CI): lint, unit tests, instrumented tests on emulator, build APK/AAB
- Signing configuration (keystore management, Play App Signing)
- Firebase App Distribution for internal builds
- Play Store deployment pipeline (via Fastlane or Google Play API)

Skills reused: `gitlab-ci-patterns`.  
New skill required: `android-build-pipeline` (Gradle tasks, AGP versions, Play Store upload, Firebase distribution).

### 2.11 User Clone Agent
**Status: Same**

Answers questions about product vision, target user persona, and business priorities from `docs/strategic/` — which now contains the Product Requirements Document, user research synthesis, and competitive analysis.

### 2.12 Workflow Architect
**Status: Identical**

---

## 3. New Agents: Creative Layer

### 3.1 Product / UX Agent
**Scope: User experience strategy and flow design. Upstream of the code loop.**

**Responsibilities:**
- Maintain the Product Requirements Document (PRD) at `docs/product/PRD.md`
- Translate business goals into user stories and acceptance criteria
- Produce UX flows and information architecture: user journey maps, navigation trees
- Produce wireframes (described in structured markdown or linked to Figma) at `docs/ux/flows/<screen_id>.md`
- Define success metrics per feature (retention, conversion, error rate targets)
- Review implemented features against UX intent (post-feature usability check)
- Maintain the product backlog alongside the Epic Planner

**Artifacts produced:**
- `docs/product/PRD.md`
- `docs/ux/flows/<screen_id>.md`
- `docs/ux/USER_JOURNEYS.md`
- `docs/ux/INFORMATION_ARCHITECTURE.md`

**Interaction with code loop:** A UX flow must be accepted (ux_accepted flag set) before a Feature Planner run starts for any user-facing feature. Infrastructure-only features bypass this gate.

> **Further analysis needed:** Integration with Figma (automated export of annotated screens as inputs to the UI Design Agent). Usability test planning and result ingestion. A/B test hypothesis tracking integrated with Firebase Remote Config.

### 3.2 UI Design Agent
**Scope: Material Design / custom design system; component specifications.**

**Responsibilities:**
- Maintain the Design System at `docs/ui/DESIGN_SYSTEM.md` (colour tokens, typography scale, spacing grid, elevation, component library)
- Produce component-level specifications for each UI feature: component name, states, variants, interaction model, accessibility notes
- Review implemented Compose UI against spec (visual correctness, animation behaviour, dark mode)
- Flag design debt (components drifting from design system, hardcoded colours)
- Export design tokens for use in Compose theme

**Artifacts produced:**
- `docs/ui/DESIGN_SYSTEM.md`
- `docs/ui/components/<component_id>.md`
- `docs/ui/screens/<screen_id>.md` (detailed spec, consuming UX flows)
- UI review reports (analogous to review_gate reports)

> **Further analysis needed:** Automated visual regression testing (Paparazzi / Shot libraries) as a CI step driven by UI Design Agent baselines. The handoff protocol between UX Agent (flows) and UI Agent (visual spec). Dark mode / dynamic colour token management.

### 3.3 Brand / Asset Agent
**Scope: Graphical assets, icons, illustrations, animations.**

**Responsibilities:**
- Validate delivered brand assets (app icon, splash screen, marketing imagery) against brand guidelines
- Manage Android resource variants: mdpi/hdpi/xhdpi/xxhdpi/xxxhdpi, night mode, RTL
- Maintain `docs/art/ASSET_CATALOG.md`
- Ensure Lottie animations are correctly exported and memory-budgeted
- Produce Vector Drawable conversions from SVG

> **Further analysis needed:** Automated density variant generation from master SVG. Asset compression pipeline (WebP conversion). Handling licensed/third-party asset tracking.

---

## 4. New Agents: Implementation Layer

### 4.1 Architecture Agent
**Scope: App architecture decisions, module graph, dependency rules.**

**Responsibilities:**
- Maintain `docs/architecture/APP_ARCHITECTURE.md` (module graph, layer definitions, dependency rules)
- Review new feature branches for architecture compliance: correct layer placement, no layer inversion, no circular dependencies
- Propose module split when a module exceeds complexity thresholds
- Maintain Dependency Injection graph consistency (Hilt modules, scopes)
- Analogous to the Workflow Architect but for application architecture, not agent infrastructure

**Key concern:** Android apps frequently accumulate architectural debt (leaky abstractions between UI and data layers, shared mutable state in static fields). The Architecture Agent provides an early warning system.

> **Further analysis needed:** Automated dependency graph analysis (`./gradlew :app:dependencies` output parsed and diffed). Module-level build time tracking. The boundary with the Infrastructure Agent (module structure vs. build system configuration).

### 4.2 Backend Integration Agent
**Scope: REST/GraphQL API integration, authentication, remote data management.**

**Responsibilities:**
- Produce API integration specs from feature specs: endpoint list, request/response schemas, error cases, retry policy
- Implement Retrofit service interfaces and response mappers
- Set up MockWebServer fixtures for testing
- Manage authentication token lifecycle (OAuth 2.0, JWT refresh)
- Define offline caching strategy (Room, DataStore, or in-memory)
- Handle API versioning and backward compatibility

**Interaction with the code loop:** For features with an API dependency, the Backend Integration Agent runs in parallel with or before the Android Coding Agent. The Feature Planner spec must list `api_dependencies`; the Backend Integration Agent validates these against the actual backend contract before implementation starts.

> **Further analysis needed:** Contract testing (Pact or similar) between Android client and backend. GraphQL schema subscription to auto-generate Kotlin models. gRPC / Protobuf integration patterns if the backend uses gRPC.

---

## 5. New Agents: Quality Layer

### 5.1 QA / UI Test Agent
**Scope: Espresso and Compose UI tests, manual QA test plans.**

**Responsibilities:**
- Produce UI test plans from feature specs (screens to cover, user paths, edge cases)
- Implement Espresso / Compose UI tests (analogous to simulated live tests)
- Run tests on emulator matrix (multiple API levels, screen sizes) in CI
- File structured bug reports at `docs/qa/bugs/<bug_id>.md`
- Maintain the regression UI test suite

**State machine:** Feeds `UI_TESTS_PASSED`.

> **Further analysis needed:** Emulator farm management (Firebase Test Lab, Browserstack Automate). Flaky test quarantine strategy. Accessibility audit automation integrated into the UI test run (Accessibility Test Framework for Android).

### 5.2 Security Agent
**Scope: Security review, ProGuard/R8 configuration, data handling audit.**

**Responsibilities:**
- Review features for security compliance: cleartext traffic, certificate pinning, data-at-rest encryption, exported components
- Validate ProGuard / R8 keep rules for new reflection-dependent code
- Audit permission declarations (no overprivileged permissions)
- Check for common Android security issues: exported Activities without permission, WebView with JavaScript enabled + file access, insecure random number generators
- Produce `docs/security/SECURITY_AUDIT_<date>.md`

> **Further analysis needed:** Automated static analysis integration (MobSF, semgrep Android rules) as a pre-review gate. Dynamic analysis (SSL pinning bypass detection, root detection). OWASP Mobile Top 10 checklist automation.

### 5.3 Accessibility Agent
**Scope: WCAG / Android accessibility compliance.**

**Responsibilities:**
- Review UI implementations against accessibility standards: content descriptions, touch target sizes (≥ 48dp), colour contrast ratios (WCAG AA minimum), focus order
- Run TalkBack traversal test plans
- Produce accessibility audit reports

> **Further analysis needed:** Automated Accessibility Test Framework (ATF) integration in Espresso tests. Screen reader narrative review (requires manual execution or a TalkBack automation harness).

### 5.4 Performance Agent (Android)
**Scope: App performance: startup time, frame rate, battery, memory.**

**Responsibilities:**
- Measure and baseline: cold start, warm start, first frame render time
- Profile frame rate in UI-heavy flows (Jetpack Macrobenchmark)
- Audit memory allocations per feature (heap dumps, allocation tracking)
- Monitor battery impact (JobScheduler / WorkManager usage patterns)
- Produce `docs/perf/PERF_REPORT_<date>.md`
- Propose optimisations; Android Coding Agent executes them

> **Further analysis needed:** Macrobenchmark CI integration. Firebase Performance Monitoring for real-device data post-launch. Baseline Profiles (Compose / ART compilation hints) generation workflow.

---

## 6. New Agents: Infra / Release Layer

### 6.1 App Store Agent
**Scope: Google Play Store listing, release management, review compliance.**

**Responsibilities:**
- Maintain Play Store listing content: title, short/full description, screenshots, feature graphic, changelogs
- Manage release tracks: internal → closed testing → open testing → production
- Validate app against Play Store policies (content policy, permissions policy, data safety section)
- Produce and upload APK/AAB via Play Developer API (Fastlane or manual)
- Maintain `docs/release/STORE_LISTING.md` and `docs/release/RELEASE_HISTORY.md`

> **Further analysis needed:** Staged rollout automation (percentage-based rollout tied to crash rate monitoring). Play Store review escalation (policy rejection handling). Multi-country localisation of store listing.

### 6.2 Device Matrix Agent
**Scope: Device and API level compatibility verification.**

**Responsibilities:**
- Maintain the target device matrix: minimum API level, target API level, tested device list
- Run the instrumented test suite on Firebase Test Lab across the matrix
- Triage device-specific failures (manufacturer UI customisations, specific Android versions)
- Maintain `docs/qa/DEVICE_MATRIX.md`

> **Further analysis needed:** Physical device lab vs. cloud emulator cost/coverage tradeoff. Automated screenshot comparison across form factors (tablets, foldables). Vendor-specific issues catalog (analogous to `LESSONS_LEARNED.md`).

---

## 7. State Machine (Android MVP Loop)

```
SPEC_ACCEPTED
  → TEST_PLAN_READY
  → REVIEW_TESTS_PASSED
  → IMPLEMENTATION
  → REVIEW_CODE_PASSED
  → BUILD_PASSED
  → UNIT_TESTS_PASSED
  → INTEGRATION_TESTS_PASSED       ← was BACKTEST_TESTS_PASSED
  → UI_TESTS_PASSED                ← was SIMULATED_LIVE_PASSED
  → FEATURE_READY
```

All rollback rules, retry counters, DEBUG state, escalation logic, and blocking-item checks are identical to equinox-trading.

**Pre-loop gates:**
- UX-facing features require `ux_accepted` flag set on the UX flow document.
- Features with API dependencies require Backend Integration Agent to confirm the API contract before `SPEC_ACCEPTED`.

---

## 8. Artifacts Map

| equinox-trading artifact | Android equivalent |
|--------------------------|--------------------|
| `specs/<feature_id>/feature_understanding.md` | Same |
| `specs/<feature_id>/tdd_plan.md` | Same |
| `specs/<feature_id>/checkpoint.md` | Same |
| `specs/<feature_id>/coding_agent_metrics.json` | Same |
| `docs/GLOBAL_FEATURE_REQUESTS.md` | Same |
| `docs/architecture/NAMESPACES.md` | `docs/architecture/MODULES.md` |
| `docs/data/TEST_DATA_CATALOG.md` | `docs/test/FIXTURES_CATALOG.md` |
| `docs/testing/LESSONS_LEARNED.md` | Same (Android-specific gotchas) |
| — | `docs/product/PRD.md` |
| — | `docs/ux/flows/<screen_id>.md` |
| — | `docs/ui/DESIGN_SYSTEM.md` |
| — | `docs/ui/components/<component_id>.md` |
| — | `docs/api/API_INTEGRATION.md` |
| — | `docs/privacy/PERMISSIONS.md` |
| — | `docs/security/SECURITY_AUDIT_<date>.md` |
| — | `docs/perf/PERF_REPORT_<date>.md` |
| — | `docs/qa/DEVICE_MATRIX.md` |
| — | `docs/release/STORE_LISTING.md` |
| — | `docs/release/RELEASE_HISTORY.md` |

---

## 9. Skills Map

| equinox skill | Android equivalent | Status |
|---------------|--------------------|--------|
| `cpp-implementation` | `kotlin-implementation` | New |
| `cpp-best-practices` | `android-best-practices` | New |
| `cpp-unit-tests` | `android-unit-tests` | New |
| `cpp-debug` | `android-debug-and-runtime-errors` | New |
| `test-data-preparation` | `android-test-data-preparation` | New |
| `agentic-workflow-architecture` | Same | Identical |
| `multi-agent-patterns` | Same | Identical |
| `documentation-audit` | Same | Identical |
| `documentation-from-implementation` | Same | Identical |
| `autonomous-agent-patterns` | Same | Identical |
| `project-values` | `project-values` (Android addendum) | Adapt |
| `gitlab-ci-patterns` | `gitlab-ci-patterns` + Gradle/Play steps | Adapt |
| `feature-planner-discussion-rules` | `android-feature-discussion-rules` | New |
| `epic-planner-discussion-rules` | Same + Android addendum | Adapt |
| — | `android-build-pipeline` | New |
| — | `android-architecture-patterns` | New |
| — | `android-security-patterns` | New |
| — | `play-store-release-patterns` | New |
| — | `backend-integration-patterns` | New |

---

## 10. Modification Zones (Android Equivalent)

| Zone | Android equivalent | Confirmation |
|------|-------------------|--------------|
| Protected | Third-party AARs in `libs/`, generated Room/Hilt/Protobuf code | Never modify |
| High confirmation | Auth flow, payment integration, data layer (repositories, DAO), API client | Always ask |
| Medium confirmation | ViewModels, navigation graph, WorkManager tasks, DataStore | Ask if unclear |
| Low confirmation | Composable UI, string resources, layout files, theme tokens | Proceed with caution |
| Free | Test files, documentation, comments, resource values, string translations | Modify autonomously |

---

## 11. Key Differences from equinox-trading

### Language change
The C++ Coding Agent is replaced by a Kotlin Coding Agent. The micro-TDD loop structure is identical; the coding rules, build system (Gradle, not CMake), and debug workflow differ.

### No "backtester" equivalent
equinox-trading's backtester is a deterministic replay engine. Android has no direct equivalent. The analogue is:
- **Integration tests** with Room in-memory database + MockWebServer (fast, deterministic)
- **UI tests** on emulator (slower, more realistic)

This is why `BACKTEST_TESTS_PASSED` maps to `INTEGRATION_TESTS_PASSED` and `SIMULATED_LIVE_PASSED` maps to `UI_TESTS_PASSED`.

### Backend dependency
equinox-trading is a self-contained C++ system. An Android app is typically a thin client over a backend API. The **Backend Integration Agent** is a material addition with no equinox-trading parallel. API contract management and mock server setup are first-class concerns.

### Device fragmentation
equinox-trading runs on a controlled server environment. Android must target hundreds of device/OS combinations. The **Device Matrix Agent** and Firebase Test Lab integration address this concern with no equinox-trading equivalent.

### Distribution pipeline
Trading software is deployed internally. Android apps go through Google Play review, staged rollouts, and public store listings. The **App Store Agent** handles this with no equinox-trading equivalent.

### Privacy and security surface
equinox-trading handles financial data on a private server. Android apps run on user devices, request device permissions, and are subject to Play Store policy review. The **Security Agent** and explicit `privacy_impact` field in feature specs address this.

---

## 12. Open Questions (for Further Analysis)

1. **iOS parity / cross-platform**: If a companion iOS app is required, should the workflow use Kotlin Multiplatform (KMP) — sharing business logic — or treat iOS as a separate project with a Swift Coding Agent? KMP would allow the same Repository and UseCase layer to be shared; the Android and iOS Coding Agents would each own their UI layer.
2. **Backend development**: If the backend is also developed in-house, should the Backend Integration Agent be elevated to a full Backend Coding Agent with its own sub-loop? The orchestrator would need to support parallel feature tracks (client + server simultaneously).
3. **Push notifications and background sync**: WorkManager and FCM integration have their own complexity. A dedicated Background Services Agent may be warranted for notification-heavy apps.
4. **Offline-first architecture**: The Feature Planner `offline_behaviour` field needs a corresponding test category (offline simulation tests). The TDD Planner needs guidance on simulating network states in tests.
5. **Analytics and attribution**: Firebase Analytics, Amplitude, or Mixpanel instrumentation is often feature-coupled. An Analytics Agent tracking event naming conventions and schema would prevent analytics debt.
6. **Accessibility compliance level**: WCAG AA is a minimum; some markets require WCAG AAA or regional standards. The Accessibility Agent scope depends on the target market.
7. **Feature flags**: Gradual rollout and A/B testing via Firebase Remote Config or LaunchDarkly. Feature flag lifecycle management (creation, clean-up) needs an agent or a clearly defined agent responsibility.
