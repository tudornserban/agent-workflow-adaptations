#!/usr/bin/env python3
"""Zero-dependency consumer launcher that locates AgentWorkflowAdaptations and forwards CLI args.

Copy into a consumer repo as `scripts/workflow.py`.
Discovery order:
  1. --workflow-root <dir>
  2. $AGENT_WORKFLOW_ROOT
  3. <repo>/external/AgentWorkflowAdaptations (or external/agent-workflow-adaptations)
  4. <repo>/../../AgentWorkflowAdaptations
  5. <repo>/../AgentWorkflowAdaptations
Optional: pass --bootstrap to clone/checkout the public GitHub mirror pinned in workflow/workflow.lock.json.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_MIRROR_URL = "https://github.com/tudornserban/agent-workflow-adaptations.git"


def _is_valid_wf(p: Path) -> bool:
    return p.is_dir() and (p / "workflow" / "cli.py").is_file() and (p / "workflow-flags.yaml").is_file()


def _discover(repo_root: Path, explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        return p if _is_valid_wf(p) else None
    env_val = os.environ.get("AGENT_WORKFLOW_ROOT", "").strip()
    if env_val:
        p = Path(env_val).expanduser().resolve()
        return p if _is_valid_wf(p) else None
    for cand in (
        repo_root / "external" / "AgentWorkflowAdaptations",
        repo_root / "external" / "agent-workflow-adaptations",
        repo_root.parent.parent / "AgentWorkflowAdaptations",
        repo_root.parent / "AgentWorkflowAdaptations",
    ):
        if _is_valid_wf(cand.resolve()):
            return cand.resolve()
    return None


def _bootstrap(repo_root: Path) -> Path:
    lock_file = repo_root / "workflow" / "workflow.lock.json"
    url = DEFAULT_MIRROR_URL
    commit = ""
    if lock_file.is_file():
        lock = json.loads(lock_file.read_text(encoding="utf-8"))
        url = str(lock.get("repository", url))
        commit = str(lock.get("commit", ""))
    target = repo_root / "external" / "AgentWorkflowAdaptations"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", url, str(target)], check=True)
    if commit:
        subprocess.run(["git", "-C", str(target), "fetch", "--all", "--tags"], check=True)
        subprocess.run(["git", "-C", str(target), "checkout", commit], check=True)
    return target.resolve()


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    explicit: str | None = None
    repo_root = Path(__file__).resolve().parents[1]
    do_bootstrap = False
    forwarded: list[str] = []

    i = 0
    while i < len(raw):
        tok = raw[i]
        if tok == "--workflow-root" and i + 1 < len(raw):
            explicit = raw[i + 1]
            i += 2
        elif tok == "--repo-root" and i + 1 < len(raw):
            repo_root = Path(raw[i + 1]).resolve()
            i += 2
        elif tok == "--bootstrap":
            do_bootstrap = True
            i += 1
        else:
            forwarded.append(tok)
            i += 1

    wf_root = _discover(repo_root, explicit)
    if wf_root is None and do_bootstrap:
        wf_root = _bootstrap(repo_root)
    if wf_root is None:
        print(
            "ERROR: Could not locate AgentWorkflowAdaptations. Set AGENT_WORKFLOW_ROOT, "
            "add external/AgentWorkflowAdaptations submodule, or pass --bootstrap.",
            file=sys.stderr,
        )
        return 1

    cmd = [
        sys.executable,
        str(wf_root / "workflow" / "cli.py"),
        "--repo-root",
        str(repo_root),
        "--workflow-root",
        str(wf_root),
        *forwarded,
    ]
    return subprocess.run(cmd, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
