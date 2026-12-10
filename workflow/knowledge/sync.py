"""Sharded Git state-repo synchronization for multi-machine & remote episodic memory."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

from workflow.knowledge.schema import kb_paths

_SYNC_CONFIG_NAME = "sync-config.json"
_WRITER_ID_NAME = ".writer_id"
_LAST_PULL_NAME = ".last_sync_pull"
_SYNC_LOCK_NAME = ".sync_git.lock"
_DEFAULT_BRANCH = "main"
_DEFAULT_PULL_TTL_SECONDS = 300
_GIT_TIMEOUT_SECONDS = 15
_FALSE_ENV_VALUES = frozenset({"false", "0", "no", "off"})
_GIT_IDENTITY_ARGS: tuple[str, ...] = (
    "-c",
    "user.name=Agent KB Sync",
    "-c",
    "user.email=kb-sync@local",
)
_SAFE_WRITER_RE = re.compile(r"[^a-z0-9_-]+")
_SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sanitize_writer_id(raw: str) -> str:
    cleaned = _SAFE_WRITER_RE.sub("-", str(raw).strip().lower()).strip("-")
    return cleaned or "agent"


def _validate_branch(branch: str) -> str:
    cleaned = str(branch or "").strip()
    if (
        not cleaned
        or cleaned.startswith("-")
        or ".." in cleaned
        or cleaned.endswith("/")
        or not _SAFE_BRANCH_RE.match(cleaned)
    ):
        raise ValueError(f"Invalid git sync branch name: {branch!r}")
    return cleaned


def _sync_dir(kb_dir: Path) -> Path:
    return Path(kb_dir).expanduser().resolve() / "sync"


def _sync_config_path(kb_dir: Path) -> Path:
    return Path(kb_dir).expanduser().resolve() / _SYNC_CONFIG_NAME


def _writer_id_path(kb_dir: Path) -> Path:
    return Path(kb_dir).expanduser().resolve() / _WRITER_ID_NAME


def _last_pull_path(kb_dir: Path) -> Path:
    return Path(kb_dir).expanduser().resolve() / _LAST_PULL_NAME


def _acquire_git_lock(kb_dir: Path):
    base = Path(kb_dir).expanduser().resolve()
    base.mkdir(parents=True, exist_ok=True)
    lock_path = base / _SYNC_LOCK_NAME
    fh = lock_path.open("a+", encoding="utf-8")
    if fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
    return fh


def _release_git_lock(fh: Any) -> None:
    try:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    finally:
        fh.close()


def resolve_writer_id(
    kb_dir: Path,
    *,
    explicit: str | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Resolve stable per-machine/agent writer shard ID (explicit > env > .writer_id > generated)."""
    if explicit is not None and str(explicit).strip():
        return _sanitize_writer_id(explicit)

    environ = os.environ if env is None else env
    env_wid = environ.get("AGENT_WORKFLOW_KB_WRITER_ID")
    if env_wid is not None and str(env_wid).strip():
        return _sanitize_writer_id(env_wid)

    wid_file = _writer_id_path(kb_dir)
    if wid_file.is_file():
        existing = wid_file.read_text(encoding="utf-8").strip()
        if existing:
            return _sanitize_writer_id(existing)

    host = _sanitize_writer_id(socket.gethostname().split(".")[0])[:24]
    generated = f"{host}-{secrets.token_hex(3)}"
    wid_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(wid_file), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        existing = wid_file.read_text(encoding="utf-8").strip()
        if existing:
            return _sanitize_writer_id(existing)
        wid_file.write_text(generated + "\n", encoding="utf-8")
        return generated
    try:
        os.write(fd, (generated + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    return generated


def load_sync_config(
    kb_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Load ``<kb_dir>/sync-config.json`` merged with ``AGENT_WORKFLOW_KB_SYNC_*`` env overrides."""
    cfg: dict[str, Any] = {
        "enabled": True,
        "remote_url": "",
        "branch": _DEFAULT_BRANCH,
        "pull_ttl_seconds": _DEFAULT_PULL_TTL_SECONDS,
        "auto_push": True,
        "writer_id": None,
    }
    cfg_file = _sync_config_path(kb_dir)
    if cfg_file.is_file():
        try:
            loaded = json.loads(cfg_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            loaded = {}
        if isinstance(loaded, dict):
            if "enabled" in loaded and isinstance(loaded["enabled"], bool):
                cfg["enabled"] = loaded["enabled"]
            if "remote_url" in loaded and isinstance(loaded["remote_url"], str):
                cfg["remote_url"] = loaded["remote_url"].strip()
            if "branch" in loaded and isinstance(loaded["branch"], str) and loaded["branch"].strip():
                cfg["branch"] = loaded["branch"].strip()
            if "pull_ttl_seconds" in loaded and isinstance(loaded["pull_ttl_seconds"], int) and not isinstance(loaded["pull_ttl_seconds"], bool):
                cfg["pull_ttl_seconds"] = max(0, int(loaded["pull_ttl_seconds"]))
            if "auto_push" in loaded and isinstance(loaded["auto_push"], bool):
                cfg["auto_push"] = loaded["auto_push"]
            if "writer_id" in loaded and isinstance(loaded["writer_id"], str) and loaded["writer_id"].strip():
                cfg["writer_id"] = _sanitize_writer_id(loaded["writer_id"])

    environ = os.environ if env is None else env
    if environ.get("AGENT_WORKFLOW_KB_SYNC_REPO", "").strip():
        cfg["remote_url"] = environ["AGENT_WORKFLOW_KB_SYNC_REPO"].strip()
    raw_enabled = environ.get("AGENT_WORKFLOW_KB_SYNC_ENABLED")
    if raw_enabled is not None and raw_enabled.strip():
        cfg["enabled"] = raw_enabled.strip().lower() not in _FALSE_ENV_VALUES
    if environ.get("AGENT_WORKFLOW_KB_SYNC_BRANCH", "").strip():
        cfg["branch"] = environ["AGENT_WORKFLOW_KB_SYNC_BRANCH"].strip()
    raw_ttl = environ.get("AGENT_WORKFLOW_KB_SYNC_PULL_TTL_SECONDS")
    if raw_ttl is not None and raw_ttl.strip():
        try:
            cfg["pull_ttl_seconds"] = max(0, int(raw_ttl.strip()))
        except ValueError:
            pass
    raw_auto_push = environ.get("AGENT_WORKFLOW_KB_SYNC_AUTO_PUSH")
    if raw_auto_push is not None and raw_auto_push.strip():
        cfg["auto_push"] = raw_auto_push.strip().lower() not in _FALSE_ENV_VALUES
    if environ.get("AGENT_WORKFLOW_KB_WRITER_ID", "").strip():
        cfg["writer_id"] = _sanitize_writer_id(environ["AGENT_WORKFLOW_KB_WRITER_ID"])
    return cfg


def is_sync_active(
    kb_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
) -> bool:
    """Return True when episodic Git sync is configured and enabled."""
    cfg = load_sync_config(kb_dir, env=env)
    if not bool(cfg.get("enabled", True)):
        return False
    sync_dir = _sync_dir(kb_dir)
    return (sync_dir / ".git").exists() or bool(cfg.get("remote_url"))


def active_episodic_write_path(
    kb_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Return the active JSONL shard path for writes (synced shard when active & cloned, else legacy)."""
    cfg = load_sync_config(kb_dir, env=env)
    sync_dir = _sync_dir(kb_dir)
    if bool(cfg.get("enabled", True)) and (sync_dir / ".git").exists():
        wid = resolve_writer_id(kb_dir, explicit=cfg.get("writer_id"), env=env)
        return sync_dir / "episodic" / f"{wid}.jsonl"
    return kb_paths(kb_dir)["episodic_path"]


def list_episodic_log_paths(kb_dir: Path) -> list[Path]:
    """Return all existing episodic JSONL log files (legacy ``episodic.jsonl`` + ``sync/episodic/*.jsonl``)."""
    found: list[Path] = []
    legacy = kb_paths(kb_dir)["episodic_path"]
    if legacy.is_file():
        found.append(legacy)
    ep_dir = _sync_dir(kb_dir) / "episodic"
    if ep_dir.is_dir():
        for shard in sorted(ep_dir.glob("*.jsonl")):
            if shard.is_file():
                found.append(shard)
    return found


def compute_episodic_fingerprint(kb_dir: Path) -> str:
    """Compute a deterministic fingerprint over all existing episodic JSONL logs."""
    base = Path(kb_dir).expanduser().resolve()
    paths = list_episodic_log_paths(base)
    if not paths:
        return ""
    records: list[dict[str, Any]] = []
    for p in paths:
        try:
            st = p.stat()
        except OSError:
            continue
        try:
            rel = p.resolve().relative_to(base).as_posix()
        except ValueError:
            rel = p.name
        records.append({"path": rel, "size": int(st.st_size), "mtime_ns": int(st.st_mtime_ns)})
    payload = json.dumps(records, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _run_git(
    args: list[str],
    *,
    cwd: Path | None = None,
    timeout: int = _GIT_TIMEOUT_SECONDS,
) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        return 124, "", f"git timed out after {timeout}s: {exc}"
    except OSError as exc:
        return 127, "", str(exc)


def _has_head(sync_dir: Path) -> bool:
    rc, _, _ = _run_git(["rev-parse", "--verify", "HEAD"], cwd=sync_dir)
    return rc == 0


def _touch_last_pull(kb_dir: Path) -> None:
    p = _last_pull_path(kb_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(_utc_now_iso() + "\n", encoding="utf-8")


def _within_pull_ttl(kb_dir: Path, ttl_seconds: int) -> bool:
    if ttl_seconds <= 0:
        return False
    p = _last_pull_path(kb_dir)
    if not p.is_file():
        return False
    try:
        age = time.time() - p.stat().st_mtime
    except OSError:
        return False
    return 0.0 <= age < float(ttl_seconds)


def init_sync_repo(
    kb_dir: Path,
    remote_url: str,
    *,
    branch: str = _DEFAULT_BRANCH,
    writer_id: str | None = None,
    pull_ttl_seconds: int = _DEFAULT_PULL_TTL_SECONDS,
    auto_push: bool = True,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Clone or bind the sharded episodic Git sync repo under ``<kb_dir>/sync``."""
    clean_remote = str(remote_url or "").strip()
    if not clean_remote:
        raise ValueError("remote_url must be a non-empty Git remote URL or path")
    clean_branch = _validate_branch(branch)
    base = Path(kb_dir).expanduser().resolve()
    base.mkdir(parents=True, exist_ok=True)
    sync_dir = _sync_dir(base)

    lock_fh = _acquire_git_lock(base)
    try:
        if (sync_dir / ".git").exists():
            rc, _, err = _run_git(["remote", "set-url", "origin", clean_remote], cwd=sync_dir)
            if rc != 0:
                _run_git(["remote", "add", "origin", clean_remote], cwd=sync_dir)
        else:
            if sync_dir.exists() and any(sync_dir.iterdir()):
                raise ValueError(f"Sync directory {sync_dir} already exists and is not a git repo")
            rc, _, err = _run_git(["clone", "--branch", clean_branch, "--single-branch", clean_remote, str(sync_dir)])
            if rc != 0:
                if sync_dir.exists() and not (sync_dir / ".git").exists():
                    # Clean partial directory if git clone failed before creating .git
                    pass
                rc2, _, err2 = _run_git(["clone", clean_remote, str(sync_dir)])
                if rc2 != 0 or not (sync_dir / ".git").exists():
                    raise RuntimeError(f"Failed to clone episodic sync repo {clean_remote!r}: {(err2 or err).strip()}")

        if not _has_head(sync_dir):
            _run_git(["symbolic-ref", "HEAD", f"refs/heads/{clean_branch}"], cwd=sync_dir)
        else:
            _run_git(["checkout", "-B", clean_branch], cwd=sync_dir)

        _run_git(["config", "user.name", "Agent KB Sync"], cwd=sync_dir)
        _run_git(["config", "user.email", "kb-sync@local"], cwd=sync_dir)
        (sync_dir / "episodic").mkdir(parents=True, exist_ok=True)
        wid = resolve_writer_id(base, explicit=writer_id, env=env)
        cfg_data = {
            "enabled": True,
            "remote_url": clean_remote,
            "branch": clean_branch,
            "pull_ttl_seconds": max(0, int(pull_ttl_seconds)),
            "auto_push": bool(auto_push),
            "writer_id": wid,
            "initialized_at": _utc_now_iso(),
        }
        _sync_config_path(base).write_text(json.dumps(cfg_data, indent=2) + "\n", encoding="utf-8")
    finally:
        _release_git_lock(lock_fh)

    pull_res = pull_sync_repo(base, force=True, env=env)
    status = sync_status(base, env=env)
    status["pull"] = pull_res
    return status


def pull_sync_repo(
    kb_dir: Path,
    *,
    force: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Pull remote episodic shards into ``<kb_dir>/sync`` (TTL-gated, offline-safe)."""
    base = Path(kb_dir).expanduser().resolve()
    cfg = load_sync_config(base, env=env)
    if not bool(cfg.get("enabled", True)):
        return {"ok": False, "skipped": True, "pulled": False, "offline": False, "reason": "sync_disabled"}

    sync_dir = _sync_dir(base)
    if not (sync_dir / ".git").exists():
        return {"ok": False, "skipped": True, "pulled": False, "offline": False, "reason": "sync_not_initialized"}

    if not force and _within_pull_ttl(base, int(cfg.get("pull_ttl_seconds", _DEFAULT_PULL_TTL_SECONDS))):
        return {"ok": True, "skipped": True, "pulled": False, "offline": False, "reason": "within_ttl"}

    branch = _validate_branch(str(cfg.get("branch") or _DEFAULT_BRANCH))
    lock_fh = _acquire_git_lock(base)
    try:
        rc_fetch, _, err_fetch = _run_git(["fetch", "origin", branch], cwd=sync_dir)
        if rc_fetch != 0:
            # Empty remote branch fails `fetch origin <branch>`; distinguish from offline/auth failure.
            rc_ls, _, err_ls = _run_git(["ls-remote", "--exit-code", "origin", f"refs/heads/{branch}"], cwd=sync_dir)
            if rc_ls == 2:
                _touch_last_pull(base)
                return {"ok": True, "skipped": False, "pulled": False, "offline": False, "reason": "remote_branch_empty"}
            return {
                "ok": False,
                "skipped": False,
                "pulled": False,
                "offline": True,
                "error": (err_fetch or err_ls).strip(),
            }

        rc_ref, _, _ = _run_git(["rev-parse", "--verify", f"refs/remotes/origin/{branch}"], cwd=sync_dir)
        if rc_ref != 0:
            _touch_last_pull(base)
            return {"ok": True, "skipped": False, "pulled": False, "offline": False, "reason": "remote_branch_empty"}

        if not _has_head(sync_dir):
            rc_co, _, err_co = _run_git(["checkout", "-B", branch, f"origin/{branch}"], cwd=sync_dir)
            if rc_co != 0:
                return {"ok": False, "skipped": False, "pulled": False, "offline": False, "error": err_co.strip()}
        else:
            rc_pull, _, err_pull = _run_git(
                [*_GIT_IDENTITY_ARGS, "pull", "--rebase", "--autostash", "origin", branch],
                cwd=sync_dir,
            )
            if rc_pull != 0:
                _run_git(["rebase", "--abort"], cwd=sync_dir)
                return {
                    "ok": False,
                    "skipped": False,
                    "pulled": False,
                    "offline": "could not resolve" in err_pull.lower() or "unable to access" in err_pull.lower(),
                    "error": err_pull.strip(),
                }

        _touch_last_pull(base)
        return {"ok": True, "skipped": False, "pulled": True, "offline": False, "branch": branch}
    finally:
        _release_git_lock(lock_fh)


def push_sync_repo(
    kb_dir: Path,
    *,
    message: str = "kb: sync episodic shard",
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Commit this writer's shard and push to origin (rebase-retry + offline-safe)."""
    base = Path(kb_dir).expanduser().resolve()
    cfg = load_sync_config(base, env=env)
    if not bool(cfg.get("enabled", True)):
        return {"ok": False, "skipped": True, "committed": False, "pushed": False, "offline": False, "reason": "sync_disabled"}

    sync_dir = _sync_dir(base)
    if not (sync_dir / ".git").exists():
        return {"ok": False, "skipped": True, "committed": False, "pushed": False, "offline": False, "reason": "sync_not_initialized"}

    branch = _validate_branch(str(cfg.get("branch") or _DEFAULT_BRANCH))
    wid = resolve_writer_id(base, explicit=cfg.get("writer_id"), env=env)
    shard_rel = f"episodic/{wid}.jsonl"
    shard_abs = sync_dir / shard_rel

    lock_fh = _acquire_git_lock(base)
    try:
        committed = False
        if shard_abs.is_file():
            _run_git(["add", "--", shard_rel], cwd=sync_dir)
            rc_st, out_st, _ = _run_git(["status", "--porcelain", "--", shard_rel], cwd=sync_dir)
            if rc_st == 0 and out_st.strip():
                rc_cm, _, err_cm = _run_git(
                    [
                        *_GIT_IDENTITY_ARGS,
                        "commit",
                        "-m",
                        message,
                        "--",
                        shard_rel,
                    ],
                    cwd=sync_dir,
                )
                if rc_cm != 0:
                    return {
                        "ok": False,
                        "skipped": False,
                        "committed": False,
                        "pushed": False,
                        "offline": False,
                        "error": err_cm.strip(),
                    }
                committed = True

        if not _has_head(sync_dir):
            return {
                "ok": True,
                "skipped": True,
                "committed": False,
                "pushed": False,
                "offline": False,
                "reason": "no_commits_to_push",
            }

        rc_push, _, err_push = _run_git(["push", "-u", "origin", f"HEAD:refs/heads/{branch}"], cwd=sync_dir)
        if rc_push != 0:
            # Retry once after pull --rebase when remote advanced (non-fast-forward).
            rc_pull, _, err_pull = _run_git(
                [*_GIT_IDENTITY_ARGS, "pull", "--rebase", "--autostash", "origin", branch],
                cwd=sync_dir,
            )
            if rc_pull == 0:
                rc_push2, _, err_push2 = _run_git(["push", "-u", "origin", f"HEAD:refs/heads/{branch}"], cwd=sync_dir)
                if rc_push2 == 0:
                    _touch_last_pull(base)
                    return {
                        "ok": True,
                        "skipped": False,
                        "committed": committed,
                        "pushed": True,
                        "offline": False,
                        "rebased": True,
                        "writer_id": wid,
                    }
                err_push = err_push2
            else:
                _run_git(["rebase", "--abort"], cwd=sync_dir)
                err_push = err_pull or err_push

            return {
                "ok": False,
                "skipped": False,
                "committed": committed,
                "pushed": False,
                "offline": True,
                "writer_id": wid,
                "error": err_push.strip(),
            }

        _touch_last_pull(base)
        return {
            "ok": True,
            "skipped": False,
            "committed": committed,
            "pushed": True,
            "offline": False,
            "rebased": False,
            "writer_id": wid,
        }
    finally:
        _release_git_lock(lock_fh)


def sync_status(
    kb_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Report current sharded episodic Git sync state without mutating remote."""
    base = Path(kb_dir).expanduser().resolve()
    cfg = load_sync_config(base, env=env)
    sync_dir = _sync_dir(base)
    initialized = (sync_dir / ".git").exists()
    active = bool(cfg.get("enabled", True)) and initialized
    wid = resolve_writer_id(base, explicit=cfg.get("writer_id"), env=env) if initialized else cfg.get("writer_id")

    shards: list[str] = []
    ep_dir = sync_dir / "episodic"
    if ep_dir.is_dir():
        shards = sorted(p.name for p in ep_dir.glob("*.jsonl") if p.is_file())

    unpushed_commits = 0
    dirty_files: list[str] = []
    if initialized:
        rc_d, out_d, _ = _run_git(["status", "--porcelain"], cwd=sync_dir)
        if rc_d == 0 and out_d.strip():
            dirty_files = [line.strip() for line in out_d.splitlines() if line.strip()]
        if _has_head(sync_dir):
            rc_u, out_u, _ = _run_git(["rev-list", "--count", "@{u}..HEAD"], cwd=sync_dir)
            if rc_u == 0 and out_u.strip().isdigit():
                unpushed_commits = int(out_u.strip())
            else:
                # No upstream tracking ref yet: count local commits if remote branch missing
                rc_c, out_c, _ = _run_git(["rev-list", "--count", "HEAD"], cwd=sync_dir)
                if rc_c == 0 and out_c.strip().isdigit():
                    unpushed_commits = int(out_c.strip())

    last_pull_at: str | None = None
    lp = _last_pull_path(base)
    if lp.is_file():
        last_pull_at = lp.read_text(encoding="utf-8").strip() or None

    return {
        "enabled": bool(cfg.get("enabled", True)),
        "initialized": initialized,
        "active": active,
        "remote_url": cfg.get("remote_url") or "",
        "branch": cfg.get("branch") or _DEFAULT_BRANCH,
        "pull_ttl_seconds": int(cfg.get("pull_ttl_seconds", _DEFAULT_PULL_TTL_SECONDS)),
        "auto_push": bool(cfg.get("auto_push", True)),
        "writer_id": wid,
        "active_write_path": str(active_episodic_write_path(base, env=env)),
        "shards": shards,
        "dirty_files": dirty_files,
        "unpushed_commits": unpushed_commits,
        "last_pull_at": last_pull_at,
    }
