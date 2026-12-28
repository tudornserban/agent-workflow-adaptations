"""Zero-dependency V2 YAML/JSON config loader, path discovery, and policy merger."""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any, Mapping

_FALSE_ENV_VALUES = frozenset({"false", "0", "no", "off"})

DEFAULT_FLAGS: dict[str, Any] = {
    "GIT_ENABLED": True,
    "GIT_REQUIRE_FEATURE_BRANCH": True,
    "GIT_TARGET_BRANCH": "main",
    "GIT_MR_ON_PUSH": True,
    "GIT_CHAIN_BRANCH_ALLOWED": True,
    "MAX_DEBUG_RETRIES": 3,
    "MAX_REVIEW_RETRIES": 2,
    "AUTO_ESCALATE_MODEL_TIER": True,
    "STRICT_HANDOFF_VALIDATION": True,
    "STRICT_ACCESS_CAN_WRITE": False,
}

DEFAULT_KNOWLEDGE_INDEX_ROOTS: list[dict[str, Any]] = [
    {"path": "docs/strategic", "priority": 1, "tag": "strategic"},
    {"path": "docs/architecture", "priority": 2, "tag": "architecture"},
    {"path": "docs/adr", "priority": 2, "tag": "adr"},
    {"path": "docs/design", "priority": 3, "tag": "design"},
    {"path": "docs/epics", "priority": 3, "tag": "epics"},
    {"path": "docs/specs", "priority": 3, "tag": "specs"},
    {"path": "specs", "priority": 3, "tag": "specs"},
    {"path": "docs/art", "priority": 4, "tag": "art"},
    {"path": "docs/asset-briefs", "priority": 4, "tag": "asset-briefs"},
    {"path": "docs/qa", "priority": 4, "tag": "qa"},
    {"path": "docs/ci", "priority": 4, "tag": "ci"},
    {"path": "docs/user", "priority": 5, "tag": "user"},
    {"path": "docs/agents", "priority": 5, "tag": "agents"},
    {"path": "docs/agentic", "priority": 2, "tag": "agentic"},
    {"path": "workflow", "priority": 5, "tag": "workflow"},
]

DEFAULT_PREFERENCE_MEMORY: dict[str, Any] = {
    "enabled": True,
    "mcp_server": "memory",
    "auto_resolve_confidence_threshold": 0.85,
    "escalate_domains": ["security", "breaking_api", "destructive_git"],
}

DEFAULT_MODULE_WORKFLOW: dict[str, Any] = {
    "enabled": False,
    "single_module_default": True,
    "registry_path": "",
    "manifests_glob": "",
    "interfaces_changelog": "",
    "dependency_checker": "",
}

DEFAULT_ASSET_PROFILE: dict[str, Any] = {
    "manifest_path": "docs/art/asset-manifest.yaml",
    "art_bible_path": None,
    "universe_canon_ref": None,
    "engine": None,
    "preferred_formats": {},
    "style_pillars": [],
    "allowed_licenses": [],
    "disallowed_licenses": [],
    "budget_posture": "indie_lean",
    "custom_asset_classes": [],
}

DEFAULT_KNOWLEDGE_MEMORY: dict[str, Any] = {
    "enabled": None,
    "vector_backend": "sqlite_vec",
    "modalities": ["text"],
    "index_interfaces": True,
    "interface_roots": ["src/interfaces", "core/interfaces", "ffi", "workflow/schemas"],
    "episodic_ttl_days": 30,
}

DEFAULT_PORTFOLIO: dict[str, Any] = {
    "enabled": False,
    "portfolio_repo": None,
    "portfolio_checkout": "external/portfolio",
    "lore_repo": None,
    "lore_checkout": "external/lore",
    "project_slug": None,
}

DEFAULT_LIFECYCLE: dict[str, Any] = {
    "enabled": False,
    "state_path": "workflow/lifecycle/state.json",
    "default_phase": "M0_CONCEPT",
}

