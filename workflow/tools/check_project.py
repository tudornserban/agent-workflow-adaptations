#!/usr/bin/env python3
"""Audits a consumer repo's workflow/project.yaml, AGENTS.md, and policy alignment."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config, parse_yaml

VALID_PROJECT_TYPES = frozenset({"game", "library", "android"})
VALID_MATURITY_TIERS = frozenset({"T0", "T1", "T2", "T3"})
VALID_GIT_HOSTS = frozenset({"gitlab", "github"})
VALID_MR_MODES = frozenset({"gitlab_push_options", "gh_cli", "manual"})


def validate_project_config_dict(raw: dict[str, Any]) -> list[str]:
    """Validate raw parsed workflow/project.yaml dictionary against V2 schema rules."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        return ["project config root must be a mapping"]
    if raw.get("schema_version") != 2:
        errors.append("schema_version must be 2")
    for req in ("project_id", "project_name", "project_type"):
        if not isinstance(raw.get(req), str) or not str(raw.get(req)).strip():
            errors.append(f"missing or empty required field: {req}")
    if raw.get("project_type") not in VALID_PROJECT_TYPES:
        errors.append(f"project_type must be one of {sorted(VALID_PROJECT_TYPES)}")
    if "maturity_tier" in raw and raw["maturity_tier"] not in VALID_MATURITY_TIERS:
        errors.append(f"maturity_tier must be one of {sorted(VALID_MATURITY_TIERS)}")
    if "git" in raw and isinstance(raw["git"], dict):
        if "host" in raw["git"] and raw["git"]["host"] not in VALID_GIT_HOSTS:
            errors.append(f"git.host must be one of {sorted(VALID_GIT_HOSTS)}")
        if "mr_mode" in raw["git"] and raw["git"]["mr_mode"] not in VALID_MR_MODES:
            errors.append(f"git.mr_mode must be one of {sorted(VALID_MR_MODES)}")
    if "preference_memory" in raw and isinstance(raw["preference_memory"], dict):
        thresh = raw["preference_memory"].get("auto_resolve_confidence_threshold")
        if thresh is not None and (not isinstance(thresh, (int, float)) or not (0.0 <= float(thresh) <= 1.0)):
            errors.append("preference_memory.auto_resolve_confidence_threshold must be between 0.0 and 1.0")
    if "flags" in raw:
        if not isinstance(raw["flags"], dict):
            errors.append("flags must be a mapping")
        else:
            bool_flags = {
                "GIT_ENABLED",
                "GIT_REQUIRE_FEATURE_BRANCH",
                "GIT_MR_ON_PUSH",
                "GIT_CHAIN_BRANCH_ALLOWED",
                "AUTO_ESCALATE_MODEL_TIER",
                "STRICT_HANDOFF_VALIDATION",
                "STRICT_ACCESS_CAN_WRITE",
            }
            int_flags = {"MAX_DEBUG_RETRIES", "MAX_REVIEW_RETRIES"}
            for k, v in raw["flags"].items():
                if k in bool_flags and not isinstance(v, bool):
                    errors.append(f"flags.{k} must be a boolean, got {type(v).__name__}")
                elif k in int_flags and (isinstance(v, bool) or not isinstance(v, int) or v < 0):
                    errors.append(f"flags.{k} must be an integer >= 0")
                elif k == "GIT_TARGET_BRANCH" and (not isinstance(v, str) or not v.strip()):
                    errors.append("flags.GIT_TARGET_BRANCH must be a non-empty string")
                elif k not in bool_flags and k not in int_flags and k != "GIT_TARGET_BRANCH":
                    errors.append(f"unknown flag in flags: {k}")
    return errors


def audit_project(repo_root: Path, workflow_root: Path | None = None) -> dict[str, Any]:
    repo = repo_root.resolve()
    errors: list[str] = []
    warnings: list[str] = []

    try:
        cfg = load_project_config(repo, workflow_root=workflow_root)
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "project_id": repo.name.lower(),
            "project_type": None,
            "workflow_root": str(workflow_root) if workflow_root else None,
            "knowledge_index_enabled": False,
            "module_workflow_enabled": False,
            "errors": [str(exc)],
            "warnings": [],
        }
    proj_path_str = (cfg.get("_meta") or {}).get("project_config_path")
    if not proj_path_str:
        errors.append("No workflow/project.yaml (or workflow/project.json / workflow.yaml) found")
    else:
        raw_path = Path(proj_path_str)
        raw_text = raw_path.read_text(encoding="utf-8")
        raw = json.loads(raw_text) if raw_path.suffix == ".json" else parse_yaml(raw_text)
        errors.extend(validate_project_config_dict(raw))

    agents_md = repo / "AGENTS.md"
    if not agents_md.is_file():
        warnings.append("Root AGENTS.md not found")
    else:
        agents_text = agents_md.read_text(encoding="utf-8", errors="replace")
        if "memory_core" not in agents_text:
            warnings.append("AGENTS.md does not reference memory_core (Personal memory MCP rule)")

    if (repo / "workflow" / "workflow-flags.yaml").is_file():
        warnings.append("Legacy consumer workflow/workflow-flags.yaml still exists; fold into workflow/project.yaml:flags")

    mod_cfg = cfg.get("module_workflow") or {}
    if bool(mod_cfg.get("enabled", False)):
        reg = str(mod_cfg.get("registry_path") or "").strip()
        if reg and not (repo / reg).is_file():
            warnings.append(f"module_workflow.registry_path not found yet: {reg}")

    return {
        "ok": len(errors) == 0,
        "project_id": cfg.get("project_id"),
        "project_type": cfg.get("project_type"),
        "workflow_root": (cfg.get("_meta") or {}).get("workflow_root"),
        "knowledge_index_enabled": bool((cfg.get("knowledge_index") or {}).get("enabled", True)),
        "module_workflow_enabled": bool(mod_cfg.get("enabled", False)),
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit a consumer repository's V2 workflow setup.")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    args = parser.parse_args(argv)

    res = audit_project(Path(args.repo_root), workflow_root=args.workflow_root)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
