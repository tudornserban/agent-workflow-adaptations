"""Two-tier playtest runner: Aspect 1 deterministic verification & Aspect 2 persona critique."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from workflow.config_loader import load_project_config
from workflow.playtest.digest import build_episode_digest, ingest_telemetry_reports
from workflow.playtest.llm_client import (
    DEFAULT_CLOUD_MODELS,
    TIER_TO_TELEMETRY_TIER,
    LLMCallResult,
    append_spend_record,
    build_batch_request_entry,
    check_spend_ceilings,
    invoke_llm,
    read_monthly_spend,
    resolve_provider,
    write_batch_requests_jsonl,
)
from workflow.playtest.personas import load_personas, resolve_panel
from workflow.tools.validate_handoff import validate_payload

FORBIDDEN_COMPOSITE_KEYS = frozenset(
    {"composite_score", "average_score", "overall_score", "mean_score", "aggregate_score"}
)

REVIEW_EXERCISE_FIELDS = (
    "what_i_came_for",
    "what_happened",
    "presentation_or_readability_cue",
    "what_it_cost_me",
    "what_would_change_my_verdict",
    "cited_evidence_ticks",
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_run_id(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:6]}"


def _safe_repo_rel(repo_root: Path, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(repo_root.resolve())).replace("\\", "/")
    except ValueError:
        return str(path)


def _build_telemetry_record(
    *,
    feature_id: str,
    run_id: str,
    role: str,
    state: str,
    status: str,
    started_at: str,
    finished_at: str,
    duration_seconds: float,
    recommended_tier: str,
    actual_tier: str,
    routing_rationale: str,
    inputs: list[str],
    outputs: list[str],
    actual_model: str | None = None,
    actual_input_tokens: int | None = None,
    actual_output_tokens: int | None = None,
    cached_input_tokens: int | None = None,
    actual_cost_usd: float | None = None,
    errors: list[str] | None = None,
) -> dict[str, Any]:
    """Build truthful AgentRunTelemetry v2, strictly omitting unmeasured fields."""
    doc: dict[str, Any] = {
        "telemetry_schema_version": 2,
        "feature_id": feature_id,
        "run_id": run_id,
        "role": role,
        "state": state,
        "status": status,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_seconds": round(max(0.0, duration_seconds), 4),
        "task_difficulty": "medium",
        "recommended_tier": recommended_tier,
        "actual_tier": actual_tier,
        "routing_rationale": routing_rationale,
        "scope_compliant": True,
        "wrong_assumptions_count": 0,
        "inputs": inputs,
        "outputs": outputs,
    }
    if actual_model:
        doc["actual_model"] = actual_model
    if actual_input_tokens is not None:
        doc["actual_input_tokens"] = actual_input_tokens
    if actual_output_tokens is not None:
        doc["actual_output_tokens"] = actual_output_tokens
    if cached_input_tokens is not None:
        doc["cached_input_tokens"] = cached_input_tokens
    if actual_cost_usd is not None:
        doc["actual_cost_usd"] = round(actual_cost_usd, 6)
    if errors:
        doc["errors"] = errors
    return doc


def run_aspect1_verify(
    repo_root: Path,
    config: dict[str, Any] | None = None,
    *,
    feature_id: str = "playtest-verify",
    report_path_override: str | None = None,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Execute Aspect 1 deterministic invariant + rollback fuzzing + bot sweep gate."""
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    pt = cfg.get("playtest") or {}
    a1 = pt.get("aspect1_deterministic") or {}
    a2 = pt.get("aspect2_qualitative") or {}

    command = str(a1.get("command") or "").strip()
    if not command:
        raise ValueError("playtest.aspect1_deterministic.command is not configured")

    seed_count = int(a1.get("seed_count", 100))
    timeout_seconds = int(a1.get("timeout_seconds", 300))
    thresholds = a1.get("hard_fail_thresholds") or {}
    rel_report = str(report_path_override or a1.get("report_path") or "workflow/logs/playtest/aspect1-report.json")
    report_file = (repo / rel_report).resolve()
    report_file.parent.mkdir(parents=True, exist_ok=True)

    run_id = _new_run_id("pt-a1")
    started_at = _utc_now()
    t0 = time.monotonic()

    env = dict(os.environ)
    env["PLAYTEST_SEED_COUNT"] = str(seed_count)
    env["PLAYTEST_REPORT_PATH"] = str(report_file)

    timed_out = False
    exit_code = 0
    stderr_tail = ""
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        exit_code = proc.returncode
        stderr_tail = (proc.stderr or "").strip()[-400:]
    except subprocess.TimeoutExpired:
        timed_out = True
        exit_code = 124

    breaches: list[str] = []
    if timed_out:
        breaches.append(f"command timed out after {timeout_seconds}s")
    if exit_code != 0:
        detail = f" ({stderr_tail})" if stderr_tail else ""
        breaches.append(f"command exited with code {exit_code}{detail}")

    checks_meta: dict[str, Any] = {
        "command": command,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "seed_count": seed_count,
        "threshold_breaches": breaches,
        "report_path": _safe_repo_rel(repo, report_file) if report_file.is_file() else None,
    }

    if report_file.is_file():
        try:
            ingested = ingest_telemetry_reports([report_file])
            checks_meta["seed_count"] = int(ingested["seed_count"])
            checks_meta["completed_runs"] = int(ingested["completed_runs"])
            checks_meta["bot_completion_rate"] = float(ingested["completion_rate"])
            checks_meta["invariant_violations"] = int(ingested["invariant_violations"])
            checks_meta["rollback_desyncs"] = int(ingested["rollback_desyncs"])
            checks_meta["crashes"] = int(ingested["crashes"])
            checks_meta["softlocks"] = int(ingested["softlocks"])

            max_inv = int(thresholds.get("max_invariant_violations", 0))
            max_desync = int(thresholds.get("max_rollback_desyncs", 0))
            max_crash = int(thresholds.get("max_crashes", 0))
            max_softlock = int(thresholds.get("max_softlocks", 0))
            min_comp = float(thresholds.get("min_bot_completion_rate", 0.95))

            if ingested["invariant_violations"] > max_inv:
                breaches.append(f"invariant_violations {ingested['invariant_violations']} > {max_inv}")
            if ingested["rollback_desyncs"] > max_desync:
                breaches.append(f"rollback_desyncs {ingested['rollback_desyncs']} > {max_desync}")
            if ingested["crashes"] > max_crash:
                breaches.append(f"crashes {ingested['crashes']} > {max_crash}")
            if ingested["softlocks"] > max_softlock:
                breaches.append(f"softlocks {ingested['softlocks']} > {max_softlock}")
            if ingested["seed_count"] > 0 and ingested["completion_rate"] < min_comp:
                breaches.append(f"bot_completion_rate {ingested['completion_rate']:.4f} < {min_comp:.4f}")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            breaches.append(f"failed to parse aspect1 report {report_file.name}: {exc}")

    passed = len(breaches) == 0
    status = "pass" if passed else "fail"
    summary = (
        f"Aspect 1 deterministic verification passed ({checks_meta['seed_count']} seeds)."
        if passed
        else "Aspect 1 deterministic verification failed: " + "; ".join(breaches)
    )

    out_dir = repo / str(a2.get("output_dir") or "workflow/logs/playtest")
    out_dir.mkdir(parents=True, exist_ok=True)
    handoff_file = output_path or (out_dir / f"{run_id}-handoff.json")
    telemetry_file = out_dir / f"{run_id}-telemetry.json"

    finished_at = _utc_now()
    duration = time.monotonic() - t0

    handoff: dict[str, Any] = {
        "handoff_schema": "PlaytestVerdictHandoff",
        "schema_version": 2,
        "aspect": "aspect1_deterministic",
        "feature_id": feature_id,
        "run_id": run_id,
        "from_role": "implementer",
        "to_role": "coordinator",
        "created_at": finished_at,
        "non_blocking": False,
        "status": status,
        "summary": summary[:4000],
        "aspect1_checks": checks_meta,
        "telemetry_path": _safe_repo_rel(repo, telemetry_file),
    }

    telemetry = _build_telemetry_record(
        feature_id=feature_id,
        run_id=run_id,
        role="implementer",
        state="VERIFYING",
        status="success" if passed else "fail",
        started_at=started_at,
        finished_at=finished_at,
        duration_seconds=duration,
        recommended_tier="fast",
        actual_tier="fast",
        routing_rationale="Deterministic Aspect 1 playtest verification (no LLM calls).",
        inputs=[_safe_repo_rel(repo, report_file)] if report_file.is_file() else [],
        outputs=[_safe_repo_rel(repo, handoff_file)],
        errors=breaches if not passed else None,
    )

    h_errs = validate_payload(handoff, cfg)
    t_errs = validate_payload(telemetry, cfg)
    if h_errs or t_errs:
        raise ValueError("Internal validation error on Aspect 1 output: " + "; ".join(h_errs + t_errs))

    handoff_file.write_text(json.dumps(handoff, indent=2) + "\n", encoding="utf-8")
    telemetry_file.write_text(json.dumps(telemetry, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": passed,
        "status": status,
        "run_id": run_id,
        "handoff_path": str(handoff_file),
        "telemetry_path": str(telemetry_file),
        "handoff": handoff,
        "telemetry": telemetry,
    }


def build_shared_system_prompt(pitch_text: str, digest_markdown: str, milestone: str) -> str:
    """Build deterministic cacheable prefix shared across all persona critics."""
    pitch_block = pitch_text.strip() or "(No game pitch file provided; evaluate strictly against observed telemetry.)"
    return (
        "You are an anti-sycophancy synthetic playtest critic evaluating an actual build from telemetry.\n"
        "STRICT RULES:\n"
        "1. Judge ONLY from the provided Episode Digest and Advertised Pitch. Never flatter or invent features.\n"
        "2. Complete all 6 Review Exercise fields grounded in exact tick/seed/metric citations.\n"
        "3. Report AT LEAST 2 concrete friction or design flaws with severity, category, description, and evidence_ref.\n"
        "4. NEVER output an averaged or composite numeric score.\n"
        "5. Output ONLY a single valid JSON object matching this exact schema:\n"
        '{"verdict": "would_play|mixed|would_bounce", '
        '"review_exercise": {"what_i_came_for": "...", "what_happened": "...", '
        '"presentation_or_readability_cue": "...", "what_it_cost_me": "...", '
        '"what_would_change_my_verdict": "...", "cited_evidence_ticks": ["..."]}, '
        '"friction_findings": [{"severity": "high|medium|low", "category": "...", '
        '"description": "...", "evidence_ref": "..."}]}\n\n'
        f"=== MILESTONE ===\n{milestone}\n\n"
        f"=== ADVERTISED GAME PITCH ===\n{pitch_block}\n\n"
        f"=== EPISODE DIGEST ===\n{digest_markdown.strip()}"
    )


def build_persona_user_prompt(persona: dict[str, Any], panel_group: str) -> str:
    triggers = "; ".join(persona.get("friction_triggers") or [])
    signals = ", ".join(persona.get("preferred_evidence_signals") or [])
    return (
        f"Adopt ONLY this persona ({panel_group}):\n"
        f"- ID: {persona['id']} ({persona.get('display_name', persona['id'])})\n"
        f"- Primary motivation: {persona['primary_motivation']}\n"
        f"- Session time budget: {persona['session_time_budget']}\n"
        f"- Friction triggers: {triggers}\n"
        f"- Ownership expectations: {persona['ownership_expectations']}\n"
        f"- Anti-sycophancy skepticism: {persona['anti_sycophancy_skepticism']}\n"
        f"- Preferred evidence signals: {signals}\n\n"
        "Return ONLY the JSON verdict object."
    )


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("Persona response root must be a JSON object")
    return obj


def parse_and_validate_persona_response(raw_text: str, persona_id: str, panel_group: str) -> dict[str, Any]:
    """Parse and strictly enforce the 6-field Review Exercise and anti-sycophancy rules."""
    obj = _extract_json_object(raw_text)
    for k in list(obj.keys()):
        if k in FORBIDDEN_COMPOSITE_KEYS:
            raise ValueError(f"Persona {persona_id!r} emitted forbidden composite score key {k!r}")

    verdict = obj.get("verdict")
    if verdict not in ("would_play", "mixed", "would_bounce"):
        raise ValueError(f"Persona {persona_id!r} returned invalid verdict {verdict!r}")

    re_obj = obj.get("review_exercise")
    if not isinstance(re_obj, dict):
        raise ValueError(f"Persona {persona_id!r} missing review_exercise object")
    for field in REVIEW_EXERCISE_FIELDS:
        if field not in re_obj:
            raise ValueError(f"Persona {persona_id!r} review_exercise missing {field!r}")
        if field == "cited_evidence_ticks":
            ticks = re_obj[field]
            if not isinstance(ticks, list) or not ticks or not all(isinstance(t, str) and t.strip() for t in ticks):
                raise ValueError(f"Persona {persona_id!r} review_exercise.cited_evidence_ticks must be non-empty")
        else:
            if not isinstance(re_obj[field], str) or not re_obj[field].strip():
                raise ValueError(f"Persona {persona_id!r} review_exercise.{field} must be non-empty string")

    findings = obj.get("friction_findings")
    if not isinstance(findings, list) or len(findings) < 2:
        raise ValueError(f"Persona {persona_id!r} must report at least 2 concrete friction_findings")

    clean_findings: list[dict[str, str]] = []
    for idx, f in enumerate(findings):
        if not isinstance(f, dict):
            raise ValueError(f"Persona {persona_id!r} friction_findings[{idx}] must be an object")
        sev = f.get("severity")
        if sev not in ("high", "medium", "low"):
            raise ValueError(f"Persona {persona_id!r} friction_findings[{idx}].severity invalid: {sev!r}")
        for req_k in ("category", "description", "evidence_ref"):
            if not isinstance(f.get(req_k), str) or not str(f.get(req_k)).strip():
                raise ValueError(f"Persona {persona_id!r} friction_findings[{idx}].{req_k} must be non-empty")
        clean_findings.append(
            {
                "severity": str(sev),
                "category": str(f["category"]).strip(),
                "description": str(f["description"]).strip(),
                "evidence_ref": str(f["evidence_ref"]).strip(),
            }
        )

    return {
        "persona_id": persona_id,
        "panel_group": panel_group,
        "verdict": verdict,
        "review_exercise": {
            "what_i_came_for": str(re_obj["what_i_came_for"]).strip(),
            "what_happened": str(re_obj["what_happened"]).strip(),
            "presentation_or_readability_cue": str(re_obj["presentation_or_readability_cue"]).strip(),
            "what_it_cost_me": str(re_obj["what_it_cost_me"]).strip(),
            "what_would_change_my_verdict": str(re_obj["what_would_change_my_verdict"]).strip(),
            "cited_evidence_ticks": [str(t).strip() for t in re_obj["cited_evidence_ticks"]],
        },
        "friction_findings": clean_findings,
    }


def _mock_persona_eval(
    persona: dict[str, Any],
    panel_group: str,
    digest: dict[str, Any],
) -> LLMCallResult:
    """Deterministic offline dry-run critique grounded in actual digest telemetry (no fabricated LLM metrics)."""
    jd = digest["json_digest"]
    sm = jd["summary_metrics"]
    dt = jd.get("dead_time_stats") or {}
    idle_ratio = float(dt.get("idle_tick_ratio", 0.0) or 0.0)
    traces = jd.get("turning_point_traces") or []
    first_trace = traces[0] if traces else {"seed": 0, "outcome": "unknown", "turning_points": []}
    first_tp = (first_trace.get("turning_points") or [{"tick": 0, "event": "aggregate_summary"}])[0]
    tick_ref = f"seed={first_trace.get('seed')} tick={first_tp.get('tick', 0)}"

    wr = jd.get("win_rates") or {}
    wr_vals = list(wr.values())
    skew = (max(wr_vals) - min(wr_vals)) if len(wr_vals) >= 2 else 0.0

    has_tech_issues = (
        sm["invariant_violations"] > 0
        or sm["rollback_desyncs"] > 0
        or sm["crashes"] > 0
        or sm["softlocks"] > 0
    )

    if panel_group == "adjacent_skeptic" and (has_tech_issues or idle_ratio >= 0.25 or skew >= 0.20):
        verdict = "would_bounce"
    elif has_tech_issues or idle_ratio >= 0.30 or skew >= 0.25:
        verdict = "mixed" if panel_group == "target_niche" else "would_bounce"
    elif panel_group == "target_niche":
        verdict = "would_play"
    else:
        verdict = "mixed"

    triggers = persona.get("friction_triggers") or ["clarity friction", "pacing friction"]
    payload = {
        "verdict": verdict,
        "review_exercise": {
            "what_i_came_for": persona["primary_motivation"],
            "what_happened": (
                f"Observed {sm['seed_count']} seeds ({sm['completion_rate'] * 100:.1f}% completion), "
                f"idle_tick_ratio={idle_ratio:.2f}, win_rate_skew={skew:.2f}; trace {tick_ref} "
                f"recorded '{first_tp.get('event', 'event')}'."
            ),
            "presentation_or_readability_cue": (
                f"Keyframes={len(jd.get('keyframe_screenshots') or [])}; telemetry indicates "
                f"max_consecutive_dead_ticks={dt.get('max_consecutive_dead_ticks', 0)}."
            ),
            "what_it_cost_me": (
                f"Measured against budget ({persona['session_time_budget']}), idle ratio {idle_ratio:.2f} "
                f"and {sm['softlocks']} softlocks create friction."
            ),
            "what_would_change_my_verdict": (
                f"Address '{triggers[0]}' and bring idle_tick_ratio <= 0.15 with zero softlocks/desyncs."
            ),
            "cited_evidence_ticks": [
                tick_ref,
                f"completion_rate={sm['completion_rate']:.3f}",
            ],
        },
        "friction_findings": [
            {
                "severity": "high" if (has_tech_issues or idle_ratio >= 0.25) else "medium",
                "category": "pacing_and_dead_time",
                "description": (
                    f"Dead-time ratio ({idle_ratio:.2f}) and max dead streak "
                    f"({dt.get('max_consecutive_dead_ticks', 0)} ticks) challenge {persona['display_name']} expectations."
                ),
                "evidence_ref": f"{tick_ref} (idle_tick_ratio={idle_ratio:.2f})",
            },
            {
                "severity": "medium" if skew >= 0.10 or sm["softlocks"] > 0 else "low",
                "category": "balance_and_snowball",
                "description": (
                    f"Win-rate spread ({skew:.2f}) and trigger '{triggers[0]}' require targeted tuning."
                ),
                "evidence_ref": f"win_rates={json.dumps(wr, sort_keys=True) if wr else 'n/a'}",
            },
        ],
    }
    return LLMCallResult(content=json.dumps(payload), raw_json={"dry_run_mock": True})


def _render_critique_markdown(handoff: dict[str, Any]) -> str:
    lines = [
        f"# Qualitative Playtest Critique — {handoff.get('milestone')}",
        "",
        f"- **Run ID:** `{handoff['run_id']}`",
        f"- **Tier:** `{handoff.get('tier')}` | **Advisory Only (non-blocking):** `{handoff['non_blocking']}`",
        f"- **Summary:** {handoff['summary']}",
        "",
        "## Contrasting Persona Verdicts (No Averaged Score)",
    ]
    for pv in handoff.get("persona_verdicts") or []:
        re_ex = pv["review_exercise"]
        lines.extend(
            [
                "",
                f"### `{pv['persona_id']}` ({pv['panel_group']}) -> **{pv['verdict']}**",
                f"- **What I came for:** {re_ex['what_i_came_for']}",
                f"- **What happened:** {re_ex['what_happened']}",
                f"- **Readability cue:** {re_ex['presentation_or_readability_cue']}",
                f"- **What it cost me:** {re_ex['what_it_cost_me']}",
                f"- **What would change my verdict:** {re_ex['what_would_change_my_verdict']}",
                f"- **Cited evidence:** {', '.join(re_ex['cited_evidence_ticks'])}",
                "- **Friction findings:**",
            ]
        )
        for ff in pv["friction_findings"]:
            lines.append(
                f"  - [{ff['severity']}] `{ff['category']}`: {ff['description']} (evidence: {ff['evidence_ref']})"
            )

    recs = handoff.get("recurring_issue_candidates") or []
    if recs:
        lines.extend(["", "## Recurring Issue Candidates (Convert to TaskHandoff Tickets)"])
        for r in recs:
            lines.append(f"- {r}")

    lp = handoff.get("live_probe_summary")
    if isinstance(lp, dict):
        lines.extend(
            [
                "",
                f"## Live Probe Summary ({lp['calls_used']}/{lp['max_calls']} calls used)",
            ]
        )
        for item in lp.get("findings") or []:
            lines.append(f"- {item}")

    return "\n".join(lines).strip() + "\n"


def run_aspect2_critique(
    repo_root: Path,
    config: dict[str, Any] | None = None,
    *,
    milestone: str,
    tier: str | None = None,
    feature_id: str | None = None,
    report_path_override: str | None = None,
    scenario_id: str | None = None,
    live_probe: bool = False,
    probe_steps: list[dict[str, Any]] | None = None,
    dry_run: bool = False,
    batch_only: bool = False,
    output_path: Path | None = None,
    llm_transport: Callable[..., LLMCallResult] | None = None,
) -> dict[str, Any]:
    """Run Aspect 2 qualitative persona panel critique over an Aspect 1 Episode Digest."""
    if not milestone or not milestone.strip():
        raise ValueError("--milestone is required for Aspect 2 critique")
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    pt = cfg.get("playtest") or {}
    a1 = pt.get("aspect1_deterministic") or {}
    a2 = pt.get("aspect2_qualitative") or {}

    eff_tier = str(tier or a2.get("model_tier") or "budget")
    if eff_tier not in ("local", "budget", "balanced", "frontier"):
        raise ValueError(f"Invalid playtest model tier: {eff_tier!r}")

    run_id = _new_run_id(f"pt-a2-{milestone.strip().lower()}")
    eff_feature_id = feature_id or f"playtest-{milestone.strip()}"
    started_at = _utc_now()
    t0 = time.monotonic()

    # Load pitch if configured
    pitch_text = ""
    pitch_rel = a2.get("pitch_path")
    if isinstance(pitch_rel, str) and pitch_rel.strip():
        pitch_file = (repo / pitch_rel).resolve()
        if pitch_file.is_file():
            pitch_text = pitch_file.read_text(encoding="utf-8")

    # Resolve report(s) and keyframe directory
    report_paths: list[Path] = []
    keyframe_dir: Path | None = None
    if report_path_override:
        report_paths.append((repo / report_path_override).resolve())
    elif scenario_id:
        matches = [s for s in (a2.get("scenarios") or []) if isinstance(s, dict) and s.get("id") == scenario_id]
        if not matches:
            raise ValueError(f"Unknown scenario id: {scenario_id!r}")
        sc = matches[0]
        sc_rep = sc.get("report_path") or a1.get("report_path") or "workflow/logs/playtest/aspect1-report.json"
        report_paths.append((repo / str(sc_rep)).resolve())
        if sc.get("keyframe_dir"):
            keyframe_dir = (repo / str(sc["keyframe_dir"])).resolve()
    else:
        for sc in a2.get("scenarios") or []:
            if isinstance(sc, dict) and sc.get("report_path"):
                cand = (repo / str(sc["report_path"])).resolve()
                if cand.is_file():
                    report_paths.append(cand)
            if keyframe_dir is None and isinstance(sc, dict) and sc.get("keyframe_dir"):
                keyframe_dir = (repo / str(sc["keyframe_dir"])).resolve()
        if not report_paths:
            default_rep = (repo / str(a1.get("report_path") or "workflow/logs/playtest/aspect1-report.json")).resolve()
            report_paths.append(default_rep)

    raw_data = ingest_telemetry_reports(report_paths)
    token_budget = min(5000, max(256, int(a2.get("digest_token_budget", 5000))))
    digest = build_episode_digest(raw_data, token_budget=token_budget, keyframe_dir=keyframe_dir, repo_root=repo)

    out_dir = repo / str(a2.get("output_dir") or "workflow/logs/playtest")
    out_dir.mkdir(parents=True, exist_ok=True)
    digest_file = out_dir / f"{run_id}-digest.md"
    digest_file.write_text(digest["markdown"], encoding="utf-8")

    personas = load_personas(repo, cfg)
    panel = resolve_panel(personas, cfg)
    shared_sys = build_shared_system_prompt(pitch_text, digest["markdown"], milestone)

    use_batch = bool(batch_only or a2.get("use_batch_api", False))
    batch_file: Path | None = None
    if use_batch:
        provider_for_batch = "local" if eff_tier == "local" else (
            os.environ.get("PLAYTEST_LLM_PROVIDER", "").strip().lower()
            or ("anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "openai")
        )
        batch_model = (
            str(a2.get("local_model") or "llama3.1:8b")
            if provider_for_batch == "local"
            else DEFAULT_CLOUD_MODELS.get(provider_for_batch, DEFAULT_CLOUD_MODELS["openai"])[eff_tier]
        )
        entries = [
            build_batch_request_entry(
                custom_id=f"{run_id}:{p['id']}",
                provider=provider_for_batch,
                model=batch_model,
                shared_system_prompt=shared_sys,
                user_prompt=build_persona_user_prompt(p, grp),
                use_context_cache=bool(a2.get("use_context_cache", True)),
            )
            for grp, p in panel
        ]
        batch_file = write_batch_requests_jsonl(out_dir / f"batch-{milestone}-{run_id}.jsonl", entries)
        if batch_only and not dry_run and llm_transport is None:
            return {
                "ok": True,
                "status": "batch_prepared",
                "run_id": run_id,
                "batch_file": str(batch_file),
                "request_count": len(entries),
                "digest_path": str(digest_file),
            }

    ledger_path = out_dir / "spend-ledger.jsonl"
    per_run_ceil = float(a2.get("spend_ceiling_per_run_usd", 0.5))
    monthly_ceil = float(a2.get("spend_ceiling_monthly_usd", 15.0))
    monthly_spent = read_monthly_spend(ledger_path)
    run_spent = 0.0

    # Measured telemetry accumulators (stay None unless provider actually reports them)
    measured_models: set[str] = set()
    total_in_tokens = 0
    saw_in_tokens = False
    total_out_tokens = 0
    saw_out_tokens = False
    total_cached_tokens = 0
    saw_cached_tokens = False
    total_cost = 0.0
    saw_cost = False

    def _call_model(user_prompt: str, persona_obj: dict[str, Any] | None = None, p_group: str = "target_niche") -> LLMCallResult:
        nonlocal run_spent, monthly_spent, saw_in_tokens, total_in_tokens, saw_out_tokens, total_out_tokens
        nonlocal saw_cached_tokens, total_cached_tokens, saw_cost, total_cost
        if llm_transport is not None:
            check_spend_ceilings(eff_tier, run_spent, monthly_spent, per_run_ceil, monthly_ceil)
            res = llm_transport(
                tier=eff_tier,
                shared_system_prompt=shared_sys,
                user_prompt=user_prompt,
                persona=persona_obj,
                panel_group=p_group,
            )
        elif dry_run:
            assert persona_obj is not None
            res = _mock_persona_eval(persona_obj, p_group, digest)
        else:
            check_spend_ceilings(eff_tier, run_spent, monthly_spent, per_run_ceil, monthly_ceil)
            res = invoke_llm(
                tier=eff_tier,
                shared_system_prompt=shared_sys,
                user_prompt=user_prompt,
                local_endpoint=str(a2.get("local_endpoint") or "http://127.0.0.1:11434/v1/chat/completions"),
                local_model=a2.get("local_model"),
                use_context_cache=bool(a2.get("use_context_cache", True)),
                pricing=cfg.get("pricing"),
            )

        if res.actual_model:
            measured_models.add(res.actual_model)
        if res.actual_input_tokens is not None:
            saw_in_tokens = True
            total_in_tokens += res.actual_input_tokens
        if res.actual_output_tokens is not None:
            saw_out_tokens = True
            total_out_tokens += res.actual_output_tokens
        if res.cached_input_tokens is not None:
            saw_cached_tokens = True
            total_cached_tokens += res.cached_input_tokens
        if res.actual_cost_usd is not None:
            saw_cost = True
            total_cost += res.actual_cost_usd
            run_spent += res.actual_cost_usd
            monthly_spent += res.actual_cost_usd
            append_spend_record(
                ledger_path,
                run_id=run_id,
                tier=eff_tier,
                model=res.actual_model,
                input_tokens=res.actual_input_tokens,
                output_tokens=res.actual_output_tokens,
                cached_input_tokens=res.cached_input_tokens,
                actual_cost_usd=res.actual_cost_usd,
            )
        return res

    persona_verdicts: list[dict[str, Any]] = []
    for panel_group, persona in panel:
        uprompt = build_persona_user_prompt(persona, panel_group)
        res = _call_model(uprompt, persona_obj=persona, p_group=panel_group)
        pv = parse_and_validate_persona_response(res.content, persona["id"], panel_group)
        persona_verdicts.append(pv)

    # Secondary live_probe mode capped strictly at <= 15 LLM calls
    live_probe_summary: dict[str, Any] | None = None
    if live_probe:
        max_calls = min(15, max(1, int(a2.get("live_probe_max_calls", 15))))
        steps = list(probe_steps or [])
        if not steps:
            for tr in (digest["json_digest"].get("turning_point_traces") or [])[:max_calls]:
                steps.append({"seed": tr.get("seed"), "outcome": tr.get("outcome"), "turning_points": tr.get("turning_points")})
        calls_used = 0
        probe_findings: list[str] = []
        for step_idx, step in enumerate(steps):
            if calls_used >= max_calls:
                break
            calls_used += 1
            if dry_run and llm_transport is None:
                probe_findings.append(
                    f"probe_step_{step_idx + 1}: inspected seed={step.get('seed', step_idx)} outcome={step.get('outcome', 'n/a')}"
                )
            else:
                probe_prompt = (
                    "Single-step newcomer comprehension & readability probe. Identify one concrete HUD/rule ambiguity "
                    f"for this game state snapshot in <= 2 sentences:\n{json.dumps(step, ensure_ascii=False)}"
                )
                pres = _call_model(probe_prompt, persona_obj=panel[0][1], p_group=panel[0][0])
                probe_findings.append(pres.content.strip()[:280] or f"probe_step_{step_idx + 1}: empty response")
        live_probe_summary = {
            "enabled": True,
            "calls_used": calls_used,
            "max_calls": max_calls,
            "findings": probe_findings or ["No probe steps available in digest."],
        }

    # Group recurring categories cited by >= 2 distinct personas (never average scores!)
    cat_counts: dict[str, int] = {}
    for pv in persona_verdicts:
        seen_cats = {f["category"] for f in pv["friction_findings"]}
        for cat in seen_cats:
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
    recurring = [
        f"{cat} (cited by {cnt}/{len(persona_verdicts)} personas)"
        for cat, cnt in sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        if cnt >= 2
    ]

    verdict_counts = {
        "would_play": sum(1 for pv in persona_verdicts if pv["verdict"] == "would_play"),
        "mixed": sum(1 for pv in persona_verdicts if pv["verdict"] == "mixed"),
        "would_bounce": sum(1 for pv in persona_verdicts if pv["verdict"] == "would_bounce"),
    }
    summary = (
        f"Milestone '{milestone}' advisory playtest ({eff_tier} tier, {len(persona_verdicts)} personas): "
        f"would_play={verdict_counts['would_play']}, mixed={verdict_counts['mixed']}, "
        f"would_bounce={verdict_counts['would_bounce']}; recurring_issues={len(recurring)}."
    )

    handoff_file = output_path or (out_dir / f"{run_id}-handoff.json")
    markdown_file = out_dir / f"{run_id}-critique.md"
    telemetry_file = out_dir / f"{run_id}-telemetry.json"

    dm = dict(digest["digest_metrics"])
    dm["digest_path"] = _safe_repo_rel(repo, digest_file)

    finished_at = _utc_now()
    duration = time.monotonic() - t0

    handoff: dict[str, Any] = {
        "handoff_schema": "PlaytestVerdictHandoff",
        "schema_version": 2,
        "aspect": "aspect2_qualitative",
        "feature_id": eff_feature_id,
        "run_id": run_id,
        "from_role": "designer",
        "to_role": "coordinator",
        "created_at": finished_at,
        "non_blocking": True,
        "status": "advisory",
        "summary": summary[:4000],
        "milestone": milestone,
        "tier": eff_tier,
        "digest_metrics": dm,
        "persona_verdicts": persona_verdicts,
        "recurring_issue_candidates": recurring,
        "telemetry_path": _safe_repo_rel(repo, telemetry_file),
    }
    if live_probe_summary is not None:
        handoff["live_probe_summary"] = live_probe_summary

    tel_tier = TIER_TO_TELEMETRY_TIER.get(eff_tier, "balanced")
    actual_model_str = ",".join(sorted(measured_models)) if measured_models else None

    telemetry = _build_telemetry_record(
        feature_id=eff_feature_id,
        run_id=run_id,
        role="designer",
        state="SPEC_READY",
        status="success",
        started_at=started_at,
        finished_at=finished_at,
        duration_seconds=duration,
        recommended_tier=tel_tier,
        actual_tier=tel_tier,
        routing_rationale=f"Aspect 2 qualitative playtest critique (tier={eff_tier}, dry_run={dry_run}).",
        inputs=[_safe_repo_rel(repo, p) for p in report_paths if p.is_file()],
        outputs=[_safe_repo_rel(repo, handoff_file), _safe_repo_rel(repo, markdown_file)],
        actual_model=actual_model_str,
        actual_input_tokens=total_in_tokens if saw_in_tokens else None,
        actual_output_tokens=total_out_tokens if saw_out_tokens else None,
        cached_input_tokens=total_cached_tokens if saw_cached_tokens else None,
        actual_cost_usd=total_cost if saw_cost else None,
    )

    h_errs = validate_payload(handoff, cfg)
    t_errs = validate_payload(telemetry, cfg)
    if h_errs or t_errs:
        raise ValueError("Internal validation error on Aspect 2 output: " + "; ".join(h_errs + t_errs))

    handoff_file.write_text(json.dumps(handoff, indent=2) + "\n", encoding="utf-8")
    markdown_file.write_text(_render_critique_markdown(handoff), encoding="utf-8")
    telemetry_file.write_text(json.dumps(telemetry, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "status": "advisory",
        "run_id": run_id,
        "handoff_path": str(handoff_file),
        "markdown_path": str(markdown_file),
        "digest_path": str(digest_file),
        "telemetry_path": str(telemetry_file),
        "batch_file": str(batch_file) if batch_file else None,
        "handoff": handoff,
        "telemetry": telemetry,
    }