DEFAULT_DIRECTOR_PROXY: dict[str, Any] = {
    "enabled": False,
    "local_decision_log": "docs/decisions/decision-log.jsonl",
    "portfolio_decision_log": "docs/decisions/decision-log.jsonl",
    "confidence_thresholds": {
        "low_risk_auto": 0.80,
        "medium_risk_auto": 0.90,
    },
    "escalate_domains": [
        "canon_override",
        "spend_budget",
        "external_publishing",
        "core_loop_pivot",
        "licensing_legal",
    ],
    "medium_risk_veto_digest_path": "workflow/logs/director-veto-digest.jsonl",
}

DEFAULT_FEEDBACK_HUB: dict[str, Any] = {
    "enabled": False,
    "ledger_path": "workflow/feedback/ledger.jsonl",
    "adapters": {
        "ai_playtest": {"enabled": False},
        "playtest_notes_forms": {"enabled": False, "inbox_glob": "workflow/feedback/imports/*.{md,csv}"},
        "itch_io": {"enabled": False, "page_url": None},
        "steam_reviews": {"enabled": False},
        "steam_forums": {"enabled": False},
        "discord": {"enabled": False},
        "social_comment_threads": {"enabled": False},
    },
}

DEFAULT_PLAYTEST: dict[str, Any] = {
    "enabled": False,
    "aspect1_deterministic": {
        "enabled": False,
        "command": "",
        "report_path": "workflow/logs/playtest/aspect1-report.json",
        "seed_count": 100,
        "timeout_seconds": 300,
        "hard_fail_thresholds": {
            "max_invariant_violations": 0,
            "max_rollback_desyncs": 0,
            "max_crashes": 0,
            "max_softlocks": 0,
            "min_bot_completion_rate": 0.95,
        },
    },
    "aspect2_qualitative": {
        "enabled": False,
        "pitch_path": None,
        "persona_panel": {
            "target_niche": ["systems_optimizer", "opening_puzzle_solver", "risk_manager"],
            "adjacent_skeptics": ["colony_storyteller", "character_roleplayer", "presentation_led_visitor"],
        },
        "persona_overrides_path": None,
        "scenarios": [],
        "digest_token_budget": 5000,
        "model_tier": "budget",
        "local_endpoint": "http://127.0.0.1:11434/v1/chat/completions",
        "local_model": None,
        "use_context_cache": True,
        "use_batch_api": False,
        "spend_ceiling_per_run_usd": 0.5,
        "spend_ceiling_monthly_usd": 15.0,
        "live_probe_max_calls": 15,
        "output_dir": "workflow/logs/playtest",
    },
    "fsm_hooks": {
        "aspect1_in_verifying": True,
        "aspect1_blocks_reviewing": True,
        "aspect2_milestone_only": True,
        "aspect2_blocks_engineering_loop": False,
        "aspect2_trigger_gates": ["milestone_playtest", "designer_gate"],
    },
}


def _deep_merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge_dict(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out

def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    escape = False
    for idx, ch in enumerate(line):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_double:
            escape = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx].rstrip()
    if in_single or in_double:
        raise ValueError(f"Unterminated string literal in YAML line: {line!r}")
    return line.rstrip()


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    in_single = False
    in_double = False
    escape = False
    for ch in text:
        if escape:
            buf.append(ch)
            escape = False
            continue
        if ch == "\\" and in_double:
            buf.append(ch)
            escape = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
        elif not in_single and not in_double:
            if ch in "[{":
                depth += 1
                buf.append(ch)
            elif ch in "]}":
                depth -= 1
                if depth < 0:
                    raise ValueError(f"Unbalanced closing bracket in YAML: {text!r}")
                buf.append(ch)
            elif ch == sep and depth == 0:
                parts.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
        else:
            buf.append(ch)
    if depth != 0 or in_single or in_double:
        raise ValueError(f"Unclosed bracket or quote in YAML: {text!r}")
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _split_key_value(content: str, line_no: int) -> tuple[str, str]:
    in_single = False
    in_double = False
    escape = False
    for idx, ch in enumerate(content):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_double:
            escape = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(content) or content[idx + 1].isspace():
                key = _parse_scalar(content[:idx].strip(), line_no)
                if not isinstance(key, str) or not key:
                    raise ValueError(f"Invalid mapping key at line {line_no}: {content!r}")
                val = content[idx + 1 :].strip()
                return key, val
    raise ValueError(f"Expected 'key: value' mapping at line {line_no}: {content!r}")


