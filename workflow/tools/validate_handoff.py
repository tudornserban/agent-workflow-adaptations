#!/usr/bin/env python3
"""Parameterized V2 handoff and telemetry validator (Python 3.10+ stdlib only)."""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config

ROLE_IDS = frozenset(
    {
        "coordinator",
        "planner",
        "implementer",
        "reviewer",
        "designer",
        "asset-planner",
        "creative-producer",
        "infra",
        "workflow-architect",
        "director-proxy",
        "art-director",
        "loremaster",
        "game-marketing",
        "game-critic",
        "playtest-lead",
    }
)
LIFECYCLE_STATES = frozenset(
    {
        "M0_CONCEPT",
        "M1_VERTICAL_SLICE",
        "M2_PRODUCTION",
        "M3_PLAYTEST_POLISH",
        "M4_LAUNCH_PREP",
        "M5_LIVE_OPS",
        "PAUSED",
        "ESCALATED",
        "ARCHIVED",
    }
)
FINDING_SEVERITIES = frozenset({"fatal", "major", "minor"})
DECISION_SCOPES = frozenset({"local", "portfolio", "both"})
RISK_CLASSES = frozenset({"low", "medium", "high"})
LIFECYCLE_MILESTONES = frozenset({"M0", "M1", "M2", "M3", "M4", "M5"})
WORKFLOW_STATES = frozenset(
    {
        "PREFLIGHT",
        "SPEC_READY",
        "IMPLEMENTING",
        "VERIFYING",
        "DEBUGGING",
        "REVIEWING",
        "FEATURE_READY",
        "ESCALATED",
    }
)
TASK_DIFFICULTIES = frozenset({"trivial", "low", "medium", "high", "critical"})
TASK_TYPES = frozenset(
    {
        "coordination",
        "planning",
        "coding",
        "debugging",
        "review",
        "design",
        "critique",
        "marketing",
        "canon",
        "feedback",
    }
)
MODEL_TIERS = frozenset({"nano", "fast", "balanced", "reasoning", "frontier"})
CONTEXT_PACKS = frozenset({"minimal", "standard", "deep"})
ISO8601_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")

DEFAULT_INVARIANTS_BY_TYPE: dict[str, list[str]] = {
    "game": [
        "core_header_hygiene",
        "determinism_preserved",
        "scope_respected",
        "tests_cover_acceptance_criteria",
    ],
    "library": [
        "module_scope_respected",
        "interface_semver_and_changelog",
        "no_forbidden_cross_module_includes",
        "tests_cover_acceptance_criteria",
    ],
    "android": [
        "architecture_layer_hygiene",
        "security_and_privacy_checked",
        "accessibility_checked",
        "scope_respected",
        "tests_cover_acceptance_criteria",
    ],
}


def normalize_repo_path(raw: str) -> tuple[str | None, str | None]:
    """Validate and normalize a repo-relative path; return (normalized, error)."""
    if not isinstance(raw, str) or not raw.strip():
        return None, "path must be a non-empty string"
    if raw != raw.strip() or any(ord(ch) < 32 for ch in raw):
        return None, f"leading/trailing whitespace or control chars forbidden: {raw!r}"
    if raw.startswith("/") or raw.startswith("\\") or re.match(r"^[A-Za-z]:", raw):
        return None, f"absolute or drive-prefixed path forbidden: {raw!r}"
    unified = raw.replace("\\", "/")
    parts = [p for p in unified.split("/") if p != ""]
    if any(p == ".." for p in parts):
        return None, f"path traversal ('..') forbidden: {raw!r}"
    norm = posixpath.normpath(unified)
    if norm in ("", ".") or norm.startswith("..") or norm.startswith("/"):
        return None, f"invalid normalized repo path: {raw!r}"
    return norm, None


def _norm_prefix_ci(raw: str) -> str:
    norm = posixpath.normpath(raw.strip().replace("\\", "/"))
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.rstrip("/").lower()


def _matches_prefix_ci(norm_path: str, prefix: str) -> bool:
    p_norm = _norm_prefix_ci(prefix)
    target = _norm_prefix_ci(norm_path)
    if not p_norm or p_norm == ".":
        return False
    return target == p_norm or target.startswith(p_norm + "/")


def _check_non_empty_str(val: Any, field: str, errors: list[str], max_len: int | None = None) -> None:
    if not isinstance(val, str) or not val.strip():
        errors.append(f"{field} must be a non-empty string")
    elif max_len is not None and len(val) > max_len:
        errors.append(f"{field} exceeds max length {max_len}")


def _check_iso8601(val: Any, field: str, errors: list[str]) -> None:
    if not isinstance(val, str) or not ISO8601_UTC_RE.match(val):
        errors.append(f"{field} must be an ISO-8601 UTC timestamp (YYYY-MM-DDTHH:MM:SSZ)")


def _check_optional_lifecycle_state(data: dict[str, Any], errors: list[str]) -> None:
    if "lifecycle_state" in data and data["lifecycle_state"] is not None:
        if data["lifecycle_state"] not in LIFECYCLE_STATES:
            errors.append(f"invalid lifecycle_state: {data['lifecycle_state']!r}")


def effective_role_ids(config: dict[str, Any] | None) -> frozenset[str]:
    """Merge canonical ROLE_IDS with roles declared in loaded access-policy."""
    if config and isinstance(config.get("roles"), dict):
        return frozenset(set(ROLE_IDS) | set(config["roles"].keys()))
    return ROLE_IDS


def _art_director_write_allowed(norm: str, config: dict[str, Any], role: dict[str, Any]) -> bool:
    """Limit declared write scopes even when general strict mode is disabled."""
    portfolio = config.get("portfolio") or {}
    mount, error = normalize_repo_path(portfolio.get("portfolio_checkout") or "external/portfolio")
    if error or not mount:
        return False
    # Reject aliases through symlinks, including links inside otherwise allowed docs.
    repo = (config.get("_meta") or {}).get("repo_root")
    if repo:
        target = Path(repo).resolve() / norm
        try:
            if target.resolve() != target:
                return False
        except (OSError, RuntimeError):
            return False
    if not _matches_prefix_ci(norm, mount):
        return any(_matches_prefix_ci(norm, prefix) for prefix in role.get("can_write", []))
    if portfolio.get("enabled") is not True or not norm.startswith(mount + "/"):
        return False
    relative = norm[len(mount) + 1:]
    if relative in role.get("portfolio_write_files", []):
        return True
    return any(relative == directory or relative.startswith(directory + "/")
               for directory in role.get("portfolio_write_dirs", []))


