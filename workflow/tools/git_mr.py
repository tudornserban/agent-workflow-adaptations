#!/usr/bin/env python3
"""Branch & MR/PR delivery helper honoring GIT_ENABLED and GitLab/GitHub modes."""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import (
    is_submodule_layout,
    load_project_config,
    resolve_effective_git_enabled,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _current_branch(repo_root: Path) -> str:
    proc = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git rev-parse failed in {repo_root}: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _log_deferred_action(
    repo_root: Path,
    config: dict[str, Any],
    role: str,
    intended: str,
) -> list[str]:
    line = f"{_utc_now()} | {role} | {repo_root} | {intended}\n"
    written: list[str] = []

    repo_log = repo_root / "workflow" / "logs" / "git-deferred-actions.log"
    repo_log.parent.mkdir(parents=True, exist_ok=True)
    with repo_log.open("a", encoding="utf-8") as fh:
        fh.write(line)
    written.append(str(repo_log))

    meta = config.get("_meta") or {}
    wf_root_str = meta.get("workflow_root")
    if wf_root_str:
        wf_root = Path(wf_root_str).resolve()
        # Mirror ONLY in non-submodule umbrella layouts (never dirty a submodule checkout)
        if wf_root != repo_root.resolve() and not is_submodule_layout(repo_root, wf_root):
            wf_log = wf_root / "logs" / "git-deferred-actions.log"
            wf_log.parent.mkdir(parents=True, exist_ok=True)
            with wf_log.open("a", encoding="utf-8") as fh:
                fh.write(line)
            written.append(str(wf_log))
    return written


def check_git_mr(
    repo_root: Path,
    config: dict[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    git_cfg = cfg.get("git") or {}
    target_branch = str(git_cfg.get("target_branch", "main"))
    require_feature = bool(git_cfg.get("require_feature_branch", True))
    git_enabled = resolve_effective_git_enabled(cfg, env=env)

    errors: list[str] = []
    try:
        branch = _current_branch(repo)
    except RuntimeError as exc:
        return {"ok": False, "git_enabled": git_enabled, "branch": None, "errors": [str(exc)]}

    if require_feature and branch == target_branch:
        errors.append(
            f"Direct push/commit on target branch {target_branch!r} is forbidden; switch to a feature branch."
        )
    return {
        "ok": len(errors) == 0,
        "git_enabled": git_enabled,
        "branch": branch,
        "target_branch": target_branch,
        "mr_mode": git_cfg.get("mr_mode", "gitlab_push_options"),
        "remote": git_cfg.get("remote", "origin"),
        "errors": errors,
    }


def _build_push_commands(
    remote: str,
    branch: str,
    target_branch: str,
    mr_mode: str,
    title: str,
    description: str,
) -> list[list[str]]:
    if mr_mode == "gitlab_push_options":
        cmd = [
            "git",
            "push",
            "-u",
            remote,
            branch,
            "-o",
            "merge_request.create",
            "-o",
            f"merge_request.target={target_branch}",
            "-o",
            f"merge_request.title={title}",
        ]
        if description:
            cmd.extend(["-o", f"merge_request.description={description}"])
        return [cmd]
    if mr_mode == "gh_cli":
        return [
            ["git", "push", "-u", remote, branch],
            [
                "gh",
                "pr",
                "create",
                "--base",
                target_branch,
                "--head",
                branch,
                "--title",
                title,
                "--body",
                description or title,
            ],
        ]
    return [["git", "push", "-u", remote, branch]]


def push_mr(
    repo_root: Path,
    title: str,
    description: str = "",
    role: str = "coordinator",
    dry_run: bool = False,
    config: dict[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    chk = check_git_mr(repo, config=cfg, env=env)
    if not chk["ok"]:
        return {"ok": False, "deferred": False, "errors": chk["errors"], "planned_commands": []}

    mr_on_push = bool((cfg.get("flags") or {}).get("GIT_MR_ON_PUSH", True))
    cmds = _build_push_commands(
        remote=chk["remote"],
        branch=chk["branch"],
        target_branch=chk["target_branch"],
        mr_mode=chk["mr_mode"] if mr_on_push else "manual",
        title=title,
        description=description,
    )
    planned_strs = [" ".join(shlex.quote(tok) for tok in c) for c in cmds]

    if not chk["git_enabled"]:
        log_paths = _log_deferred_action(repo, cfg, role, f"would run: {' && '.join(planned_strs)}")
        return {
            "ok": True,
            "deferred": True,
            "planned_commands": planned_strs,
            "deferred_logs": log_paths,
        }

    if dry_run:
        return {"ok": True, "deferred": False, "dry_run": True, "planned_commands": planned_strs}

    outputs: list[dict[str, Any]] = []
    for cmd in cmds:
        proc = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, check=False)
        outputs.append(
            {
                "command": " ".join(shlex.quote(t) for t in cmd),
                "exit_code": proc.returncode,
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
            }
        )
        if proc.returncode != 0:
            return {"ok": False, "deferred": False, "planned_commands": planned_strs, "results": outputs}
    return {"ok": True, "deferred": False, "planned_commands": planned_strs, "results": outputs}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="V2 branch and MR/PR delivery helper.")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="Validate branch & GIT_ENABLED status")

    p_push = sub.add_parser("push-mr", help="Push feature branch and create MR/PR")
    p_push.add_argument("--title", required=True)
    p_push.add_argument("--description", default="")
    p_push.add_argument("--role", default="coordinator")
    p_push.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)
    repo = Path(args.repo_root).resolve()
    cfg = load_project_config(repo, workflow_root=args.workflow_root)

    if args.command == "check":
        res = check_git_mr(repo, config=cfg)
    else:
        res = push_mr(
            repo,
            title=args.title,
            description=args.description,
            role=args.role,
            dry_run=args.dry_run,
            config=cfg,
        )
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