def _parse_scalar(raw: str, line_no: int) -> Any:
    text = raw.strip()
    if not text:
        return None
    if text.startswith("["):
        if not text.endswith("]"):
            raise ValueError(f"Unclosed inline list at line {line_no}: {raw!r}")
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(item, line_no) for item in _split_top_level(inner, ",")]
    if text.startswith("{"):
        if not text.endswith("}"):
            raise ValueError(f"Unclosed inline mapping at line {line_no}: {raw!r}")
        inner = text[1:-1].strip()
        if not inner:
            return {}
        result: dict[str, Any] = {}
        for pair in _split_top_level(inner, ","):
            k, v = _split_key_value(pair, line_no)
            result[k] = _parse_scalar(v, line_no)
        return result
    if (text.startswith('"') and text.endswith('"')) or (
        text.startswith("'") and text.endswith("'")
    ):
        if len(text) < 2:
            raise ValueError(f"Unterminated quoted string at line {line_no}: {raw!r}")
        if text[0] == '"':
            return json.loads(text)
        return text[1:-1].replace("''", "'")
    lower = text.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if lower in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    return text


def parse_yaml(text: str) -> Any:
    """Parse a clean YAML subset (mappings, sequences, inline collections, scalars) using stdlib only."""
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass

    tokens: list[tuple[int, int, str]] = []
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        if "\t" in raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]:
            raise ValueError(f"Tab indentation is not allowed in YAML at line {line_no}")
        cleaned = _strip_comment(raw_line)
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        tokens.append((line_no, indent, cleaned.strip()))

    if not tokens:
        return {}

    def parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        line_no, indent, content = tokens[idx]
        if indent < min_indent:
            raise ValueError(f"Unexpected indentation at line {line_no}")
        if content.startswith("- ") or content == "-":
            return parse_seq(idx, indent)
        return parse_map(idx, indent)

    def parse_seq(idx: int, seq_indent: int) -> tuple[list[Any], int]:
        items: list[Any] = []
        while idx < len(tokens):
            line_no, indent, content = tokens[idx]
            if indent < seq_indent:
                break
            if indent > seq_indent:
                raise ValueError(f"Unexpected indentation inside list at line {line_no}: {content!r}")
            if not (content.startswith("- ") or content == "-"):
                break
            rest = content[1:].strip()
            idx += 1
            if not rest:
                if idx < len(tokens) and tokens[idx][1] > seq_indent:
                    val, idx = parse_block(idx, tokens[idx][1])
                    items.append(val)
                else:
                    items.append(None)
                continue
            # Check if inline mapping item like "- path: docs/strategic"
            has_inline_kv = False
            try:
                _split_key_value(rest, line_no)
                has_inline_kv = not (rest.startswith("{") or rest.startswith("[") or rest.startswith('"') or rest.startswith("'"))
            except ValueError:
                has_inline_kv = False
            if has_inline_kv:
                k, v = _split_key_value(rest, line_no)
                item_map: dict[str, Any] = {}
                if v:
                    item_map[k] = _parse_scalar(v, line_no)
                elif idx < len(tokens) and tokens[idx][1] > seq_indent:
                    item_map[k], idx = parse_block(idx, tokens[idx][1])
                else:
                    item_map[k] = None
                # Consume any sibling keys indented deeper than seq_indent
                if idx < len(tokens) and tokens[idx][1] > seq_indent:
                    sub_indent = tokens[idx][1]
                    extra, idx = parse_map(idx, sub_indent)
                    item_map.update(extra)
                items.append(item_map)
            else:
                items.append(_parse_scalar(rest, line_no))
        return items, idx

    def parse_map(idx: int, map_indent: int) -> tuple[dict[str, Any], int]:
        mapping: dict[str, Any] = {}
        while idx < len(tokens):
            line_no, indent, content = tokens[idx]
            if indent < map_indent:
                break
            if indent > map_indent:
                raise ValueError(f"Unexpected indentation in mapping at line {line_no}: {content!r}")
            if content.startswith("- ") or content == "-":
                raise ValueError(f"Unexpected list item in mapping at line {line_no}: {content!r}")
            key, val_str = _split_key_value(content, line_no)
            idx += 1
            if val_str:
                mapping[key] = _parse_scalar(val_str, line_no)
            else:
                if idx < len(tokens) and tokens[idx][1] > map_indent:
                    val, idx = parse_block(idx, tokens[idx][1])
                    mapping[key] = val
                elif idx < len(tokens) and tokens[idx][1] == map_indent and (
                    tokens[idx][2].startswith("- ") or tokens[idx][2] == "-"
                ):
                    val, idx = parse_seq(idx, map_indent)
                    mapping[key] = val
                else:
                    mapping[key] = None
        return mapping, idx

    result, next_idx = parse_block(0, tokens[0][1])
    if next_idx != len(tokens):
        bad_line = tokens[next_idx][0]
        raise ValueError(f"Unexpected trailing content at line {bad_line}")
    return result