def _check_write_paths(
    paths: list[str],
    role_name: str,
    forbidden_local: list[str],
    config: dict[str, Any] | None,
    field_label: str,
    errors: list[str],
) -> None:
    protected = list((config or {}).get("protected_write_prefixes") or [".env", ".env.local"])
    role_cfg = ((config or {}).get("roles") or {}).get(role_name) or {}
    role_forbidden = list(role_cfg.get("forbidden_write") or [])
    role_can_write = list(role_cfg.get("can_write") or [])
    strict_can_write = bool(((config or {}).get("flags") or {}).get("STRICT_ACCESS_CAN_WRITE", False))

    for raw in paths:
        norm, err = normalize_repo_path(raw)
        if err or norm is None:
            errors.append(f"{field_label}: {err}")
            continue
        for pref in protected:
            if _matches_prefix_ci(norm, pref):
                errors.append(f"{field_label}: path {raw!r} touches protected prefix {pref!r}")
        for pref in forbidden_local:
            if _matches_prefix_ci(norm, pref):
                errors.append(f"{field_label}: path {raw!r} conflicts with forbidden_paths {pref!r}")
        for pref in role_forbidden:
            if _matches_prefix_ci(norm, pref):
                errors.append(
                    f"{field_label}: path {raw!r} violates role {role_name!r} forbidden_write {pref!r}"
                )
        if role_name == "art-director" and config is not None:
            if not _art_director_write_allowed(norm, config, role_cfg):
                errors.append(f"{field_label}: path {raw!r} is outside art-director write scope")
        elif strict_can_write and role_can_write and "*" not in role_can_write:
            if not any(_matches_prefix_ci(norm, allow) for allow in role_can_write):
                errors.append(
                    f"{field_label}: path {raw!r} is outside role {role_name!r} can_write allowlist"
                )


def _validate_task_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "handoff_schema",
        "schema_version",
        "feature_id",
        "epic_id",
        "run_id",
        "state",
        "from_role",
        "to_role",
        "created_at",
        "task_difficulty",
        "recommended_tier",
        "routing_rationale",
        "context_pack",
        "objective",
        "scope",
        "acceptance_criteria",
    }
    optional = {
        "prior_feedback_path",
        "module_id",
        "cross_cutting",
        "task_type",
        "selected_model",
        "origin",
        "lifecycle_state",
    }
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")

    if data.get("schema_version") != 2:
        errors.append("schema_version must be 2")
    for f in ("feature_id", "epic_id", "run_id", "routing_rationale", "objective"):
        if f in data:
            _check_non_empty_str(data[f], f, errors)
    if data.get("state") not in WORKFLOW_STATES:
        errors.append(f"invalid state: {data.get('state')!r}")
    if data.get("from_role") not in roles:
        errors.append(f"invalid from_role: {data.get('from_role')!r}")
    if data.get("to_role") not in roles:
        errors.append(f"invalid to_role: {data.get('to_role')!r}")
    _check_optional_lifecycle_state(data, errors)
    if "created_at" in data:
        _check_iso8601(data["created_at"], "created_at", errors)
    if data.get("task_difficulty") not in TASK_DIFFICULTIES:
        errors.append(f"invalid task_difficulty: {data.get('task_difficulty')!r}")
    if data.get("recommended_tier") not in MODEL_TIERS:
        errors.append(f"invalid recommended_tier: {data.get('recommended_tier')!r}")
    if data.get("context_pack") not in CONTEXT_PACKS:
        errors.append(f"invalid context_pack: {data.get('context_pack')!r}")

    ac = data.get("acceptance_criteria")
    if not isinstance(ac, list) or len(ac) < 1 or not all(isinstance(x, str) and x.strip() for x in ac):
        errors.append("acceptance_criteria must be a non-empty array of non-empty strings")

    if "prior_feedback_path" in data and data["prior_feedback_path"] is not None:
        if not isinstance(data["prior_feedback_path"], str):
            errors.append("prior_feedback_path must be string or null")
    if "module_id" in data and data["module_id"] is not None:
        if not isinstance(data["module_id"], str):
            errors.append("module_id must be string or null")
    if "cross_cutting" in data and not isinstance(data["cross_cutting"], bool):
        errors.append("cross_cutting must be boolean")
    if "task_type" in data and data["task_type"] is not None:
        if not isinstance(data["task_type"], str) or data["task_type"] not in TASK_TYPES:
            errors.append(f"invalid task_type: {data['task_type']!r}")
    for opt_str in ("selected_model", "origin"):
        if opt_str in data and data[opt_str] is not None and not isinstance(data[opt_str], str):
            errors.append(f"{opt_str} must be string or null")

    scope = data.get("scope")
    if not isinstance(scope, dict):
        errors.append("scope must be an object")
    else:
        scope_req = {"read_files", "allowed_write_paths", "forbidden_paths"}
        for k in sorted(scope_req - set(scope.keys())):
            errors.append(f"scope missing required field: {k}")
        for k in sorted(set(scope.keys()) - scope_req):
            errors.append(f"scope has unexpected property: {k}")
        for k in ("read_files", "allowed_write_paths", "forbidden_paths"):
            v = scope.get(k)
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                errors.append(f"scope.{k} must be an array of strings")
        if isinstance(scope.get("read_files"), list):
            for rp in scope["read_files"]:
                _, err = normalize_repo_path(rp)
                if err:
                    errors.append(f"scope.read_files: {err}")
        if isinstance(scope.get("forbidden_paths"), list):
            for fp in scope["forbidden_paths"]:
                _, err = normalize_repo_path(fp)
                if err:
                    errors.append(f"scope.forbidden_paths: {err}")
        if isinstance(scope.get("allowed_write_paths"), list):
            _check_write_paths(
                scope["allowed_write_paths"],
                str(data.get("to_role", "")),
                scope.get("forbidden_paths") if isinstance(scope.get("forbidden_paths"), list) else [],
                config,
                "scope.allowed_write_paths",
                errors,
            )
    return errors


