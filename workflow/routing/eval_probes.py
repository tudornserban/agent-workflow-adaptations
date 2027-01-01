"""Active self-verifying probe suite for periodic model evaluation (stdlib only, no exec/eval)."""

from __future__ import annotations

import ast
import json
import os
import re
import shlex
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from workflow.routing.difficulty import VALID_TASK_TYPES
from workflow.routing.registry import (
    load_merged_registry,
    record_channel_updates,
    resolve_model_alias,
    utc_now_str,
)

DEFAULT_PROBES_PATH = Path(__file__).resolve().parent / "probes" / "core_probes.json"
_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_VALID_PROVIDERS = frozenset({"openai", "anthropic", "gemini", "xai", "local"})

ModelInvoker = Callable[[str, str, str, str], str]


def load_probes(
    probes_path: Path | str | None = None,
    *,
    task_types: list[str] | None = None,
) -> dict[str, Any]:
    """Load probe suite JSON and optionally filter by task_types."""
    path = Path(probes_path).expanduser().resolve() if probes_path else DEFAULT_PROBES_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("probes"), list):
        raise ValueError(f"Invalid probe suite format: {path}")
    suite_name = str(data.get("suite") or path.stem)
    wanted: set[str] | None = None
    if task_types:
        wanted = set()
        for t in task_types:
            tt = str(t).strip().lower()
            if tt not in VALID_TASK_TYPES:
                raise ValueError(f"Invalid task_type filter: {t!r}")
            wanted.add(tt)
    selected = []
    for p in data["probes"]:
        if not isinstance(p, dict):
            continue
        if wanted is not None and str(p.get("task_type") or "").lower() not in wanted:
            continue
        selected.append(p)
    return {"suite": suite_name, "path": str(path), "probes": selected}


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    text = _THINK_BLOCK_RE.sub("", str(raw_text or "")).strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = _FENCED_JSON_RE.search(text)
    if match:
        try:
            parsed = json.loads(match.group(1))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return None