def _is_valid_workflow_root(candidate: Path) -> bool:
    return candidate.is_dir() and (candidate / "workflow").is_dir() and (candidate / "workflow-flags.yaml").is_file()


def discover_workflow_root(repo_root: Path, explicit: str | Path | None = None) -> Path:
    """Resolve AgentWorkflowAdaptations root using canonical precedence."""
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if _is_valid_workflow_root(p):
            return p
        raise FileNotFoundError(f"Explicit --workflow-root is not a valid AgentWorkflowAdaptations directory: {p}")

    env_val = os.environ.get("AGENT_WORKFLOW_ROOT", "").strip()
    if env_val:
        p = Path(env_val).expanduser().resolve()
        if _is_valid_workflow_root(p):
            return p
        raise FileNotFoundError(f"AGENT_WORKFLOW_ROOT is not a valid AgentWorkflowAdaptations directory: {p}")

    repo = repo_root.resolve()
    candidates = [
        repo / "external" / "AgentWorkflowAdaptations",
        repo / "external" / "agent-workflow-adaptations",
        repo.parent.parent / "AgentWorkflowAdaptations",
        repo.parent / "AgentWorkflowAdaptations",
        repo,  # When running directly inside AgentWorkflowAdaptations itself
        Path(__file__).resolve().parents[1],
    ]
    for cand in candidates:
        resolved = cand.resolve()
        if _is_valid_workflow_root(resolved):
            return resolved
    raise FileNotFoundError(f"Could not locate AgentWorkflowAdaptations from {repo}")


def is_submodule_layout(repo_root: Path, workflow_root: Path) -> bool:
    """Return True if workflow_root resides inside repo_root (e.g. external/AgentWorkflowAdaptations)."""
    repo = repo_root.resolve()
    wf = workflow_root.resolve()
    if repo == wf:
        return False
    try:
        wf.relative_to(repo)
        return True
    except ValueError:
        return False