def _validate_result_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "handoff_schema",
        "schema_version",
        "feature_id",
        "run_id",
        "state",
        "from_role",
        "to_role",
        "created_at",
        "status",
        "summary",
        "files_modified",
        "commands_executed",
        "assumptions",
    }
    optional = {"blockers", "telemetry_path", "module_id", "preference_citations", "lifecycle_state"}
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")

    if data.get("schema_version") != 2:
        errors.append("schema_version must be 2")
    for f in ("feature_id", "run_id"):
        if f in data:
            _check_non_empty_str(data[f], f, errors)
    if "summary" in data:
        _check_non_empty_str(data["summary"], "summary", errors, max_len=4000)
    if data.get("state") not in WORKFLOW_STATES:
        errors.append(f"invalid state: {data.get('state')!r}")
    if data.get("from_role") not in roles:
        errors.append(f"invalid from_role: {data.get('from_role')!r}")
    if data.get("to_role") not in roles:
        errors.append(f"invalid to_role: {data.get('to_role')!r}")
    _check_optional_lifecycle_state(data, errors)
    if "created_at" in data:
        _check_iso8601(data["created_at"], "created_at", errors)
    if data.get("status") not in ("success", "fail", "blocked"):
        errors.append(f"invalid status: {data.get('status')!r}")

    fm = data.get("files_modified")
    if not isinstance(fm, list) or not all(isinstance(x, str) for x in fm):
        errors.append("files_modified must be an array of strings")
    else:
        _check_write_paths(fm, str(data.get("from_role", "")), [], config, "files_modified", errors)

    cmds = data.get("commands_executed")
    if not isinstance(cmds, list):
        errors.append("commands_executed must be an array")
    else:
        for i, item in enumerate(cmds):
            if not isinstance(item, dict):
                errors.append(f"commands_executed[{i}] must be an object")
                continue
            if set(item.keys()) != {"command", "exit_code"}:
                errors.append(f"commands_executed[{i}] must have exact keys command and exit_code")
            else:
                _check_non_empty_str(item["command"], f"commands_executed[{i}].command", errors)
                if not isinstance(item["exit_code"], int) or isinstance(item["exit_code"], bool):
                    errors.append(f"commands_executed[{i}].exit_code must be integer")

    for arr_field in ("assumptions", "blockers", "preference_citations"):
        if arr_field in data:
            v = data[arr_field]
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                errors.append(f"{arr_field} must be an array of strings")

    for opt_str in ("telemetry_path", "module_id"):
        if opt_str in data and data[opt_str] is not None and not isinstance(data[opt_str], str):
            errors.append(f"{opt_str} must be string or null")
    return errors


def _validate_review_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    required = {
        "handoff_schema",
        "schema_version",
        "feature_id",
        "run_id",
        "from_role",
        "to_role",
        "created_at",
        "verdict",
        "summary",
        "invariants",
        "findings",
    }
    optional = {"review_notes_path", "lifecycle_state"}
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")

    if data.get("schema_version") != 2:
        errors.append("schema_version must be 2")
    _check_optional_lifecycle_state(data, errors)
    if data.get("from_role") != "reviewer":
        errors.append("ReviewHandoff.from_role must be 'reviewer'")
    if data.get("to_role") != "coordinator":
        errors.append("ReviewHandoff.to_role must be 'coordinator'")
    for f in ("feature_id", "run_id"):
        if f in data:
            _check_non_empty_str(data[f], f, errors)
    if "summary" in data:
        _check_non_empty_str(data["summary"], "summary", errors, max_len=4000)
    if "created_at" in data:
        _check_iso8601(data["created_at"], "created_at", errors)
    verdict = data.get("verdict")
    if verdict not in ("pass", "fail", "conditional"):
        errors.append(f"invalid verdict: {verdict!r}")

    invariants = data.get("invariants")
    if not isinstance(invariants, dict) or not invariants:
        errors.append("invariants must be a non-empty object of booleans")
    else:
        for k, v in invariants.items():
            if not isinstance(v, bool):
                errors.append(f"invariants.{k} must be boolean")
        expected_keys = (config or {}).get("review_invariants")
        if expected_keys is None:
            ptype = (config or {}).get("project_type", "game")
            expected_keys = DEFAULT_INVARIANTS_BY_TYPE.get(ptype, DEFAULT_INVARIANTS_BY_TYPE["game"])
        if expected_keys:
            missing_inv = [k for k in expected_keys if k not in invariants]
            if missing_inv:
                errors.append(f"invariants missing required keys: {', '.join(missing_inv)}")
        if verdict == "pass" and any(v is False for v in invariants.values()):
            errors.append("verdict 'pass' is forbidden when any invariant is false")

    findings = data.get("findings")
    if not isinstance(findings, list):
        errors.append("findings must be an array")
    else:
        has_blocking = False
        for i, item in enumerate(findings):
            if not isinstance(item, dict):
                errors.append(f"findings[{i}] must be an object")
                continue
            allowed = {"severity", "file", "line", "message"}
            for k in sorted({"severity", "file", "message"} - set(item.keys())):
                errors.append(f"findings[{i}] missing {k}")
            for k in sorted(set(item.keys()) - allowed):
                errors.append(f"findings[{i}] has unexpected property {k}")
            sev = item.get("severity")
            if sev not in ("blocking", "warning", "note"):
                errors.append(f"findings[{i}].severity invalid: {sev!r}")
            if sev == "blocking":
                has_blocking = True
            if "file" in item:
                _check_non_empty_str(item["file"], f"findings[{i}].file", errors)
            if "message" in item:
                _check_non_empty_str(item["message"], f"findings[{i}].message", errors)
            if "line" in item and item["line"] is not None:
                if not isinstance(item["line"], int) or isinstance(item["line"], bool) or item["line"] < 1:
                    errors.append(f"findings[{i}].line must be integer >= 1 or null")
        if verdict == "pass" and has_blocking:
            errors.append("verdict 'pass' is forbidden when any finding has severity 'blocking'")

    if "review_notes_path" in data and data["review_notes_path"] is not None:
        if not isinstance(data["review_notes_path"], str):
            errors.append("review_notes_path must be string or null")
    return errors


