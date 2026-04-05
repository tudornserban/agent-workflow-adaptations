#!/usr/bin/env python3
"""Build docs/strategic/_index/manifest.json for a game repo (markdown inventory)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def _title_from_markdown(text: str, path: Path) -> str:
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            fm = text[3:end]
            for line in fm.splitlines():
                if line.lower().startswith("title:"):
                    return line.split(":", 1)[1].strip().strip('"').strip("'")
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem.replace("_", " ").title()


def _scan_dir(base: Path, sub: Path, patterns: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    if not sub.exists():
        return out
    for pat in patterns:
        out.extend(sorted(sub.rglob(pat)))
    return out


def build_manifest(project_root: Path) -> dict:
    roots = [
        project_root / "docs" / "strategic",
        project_root / "docs" / "specs",
        project_root / "docs" / "agents",
        project_root / "docs" / "design",
        project_root / "docs" / "user",
    ]
    entries: list[dict] = []
    seen: set[Path] = set()

    for root in roots:
        if not root.exists():
            continue
        for path in _scan_dir(project_root, root, ("*.md",)):
            try:
                rel = path.relative_to(project_root)
            except ValueError:
                continue
            if path in seen:
                continue
            seen.add(path)
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            rel_s = rel.as_posix()
            priority = 1
            if "strategic" in rel_s:
                priority = 0
            elif "specs" in rel_s:
                priority = 2
            entries.append(
                {
                    "path": rel_s,
                    "title": _title_from_markdown(text, path),
                    "tags": _infer_tags(rel_s),
                    "agent_read_priority": priority,
                    "mtime_utc": datetime.fromtimestamp(
                        path.stat().st_mtime, tz=timezone.utc
                    ).strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
            )

    entries.sort(key=lambda e: (e["agent_read_priority"], e["path"]))
    return {
        "schema_version": 1,
        "project_root_hint": project_root.name,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entries": entries,
    }


def _infer_tags(rel_posix: str) -> list[str]:
    tags: list[str] = []
    if "/strategic/" in rel_posix:
        tags.append("strategic")
    if "/specs/" in rel_posix:
        tags.append("specs")
    if "/agents/" in rel_posix:
        tags.append("agents")
    if "/design/" in rel_posix:
        tags.append("design")
    if "/user/" in rel_posix:
        tags.append("user")
    return tags


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--project-root",
        type=Path,
        required=True,
        help="Game repo root (contains docs/)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Print entry count only",
    )
    args = p.parse_args()
    root: Path = args.project_root.resolve()
    if not (root / "docs").is_dir():
        print(f"ERROR: no docs/ under {root}", file=sys.stderr)
        return 2

    manifest = build_manifest(root)
    out_dir = root / "docs" / "strategic" / "_index"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "manifest.json"

    if args.dry_run:
        print(f"Would write {len(manifest['entries'])} entries to {out_path}")
        return 0

    out_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path} ({len(manifest['entries'])} entries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
