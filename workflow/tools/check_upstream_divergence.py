#!/usr/bin/env python3
"""Generalized upstream parity/divergence watcher (local git, GitLab API, GitHub API)."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import parse_yaml


def _load_manifest(manifest_path: Path) -> dict[str, Any]:
    data = parse_yaml(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Watch manifest must be a YAML mapping: {manifest_path}")
    return data


def _extract_watched_paths(manifest: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    raw = manifest.get("watched_paths") or manifest.get("watches") or []
    for item in raw:
        if isinstance(item, str):
            paths.append(item)
        elif isinstance(item, dict):
            p = item.get("upstream_path") or item.get("path")
            if isinstance(p, str):
                paths.append(p)
    return paths


def _matches_watched(changed_file: str, watched_paths: list[str]) -> bool:
    cf = changed_file.replace("\\", "/").lstrip("./")
    for wp in watched_paths:
        w = wp.replace("\\", "/").lstrip("./").rstrip("/")
        if cf == w or cf.startswith(w + "/"):
            return True
    return False


def _update_manifest_pin(manifest_path: Path, new_sha: str) -> dict[str, Any]:
    text = manifest_path.read_text(encoding="utf-8")
    if re.search(r"^pinned_commit\s*:", text, flags=re.MULTILINE):
        updated = re.sub(
            r'^(pinned_commit\s*:\s*).*$',
            rf'\1"{new_sha}"',
            text,
            flags=re.MULTILINE,
        )
    else:
        updated = text.rstrip() + f'\npinned_commit: "{new_sha}"\n'
    manifest_path.write_text(updated, encoding="utf-8")
    return {"updated": True, "manifest": str(manifest_path), "pinned_commit": new_sha}


def _check_local_git(upstream_dir: Path, pinned: str, watched_paths: list[str]) -> tuple[str, list[str]]:
    latest = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=upstream_dir, text=True).strip()
    if not pinned or pinned == latest:
        return latest, []
    diff_out = subprocess.check_output(
        ["git", "diff", "--name-only", f"{pinned}..{latest}"],
        cwd=upstream_dir,
        text=True,
    )
    changed = [line.strip() for line in diff_out.splitlines() if line.strip()]
    matched = [f for f in changed if not watched_paths or _matches_watched(f, watched_paths)]
    return latest, matched


def _http_get_json(url: str, headers: dict[str, str] | None = None) -> Any:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _check_github_api(repo_slug: str, branch: str, pinned: str, watched_paths: list[str]) -> tuple[str, list[str]]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "AgentWorkflowAdaptations-V2"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    enc_branch = urllib.parse.quote(branch, safe="")
    commit_data = _http_get_json(f"https://api.github.com/repos/{repo_slug}/commits/{enc_branch}", headers)
    latest = str(commit_data["sha"])
    if not pinned or pinned == latest:
        return latest, []
    cmp_data = _http_get_json(f"https://api.github.com/repos/{repo_slug}/compare/{pinned}...{latest}", headers)
    changed = [f["filename"] for f in cmp_data.get("files", []) if "filename" in f]
    matched = [f for f in changed if not watched_paths or _matches_watched(f, watched_paths)]
    return latest, matched


def _check_gitlab_api(project_path: str, branch: str, pinned: str, watched_paths: list[str]) -> tuple[str, list[str]]:
    headers = {"User-Agent": "AgentWorkflowAdaptations-V2"}
    token = os.environ.get("GITLAB_PAT") or os.environ.get("GITLAB_TOKEN")
    if token:
        headers["PRIVATE-TOKEN"] = token
    encoded = urllib.parse.quote(project_path, safe="")
    enc_branch = urllib.parse.quote(branch, safe="")
    branch_data = _http_get_json(
        f"https://gitlab.com/api/v4/projects/{encoded}/repository/branches/{enc_branch}", headers
    )
    latest = str(branch_data["commit"]["id"])
    if not pinned or pinned == latest:
        return latest, []
    cmp_data = _http_get_json(
        f"https://gitlab.com/api/v4/projects/{encoded}/repository/compare?from={pinned}&to={latest}",
        headers,
    )
    changed = [d.get("new_path") or d.get("old_path", "") for d in cmp_data.get("diffs", [])]
    matched = [f for f in changed if f and (not watched_paths or _matches_watched(f, watched_paths))]
    return latest, matched


def check_divergence(
    manifest_path: Path,
    upstream_dir: Path | None = None,
    use_gitlab_api: bool = False,
    use_github_api: bool = False,
    update_pin: str | None = None,
) -> dict[str, Any]:
    if update_pin:
        return _update_manifest_pin(manifest_path, update_pin)

    manifest = _load_manifest(manifest_path)
    pinned = str(manifest.get("pinned_commit") or "").strip()
    branch = str(manifest.get("upstream_branch") or "main")
    watched = _extract_watched_paths(manifest)

    if upstream_dir is not None:
        latest, matched = _check_local_git(upstream_dir.resolve(), pinned, watched)
    elif use_github_api:
        slug = str(manifest.get("github_repo") or "")
        if not slug:
            raise ValueError("github_repo missing from watch manifest")
        latest, matched = _check_github_api(slug, branch, pinned, watched)
    elif use_gitlab_api:
        proj = str(manifest.get("gitlab_project") or "")
        if not proj:
            raise ValueError("gitlab_project missing from watch manifest")
        latest, matched = _check_gitlab_api(proj, branch, pinned, watched)
    else:
        raise ValueError("Specify one of --upstream-dir, --gitlab-api, --github-api, or --update-pin")

    return {
        "upstream_name": manifest.get("upstream_name", manifest_path.stem),
        "pinned_commit": pinned,
        "latest_commit": latest,
        "diverged": bool(matched),
        "changed_watched_paths": matched,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check upstream repo divergence against a watch manifest.")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root")
    parser.add_argument("--manifest", required=True, help="Path to watch YAML manifest")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--upstream-dir", default=None, help="Local upstream git checkout")
    group.add_argument("--gitlab-api", action="store_true", help="Query GitLab API")
    group.add_argument("--github-api", action="store_true", help="Query GitHub API")
    group.add_argument("--update-pin", default=None, help="Update pinned_commit SHA in manifest")
    args = parser.parse_args(argv)

    manifest_path = Path(args.manifest)
    if not manifest_path.is_absolute():
        manifest_path = (Path(args.repo_root) / manifest_path).resolve()

    res = check_divergence(
        manifest_path=manifest_path,
        upstream_dir=Path(args.upstream_dir) if args.upstream_dir else None,
        use_gitlab_api=args.gitlab_api,
        use_github_api=args.github_api,
        update_pin=args.update_pin,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