def _validate_telemetry(data: dict[str, Any], config: dict[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "telemetry_schema_version",
        "feature_id",
        "run_id",
        "role",
        "state",
        "status",
        "started_at",
        "finished_at",
        "duration_seconds",
        "task_difficulty",
        "recommended_tier",
        "actual_tier",
        "routing_rationale",
        "scope_compliant",
        "wrong_assumptions_count",
        "inputs",
        "outputs",
    }
    optional = {
        "actual_model",
        "actual_input_tokens",
        "actual_output_tokens",
        "cached_input_tokens",
        "actual_cost_usd",
        "estimated_input_tokens",
        "estimated_output_tokens",
        "estimated_cost_usd",
        "review_verdict",
        "wrong_assumptions",
        "errors",
        "module_id",
        "task_type",
        "origin",
        "lifecycle_state",
        "handoff_schema_emitted",
        "portfolio_scoped",
    }
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")

    if data.get("telemetry_schema_version") != 2:
        errors.append("telemetry_schema_version must be 2")
    for f in ("feature_id", "run_id", "routing_rationale"):
        if f in data:
            _check_non_empty_str(data[f], f, errors)
    if data.get("role") not in roles:
        errors.append(f"invalid role: {data.get('role')!r}")
    if "lifecycle_state" in data and data["lifecycle_state"] is not None:
        if data["lifecycle_state"] not in LIFECYCLE_STATES:
            errors.append(f"invalid lifecycle_state: {data['lifecycle_state']!r}")
    if "handoff_schema_emitted" in data and data["handoff_schema_emitted"] is not None:
        if not isinstance(data["handoff_schema_emitted"], str) or not data["handoff_schema_emitted"].strip():
            errors.append("handoff_schema_emitted must be a non-empty string or null")
    if "portfolio_scoped" in data and not isinstance(data["portfolio_scoped"], bool):
        errors.append("portfolio_scoped must be boolean when present")
    if data.get("state") not in WORKFLOW_STATES:
        errors.append(f"invalid state: {data.get('state')!r}")
    if data.get("status") not in ("success", "fail", "blocked", "skipped"):
        errors.append(f"invalid status: {data.get('status')!r}")
    if "started_at" in data:
        _check_iso8601(data["started_at"], "started_at", errors)
    if "finished_at" in data:
        _check_iso8601(data["finished_at"], "finished_at", errors)
    dur = data.get("duration_seconds")
    if isinstance(dur, bool) or not isinstance(dur, (int, float)) or dur < 0:
        errors.append("duration_seconds must be a number >= 0")
    if data.get("task_difficulty") not in TASK_DIFFICULTIES:
        errors.append(f"invalid task_difficulty: {data.get('task_difficulty')!r}")
    if data.get("recommended_tier") not in MODEL_TIERS:
        errors.append(f"invalid recommended_tier: {data.get('recommended_tier')!r}")
    if data.get("actual_tier") not in MODEL_TIERS:
        errors.append(f"invalid actual_tier: {data.get('actual_tier')!r}")
    if not isinstance(data.get("scope_compliant"), bool):
        errors.append("scope_compliant must be boolean")
    wac = data.get("wrong_assumptions_count")
    if isinstance(wac, bool) or not isinstance(wac, int) or wac < 0:
        errors.append("wrong_assumptions_count must be integer >= 0")
    for arr_field in ("inputs", "outputs", "wrong_assumptions", "errors"):
        if arr_field in data:
            v = data[arr_field]
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                errors.append(f"{arr_field} must be an array of strings")
    for opt_int in (
        "actual_input_tokens",
        "actual_output_tokens",
        "cached_input_tokens",
        "estimated_input_tokens",
        "estimated_output_tokens",
    ):
        if opt_int in data and data[opt_int] is not None:
            v = data[opt_int]
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                errors.append(f"{opt_int} must be integer >= 0 or null")
    for opt_cost in ("actual_cost_usd", "estimated_cost_usd"):
        if opt_cost in data and data[opt_cost] is not None:
            v = data[opt_cost]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                errors.append(f"{opt_cost} must be number >= 0 or null")
    if "review_verdict" in data and data["review_verdict"] is not None:
        if data["review_verdict"] not in ("pass", "fail", "conditional"):
            errors.append(f"invalid review_verdict: {data['review_verdict']!r}")
    if "task_type" in data and data["task_type"] is not None:
        if not isinstance(data["task_type"], str) or data["task_type"] not in TASK_TYPES:
            errors.append(f"invalid task_type: {data['task_type']!r}")
    for opt_str in ("actual_model", "module_id", "origin"):
        if opt_str in data and data[opt_str] is not None and not isinstance(data[opt_str], str):
            errors.append(f"{opt_str} must be string or null")
    return errors


def _validate_playtest_verdict_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "handoff_schema",
        "schema_version",
        "aspect",
        "feature_id",
        "run_id",
        "from_role",
        "to_role",
        "created_at",
        "non_blocking",
        "status",
        "summary",
    }
    optional = {
        "milestone",
        "tier",
        "aspect1_checks",
        "digest_metrics",
        "persona_verdicts",
        "live_probe_summary",
        "recurring_issue_candidates",
        "telemetry_path",
        "preference_citations",
        "lifecycle_state",
    }
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")

    if data.get("schema_version") != 2:
        errors.append("schema_version must be 2")
    _check_optional_lifecycle_state(data, errors)
    aspect = data.get("aspect")
    if aspect not in ("aspect1_deterministic", "aspect2_qualitative"):
        errors.append(f"invalid aspect: {aspect!r}")
    for f in ("feature_id", "run_id"):
        if f in data:
            _check_non_empty_str(data[f], f, errors)
    if "summary" in data:
        _check_non_empty_str(data["summary"], "summary", errors, max_len=4000)
    if data.get("from_role") not in roles:
        errors.append(f"invalid from_role: {data.get('from_role')!r}")
    if data.get("to_role") not in roles:
        errors.append(f"invalid to_role: {data.get('to_role')!r}")
    if "created_at" in data:
        _check_iso8601(data["created_at"], "created_at", errors)
    if not isinstance(data.get("non_blocking"), bool):
        errors.append("non_blocking must be boolean")

    status = data.get("status")
    if status not in ("pass", "fail", "advisory"):
        errors.append(f"invalid status: {status!r}")

    if "milestone" in data and data["milestone"] is not None:
        _check_non_empty_str(data["milestone"], "milestone", errors)
    if "tier" in data and data["tier"] is not None:
        if data["tier"] not in ("local", "budget", "balanced", "frontier"):
            errors.append(f"invalid tier: {data['tier']!r}")
    if "telemetry_path" in data and data["telemetry_path"] is not None:
        if not isinstance(data["telemetry_path"], str):
            errors.append("telemetry_path must be string or null")
    for arr_field in ("recurring_issue_candidates", "preference_citations"):
        if arr_field in data:
            v = data[arr_field]
            if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
                errors.append(f"{arr_field} must be an array of non-empty strings")

    # Aspect-specific invariants
    if aspect == "aspect1_deterministic":
        if status not in ("pass", "fail"):
            errors.append("aspect1_deterministic status must be 'pass' or 'fail'")
        a1 = data.get("aspect1_checks")
        if not isinstance(a1, dict):
            errors.append("aspect1_deterministic requires aspect1_checks object")
        else:
            a1_req = {"command", "exit_code", "timed_out", "seed_count", "threshold_breaches"}
            a1_opt = {
                "completed_runs",
                "bot_completion_rate",
                "invariant_violations",
                "rollback_desyncs",
                "crashes",
                "softlocks",
                "report_path",
            }
            for k in sorted(a1_req - set(a1.keys())):
                errors.append(f"aspect1_checks missing required field: {k}")
            for k in sorted(set(a1.keys()) - a1_req - a1_opt):
                errors.append(f"aspect1_checks has unexpected property: {k}")
            if "command" in a1:
                _check_non_empty_str(a1["command"], "aspect1_checks.command", errors)
            if "exit_code" in a1 and (isinstance(a1["exit_code"], bool) or not isinstance(a1["exit_code"], int)):
                errors.append("aspect1_checks.exit_code must be integer")
            if "timed_out" in a1 and not isinstance(a1["timed_out"], bool):
                errors.append("aspect1_checks.timed_out must be boolean")
            for ik in ("seed_count", "completed_runs", "invariant_violations", "rollback_desyncs", "crashes", "softlocks"):
                if ik in a1 and a1[ik] is not None:
                    v = a1[ik]
                    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                        errors.append(f"aspect1_checks.{ik} must be integer >= 0")
            if "bot_completion_rate" in a1 and a1["bot_completion_rate"] is not None:
                v = a1["bot_completion_rate"]
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not (0.0 <= float(v) <= 1.0):
                    errors.append("aspect1_checks.bot_completion_rate must be between 0.0 and 1.0")
            if "threshold_breaches" in a1:
                tb = a1["threshold_breaches"]
                if not isinstance(tb, list) or not all(isinstance(x, str) and x.strip() for x in tb):
                    errors.append("aspect1_checks.threshold_breaches must be an array of non-empty strings")
            if "report_path" in a1 and a1["report_path"] is not None and not isinstance(a1["report_path"], str):
                errors.append("aspect1_checks.report_path must be string or null")

    if aspect == "aspect2_qualitative":
        if data.get("non_blocking") is not True:
            errors.append("aspect2_qualitative must set non_blocking: true")
        if status != "advisory":
            errors.append("aspect2_qualitative status must be 'advisory'")
        if not isinstance(data.get("milestone"), str) or not str(data.get("milestone")).strip():
            errors.append("aspect2_qualitative requires a non-empty milestone")
        pv = data.get("persona_verdicts")
        if not isinstance(pv, list) or len(pv) < 1:
            errors.append("aspect2_qualitative requires non-empty persona_verdicts array")

    if "digest_metrics" in data and data["digest_metrics"] is not None:
        dm = data["digest_metrics"]
        if not isinstance(dm, dict):
            errors.append("digest_metrics must be an object or null")
        else:
            dm_req = {"digest_token_budget", "digest_estimated_tokens", "truncated"}
            dm_opt = {
                "seed_count",
                "completion_rate",
                "invariant_violations",
                "rollback_desyncs",
                "crashes",
                "softlocks",
                "digest_path",
            }
            for k in sorted(dm_req - set(dm.keys())):
                errors.append(f"digest_metrics missing required field: {k}")
            for k in sorted(set(dm.keys()) - dm_req - dm_opt):
                errors.append(f"digest_metrics has unexpected property: {k}")
            for ik in ("digest_token_budget", "digest_estimated_tokens"):
                if ik in dm:
                    v = dm[ik]
                    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
                        errors.append(f"digest_metrics.{ik} must be integer >= 1")
            if "truncated" in dm and not isinstance(dm["truncated"], bool):
                errors.append("digest_metrics.truncated must be boolean")

    if "persona_verdicts" in data and data["persona_verdicts"] is not None:
        pv = data["persona_verdicts"]
        if not isinstance(pv, list):
            errors.append("persona_verdicts must be an array")
        else:
            for idx, item in enumerate(pv):
                pctx = f"persona_verdicts[{idx}]"
                if not isinstance(item, dict):
                    errors.append(f"{pctx} must be an object")
                    continue
                p_req = {"persona_id", "panel_group", "verdict", "review_exercise", "friction_findings"}
                for k in sorted(p_req - set(item.keys())):
                    errors.append(f"{pctx} missing required field: {k}")
                for k in sorted(set(item.keys()) - p_req):
                    errors.append(f"{pctx} has unexpected property: {k}")
                if "persona_id" in item:
                    _check_non_empty_str(item["persona_id"], f"{pctx}.persona_id", errors)
                if item.get("panel_group") not in ("target_niche", "adjacent_skeptic"):
                    errors.append(f"{pctx}.panel_group invalid: {item.get('panel_group')!r}")
                if item.get("verdict") not in ("would_play", "mixed", "would_bounce"):
                    errors.append(f"{pctx}.verdict invalid: {item.get('verdict')!r}")

                re_obj = item.get("review_exercise")
                if not isinstance(re_obj, dict):
                    errors.append(f"{pctx}.review_exercise must be an object")
                else:
                    re_req = {
                        "what_i_came_for",
                        "what_happened",
                        "presentation_or_readability_cue",
                        "what_it_cost_me",
                        "what_would_change_my_verdict",
                        "cited_evidence_ticks",
                    }
                    for k in sorted(re_req - set(re_obj.keys())):
                        errors.append(f"{pctx}.review_exercise missing required field: {k}")
                    for k in sorted(set(re_obj.keys()) - re_req):
                        errors.append(f"{pctx}.review_exercise has unexpected property: {k}")
                    for sk in (
                        "what_i_came_for",
                        "what_happened",
                        "presentation_or_readability_cue",
                        "what_it_cost_me",
                        "what_would_change_my_verdict",
                    ):
                        if sk in re_obj:
                            _check_non_empty_str(re_obj[sk], f"{pctx}.review_exercise.{sk}", errors)
                    ticks = re_obj.get("cited_evidence_ticks")
                    if (
                        not isinstance(ticks, list)
                        or len(ticks) < 1
                        or not all(isinstance(t, str) and t.strip() for t in ticks)
                    ):
                        errors.append(
                            f"{pctx}.review_exercise.cited_evidence_ticks must be a non-empty array of non-empty strings"
                        )

                ff = item.get("friction_findings")
                if not isinstance(ff, list) or len(ff) < 2:
                    errors.append(f"{pctx}.friction_findings must contain at least 2 concrete findings")
                else:
                    for fidx, fobj in enumerate(ff):
                        fctx = f"{pctx}.friction_findings[{fidx}]"
                        if not isinstance(fobj, dict):
                            errors.append(f"{fctx} must be an object")
                            continue
                        f_req = {"severity", "category", "description", "evidence_ref"}
                        for k in sorted(f_req - set(fobj.keys())):
                            errors.append(f"{fctx} missing required field: {k}")
                        for k in sorted(set(fobj.keys()) - f_req):
                            errors.append(f"{fctx} has unexpected property: {k}")
                        if fobj.get("severity") not in ("high", "medium", "low"):
                            errors.append(f"{fctx}.severity invalid: {fobj.get('severity')!r}")
                        for sk in ("category", "description", "evidence_ref"):
                            if sk in fobj:
                                _check_non_empty_str(fobj[sk], f"{fctx}.{sk}", errors)

    if "live_probe_summary" in data and data["live_probe_summary"] is not None:
        lp = data["live_probe_summary"]
        if not isinstance(lp, dict):
            errors.append("live_probe_summary must be an object or null")
        else:
            lp_req = {"enabled", "calls_used", "max_calls", "findings"}
            for k in sorted(lp_req - set(lp.keys())):
                errors.append(f"live_probe_summary missing required field: {k}")
            for k in sorted(set(lp.keys()) - lp_req):
                errors.append(f"live_probe_summary has unexpected property: {k}")
            if "enabled" in lp and not isinstance(lp["enabled"], bool):
                errors.append("live_probe_summary.enabled must be boolean")
            cu = lp.get("calls_used")
            mc = lp.get("max_calls")
            if isinstance(cu, bool) or not isinstance(cu, int) or cu < 0 or cu > 15:
                errors.append("live_probe_summary.calls_used must be integer between 0 and 15")
            if isinstance(mc, bool) or not isinstance(mc, int) or mc < 1 or mc > 15:
                errors.append("live_probe_summary.max_calls must be integer between 1 and 15")
            if isinstance(cu, int) and isinstance(mc, int) and cu > mc:
                errors.append("live_probe_summary.calls_used cannot exceed max_calls")
            lf = lp.get("findings")
            if not isinstance(lf, list) or not all(isinstance(x, str) and x.strip() for x in lf):
                errors.append("live_probe_summary.findings must be an array of non-empty strings")

    return errors


