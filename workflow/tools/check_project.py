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
from workflow.tools.validate_handoff import normalize_repo_path

VALID_PROJECT_TYPES = frozenset({"game", "library", "android"})
VALID_MATURITY_TIERS = frozenset({"T0", "T1", "T2", "T3"})
VALID_GIT_HOSTS = frozenset({"gitlab", "github"})
VALID_MR_MODES = frozenset({"gitlab_push_options", "gh_cli", "manual"})
VALID_BUDGET_POSTURES = frozenset({"zero_cost_first", "indie_lean", "commercial_custom"})
ASSET_PROFILE_KEYS = frozenset(
    {
        "manifest_path",
        "art_bible_path",
        "universe_canon_ref",
        "engine",
        "preferred_formats",
        "style_pillars",
        "allowed_licenses",
        "disallowed_licenses",
        "budget_posture",
        "custom_asset_classes",
    }
)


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
    if "asset_profile" in raw:
        ap = raw["asset_profile"]
        if not isinstance(ap, dict):
            errors.append("asset_profile must be a mapping")
        else:
            for k in ap:
                if k not in ASSET_PROFILE_KEYS:
                    if k == "target_milestone":
                        errors.append(
                            "asset_profile.target_milestone is forbidden (target_milestone belongs in asset-manifest.yaml)"
                        )
                    else:
                        errors.append(f"unknown key in asset_profile: {k}")
            if "manifest_path" in ap:
                _, path_err = normalize_repo_path(ap["manifest_path"])
                if path_err:
                    errors.append(f"asset_profile.manifest_path: {path_err}")
            if "art_bible_path" in ap and ap["art_bible_path"] is not None:
                _, path_err = normalize_repo_path(ap["art_bible_path"])
                if path_err:
                    errors.append(f"asset_profile.art_bible_path: {path_err}")
            for opt_str_key in ("universe_canon_ref", "engine"):
                if opt_str_key in ap and ap[opt_str_key] is not None:
                    if not isinstance(ap[opt_str_key], str) or not ap[opt_str_key].strip():
                        errors.append(f"asset_profile.{opt_str_key} must be a non-empty string or null")
            if "budget_posture" in ap and ap["budget_posture"] not in VALID_BUDGET_POSTURES:
                errors.append(f"asset_profile.budget_posture must be one of {sorted(VALID_BUDGET_POSTURES)}")
            if "preferred_formats" in ap:
                pf = ap["preferred_formats"]
                if not isinstance(pf, dict):
                    errors.append("asset_profile.preferred_formats must be a mapping")
                else:
                    for fk, fv in pf.items():
                        if not isinstance(fk, str) or not fk.strip() or not isinstance(fv, str) or not fv.strip():
                            errors.append(f"asset_profile.preferred_formats.{fk} must be a non-empty string")
            for list_key in ("style_pillars", "allowed_licenses", "disallowed_licenses", "custom_asset_classes"):
                if list_key in ap:
                    lv = ap[list_key]
                    if not isinstance(lv, list) or any(not isinstance(item, str) or not item.strip() for item in lv):
                        errors.append(f"asset_profile.{list_key} must be a list of non-empty strings")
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
