# Game Playtest Onboarding Scaffold

Drop these starter files into a GameSeeds repository to adopt two-tier Automated AI Playtesting in minutes:

1. **Wire `workflow/project.yaml`:** Copy the `playtest:` block from `project.playtest.snippet.yaml` into your repo's `workflow/project.yaml` and point `aspect1_deterministic.command` to your headless fuzz/bot sweep executable (or `aspect1_harness_example.py` as a starting template).
2. **Add your game pitch:** Copy `pitch.md` to `docs/design/pitch.md` and replace with your actual Steam description or GDD hook excerpt (this is what Aspect 2 personas compare against reality).
3. **Optional persona overrides:** Copy `persona_overrides.yaml` to `docs/qa/persona_overrides.yaml` to tailor base archetypes from `workflow/playtest/personas/base_archetypes.yaml` or add game-specific personas.
4. **Emit Aspect 1 JSON telemetry:** Ensure your headless runner writes JSON matching `aspect1_harness_example.py` to `PLAYTEST_REPORT_PATH` (respecting `PLAYTEST_SEED_COUNT`).

## CLI Usage

```bash
# Aspect 1: Deterministic invariant + rollback + bot sweep gate (blocks VERIFYING -> REVIEWING on fail)
python3 scripts/workflow.py playtest verify

# Aspect 2: Zero-cost dry-run / local iteration
python3 scripts/workflow.py playtest critique --milestone M1 --tier local --dry-run

# Aspect 2: Milestone critique on budget cloud tier (non-blocking advisory)
python3 scripts/workflow.py playtest critique --milestone M1 --tier budget

# Optional coarse turn-level live probe (strictly capped <= 15 calls)
python3 scripts/workflow.py playtest critique --milestone M1 --tier budget --live-probe
```