def _validate_handoff_common_meta(
    data: dict[str, Any],
    roles: frozenset[str],
    errors: list[str],
    *,
    require_from: str | None = None,
) -> None:
    if data.get("schema_version") != 2:
        errors.append("schema_version must be 2")
    if "created_at" in data:
        _check_iso8601(data["created_at"], "created_at", errors)
    if require_from is not None and data.get("from_role") != require_from:
        errors.append(f"{data.get('handoff_schema')}.from_role must be {require_from!r}")
    elif "from_role" in data and data.get("from_role") not in roles:
        errors.append(f"invalid from_role: {data.get('from_role')!r}")
    if "to_role" in data and data.get("to_role") not in roles:
        errors.append(f"invalid to_role: {data.get('to_role')!r}")
    _check_optional_lifecycle_state(data, errors)


def _validate_director_decision_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "handoff_schema",
        "schema_version",
        "decision_id",
        "scope",
        "domain",
        "question",
        "options",
        "chosen_option_id",
        "confidence",
        "auto_resolved",
        "escalated",
        "from_role",
        "to_role",
        "project_id",
        "lifecycle_state",
        "created_at",
    }
    optional = {
        "override_of",
        "preference_citations",
        "evidence_refs",
        "risk_class",
        "director_proxy_run_id",
    }
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")
    if data.get("handoff_schema") != "DirectorDecisionHandoff":
        errors.append("handoff_schema must be 'DirectorDecisionHandoff'")
    _validate_handoff_common_meta(data, roles, errors, require_from="director-proxy")
    for f in ("decision_id", "domain", "question", "project_id", "chosen_option_id"):
        if f in data:
            _check_non_empty_str(data[f], f, errors)
    if data.get("scope") not in DECISION_SCOPES:
        errors.append(f"invalid scope: {data.get('scope')!r}")
    if data.get("lifecycle_state") not in LIFECYCLE_STATES:
        errors.append(f"invalid lifecycle_state: {data.get('lifecycle_state')!r}")
    conf = data.get("confidence")
    if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not (0.0 <= float(conf) <= 1.0):
        errors.append("confidence must be a number between 0.0 and 1.0")
    for bf in ("auto_resolved", "escalated"):
        if bf in data and not isinstance(data[bf], bool):
            errors.append(f"{bf} must be boolean")
    opts = data.get("options")
    option_ids: set[str] = set()
    if not isinstance(opts, list) or len(opts) < 1:
        errors.append("options must be a non-empty array")
    else:
        for idx, opt in enumerate(opts):
            if not isinstance(opt, dict):
                errors.append(f"options[{idx}] must be an object")
                continue
            for k in ("id", "label", "summary"):
                if k not in opt:
                    errors.append(f"options[{idx}] missing {k}")
                else:
                    _check_non_empty_str(opt[k], f"options[{idx}].{k}", errors)
            if isinstance(opt.get("id"), str) and opt["id"].strip():
                option_ids.add(opt["id"].strip())
    chosen = data.get("chosen_option_id")
    if isinstance(chosen, str) and chosen.strip() and option_ids and chosen.strip() not in option_ids:
        errors.append("chosen_option_id must match an options[].id")
    if data.get("auto_resolved") and data.get("escalated"):
        errors.append("auto_resolved and escalated cannot both be true")
    for arr_field in ("preference_citations", "evidence_refs"):
        if arr_field in data:
            v = data[arr_field]
            if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
                errors.append(f"{arr_field} must be an array of non-empty strings")
    if "override_of" in data and data["override_of"] is not None and not isinstance(data["override_of"], str):
        errors.append("override_of must be string or null")
    if "risk_class" in data and data["risk_class"] is not None:
        if str(data["risk_class"]).lower() not in RISK_CLASSES:
            errors.append(f"invalid risk_class: {data['risk_class']!r}")
    if "director_proxy_run_id" in data and data["director_proxy_run_id"] is not None:
        if not isinstance(data["director_proxy_run_id"], str) or not data["director_proxy_run_id"].strip():
            errors.append("director_proxy_run_id must be a non-empty string or null")
    return errors


