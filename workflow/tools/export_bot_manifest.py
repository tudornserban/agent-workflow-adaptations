#!/usr/bin/env python3
"""Export bot-manifest.json — single source of truth for external bot operators."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import discover_workflow_root, parse_yaml


MANIFEST_VERSION = 2
DEFAULT_MANIFEST_NAME = "bot-manifest.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _git_commit(workflow_root: Path) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(workflow_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def _load_access_policy(workflow_root: Path) -> dict[str, Any]:
    path = workflow_root / "workflow" / "policies" / "access-policy.yaml"
    return parse_yaml(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _load_model_routing(workflow_root: Path) -> dict[str, Any]:
    path = workflow_root / "workflow" / "policies" / "model-routing.yaml"
    return parse_yaml(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _handoff_schema_id(schema_path: Path, doc: dict[str, Any]) -> str:
    props = doc.get("properties") if isinstance(doc.get("properties"), dict) else {}
    hs = props.get("handoff_schema") if isinstance(props.get("handoff_schema"), dict) else {}
    if isinstance(hs.get("const"), str):
        return hs["const"]
    return schema_path.stem.replace("-", " ").title().replace(" ", "")


def build_manifest(workflow_root: Path | None = None, repo_root: Path | None = None) -> dict[str, Any]:
    repo = (repo_root or Path(".")).resolve()
    wf = discover_workflow_root(repo, explicit=workflow_root)
    flags_path = wf / "workflow-flags.yaml"
    flags = parse_yaml(flags_path.read_text(encoding="utf-8")) if flags_path.is_file() else {}
    access = _load_access_policy(wf)
    routing = _load_model_routing(wf)
    roles_policy = access.get("roles") if isinstance(access.get("roles"), dict) else {}

    role_prompts: list[dict[str, Any]] = []
    agents_dir = wf / "workflow" / "agents"
    for path in sorted(agents_dir.glob("*.md")):
        role_id = path.stem
        body = path.read_text(encoding="utf-8")
        pol = roles_policy.get(role_id) if isinstance(roles_policy.get(role_id), dict) else {}
        role_prompts.append(
            {
                "role_id": role_id,
                "path": f"workflow/agents/{path.name}",
                "execution_scope": str(pol.get("execution_scope", "local")),
                "default_tier": str(pol.get("default_tier", routing.get("role_minimum_tier", {}).get(role_id, "balanced"))),
                "content_sha256": _sha256_text(body),
            }
        )

    schemas: list[dict[str, Any]] = []
    for path in sorted((wf / "workflow" / "schemas").glob("*.schema.json")):
        raw = path.read_text(encoding="utf-8")
        doc = json.loads(raw)
        schemas.append(
            {
                "schema_id": _handoff_schema_id(path, doc),
                "path": f"workflow/schemas/{path.name}",
                "sha256": _sha256_hash_or_file(raw, path),
            }
        )

    def _policy_entry(rel: str) -> dict[str, str]:
        p = wf / rel
        return {"path": rel, "sha256": _sha256_file(p) if p.is_file() else ""}

    registry_path = wf / "skills-registry.yaml"
    skills_summary: dict[str, Any] = {"path": "skills-registry.yaml", "sha256": ""}
    if registry_path.is_file():
        reg = parse_yaml(registry_path.read_text(encoding="utf-8"))
        skills_summary["sha256"] = _sha256_file(registry_path)
        skills_summary["skill_count"] = len(reg.get("skills") or [])
        skills_summary["skills"] = [
            {"id": s.get("id"), "path": s.get("path")}
            for s in (reg.get("skills") or [])
            if isinstance(s, dict)
        ]

    return {
        "manifest_schema_version": MANIFEST_VERSION,
        "engine": {
            "workflow_flags_schema_version": flags.get("schema_version"),
            "git_commit": _git_commit(wf),
            "workflow_root": str(wf),
        },
        "role_prompts": role_prompts,
        "handoff_schemas": schemas,
        "policies": {
            "access_policy": _policy_entry("workflow/policies/access-policy.yaml"),
            "model_routing": _policy_entry("workflow/policies/model-routing.yaml"),
        },
        "skills_registry": skills_summary,
    }


def _sha256_hash_or_file(raw: str, path: Path) -> str:
    return _sha256_text(raw) if raw else (_sha256_file(path) if path.is_file() else "")


def write_manifest(manifest: dict[str, Any], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def check_manifest(manifest: dict[str, Any], out_path: Path) -> list[str]:
    errors: list[str] = []
    if not out_path.is_file():
        return [f"missing manifest file at {out_path}"]
    on_disk = json.loads(out_path.read_text(encoding="utf-8"))
    canonical = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    existing = json.dumps(on_disk, indent=2, sort_keys=True) + "\n"
    if canonical != existing:
        errors.append("bot-manifest drift: regenerate with export_bot_manifest.py")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export bot-manifest.json for external bots")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root (for workflow discovery)")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    parser.add_argument("--out", default=DEFAULT_MANIFEST_NAME, help="Output manifest path")
    parser.add_argument("--check", action="store_true", help="Verify --out matches current engine state")
    args = parser.parse_args(argv)

    repo = Path(args.repo_root).resolve()
    wf = discover_workflow_root(repo, explicit=args.workflow_root and Path(args.workflow_root))
    manifest = build_manifest(workflow_root=wf, repo_root=repo)
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = wf / out_path

    if args.check:
        errs = check_manifest(manifest, out_path)
        if errs:
            for e in errs:
                print(f"ERROR: {e}", file=sys.stderr)
            return 1
        print(json.dumps({"ok": True, "path": str(out_path)}, indent=2))
        return 0

    write_manifest(manifest, out_path)
    print(json.dumps({"ok": True, "path": str(out_path), "role_count": len(manifest["role_prompts"])}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())