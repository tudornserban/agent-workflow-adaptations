"""Offline production planner. Only a trusted external worker executes adapters."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import shutil
import statistics
import sys

from workflow.config_loader import load_project_config
from workflow.routing import effective_local_offload_status, load_merged_registry, resolve_model_alias, select_model


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("expected finite nonnegative number")
    return value


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def key(profile):
    return fingerprint([profile[k] for k in ("id", "host", "runtime", "revision", "profile")])


def agent(config, job, inventory):
    """Use a trusted caller's inventory. Do not trigger network discovery in a plan."""
    origin = "local" if job.get("local_only", True) else inventory["origin"]
    pool = inventory["agents"].get(origin, [])
    if not isinstance(pool, list) or not pool:
        return {"ok": False, "reason": "empty agent pool"}
    picked = select_model(config=config, origin=origin, available_models=pool,
                          role=job["role"], objective=job["brief"], task_type="design",
                          excluded_models=inventory.get("excluded", []), allow_local_offload=False)
    if not picked["ok"] or picked.get("qualification_status") != "qualified":
        return {"ok": False, "reason": "no qualified agent"}
    _, info = resolve_model_alias(picked["selected_runtime_name"], load_merged_registry(config))
    local = (info or {}).get("provider") == "local"
    if origin == "local" and not local:
        return {"ok": False, "reason": "agent locality unverified"}
    if local and (not picked["local_offload"]["eligible_task"] or
                  not effective_local_offload_status(config)["effective_enabled"]):
        return {"ok": False, "reason": "local agent policy"}
    return {"ok": True, "model": picked["selected_runtime_name"], "origin": origin}


def qualify(rows):
    """Evaluate ten paired briefs with exactly three attempts and one control each."""
    if len(rows) != 10 or len({r["brief"] for r in rows}) != 10:
        raise ValueError("need ten distinct paired briefs")
    times, controls, passed = [], [], 0
    safe = True
    for row in rows:
        attempts = row["attempts"]
        if len(attempts) != 3 or len({a["seed"] for a in attempts}) != 3:
            raise ValueError("three distinct seeds required")
        accepted = sum(a["accepted"] is True for a in attempts)
        safe &= row["policy_ok"] is True and row["memory_ok"] is True
        passed += accepted
        controls.append(number(row["control_s"]))
        # Include rejects and repairs. A completely failed brief needs the control.
        elapsed = sum(number(a["total_s"]) for a in attempts)
        times.append(elapsed / accepted if accepted else elapsed + controls[-1])
    faster = statistics.median(times) < statistics.median(controls)
    return {"accepted": passed, "median_s": statistics.median(times),
            "control_s": statistics.median(controls),
            "eligible_for_review": bool(safe and passed >= 24 and faster)}


def reasons(job, p, health, cost, seconds):
    issues = []
    if not isinstance(p["formats"], list):
        raise ValueError("formats must be a list")
    if job["class"] != p["class"] or job["format"] not in p["formats"]:
        issues.append("capability")
    if not set(job.get("controls", [])) <= set(p.get("controls", [])):
        issues.append("controls")
    if job.get("local_only", True) and p.get("local") is not True:
        issues.append("privacy")
    if p.get("available") is not True:
        issues.append("offline")
    if p.get("rights_ok") is not True:
        issues.append("rights")
    if p.get("qualified") is not True or p.get("fresh") is not True:
        issues.append("qualification")
    if number(p["memory_mb"]) > number(job["memory_mb"]):
        issues.append("memory")
    if number(p["cost"]) and job.get("paid_approved") is not True:
        issues.append("approval")
    if cost + number(p["cost"]) > number(job["budget"]):
        issues.append("budget")
    if seconds + number(p["seconds"]) > number(job["deadline_s"]):
        issues.append("time")
    if health.get(key(p), 0) >= 2:
        issues.append("breaker")
    return issues


def plan(job, inventory, events=None, config=None):
    """Reconstruct a job from a frozen inventory and ordered worker/reviewer events."""
    if type(job.get("local_only", True)) is not bool:
        raise ValueError("invalid privacy setting")
    profiles = inventory["profiles"]
    if len({p["id"] for p in profiles}) != len(profiles):
        raise ValueError("duplicate adapter ID")
    health = dict(inventory.get("failures", {}))
    result = {"state": "blocked", "attempts": [],
              "cost": 0, "elapsed_s": 0, "failures": health}
    if "role" in job:
        result["agent"] = agent(config, job, inventory)
        if not result["agent"]["ok"]:
            return result
    result["pin"] = fingerprint([job, inventory, result.get("agent")])
    events = list(events or [])
    while True:
        rejected, eligible = {}, []
        for p in profiles:
            why = reasons(job, p, health, result["cost"], result["elapsed_s"])
            if p["id"] in result["attempts"]:
                why.append("already attempted")
            if why:
                rejected[p["id"]] = why
            else:
                eligible.append(p)
        eligible.sort(key=lambda p: (p["cost"], p["seconds"], p["id"]))
        result.update(rejected=rejected, candidates=[p["id"] for p in eligible])
        if not eligible or len(result["attempts"]) >= 2:
            result["state"] = "blocked"
            break
        chosen = eligible[0]
        if not events:
            result.update(state="awaiting_worker", selected=chosen["id"])
            break
        event = events.pop(0)
        if event["pin"] != result["pin"] or event["adapter"] != chosen["id"]:
            raise ValueError("stale pin or unexpected adapter")
        result["attempts"].append(chosen["id"])
        result["cost"] += number(event["cost"])
        result["elapsed_s"] += number(event["seconds"])
        if result["cost"] > job["budget"] or result["elapsed_s"] > job["deadline_s"]:
            result["state"] = "overrun"
            break
        k = key(chosen)
        if event["status"] in ("timeout", "oom", "failed"):
            health[k] = health.get(k, 0) + 1
            continue
        if event["status"] != "produced":
            raise ValueError("invalid worker status")
        sha = event["sha256"]
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError("invalid output digest")
        health[k] = 0
        if not events:
            result.update(state="awaiting_review", sha256=sha)
            break
        review = events.pop(0)
        if review["pin"] != result["pin"] or review["sha256"] != sha:
            raise ValueError("review does not match output")
        if review["status"] == "accepted":
            result.update(state="accepted_preview", sha256=sha)
            break
        if review["status"] != "rejected":
            raise ValueError("invalid review")
    if events:
        raise ValueError("unexpected extra events")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--workflow-root", type=Path)
    parser.add_argument("action", choices=["plan", "qualify", "probe"])
    parser.add_argument("input", nargs="?", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "probe":
            out = {"os": platform.system(), "arch": platform.machine(),
                   "free_disk_mb": shutil.disk_usage(args.repo_root).free // 1048576,
                   "tools": {name: bool(shutil.which(name)) for name in ("blender", "ollama", "ffmpeg")}}
        else:
            if not args.input:
                parser.error("JSON input required")
            data = json.loads(args.input.read_text(encoding="utf-8"))
            if args.action == "qualify":
                out = qualify(data)
            else:
                config = load_project_config(args.repo_root, args.workflow_root) if "role" in data["job"] else None
                out = plan(data["job"], data["inventory"], data.get("events"), config)
        print(json.dumps(out, indent=2, allow_nan=False))
        return 2 if out.get("state") in ("blocked", "overrun") else 0
    except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError) as exc:
        print(f"asset input error: {exc}", file=sys.stderr)
        return 1