def _validate_critic_verdict_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "handoff_schema",
        "schema_version",
        "subject_type",
        "steelman_summary",
        "findings",
        "taste_vs_flaw_flags",
        "top_risks",
        "blocks_lifecycle_advance",
        "from_role",
        "to_role",
        "created_at",
    }
    optional = {"portfolio_overlap", "project_id", "lifecycle_state"}
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")
    _validate_handoff_common_meta(data, roles, errors, require_from="game-critic")
    _check_non_empty_str(data.get("steelman_summary"), "steelman_summary", errors)
    subject_types = {
        "gdd",
        "prototype",
        "scope",
        "market_fit",
        "art_readability",
        "store_hook",
        "portfolio_overlap",
    }
    if data.get("subject_type") not in subject_types:
        errors.append(f"invalid subject_type: {data.get('subject_type')!r}")
    findings = data.get("findings")
    has_fatal = False
    if not isinstance(findings, list):
        errors.append("findings must be an array")
    else:
        for idx, item in enumerate(findings):
            if not isinstance(item, dict):
                errors.append(f"findings[{idx}] must be an object")
                continue
            for k in ("severity", "claim", "evidence_refs"):
                if k not in item:
                    errors.append(f"findings[{idx}] missing {k}")
            if item.get("severity") not in FINDING_SEVERITIES:
                errors.append(f"findings[{idx}].severity invalid: {item.get('severity')!r}")
            elif item.get("severity") == "fatal":
                has_fatal = True
            if "claim" in item:
                _check_non_empty_str(item["claim"], f"findings[{idx}].claim", errors)
            ev = item.get("evidence_refs")
            if not isinstance(ev, list) or not all(isinstance(x, str) and x.strip() for x in ev):
                errors.append(f"findings[{idx}].evidence_refs must be a non-empty array of strings")
            if "comparables" in item:
                comp = item["comparables"]
                if not isinstance(comp, list) or not all(isinstance(x, str) and x.strip() for x in comp):
                    errors.append(f"findings[{idx}].comparables must be an array of non-empty strings")
    flags = data.get("taste_vs_flaw_flags")
    if not isinstance(flags, list) or not all(f in ("taste", "flaw", "mixed") for f in flags):
        errors.append("taste_vs_flaw_flags must be an array of taste|flaw|mixed")
    elif isinstance(findings, list) and len(flags) != len(findings):
        errors.append("taste_vs_flaw_flags length must match findings length")
    top = data.get("top_risks")
    if not isinstance(top, list) or len(top) < 1 or len(top) > 3:
        errors.append("top_risks must contain 1 to 3 items")
    else:
        for idx, risk in enumerate(top):
            if not isinstance(risk, dict):
                errors.append(f"top_risks[{idx}] must be an object")
                continue
            for k in ("risk", "cheapest_disproof_test"):
                if k not in risk:
                    errors.append(f"top_risks[{idx}] missing {k}")
                else:
                    _check_non_empty_str(risk[k], f"top_risks[{idx}].{k}", errors)
    if "portfolio_overlap" in data and data["portfolio_overlap"] is not None:
        po = data["portfolio_overlap"]
        if not isinstance(po, list) or not all(isinstance(x, str) and x.strip() for x in po):
            errors.append("portfolio_overlap must be an array of non-empty strings or null")
    if not isinstance(data.get("blocks_lifecycle_advance"), bool):
        errors.append("blocks_lifecycle_advance must be boolean")
    elif has_fatal and not data.get("blocks_lifecycle_advance"):
        errors.append("blocks_lifecycle_advance must be true when any fatal finding is present")
    elif not has_fatal and data.get("blocks_lifecycle_advance"):
        errors.append("blocks_lifecycle_advance must be false when no fatal findings are present")
    return errors