def _load_yaml_or_json(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
    else:
        data = parse_yaml(text)
    if not isinstance(data, dict):
        raise ValueError(f"Expected top-level mapping in {path}")
    return data


def _find_project_config_file(repo_root: Path) -> Path | None:
    for rel in ("workflow/project.yaml", "workflow/project.json", "workflow.yaml"):
        candidate = repo_root / rel
        if candidate.is_file():
            return candidate
    return None


def _dedupe_str_list(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _apply_access_overrides(
    base_roles: dict[str, dict[str, Any]],
    overrides: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    roles = copy.deepcopy(base_roles)
    for role_name, ov in overrides.items():
        if not isinstance(ov, dict):
            continue
        role_cfg = roles.setdefault(
            role_name,
            {"default_tier": "balanced", "can_read": ["*"], "can_write": [], "forbidden_write": []},
        )
        if "replace_can_write" in ov and ov["replace_can_write"] is not None:
            role_cfg["can_write"] = list(ov["replace_can_write"])
        if "add_can_write" in ov and ov["add_can_write"]:
            role_cfg["can_write"] = _dedupe_str_list(list(role_cfg.get("can_write", [])) + list(ov["add_can_write"]))
        if "replace_forbidden_write" in ov and ov["replace_forbidden_write"] is not None:
            role_cfg["forbidden_write"] = list(ov["replace_forbidden_write"])
        if "add_forbidden_write" in ov and ov["add_forbidden_write"]:
            role_cfg["forbidden_write"] = _dedupe_str_list(
                list(role_cfg.get("forbidden_write", [])) + list(ov["add_forbidden_write"])
            )
        if "replace_can_read" in ov and ov["replace_can_read"] is not None:
            role_cfg["can_read"] = list(ov["replace_can_read"])
        if "add_can_read" in ov and ov["add_can_read"]:
            role_cfg["can_read"] = _dedupe_str_list(list(role_cfg.get("can_read", [])) + list(ov["add_can_read"]))
        if "default_tier" in ov and ov["default_tier"]:
            role_cfg["default_tier"] = str(ov["default_tier"])
        if "knowledge_read" in ov and isinstance(ov["knowledge_read"], dict):
            existing_kr = dict(role_cfg.get("knowledge_read") or {})
            for kr_k, kr_v in ov["knowledge_read"].items():
                existing_kr[kr_k] = copy.deepcopy(kr_v)
            role_cfg["knowledge_read"] = existing_kr
    return roles


def load_project_config(
    repo_root: Path,
    workflow_root: Path | None = None,
) -> dict[str, Any]:
    """Load and merge global flags, access/routing policies, project_type preset, and project.yaml."""
    repo = repo_root.resolve()
    wf_root = discover_workflow_root(repo, explicit=workflow_root)

    global_flags = _load_yaml_or_json(wf_root / "workflow-flags.yaml")
    access_policy = _load_yaml_or_json(wf_root / "workflow" / "policies" / "access-policy.yaml")
    model_routing = _load_yaml_or_json(wf_root / "workflow" / "policies" / "model-routing.yaml")
    pricing_path = wf_root / "workflow" / "policies" / "model-pricing.json"
    model_pricing = json.loads(pricing_path.read_text(encoding="utf-8")) if pricing_path.is_file() else {}
    registry_path = wf_root / "workflow" / "policies" / "model-registry.json"
    model_registry = json.loads(registry_path.read_text(encoding="utf-8")) if registry_path.is_file() else {}

    project_file = _find_project_config_file(repo)
    raw_project: dict[str, Any] = _load_yaml_or_json(project_file) if project_file else {}

    project_type = str(raw_project.get("project_type", "game"))
    presets = access_policy.get("project_type_presets", {})
    preset = copy.deepcopy(presets.get(project_type, presets.get("game", {})))

    # Transitional fallback for legacy consumer workflow/workflow-flags.yaml
    legacy_flags_path = repo / "workflow" / "workflow-flags.yaml"
    legacy_flags: dict[str, Any] = {}
    if legacy_flags_path.is_file():
        legacy_flags = _load_yaml_or_json(legacy_flags_path)

    merged_flags = copy.deepcopy(DEFAULT_FLAGS)
    for k, v in global_flags.items():
        if k in merged_flags:
            merged_flags[k] = v
    project_flags_input: dict[str, Any] = {}
    for k, v in legacy_flags.items():
        if k in merged_flags:
            project_flags_input[k] = v
    for k, v in (raw_project.get("flags") or {}).items():
        project_flags_input[k] = v
    for k, v in project_flags_input.items():
        merged_flags[k] = v

    # Preserve individual GIT_ENABLED layers for strict fail-closed AND evaluation
    def _strict_git_bool(val: Any) -> bool:
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.strip().lower() == "true"
        return False

    global_git_enabled = _strict_git_bool(global_flags.get("GIT_ENABLED", True))
    project_git_enabled = _strict_git_bool(project_flags_input.get("GIT_ENABLED", True))
    merged_flags["GIT_ENABLED"] = global_git_enabled and project_git_enabled

    # Protected write prefixes: always union global + preset + project
    protected_prefixes = _dedupe_str_list(
        list(access_policy.get("global_protected_write_prefixes", [".env", ".env.local"]))
        + list(preset.get("protected_write_prefixes", []))
        + list(raw_project.get("protected_write_prefixes", []))
    )

    review_invariants = list(
        raw_project.get("review_invariants")
        if raw_project.get("review_invariants") is not None
        else preset.get("review_invariants", [])
    )
    creative_gates = list(
        raw_project.get("creative_gates")
        if raw_project.get("creative_gates") is not None
        else preset.get("creative_gates", [])
    )
    high_confirmation_paths = list(
        raw_project.get("high_confirmation_paths")
        if raw_project.get("high_confirmation_paths") is not None
        else preset.get("high_confirmation_paths", [])
    )

    roles = _apply_access_overrides(
        access_policy.get("roles", {}),
        raw_project.get("access_overrides") or {},
    )

    git_cfg = {
        "host": "github",
        "remote": "origin",
        "target_branch": str(merged_flags.get("GIT_TARGET_BRANCH", "main")),
        "mr_mode": "gh_cli",
        "require_feature_branch": bool(merged_flags.get("GIT_REQUIRE_FEATURE_BRANCH", True)),
        "chain_branch_allowed": bool(merged_flags.get("GIT_CHAIN_BRANCH_ALLOWED", True)),
    }
    git_cfg.update(raw_project.get("git") or {})

    kb_cfg = {
        "enabled": True,
        "output_path": "docs/strategic/_index/manifest.json",
        "scan_roots": copy.deepcopy(DEFAULT_KNOWLEDGE_INDEX_ROOTS),
    }
    if isinstance(raw_project.get("knowledge_index"), dict):
        kb_cfg.update(raw_project["knowledge_index"])

    km_cfg = copy.deepcopy(DEFAULT_KNOWLEDGE_MEMORY)
    if isinstance(raw_project.get("knowledge_memory"), dict):
        for k, v in raw_project["knowledge_memory"].items():
            km_cfg[k] = copy.deepcopy(v)
    if km_cfg.get("enabled") is None:
        km_cfg["enabled"] = bool(kb_cfg.get("enabled", True))
    else:
        km_cfg["enabled"] = bool(km_cfg["enabled"])

    mod_cfg = copy.deepcopy(DEFAULT_MODULE_WORKFLOW)
    if isinstance(raw_project.get("module_workflow"), dict):
        mod_cfg.update(raw_project["module_workflow"])

    pref_cfg = copy.deepcopy(DEFAULT_PREFERENCE_MEMORY)
    if isinstance(raw_project.get("preference_memory"), dict):
        pref_cfg.update(raw_project["preference_memory"])

    asset_cfg = copy.deepcopy(DEFAULT_ASSET_PROFILE)
    if isinstance(raw_project.get("asset_profile"), dict):
        raw_ap = raw_project["asset_profile"]
        for k, v in raw_ap.items():
            if k == "preferred_formats" and isinstance(v, dict):
                asset_cfg["preferred_formats"].update(v)
            else:
                asset_cfg[k] = copy.deepcopy(v)

    playtest_cfg = copy.deepcopy(DEFAULT_PLAYTEST)
    if isinstance(raw_project.get("playtest"), dict):
        playtest_cfg = _deep_merge_dict(playtest_cfg, raw_project["playtest"])

    portfolio_cfg = copy.deepcopy(DEFAULT_PORTFOLIO)
    if isinstance(raw_project.get("portfolio"), dict):
        portfolio_cfg = _deep_merge_dict(portfolio_cfg, raw_project["portfolio"])

    lifecycle_cfg = copy.deepcopy(DEFAULT_LIFECYCLE)
    if isinstance(raw_project.get("lifecycle"), dict):
        lifecycle_cfg = _deep_merge_dict(lifecycle_cfg, raw_project["lifecycle"])

    director_proxy_cfg = copy.deepcopy(DEFAULT_DIRECTOR_PROXY)
    if isinstance(raw_project.get("director_proxy"), dict):
        director_proxy_cfg = _deep_merge_dict(director_proxy_cfg, raw_project["director_proxy"])

    feedback_hub_cfg = copy.deepcopy(DEFAULT_FEEDBACK_HUB)
    if isinstance(raw_project.get("feedback_hub"), dict):
        feedback_hub_cfg = _deep_merge_dict(feedback_hub_cfg, raw_project["feedback_hub"])

    return {
        "schema_version": int(raw_project.get("schema_version", 2)),
        "project_id": str(raw_project.get("project_id", repo.name.lower())),
        "project_name": str(raw_project.get("project_name", repo.name)),
        "project_type": project_type,
        "maturity_tier": str(raw_project.get("maturity_tier", "T2")),
        "stack": list(raw_project.get("stack", [])),
        "specs_dir": str(raw_project.get("specs_dir", preset.get("specs_dir", "specs"))),
        "protected_write_prefixes": protected_prefixes,
        "review_invariants": review_invariants,
        "creative_gates": creative_gates,
        "high_confirmation_paths": high_confirmation_paths,
        "verification_commands": dict(raw_project.get("verification_commands") or {}),
        "flags": merged_flags,
        "git": git_cfg,
        "roles": roles,
        "routing": model_routing,
        "pricing": model_pricing,
        "model_registry": model_registry,
        "knowledge_index": kb_cfg,
        "knowledge_memory": km_cfg,
        "module_workflow": mod_cfg,
        "preference_memory": pref_cfg,
        "asset_profile": asset_cfg,
        "playtest": playtest_cfg,
        "portfolio": portfolio_cfg,
        "lifecycle": lifecycle_cfg,
        "director_proxy": director_proxy_cfg,
        "feedback_hub": feedback_hub_cfg,
        "upstream_watches": list(raw_project.get("upstream_watches", [])),
        "_meta": {
            "repo_root": str(repo),
            "workflow_root": str(wf_root),
            "project_config_path": str(project_file) if project_file else None,
            "is_submodule": is_submodule_layout(repo, wf_root),
            "global_git_enabled": global_git_enabled,
            "project_git_enabled": project_git_enabled,
        },
    }


def _resolve_under_repo(repo_root: Path, rel: str) -> Path:
    repo = repo_root.resolve()
    target = (repo / rel).resolve()
    try:
        target.relative_to(repo)
    except ValueError as exc:
        raise ValueError(f"path {rel!r} resolves outside repository root") from exc
    return target


def resolve_portfolio_root(repo_root: Path, config: dict[str, Any]) -> Path:
    """Return portfolio checkout directory; raises if disabled or missing."""
    portfolio = config.get("portfolio") or {}
    if not portfolio.get("enabled", False):
        raise ValueError("portfolio.enabled is false; configure portfolio checkout in workflow/project.yaml")
    checkout = str(portfolio.get("portfolio_checkout") or "external/portfolio")
    path = _resolve_under_repo(repo_root, checkout)
    if not path.is_dir():
        raise FileNotFoundError(f"portfolio checkout not found at {path}")
    return path


def resolve_lore_root(repo_root: Path, config: dict[str, Any]) -> Path | None:
    portfolio = config.get("portfolio") or {}
    checkout = portfolio.get("lore_checkout")
    if not checkout:
        return None
    path = _resolve_under_repo(repo_root, str(checkout))
    if not path.is_dir():
        raise FileNotFoundError(f"lore checkout not found at {path}")
    return path


def resolve_local_decision_log_path(repo_root: Path, config: dict[str, Any]) -> Path:
    dp = config.get("director_proxy") or {}
    rel = str(dp.get("local_decision_log", "docs/decisions/decision-log.jsonl"))
    return _resolve_under_repo(repo_root, rel)


def resolve_portfolio_decision_log_path(repo_root: Path, config: dict[str, Any]) -> Path:
    dp = config.get("director_proxy") or {}
    rel = str(dp.get("portfolio_decision_log", "docs/decisions/decision-log.jsonl"))
    port_root = resolve_portfolio_root(repo_root, config)
    path = (port_root / rel).resolve()
    try:
        path.relative_to(port_root.resolve())
    except ValueError as exc:
        raise ValueError("portfolio_decision_log escapes portfolio checkout root") from exc
    return path


def resolve_effective_git_enabled(
    config: dict[str, Any],
    env: Mapping[str, str] | None = None,
) -> bool:
    """Compute effective GIT_ENABLED = env AND global AND project."""
    environ = os.environ if env is None else env
    raw_env = environ.get("AGENT_WORKFLOW_GIT_ENABLED")
    env_enabled = True
    if raw_env is not None and raw_env.strip():
        env_enabled = raw_env.strip().lower() not in _FALSE_ENV_VALUES

    meta = config.get("_meta") or {}
    global_enabled = bool(meta.get("global_git_enabled", True))
    project_enabled = bool(meta.get("project_git_enabled", True))
    flag_enabled = bool((config.get("flags") or {}).get("GIT_ENABLED", True))
    return env_enabled and global_enabled and project_enabled and flag_enabled
