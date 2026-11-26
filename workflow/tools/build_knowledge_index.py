#!/usr/bin/env python3
"""Configurable V2 Knowledge Base index builder (Python 3.10+ stdlib only)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config

_INDEX_EXTS = frozenset({".md", ".yaml", ".yml", ".json"})


def _extract_title(path: Path) -> str:
    if path.suffix.lower() == ".md":
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[:30]:
                s = line.strip()
                if s.startswith("# "):
                    return s[2:].strip()
        except OSError:
            pass
    return path.stem.replace("-", " ").replace("_", " ").strip()


def build_index(
    repo_root: Path,
    dry_run: bool = False,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    kb_cfg = cfg.get("knowledge_index") or {}

    if not bool(kb_cfg.get("enabled", True)):
        return {
            "skipped": True,
            "reason": "knowledge_index.enabled is false in project configuration",
            "entries_count": 0,
            "output_path": None,
        }

    output_rel = str(kb_cfg.get("output_path", "docs/strategic/_index/manifest.json"))
    output_file = (repo / output_rel).resolve()
    scan_roots = list(kb_cfg.get("scan_roots") or [])

    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for root_spec in scan_roots:
        if isinstance(root_spec, str):
            rel_root, priority, tag = root_spec, 5, root_spec
        else:
            rel_root = str(root_spec.get("path", "")).strip()
            priority = int(root_spec.get("priority", 5))
            tag = str(root_spec.get("tag", rel_root))
        if not rel_root:
            continue
        root_dir = repo / rel_root
        if not root_dir.is_dir():
            continue
        for file_path in sorted(root_dir.rglob("*")):
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() not in _INDEX_EXTS:
                continue
            if file_path.resolve() == output_file:
                continue
            if any(part.startswith(".") or part == "__pycache__" for part in file_path.relative_to(repo).parts):
                continue
            rel_posix = file_path.relative_to(repo).as_posix()
            if rel_posix in seen:
                continue
            seen.add(rel_posix)
            entries.append(
                {
                    "path": rel_posix,
                    "title": _extract_title(file_path),
                    "priority": priority,
                    "tag": tag,
                    "bytes": file_path.stat().st_size,
                }
            )

    entries.sort(key=lambda e: (e["priority"], e["path"]))
    manifest = {
        "schema_version": 2,
        "project_id": cfg.get("project_id", repo.name.lower()),
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entries_count": len(entries),
        "entries": entries,
    }
    if not dry_run:
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    return {
        "skipped": False,
        "dry_run": dry_run,
        "output_path": output_rel,
        "entries_count": len(entries),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build V2 Knowledge Base manifest.json.")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    parser.add_argument("--dry-run", action="store_true", help="Compute index without writing manifest")
    args = parser.parse_args(argv)

    repo = Path(args.repo_root).resolve()
    cfg = load_project_config(repo, workflow_root=args.workflow_root)
    result = build_index(repo, dry_run=args.dry_run, config=cfg)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