def _validate_feedback_digest_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "handoff_schema",
        "schema_version",
        "digest_id",
        "sources",
        "clusters",
        "episode_digest_refs",
        "deduped_ticket_ids",
        "recommended_routes",
        "from_role",
        "created_at",
    }
    optional = {"project_id", "lifecycle_state"}
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")
    _validate_handoff_common_meta(data, roles, errors, require_from="playtest-lead")
    _check_non_empty_str(data.get("digest_id"), "digest_id", errors)
    for arr_name in ("episode_digest_refs", "deduped_ticket_ids"):
        arr = data.get(arr_name)
        if not isinstance(arr, list) or not all(isinstance(x, str) for x in arr):
            errors.append(f"{arr_name} must be an array of strings")
        elif arr_name == "episode_digest_refs":
            for rp in arr:
                _, perr = normalize_repo_path(rp)
                if perr:
                    errors.append(f"{arr_name}: {perr}")
    sources = data.get("sources")
    if not isinstance(sources, list):
        errors.append("sources must be an array")
    else:
        for idx, src in enumerate(sources):
            if not isinstance(src, dict):
                errors.append(f"sources[{idx}] must be an object")
                continue
            for k in ("adapter", "item_count", "time_range"):
                if k not in src:
                    errors.append(f"sources[{idx}] missing {k}")
            if "adapter" in src:
                _check_non_empty_str(src["adapter"], f"sources[{idx}].adapter", errors)
            if "time_range" in src:
                _check_non_empty_str(src["time_range"], f"sources[{idx}].time_range", errors)
            ic = src.get("item_count")
            if isinstance(ic, bool) or not isinstance(ic, int) or ic < 0:
                errors.append(f"sources[{idx}].item_count must be integer >= 0")
    clusters = data.get("clusters")
    if not isinstance(clusters, list):
        errors.append("clusters must be an array")
    else:
        for idx, cl in enumerate(clusters):
            if not isinstance(cl, dict):
                errors.append(f"clusters[{idx}] must be an object")
                continue
            for k in ("theme", "sentiment", "severity", "linked_feedback_ids"):
                if k not in cl:
                    errors.append(f"clusters[{idx}] missing {k}")
            if cl.get("severity") not in FINDING_SEVERITIES:
                errors.append(f"clusters[{idx}].severity invalid: {cl.get('severity')!r}")
            lf = cl.get("linked_feedback_ids")
            if not isinstance(lf, list) or not all(isinstance(x, str) and x.strip() for x in lf):
                errors.append(f"clusters[{idx}].linked_feedback_ids must be an array of non-empty strings")
    routes = data.get("recommended_routes")
    if not isinstance(routes, list):
        errors.append("recommended_routes must be an array")
    else:
        for idx, route in enumerate(routes):
            if not isinstance(route, dict):
                errors.append(f"recommended_routes[{idx}] must be an object")
                continue
            for k in ("to_role", "priority", "objective"):
                if k not in route:
                    errors.append(f"recommended_routes[{idx}] missing {k}")
            if route.get("to_role") not in roles:
                errors.append(f"recommended_routes[{idx}].to_role invalid: {route.get('to_role')!r}")
            if route.get("priority") not in FINDING_SEVERITIES:
                errors.append(f"recommended_routes[{idx}].priority invalid: {route.get('priority')!r}")
            if "objective" in route:
                _check_non_empty_str(route["objective"], f"recommended_routes[{idx}].objective", errors)
    return errors


def _validate_marketing_brief_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "handoff_schema",
        "schema_version",
        "brief_type",
        "comps",
        "hooks",
        "requires_human_approval",
        "from_role",
        "to_role",
        "created_at",
    }
    optional = {"store_copy", "canon_check_ref", "project_id", "lifecycle_state"}
    brief_types = {"positioning", "store_page", "trailer_beats", "festival_pitch", "launch_cadence", "bundle"}
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")
    _validate_handoff_common_meta(data, roles, errors, require_from="game-marketing")
    if data.get("brief_type") not in brief_types:
        errors.append(f"invalid brief_type: {data.get('brief_type')!r}")
    if data.get("requires_human_approval") is not True:
        errors.append("requires_human_approval must be true")
    hooks = data.get("hooks")
    if not isinstance(hooks, list) or not all(isinstance(x, str) and x.strip() for x in hooks):
        errors.append("hooks must be an array of non-empty strings")
    comps = data.get("comps")
    if not isinstance(comps, list):
        errors.append("comps must be an array")
    else:
        for idx, comp in enumerate(comps):
            if not isinstance(comp, dict):
                errors.append(f"comps[{idx}] must be an object")
                continue
            for k in ("title", "relevance", "lesson"):
                if k not in comp:
                    errors.append(f"comps[{idx}] missing {k}")
                else:
                    _check_non_empty_str(comp[k], f"comps[{idx}].{k}", errors)
    if "store_copy" in data and data["store_copy"] is not None:
        sc = data["store_copy"]
        if not isinstance(sc, dict):
            errors.append("store_copy must be an object or null")
        else:
            for k in sc:
                if k not in ("capsule", "short_description", "long_description"):
                    errors.append(f"store_copy has unexpected property: {k}")
    if "canon_check_ref" in data and data["canon_check_ref"] is not None:
        if not isinstance(data["canon_check_ref"], str):
            errors.append("canon_check_ref must be string or null")
    return errors


