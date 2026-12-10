"""Stdlib-only LLM transport, context-caching, batch export, and spend-ceiling guardrails."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TIER_TO_TELEMETRY_TIER: dict[str, str] = {
    "local": "nano",
    "budget": "fast",
    "balanced": "balanced",
    "frontier": "frontier",
}

DEFAULT_CLOUD_MODELS: dict[str, dict[str, str]] = {
    "anthropic": {
        "budget": "claude-haiku-4-5",
        "balanced": "claude-sonnet-4-5",
        "frontier": "claude-opus-4-5",
    },
    "openai": {
        "budget": "gpt-4.1-mini",
        "balanced": "gpt-4.1",
        "frontier": "o3",
    },
}


class SpendCeilingExceededError(RuntimeError):
    """Raised when per-run or monthly playtest LLM spend ceiling is reached."""


@dataclass
class LLMCallResult:
    content: str
    raw_json: dict[str, Any]
    actual_model: str | None = None
    actual_input_tokens: int | None = None
    actual_output_tokens: int | None = None
    cached_input_tokens: int | None = None
    actual_cost_usd: float | None = None


def _current_month_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def read_monthly_spend(ledger_path: Path, month_prefix: str | None = None) -> float:
    """Sum recorded actual_cost_usd for the target UTC YYYY-MM month."""
    if not ledger_path.is_file():
        return 0.0
    target = month_prefix or _current_month_utc()
    total = 0.0
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict) and str(rec.get("at", "")).startswith(target):
            cost = rec.get("actual_cost_usd")
            if isinstance(cost, (int, float)) and not isinstance(cost, bool):
                total += float(cost)
    return round(total, 6)


def append_spend_record(
    ledger_path: Path,
    run_id: str,
    tier: str,
    model: str | None,
    input_tokens: int | None,
    output_tokens: int | None,
    cached_input_tokens: int | None,
    actual_cost_usd: float | None,
) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run_id": run_id,
        "tier": tier,
    }
    if model is not None:
        record["actual_model"] = model
    if input_tokens is not None:
        record["actual_input_tokens"] = input_tokens
    if output_tokens is not None:
        record["actual_output_tokens"] = output_tokens
    if cached_input_tokens is not None:
        record["cached_input_tokens"] = cached_input_tokens
    if actual_cost_usd is not None:
        record["actual_cost_usd"] = actual_cost_usd
    with ledger_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def check_spend_ceilings(
    tier: str,
    run_spent_usd: float,
    monthly_spent_usd: float,
    per_run_ceiling: float,
    monthly_ceiling: float,
) -> None:
    if tier == "local":
        return
    if run_spent_usd >= per_run_ceiling and per_run_ceiling >= 0:
        raise SpendCeilingExceededError(
            f"Per-run spend ceiling reached: spent ${run_spent_usd:.4f} >= ceiling ${per_run_ceiling:.4f}"
        )
    if monthly_spent_usd >= monthly_ceiling and monthly_ceiling >= 0:
        raise SpendCeilingExceededError(
            f"Monthly spend ceiling reached: spent ${monthly_spent_usd:.4f} >= ceiling ${monthly_ceiling:.4f}"
        )


def resolve_provider(tier: str) -> str:
    if tier == "local":
        return "local"
    explicit = os.environ.get("PLAYTEST_LLM_PROVIDER", "").strip().lower()
    if explicit in ("anthropic", "openai", "local"):
        return explicit
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return "anthropic"
    if os.environ.get("OPENAI_API_KEY", "").strip():
        return "openai"
    raise RuntimeError(
        "No LLM API key found for cloud playtest tier. Set ANTHROPIC_API_KEY or OPENAI_API_KEY, "
        "or run with --tier local / --dry-run."
    )


def build_batch_request_entry(
    custom_id: str,
    provider: str,
    model: str,
    shared_system_prompt: str,
    user_prompt: str,
    use_context_cache: bool = True,
) -> dict[str, Any]:
    if provider == "anthropic":
        system_block: dict[str, Any] = {"type": "text", "text": shared_system_prompt}
        if use_context_cache:
            system_block["cache_control"] = {"type": "ephemeral"}
        return {
            "custom_id": custom_id,
            "params": {
                "model": model,
                "max_tokens": 1400,
                "temperature": 0.2,
                "system": [system_block],
                "messages": [{"role": "user", "content": user_prompt}],
            },
        }
    return {
        "custom_id": custom_id,
        "method": "POST",
        "url": "/v1/chat/completions",
        "body": {
            "model": model,
            "temperature": 0.2,
            "max_tokens": 1400,
            "messages": [
                {"role": "system", "content": shared_system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        },
    }


def write_batch_requests_jsonl(path: Path, entries: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for entry in entries:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return path


def _post_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: int = 60) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError(f"Expected JSON object from LLM endpoint {url}")
            return parsed
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LLM endpoint HTTP {exc.code} from {url}: {err_body[:400]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"LLM endpoint unreachable ({url}): {exc.reason}") from exc


def invoke_llm(
    *,
    tier: str,
    shared_system_prompt: str,
    user_prompt: str,
    local_endpoint: str = "http://127.0.0.1:11434/v1/chat/completions",
    local_model: str | None = None,
    use_context_cache: bool = True,
    pricing: dict[str, Any] | None = None,
) -> LLMCallResult:
    """Execute one LLM completion call via stdlib urllib and extract ONLY measured telemetry."""
    provider = resolve_provider(tier)

    if provider == "local":
        model_name = local_model or os.environ.get("PLAYTEST_LOCAL_MODEL", "llama3.1:8b")
        payload = {
            "model": model_name,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": shared_system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Content-Type": "application/json"}
        local_key = os.environ.get("PLAYTEST_LOCAL_API_KEY", "").strip()
        if local_key:
            headers["Authorization"] = f"Bearer {local_key}"
        resp = _post_json(local_endpoint, headers, payload)
        choices = resp.get("choices") or []
        content = ""
        if choices and isinstance(choices[0], dict):
            content = str(((choices[0].get("message") or {}).get("content")) or "")
        usage = resp.get("usage") if isinstance(resp.get("usage"), dict) else {}
        in_tok = usage.get("prompt_tokens") if isinstance(usage.get("prompt_tokens"), int) else None
        out_tok = usage.get("completion_tokens") if isinstance(usage.get("completion_tokens"), int) else None
        actual_model = resp.get("model") if isinstance(resp.get("model"), str) else None
        return LLMCallResult(
            content=content,
            raw_json=resp,
            actual_model=actual_model,
            actual_input_tokens=in_tok,
            actual_output_tokens=out_tok,
            cached_input_tokens=None,
            actual_cost_usd=0.0 if (in_tok is not None or out_tok is not None) else None,
        )

    if provider == "anthropic":
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        model_name = DEFAULT_CLOUD_MODELS["anthropic"][tier]
        sys_block: dict[str, Any] = {"type": "text", "text": shared_system_prompt}
        if use_context_cache:
            sys_block["cache_control"] = {"type": "ephemeral"}
        payload = {
            "model": model_name,
            "max_tokens": 1400,
            "temperature": 0.2,
            "system": [sys_block],
            "messages": [{"role": "user", "content": user_prompt}],
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        resp = _post_json("https://api.anthropic.com/v1/messages", headers, payload)
        blocks = resp.get("content") or []
        texts = [str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
        usage = resp.get("usage") if isinstance(resp.get("usage"), dict) else {}
        in_tok = usage.get("input_tokens") if isinstance(usage.get("input_tokens"), int) else None
        out_tok = usage.get("output_tokens") if isinstance(usage.get("output_tokens"), int) else None
        cached_tok = usage.get("cache_read_input_tokens") if isinstance(usage.get("cache_read_input_tokens"), int) else None
        actual_model = resp.get("model") if isinstance(resp.get("model"), str) else None
        cost = _compute_measured_cost(tier, in_tok, out_tok, pricing)
        return LLMCallResult(
            content="\n".join(texts).strip(),
            raw_json=resp,
            actual_model=actual_model,
            actual_input_tokens=in_tok,
            actual_output_tokens=out_tok,
            cached_input_tokens=cached_tok,
            actual_cost_usd=cost,
        )

    # OpenAI-compatible cloud endpoint
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1/chat/completions").strip()
    model_name = DEFAULT_CLOUD_MODELS["openai"][tier]
    payload = {
        "model": model_name,
        "temperature": 0.2,
        "max_tokens": 1400,
        "messages": [
            {"role": "system", "content": shared_system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    resp = _post_json(base_url, headers, payload)
    choices = resp.get("choices") or []
    content = ""
    if choices and isinstance(choices[0], dict):
        content = str(((choices[0].get("message") or {}).get("content")) or "")
    usage = resp.get("usage") if isinstance(resp.get("usage"), dict) else {}
    in_tok = usage.get("prompt_tokens") if isinstance(usage.get("prompt_tokens"), int) else None
    out_tok = usage.get("completion_tokens") if isinstance(usage.get("completion_tokens"), int) else None
    details = usage.get("prompt_tokens_details") if isinstance(usage.get("prompt_tokens_details"), dict) else {}
    cached_tok = details.get("cached_tokens") if isinstance(details.get("cached_tokens"), int) else None
    actual_model = resp.get("model") if isinstance(resp.get("model"), str) else None
    cost = _compute_measured_cost(tier, in_tok, out_tok, pricing)
    return LLMCallResult(
        content=content,
        raw_json=resp,
        actual_model=actual_model,
        actual_input_tokens=in_tok,
        actual_output_tokens=out_tok,
        cached_input_tokens=cached_tok,
        actual_cost_usd=cost,
    )


def _compute_measured_cost(
    tier: str,
    in_tok: int | None,
    out_tok: int | None,
    pricing: dict[str, Any] | None,
) -> float | None:
    if in_tok is None and out_tok is None:
        return None
    tel_tier = TIER_TO_TELEMETRY_TIER.get(tier, "balanced")
    tiers = (pricing or {}).get("tiers") or {}
    default_price = ((pricing or {}).get("models") or {}).get("default") or {
        "input_per_1m_usd": 3.0,
        "output_per_1m_usd": 15.0,
    }
    t_price = tiers.get(tel_tier, default_price)
    cost = 0.0
    if isinstance(in_tok, int):
        cost += (in_tok / 1_000_000.0) * float(t_price.get("input_per_1m_usd", 3.0))
    if isinstance(out_tok, int):
        cost += (out_tok / 1_000_000.0) * float(t_price.get("output_per_1m_usd", 15.0))
    return round(cost, 6)
