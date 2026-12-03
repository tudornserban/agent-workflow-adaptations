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
    }
)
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
        if strict_can_write and role_can_write and "*" not in role_can_write:
            if not any(_matches_prefix_ci(norm, allow) for allow in role_can_write):
                errors.append(
                    f"{field_label}: path {raw!r} is outside role {role_name!r} can_write allowlist"
                )


def _validate_task_handoff(data: dict[str, Any], config: dict[str, Any] | None) -> list[str]:
    errors: list[str] = []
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
    optional = {"prior_feedback_path", "module_id", "cross_cutting"}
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
    if data.get("from_role") not in ROLE_IDS:
        errors.append(f"invalid from_role: {data.get('from_role')!r}")
    if data.get("to_role") not in ROLE_IDS:
        errors.append(f"invalid to_role: {data.get('to_role')!r}")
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
    optional = {"blockers", "telemetry_path", "module_id", "preference_citations"}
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
    if data.get("from_role") not in ROLE_IDS:
        errors.append(f"invalid from_role: {data.get('from_role')!r}")
    if data.get("to_role") not in ROLE_IDS:
        errors.append(f"invalid to_role: {data.get('to_role')!r}")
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
    optional = {"review_notes_path"}
    for key in sorted(required - set(data.keys())):
        errors.append(f"missing required field: {key}")
    for key in sorted(set(data.keys()) - required - optional):
        errors.append(f"unexpected property: {key}")

    if data.get("schema_version") != 2:
        errors.append("schema_version must be 2")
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


def _validate_telemetry(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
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
        "estimated_input_tokens",
        "estimated_output_tokens",
        "estimated_cost_usd",
        "review_verdict",
        "wrong_assumptions",
        "errors",
        "module_id",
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
    if data.get("role") not in ROLE_IDS:
        errors.append(f"invalid role: {data.get('role')!r}")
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
    for opt_int in ("estimated_input_tokens", "estimated_output_tokens"):
        if opt_int in data and data[opt_int] is not None:
            v = data[opt_int]
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                errors.append(f"{opt_int} must be integer >= 0 or null")
    if "estimated_cost_usd" in data and data["estimated_cost_usd"] is not None:
        v = data["estimated_cost_usd"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            errors.append("estimated_cost_usd must be number >= 0 or null")
    if "review_verdict" in data and data["review_verdict"] is not None:
        if data["review_verdict"] not in ("pass", "fail", "conditional"):
            errors.append(f"invalid review_verdict: {data['review_verdict']!r}")
    for opt_str in ("actual_model", "module_id"):
        if opt_str in data and data[opt_str] is not None and not isinstance(data[opt_str], str):
            errors.append(f"{opt_str} must be string or null")
    return errors


def validate_payload(data: dict[str, Any], config: dict[str, Any] | None = None) -> list[str]:
    """Validate a V2 handoff or telemetry JSON payload against schema & project policies."""
    if not isinstance(data, dict):
        return ["payload root must be a JSON object"]
    if "telemetry_schema_version" in data:
        return _validate_telemetry(data)
    kind = data.get("handoff_schema")
    if kind == "TaskHandoff":
        return _validate_task_handoff(data, config)
    if kind == "ResultHandoff":
        return _validate_result_handoff(data, config)
    if kind == "ReviewHandoff":
        return _validate_review_handoff(data, config)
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