def _validate_art_direction_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "handoff_schema",
        "schema_version",
        "directive_type",
        "target_milestone",
        "affected_asset_classes",
        "from_role",
        "to_role",
        "created_at",
    }
    optional = {"reuse_candidates", "prompt_sheet_refs", "project_id", "lifecycle_state"}
    directive_types = {"style_lock", "palette", "silhouette", "reuse", "key_art", "trailer_visual"}
    allowed_to = frozenset({"asset-planner", "creative-producer"})
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")
    _validate_handoff_common_meta(data, roles, errors, require_from="art-director")
    if data.get("directive_type") not in directive_types:
        errors.append(f"invalid directive_type: {data.get('directive_type')!r}")
    if data.get("target_milestone") not in LIFECYCLE_MILESTONES:
        errors.append(f"invalid target_milestone: {data.get('target_milestone')!r}")
    aac = data.get("affected_asset_classes")
    if not isinstance(aac, list) or not all(isinstance(x, str) and x.strip() for x in aac):
        errors.append("affected_asset_classes must be an array of non-empty strings")
    to_role = data.get("to_role")
    if to_role not in allowed_to:
        errors.append("ArtDirectionHandoff.to_role must be asset-planner and/or creative-producer")
    if "prompt_sheet_refs" in data:
        ps = data["prompt_sheet_refs"]
        if not isinstance(ps, list) or not all(isinstance(x, str) for x in ps):
            errors.append("prompt_sheet_refs must be an array of strings")
        else:
            for rp in ps:
                _, perr = normalize_repo_path(rp)
                if perr:
                    errors.append(f"prompt_sheet_refs: {perr}")
    if "reuse_candidates" in data and data["reuse_candidates"] is not None:
        rc = data["reuse_candidates"]
        if not isinstance(rc, list):
            errors.append("reuse_candidates must be an array or null")
        else:
            for idx, item in enumerate(rc):
                if not isinstance(item, dict):
                    errors.append(f"reuse_candidates[{idx}] must be an object")
                    continue
                for k in ("asset_id", "source_project_id", "rationale"):
                    if k not in item:
                        errors.append(f"reuse_candidates[{idx}] missing {k}")
                    else:
                        _check_non_empty_str(item[k], f"reuse_candidates[{idx}].{k}", errors)
    return errors


def _validate_canon_check_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
    roles = effective_role_ids(config)
    required = {
        "handoff_schema",
        "schema_version",
        "artifact_paths",
        "canon_status",
        "contradictions",
        "proposal_tags",
        "from_role",
        "to_role",
        "created_at",
    }
    optional = {"blocks_gate", "project_id", "lifecycle_state"}
    canon_statuses = {"approved", "tentative", "proposal_only", "rejected"}
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")
    _validate_handoff_common_meta(data, roles, errors, require_from="loremaster")
    paths = data.get("artifact_paths")
    if not isinstance(paths, list) or len(paths) < 1:
        errors.append("artifact_paths must be a non-empty array")
    else:
        for rp in paths:
            _, perr = normalize_repo_path(rp)
            if perr:
                errors.append(f"artifact_paths: {perr}")
    if data.get("canon_status") not in canon_statuses:
        errors.append(f"invalid canon_status: {data.get('canon_status')!r}")
    contradictions = data.get("contradictions")
    if not isinstance(contradictions, list):
        errors.append("contradictions must be an array")
    else:
        for idx, item in enumerate(contradictions):
            if not isinstance(item, dict):
                errors.append(f"contradictions[{idx}] must be an object")
                continue
            for k in ("lore_ref", "excerpt", "conflict_summary", "logged_not_merged"):
                if k not in item:
                    errors.append(f"contradictions[{idx}] missing {k}")
            if item.get("logged_not_merged") is not True:
                errors.append(f"contradictions[{idx}].logged_not_merged must be true")
    tags = data.get("proposal_tags")
    if not isinstance(tags, list) or not all(isinstance(x, str) for x in tags):
        errors.append("proposal_tags must be an array of strings")
    if "blocks_gate" in data and data["blocks_gate"] is not None:
        if not isinstance(data["blocks_gate"], str) or not data["blocks_gate"].strip():
            errors.append("blocks_gate must be a non-empty string or null")
    return errors


def validate_payload(data: dict[str, Any], config: dict[str, Any] | None = None) -> list[str]:
    """Validate a V2 handoff or telemetry JSON payload against schema & project policies."""
    if not isinstance(data, dict):
        return ["payload root must be a JSON object"]
    if "telemetry_schema_version" in data:
        return _validate_telemetry(data, config)
    kind = data.get("handoff_schema")
    if kind == "TaskHandoff":
        return _validate_task_handoff(data, config)
    if kind == "ResultHandoff":
        return _validate_result_handoff(data, config)
    if kind == "ReviewHandoff":
        return _validate_review_handoff(data, config)
    if kind == "PlaytestVerdictHandoff":
        return _validate_playtest_verdict_handoff(data, config)
    if kind == "DirectorDecisionHandoff":
        return _validate_director_decision_handoff(data, config)
    if kind == "CriticVerdictHandoff":
        return _validate_critic_verdict_handoff(data, config)
    if kind == "FeedbackDigestHandoff":
        return _validate_feedback_digest_handoff(data, config)
    if kind == "MarketingBriefHandoff":
        return _validate_marketing_brief_handoff(data, config)
    if kind == "ArtDirectionHandoff":
        return _validate_art_direction_handoff(data, config)
    if kind == "CanonCheckHandoff":
        return _validate_canon_check_handoff(data, config)
    return [f"unknown or missing handoff_schema / telemetry_schema_version: {kind!r}"]


def validate_file(path: Path, config: dict[str, Any] | None = None) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"{path}: failed to read/parse JSON: {exc}"]
    return validate_payload(data, config)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate V2 workflow handoff or telemetry JSON files.")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    parser.add_argument("files", nargs="+", help="JSON files to validate")
    args = parser.parse_args(argv)

    config = load_project_config(Path(args.repo_root), workflow_root=args.workflow_root)
    exit_code = 0
    for f in args.files:
        p = Path(f)
        errs = validate_file(p, config)
        if errs:
            exit_code = 1
            print(f"FAIL {p}:")
            for e in errs:
                print(f"  - {e}")
        else:
            print(f"OK   {p}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