def score_probe_response(probe: dict[str, Any], response_text: str) -> dict[str, Any]:
    """Deterministically verify a probe response via JSON, keyword, and AST checks (never exec/eval)."""
    verifier = probe.get("verifier") if isinstance(probe.get("verifier"), dict) else {}
    checks: list[dict[str, Any]] = []

    def _record(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    fmt = str(verifier.get("format") or "json").lower()
    parsed: dict[str, Any] | None = None
    if fmt == "json":
        parsed = _extract_json_object(response_text)
        _record("valid_json_object", parsed is not None, "" if parsed is not None else "could not parse JSON object")
        if parsed is None:
            return {"passed": False, "score": 0.0, "check_pass_rate": 0.0, "checks": checks}
    else:
        _record("non_empty_response", bool(str(response_text or "").strip()))

    if parsed is not None:
        req_keys = verifier.get("required_keys") or []
        for k in req_keys:
            _record(f"required_key:{k}", k in parsed and parsed[k] is not None, "" if k in parsed else f"missing key {k}")

        exact = verifier.get("exact_fields") or {}
        for k, expected in exact.items():
            actual = parsed.get(k)
            if isinstance(expected, str) and isinstance(actual, str):
                ok = actual.strip().lower() == expected.strip().lower()
            else:
                ok = actual == expected and type(actual) is type(expected)
            _record(f"exact_field:{k}", ok, f"expected={expected!r} actual={actual!r}")

        acceptable = verifier.get("acceptable_fields") or {}
        for k, options in acceptable.items():
            actual = parsed.get(k)
            if isinstance(actual, str):
                norm_actual = re.sub(r"\s+", " ", actual.strip().lower())
                norm_opts = [re.sub(r"\s+", " ", str(o).strip().lower()) for o in (options or [])]
                ok = norm_actual in norm_opts
            else:
                ok = actual in (options or [])
            _record(f"acceptable_field:{k}", ok, f"actual={actual!r}")

        min_lists = verifier.get("min_list_lengths") or {}
        for k, min_len in min_lists.items():
            val = parsed.get(k)
            ok = isinstance(val, list) and len(val) >= int(min_len)
            _record(f"min_list_length:{k}", ok, f"min={min_len}")

        ast_field = verifier.get("ast_python_field")
        if isinstance(ast_field, str) and ast_field:
            code_val = parsed.get(ast_field)
            if not isinstance(code_val, str) or not code_val.strip():
                _record(f"ast_parse:{ast_field}", False, "field is not a non-empty string")
            else:
                try:
                    tree = ast.parse(code_val)
                    _record(f"ast_parse:{ast_field}", True)
                    req_funcs = verifier.get("required_functions") or []
                    defined = {
                        node.name
                        for node in ast.walk(tree)
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    }
                    for fn in req_funcs:
                        _record(f"required_function:{fn}", fn in defined, f"found={sorted(defined)}")
                except SyntaxError as exc:
                    _record(f"ast_parse:{ast_field}", False, f"SyntaxError: {exc.msg}")

        haystack_parts: list[str] = []
        for v in parsed.values():
            if isinstance(v, str):
                haystack_parts.append(v)
            elif isinstance(v, list):
                haystack_parts.extend(str(x) for x in v)
            else:
                haystack_parts.append(str(v))
        haystack = "\n".join(haystack_parts).lower()
    else:
        haystack = str(response_text or "").lower()

    for group in verifier.get("keyword_groups") or []:
        if not isinstance(group, list) or not group:
            continue
        ok = any(str(kw).lower() in haystack for kw in group)
        _record(f"keyword_group:{'|'.join(str(x) for x in group)}", ok)

    for bad in verifier.get("forbidden_substrings") or []:
        ok = str(bad).lower() not in haystack
        _record(f"forbidden_substring:{bad}", ok)

    total = len(checks)
    passed_cnt = sum(1 for c in checks if c["ok"])
    passed = passed_cnt == total and total > 0
    check_pass_rate = round(passed_cnt / total, 4) if total else 0.0
    score = 1.0 if passed else 0.0
    return {
        "passed": passed,
        "score": score,
        "check_pass_rate": check_pass_rate,
        "checks": checks,
    }


def _http_post_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: int = 60) -> dict[str, Any]:
    req = urllib.request.Request(
        url=url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError(f"Expected JSON object from {url}")
            return parsed
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Model API HTTP {exc.code} from {url}: {body[:400]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Model API unreachable ({url}): {exc.reason}") from exc


def invoke_model_api(
    provider: str,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    *,
    timeout: int = 60,
) -> str:
    """Invoke a model via stdlib urllib across openai, anthropic, gemini, xai, or local endpoints."""
    prov = str(provider or "").strip().lower()
    if prov == "local":
        url = os.environ.get("ROUTE_LOCAL_ENDPOINT", "http://127.0.0.1:11434/v1/chat/completions").strip()
        headers = {"Content-Type": "application/json"}
        local_key = os.environ.get("ROUTE_LOCAL_API_KEY", "").strip()
        if local_key:
            headers["Authorization"] = f"Bearer {local_key}"
        resp = _http_post_json(
            url,
            headers,
            {
                "model": model_id,
                "temperature": 0.0,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=timeout,
        )
        choices = resp.get("choices") or []
        if choices and isinstance(choices[0], dict):
            return str(((choices[0].get("message") or {}).get("content")) or "")
        return ""

    if prov == "anthropic":
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("Missing ANTHROPIC_API_KEY for anthropic eval probe")
        resp = _http_post_json(
            "https://api.anthropic.com/v1/messages",
            {
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            {
                "model": model_id,
                "max_tokens": 1200,
                "temperature": 0.0,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            timeout=timeout,
        )
        blocks = resp.get("content") or []
        return "\n".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()

    if prov == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get("GOOGLE_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("Missing GEMINI_API_KEY (or GOOGLE_API_KEY) for gemini eval probe")
        base = os.environ.get("GEMINI_API_BASE", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        url = f"{base}/models/{model_id}:generateContent?key={api_key}"
        resp = _http_post_json(
            url,
            {"Content-Type": "application/json"},
            {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
            },
            timeout=timeout,
        )
        cands = resp.get("candidates") or []
        if cands and isinstance(cands[0], dict):
            parts = ((cands[0].get("content") or {}).get("parts")) or []
            return "\n".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
        return ""

    if prov in ("openai", "xai"):
        env_key = "XAI_API_KEY" if prov == "xai" else "OPENAI_API_KEY"
        default_url = "https://api.x.ai/v1/chat/completions" if prov == "xai" else "https://api.openai.com/v1/chat/completions"
        url_env = "XAI_BASE_URL" if prov == "xai" else "OPENAI_BASE_URL"
        api_key = os.environ.get(env_key, "").strip()
        if not api_key:
            raise RuntimeError(f"Missing {env_key} for {prov} eval probe")
        url = os.environ.get(url_env, default_url).strip()
        resp = _http_post_json(
            url,
            {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            {
                "model": model_id,
                "temperature": 0.0,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=timeout,
        )
        choices = resp.get("choices") or []
        if choices and isinstance(choices[0], dict):
            return str(((choices[0].get("message") or {}).get("content")) or "")
        return ""

    raise ValueError(f"Unsupported API provider {provider!r}; expected openai, anthropic, gemini, xai, or local")


def invoke_model_cli(
    runner_cmd: str,
    model_id: str,
    system_prompt: str,
    user_prompt: str,
    *,
    timeout: int = 120,
) -> str:
    """Invoke a headless CLI model runner using shell=False and {model} placeholder substitution."""
    tokens = shlex.split(str(runner_cmd or ""))
    if not tokens:
        raise ValueError("runner_cmd must be a non-empty command template")
    argv = [tok.replace("{model}", model_id) for tok in tokens]
    prompt = f"{system_prompt}\n\n{user_prompt}\n"
    proc = subprocess.run(
        argv,
        input=prompt,
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"CLI runner exited {proc.returncode}: {proc.stderr.strip()[:400]}")
    return proc.stdout.strip()


def run_eval_suite(
    *,
    config: dict[str, Any],
    models: list[str],
    adapter: str = "dry-run",
    probes_path: Path | str | None = None,
    task_types: list[str] | None = None,
    runner_cmd: str | None = None,
    eval_store_path: Path | str | None = None,
    update_registry: bool = False,
    invoker: ModelInvoker | None = None,
    provider_override: str | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    """Run active probe evaluations across target models and persist results."""
    mode = str(adapter or "dry-run").strip().lower()
    if mode not in ("api", "cli", "dry-run"):
        raise ValueError(f"Invalid adapter {adapter!r}; expected api, cli, or dry-run")
    if mode == "cli" and invoker is None and not (runner_cmd and runner_cmd.strip()):
        raise ValueError("runner_cmd is required when adapter='cli'")
    norm_prov_override: str | None = None
    if provider_override is not None and str(provider_override).strip():
        norm_prov_override = str(provider_override).strip().lower()
        if norm_prov_override not in _VALID_PROVIDERS:
            raise ValueError(f"Invalid provider override {provider_override!r}; expected one of {sorted(_VALID_PROVIDERS)}")

    suite = load_probes(probes_path, task_types=task_types)
    probes = suite["probes"]
    reg = load_merged_registry(config, eval_store_path=eval_store_path)

    target_models: list[tuple[str, str]] = []
    seen: set[str] = set()
    for m in models:
        canon, entry = resolve_model_alias(m, reg)
        if not canon or canon.lower() in seen:
            continue
        seen.add(canon.lower())
        if norm_prov_override is not None:
            prov = norm_prov_override
        elif isinstance(entry, dict) and entry.get("provider"):
            prov = str(entry["provider"])
        elif ":" in canon:
            prov = "local"
        else:
            prov = "unknown"
        target_models.append((canon, prov))

    if not target_models:
        raise ValueError("At least one model is required for run_eval_suite")

    if mode == "dry-run" and invoker is None:
        return {
            "ok": True,
            "dry_run": True,
            "suite": suite["suite"],
            "probes_path": suite["path"],
            "models": [{"model_id": mid, "provider": prov} for mid, prov in target_models],
            "probe_count": len(probes),
            "task_types": sorted({str(p.get("task_type")) for p in probes}),
            "planned_calls": len(target_models) * len(probes),
            "written_paths": [],
        }

    now_str = utc_now_str()
    results_by_model: dict[str, dict[str, Any]] = {}
    updates: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    errors: list[dict[str, str]] = []

    for model_id, provider in target_models:
        per_task: dict[str, list[dict[str, Any]]] = {}
        for probe in probes:
            pid = str(probe.get("id") or "probe")
            tt = str(probe.get("task_type") or "coding")
            sys_p = str(probe.get("system_prompt") or "")
            usr_p = str(probe.get("user_prompt") or "")
            try:
                if invoker is not None:
                    raw_resp = invoker(provider, model_id, sys_p, usr_p)
                elif mode == "cli":
                    raw_resp = invoke_model_cli(str(runner_cmd), model_id, sys_p, usr_p, timeout=timeout)
                else:
                    raw_resp = invoke_model_api(provider, model_id, sys_p, usr_p, timeout=timeout)
                scored = score_probe_response(probe, raw_resp)
                per_task.setdefault(tt, []).append({"probe_id": pid, **scored})
            except Exception as exc:
                err_msg = str(exc)
                errors.append({"model_id": model_id, "probe_id": pid, "error": err_msg})
                per_task.setdefault(tt, []).append(
                    {"probe_id": pid, "passed": False, "score": 0.0, "checks": [], "error": err_msg}
                )

        task_summaries: dict[str, Any] = {}
        for tt, items in sorted(per_task.items()):
            total = len(items)
            passed = sum(1 for x in items if x["passed"])
            pass_rate = round(passed / total, 4) if total else 0.0
            avg_check_pass_rate = (
                round(sum(float(x.get("check_pass_rate", x["score"])) for x in items) / total, 4) if total else 0.0
            )
            task_summaries[tt] = {
                "score": pass_rate,
                "check_pass_rate": avg_check_pass_rate,
                "passed": passed,
                "total": total,
                "probes": items,
            }
            updates.setdefault(model_id, {}).setdefault(tt, {})["probe"] = {
                "score": pass_rate,
                "check_pass_rate": avg_check_pass_rate,
                "passed": passed,
                "total": total,
                "suite": suite["suite"],
                "adapter": "custom" if invoker is not None else mode,
                "updated_at": now_str,
            }
        results_by_model[model_id] = {"provider": provider, "tasks": task_summaries}

    written = record_channel_updates(
        updates,
        config,
        eval_store_path=eval_store_path,
        update_registry=update_registry,
    )

    # Auto-trip local_offload circuit breaker on repeated local probe errors or total failure across allowed tasks
    # when no other local model remains qualified for local offload.
    from workflow.routing.local_offload import get_local_offload_policy, record_local_failure
    from workflow.routing.registry import evaluate_model_qualification, get_eval_policy

    lo_policy = get_local_offload_policy(config)
    cb = lo_policy.get("circuit_breaker") or {}
    trip_after = max(1, int(cb.get("consecutive_failures_trip", 2)))
    allowed_types = {str(t).strip().lower() for t in (lo_policy.get("allowed_task_types") or [])}
    eval_policy = get_eval_policy(config)
    min_scores = eval_policy.get("min_composite_score_by_task_type") or {}
    local_offload_tripped = False
    failed_local_evals: list[tuple[str, list[str]]] = []

    for model_id, provider in target_models:
        if provider != "local":
            continue
        model_errs = [e for e in errors if e.get("model_id") == model_id]
        if len(model_errs) >= trip_after:
            res_trip = record_local_failure(
                config,
                model_id=model_id,
                reason=f"{len(model_errs)} probe invocation errors during eval",
                kind="probe_regression",
                eval_store_path=eval_store_path,
            )
            local_offload_tripped = local_offload_tripped or bool(res_trip.get("tripped"))
            continue
        t_map = (results_by_model.get(model_id) or {}).get("tasks") or {}
        eval_allowed = [tt for tt in allowed_types if tt in t_map]
        if eval_allowed and all(
            float(t_map[tt].get("score", 0.0)) < float(min_scores.get(tt, 0.75)) for tt in eval_allowed
        ):
            failed_local_evals.append((model_id, sorted(eval_allowed)))

    if failed_local_evals:
        failed_ids = {mid for mid, _ in failed_local_evals}
        merged_reg = load_merged_registry(config, eval_store_path=eval_store_path)
        other_qualified_local = False
        for mid, entry in (merged_reg.get("models") or {}).items():
            if mid in failed_ids or not isinstance(entry, dict):
                continue
            is_local = str(entry.get("provider") or "").lower() == "local" or (":" in str(mid))
            if not is_local:
                continue
            if any(
                evaluate_model_qualification(entry, tt, eval_policy)["status"] == "qualified"
                for tt in allowed_types
            ):
                other_qualified_local = True
                break
        if not other_qualified_local:
            for model_id, eval_allowed in failed_local_evals:
                res_trip = record_local_failure(
                    config,
                    model_id=model_id,
                    reason=f"failed all evaluated allowed_task_types={eval_allowed}",
                    kind="probe_regression",
                    eval_store_path=eval_store_path,
                )
                local_offload_tripped = local_offload_tripped or bool(res_trip.get("tripped"))

    return {
        "ok": len(errors) == 0,
        "dry_run": False,
        "suite": suite["suite"],
        "adapter": "custom" if invoker is not None else mode,
        "evaluated_at": now_str,
        "models": results_by_model,
        "errors": errors,
        "local_offload_tripped": local_offload_tripped,
        "written_paths": written,
    }
