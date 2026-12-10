"""Role read-scope policy compiler and HMAC-SHA256 signed scope_token enforcement."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from workflow.knowledge.schema import kb_paths

CROSS_PROJECT_ORDER: dict[str, int] = {
    "none": 0,
    "universe": 1,
    "portfolio": 2,
}

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_MODULE_SCOPED_DOC_TYPES: tuple[str, ...] = ("interface_contract", "spec", "episodic_note")
_FEATURE_SCOPED_DOC_TYPES: tuple[str, ...] = ("spec", "episodic_note")
_SCOPE_KEY_BYTES = 32


@dataclass
class ScopeContext:
    """Resolved read-scope constraints for a role and optional signed scope_token."""

    role: str
    project_id: str | None
    universe: str | None
    cross_project_read: str
    allowed_doc_types: list[str]
    allowed_kb_levels: list[str]
    include_episodic: bool
    max_fetch_tokens: int
    module_id: str | None = None
    feature_id: str | None = None
    token_bound: bool = False


def _normalize_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _dedupe_str_list(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in values:
        item = str(raw).strip()
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _get_role_knowledge_read(config: dict[str, Any], role: str) -> dict[str, Any]:
    roles = config.get("roles")
    if not isinstance(roles, dict) or role not in roles:
        raise ValueError(f"Unknown role {role!r} in workflow config")
    role_cfg = roles[role]
    if not isinstance(role_cfg, dict) or not isinstance(role_cfg.get("knowledge_read"), dict):
        raise ValueError(f"Role {role!r} is missing 'knowledge_read' policy")
    kr = role_cfg["knowledge_read"]

    cpr = str(kr.get("cross_project_read", "")).strip()
    if cpr not in CROSS_PROJECT_ORDER:
        raise ValueError(f"Invalid cross_project_read {cpr!r} for role {role!r}")

    raw_doc_types = kr.get("allowed_doc_types")
    raw_kb_levels = kr.get("allowed_kb_levels")
    if not isinstance(raw_doc_types, list) or not isinstance(raw_kb_levels, list):
        raise ValueError(f"Role {role!r} knowledge_read allowlists must be lists")

    raw_max_tokens = kr.get("max_fetch_tokens")
    if isinstance(raw_max_tokens, bool) or not isinstance(raw_max_tokens, int) or raw_max_tokens <= 0:
        raise ValueError(f"Role {role!r} max_fetch_tokens must be a positive integer")

    return {
        "cross_project_read": cpr,
        "allowed_doc_types": _dedupe_str_list([str(x) for x in raw_doc_types]),
        "allowed_kb_levels": _dedupe_str_list([str(x) for x in raw_kb_levels]),
        "include_episodic": bool(kr.get("include_episodic", True)),
        "max_fetch_tokens": int(raw_max_tokens),
    }


def _cap_cross_project(requested: str, maximum: str) -> str:
    if requested not in CROSS_PROJECT_ORDER:
        raise ValueError(f"Invalid cross_project_read: {requested!r}")
    if maximum not in CROSS_PROJECT_ORDER:
        raise ValueError(f"Invalid cross_project_read maximum: {maximum!r}")
    if CROSS_PROJECT_ORDER[requested] <= CROSS_PROJECT_ORDER[maximum]:
        return requested
    return maximum


def _cap_allowlist(requested: list[str] | None, policy_allowed: list[str], *, label: str) -> list[str]:
    if requested is None:
        return list(policy_allowed)
    if not isinstance(requested, list):
        raise ValueError(f"{label} must be a list of strings")
    req_clean = _dedupe_str_list([str(x) for x in requested])
    if "*" in policy_allowed:
        return ["*"] if "*" in req_clean else req_clean
    if req_clean == ["*"]:
        return list(policy_allowed)
    allowed_set = set(policy_allowed)
    return [item for item in req_clean if item in allowed_set]


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(token_part: str) -> bytes:
    if not token_part or not _B64URL_RE.fullmatch(token_part):
        raise ValueError("Invalid base64url segment in scope_token")
    padded = token_part + "=" * ((-len(token_part)) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Malformed base64url segment in scope_token") from exc


def _load_or_create_scope_key(kb_dir: Path) -> bytes:
    key_path = kb_paths(kb_dir)["scope_key_path"]
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.is_file():
        existing = key_path.read_bytes()
        if len(existing) < _SCOPE_KEY_BYTES:
            raise ValueError(f"Corrupt scope key at {key_path}")
        if os.name == "posix":
            os.chmod(key_path, 0o600)
        return existing

    secret = secrets.token_bytes(_SCOPE_KEY_BYTES)
    tmp_path = key_path.with_name(f".scope_key.{os.getpid()}.{secrets.token_hex(6)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        fd = os.open(tmp_path, flags, 0o600)
        try:
            os.write(fd, secret)
            os.fsync(fd)
        finally:
            os.close(fd)
        if os.name == "posix":
            os.chmod(tmp_path, 0o600)
        try:
            os.link(tmp_path, key_path)
        except FileExistsError:
            existing = key_path.read_bytes()
            if len(existing) < _SCOPE_KEY_BYTES:
                raise ValueError(f"Corrupt scope key at {key_path}")
            return existing
        if os.name == "posix":
            os.chmod(key_path, 0o600)
        return secret
    finally:
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass


def _load_scope_key(kb_dir: Path) -> bytes:
    key_path = kb_paths(kb_dir)["scope_key_path"]
    if not key_path.is_file():
        raise ValueError(f"Scope key not found at {key_path}")
    secret = key_path.read_bytes()
    if len(secret) < _SCOPE_KEY_BYTES:
        raise ValueError(f"Invalid scope key at {key_path}")
    return secret


def _infer_universe(config: dict[str, Any], project_id: str | None, universe: str | None) -> str | None:
    explicit = _normalize_optional_str(universe)
    if explicit is not None:
        return explicit
    cfg_project = _normalize_optional_str(config.get("project_id"))
    if project_id is not None and cfg_project is not None and project_id == cfg_project:
        return _normalize_optional_str(
            config.get("universe") or (config.get("asset_profile") or {}).get("universe_canon_ref")
        )
    return None


def mint_scope_token(
    kb_dir: Path,
    *,
    minter_role: str,
    target_role: str,
    project_id: str,
    config: dict[str, Any],
    universe: str | None = None,
    cross_project_read: str | None = None,
    module_id: str | None = None,
    feature_id: str | None = None,
    allowed_doc_types: list[str] | None = None,
    allowed_kb_levels: list[str] | None = None,
    max_fetch_tokens: int | None = None,
    ttl_minutes: int = 120,
) -> dict[str, Any]:
    """Mint an HMAC-SHA256 signed ``scope_token`` (strictly ``coordinator``-only)."""
    if minter_role != "coordinator":
        raise PermissionError(f"Role {minter_role!r} is not permitted to mint scope tokens; 'coordinator' required")

    clean_project_id = _normalize_optional_str(project_id)
    if clean_project_id is None:
        raise ValueError("project_id is required when minting a scope_token")

    if isinstance(ttl_minutes, bool) or not isinstance(ttl_minutes, int) or ttl_minutes <= 0:
        raise ValueError("ttl_minutes must be a positive integer")

    role_kr = _get_role_knowledge_read(config, target_role)

    # When pinned to a project_id, cross_project_read defaults to "none" and never exceeds role policy.
    requested_cpr = "none" if cross_project_read is None else str(cross_project_read).strip()
    effective_cpr = _cap_cross_project(requested_cpr, role_kr["cross_project_read"])

    effective_doc_types = _cap_allowlist(allowed_doc_types, role_kr["allowed_doc_types"], label="allowed_doc_types")
    effective_kb_levels = _cap_allowlist(allowed_kb_levels, role_kr["allowed_kb_levels"], label="allowed_kb_levels")

    if max_fetch_tokens is None:
        effective_max_tokens = role_kr["max_fetch_tokens"]
    else:
        if isinstance(max_fetch_tokens, bool) or not isinstance(max_fetch_tokens, int) or max_fetch_tokens <= 0:
            raise ValueError("max_fetch_tokens must be a positive integer")
        effective_max_tokens = min(int(max_fetch_tokens), role_kr["max_fetch_tokens"])

    effective_include_episodic = bool(role_kr["include_episodic"]) and (
        "*" in effective_doc_types or "episodic_note" in effective_doc_types
    ) and ("*" in effective_kb_levels or "episodic" in effective_kb_levels)

    exp_ts = int(time.time()) + (ttl_minutes * 60)
    claims: dict[str, Any] = {
        "role": target_role,
        "project_id": clean_project_id,
        "universe": _infer_universe(config, clean_project_id, universe),
        "cross_project_read": effective_cpr,
        "module_id": _normalize_optional_str(module_id),
        "feature_id": _normalize_optional_str(feature_id),
        "allowed_doc_types": effective_doc_types,
        "allowed_kb_levels": effective_kb_levels,
        "include_episodic": effective_include_episodic,
        "max_fetch_tokens": effective_max_tokens,
        "exp": exp_ts,
    }

    secret = _load_or_create_scope_key(kb_dir)
    payload_bytes = json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64u_encode(payload_bytes)
    sig_bytes = hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = _b64u_encode(sig_bytes)
    token = f"{payload_b64}.{sig_b64}"

    return {
        "token": token,
        "claims": claims,
        "expires_at": datetime.fromtimestamp(exp_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def verify_scope_token(kb_dir: Path, token: str) -> dict[str, Any]:
    """Verify HMAC-SHA256 signature and expiry of ``token`` and return its claims."""
    if not isinstance(token, str) or token.count(".") != 1:
        raise ValueError("Invalid scope_token format")
    payload_b64, sig_b64 = token.split(".", 1)
    if not payload_b64 or not sig_b64 or not _B64URL_RE.fullmatch(sig_b64):
        raise ValueError("Invalid scope_token format")

    secret = _load_scope_key(kb_dir)
    expected_sig = _b64u_encode(hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise ValueError("Invalid scope_token signature")

    raw_payload = _b64u_decode(payload_b64)
    try:
        claims = json.loads(raw_payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Corrupt scope_token payload") from exc

    if not isinstance(claims, dict):
        raise ValueError("Invalid scope_token claims structure")

    required_keys = (
        "role",
        "project_id",
        "cross_project_read",
        "allowed_doc_types",
        "allowed_kb_levels",
        "max_fetch_tokens",
        "exp",
    )
    for key in required_keys:
        if key not in claims:
            raise ValueError(f"scope_token missing required claim: {key}")

    exp = claims["exp"]
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        raise ValueError("Invalid scope_token exp claim")
    if float(exp) <= time.time():
        raise ValueError("scope_token has expired")

    role = claims["role"]
    project_id = claims["project_id"]
    cpr = claims["cross_project_read"]
    doc_types = claims["allowed_doc_types"]
    kb_levels = claims["allowed_kb_levels"]
    max_tokens = claims["max_fetch_tokens"]

    if not isinstance(role, str) or not role.strip():
        raise ValueError("Invalid scope_token role claim")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("Invalid scope_token project_id claim")
    if cpr not in CROSS_PROJECT_ORDER:
        raise ValueError("Invalid scope_token cross_project_read claim")
    if not isinstance(doc_types, list) or not all(isinstance(x, str) for x in doc_types):
        raise ValueError("Invalid scope_token allowed_doc_types claim")
    if not isinstance(kb_levels, list) or not all(isinstance(x, str) for x in kb_levels):
        raise ValueError("Invalid scope_token allowed_kb_levels claim")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
        raise ValueError("Invalid scope_token max_fetch_tokens claim")
    for opt_key in ("universe", "module_id", "feature_id"):
        if opt_key in claims and claims[opt_key] is not None and not isinstance(claims[opt_key], str):
            raise ValueError(f"Invalid scope_token {opt_key} claim")
    if "include_episodic" in claims and not isinstance(claims["include_episodic"], bool):
        raise ValueError("Invalid scope_token include_episodic claim")

    return claims


def resolve_scope(
    agent_role: str,
    config: dict[str, Any],
    *,
    kb_dir: Path | None = None,
    project_id: str | None = None,
    universe: str | None = None,
    module_id: str | None = None,
    feature_id: str | None = None,
    scope_token: str | None = None,
) -> ScopeContext:
    """Resolve effective ``ScopeContext`` from role policy and optional signed ``scope_token``."""
    req_project_id = _normalize_optional_str(project_id)
    req_universe = _normalize_optional_str(universe)
    req_module_id = _normalize_optional_str(module_id)
    req_feature_id = _normalize_optional_str(feature_id)

    if scope_token is None:
        kr = _get_role_knowledge_read(config, agent_role)
        eff_universe = _infer_universe(config, req_project_id, req_universe)
        if kr["cross_project_read"] == "none" and req_project_id is None:
            raise ValueError(f"Role {agent_role!r} with cross_project_read='none' requires an active project_id")
        return ScopeContext(
            role=agent_role,
            project_id=req_project_id,
            universe=eff_universe,
            cross_project_read=kr["cross_project_read"],
            allowed_doc_types=list(kr["allowed_doc_types"]),
            allowed_kb_levels=list(kr["allowed_kb_levels"]),
            include_episodic=bool(kr["include_episodic"]),
            max_fetch_tokens=int(kr["max_fetch_tokens"]),
            module_id=req_module_id,
            feature_id=req_feature_id,
            token_bound=False,
        )

    if kb_dir is None:
        raise ValueError("kb_dir is required to verify scope_token")

    claims = verify_scope_token(kb_dir, scope_token)
    token_role = str(claims["role"]).strip()
    if agent_role != token_role:
        raise PermissionError(
            f"Caller role {agent_role!r} cannot override scope_token role {token_role!r}"
        )

    kr = _get_role_knowledge_read(config, token_role)

    token_project_id = str(claims["project_id"]).strip()
    if req_project_id is not None and req_project_id != token_project_id:
        raise PermissionError(
            f"Caller project_id {req_project_id!r} cannot widen beyond scope_token project_id {token_project_id!r}"
        )

    token_universe = _normalize_optional_str(claims.get("universe"))
    if token_universe is not None:
        if req_universe is not None and req_universe != token_universe:
            raise PermissionError(
                f"Caller universe {req_universe!r} cannot override scope_token universe {token_universe!r}"
            )
        eff_universe = token_universe
    else:
        eff_universe = _infer_universe(config, token_project_id, req_universe)

    token_module_id = _normalize_optional_str(claims.get("module_id"))
    if token_module_id is not None:
        if req_module_id is not None and req_module_id != token_module_id:
            raise PermissionError(
                f"Caller module_id {req_module_id!r} cannot override scope_token module_id {token_module_id!r}"
            )
        eff_module_id = token_module_id
    else:
        eff_module_id = req_module_id

    token_feature_id = _normalize_optional_str(claims.get("feature_id"))
    if token_feature_id is not None:
        if req_feature_id is not None and req_feature_id != token_feature_id:
            raise PermissionError(
                f"Caller feature_id {req_feature_id!r} cannot override scope_token feature_id {token_feature_id!r}"
            )
        eff_feature_id = token_feature_id
    else:
        eff_feature_id = req_feature_id

    eff_cpr = _cap_cross_project(str(claims["cross_project_read"]), kr["cross_project_read"])
    eff_doc_types = _cap_allowlist(list(claims["allowed_doc_types"]), kr["allowed_doc_types"], label="allowed_doc_types")
    eff_kb_levels = _cap_allowlist(list(claims["allowed_kb_levels"]), kr["allowed_kb_levels"], label="allowed_kb_levels")
    eff_include_episodic = bool(claims.get("include_episodic", True)) and bool(kr["include_episodic"])
    eff_max_tokens = min(int(claims["max_fetch_tokens"]), int(kr["max_fetch_tokens"]))

    return ScopeContext(
        role=token_role,
        project_id=token_project_id,
        universe=eff_universe,
        cross_project_read=eff_cpr,
        allowed_doc_types=eff_doc_types,
        allowed_kb_levels=eff_kb_levels,
        include_episodic=eff_include_episodic,
        max_fetch_tokens=eff_max_tokens,
        module_id=eff_module_id,
        feature_id=eff_feature_id,
        token_bound=True,
    )


def compile_scope_sql(
    scope: ScopeContext,
    *,
    allow_cross_project_episodic: bool = False,
    table_alias: str = "c",
) -> tuple[str, dict[str, Any]]:
    """Compile a ``ScopeContext`` into a parameterized SQLite WHERE fragment and ``:scope_*`` binds."""
    if not _IDENTIFIER_RE.fullmatch(table_alias):
        raise ValueError(f"Invalid SQL table_alias: {table_alias!r}")
    if scope.cross_project_read not in CROSS_PROJECT_ORDER:
        raise ValueError(f"Invalid cross_project_read: {scope.cross_project_read!r}")

    a = table_alias
    clauses: list[str] = []
    params: dict[str, Any] = {}

    # 1. Project / universe / portfolio isolation
    if scope.cross_project_read == "none":
        active_project = _normalize_optional_str(scope.project_id)
        if active_project is None:
            raise ValueError("project_id is required when cross_project_read='none'")
        clauses.append(f"{a}.project_id = :scope_project_id")
        params["scope_project_id"] = active_project
    elif scope.cross_project_read == "universe":
        proj_parts: list[str] = []
        active_project = _normalize_optional_str(scope.project_id)
        active_universe = _normalize_optional_str(scope.universe)
        if active_project is not None:
            proj_parts.append(f"{a}.project_id = :scope_project_id")
            params["scope_project_id"] = active_project
        if active_universe is not None:
            proj_parts.append(f"({a}.universe IS NOT NULL AND {a}.universe = :scope_universe)")
            params["scope_universe"] = active_universe
        proj_parts.append(f"{a}.project_id = :scope_coreengine_id")
        params["scope_coreengine_id"] = "coreengine"
        clauses.append(f"({' OR '.join(proj_parts)})")
    # "portfolio" permits all indexed projects (caller query filters may still narrow).

    # 2. allowed_doc_types
    doc_types = _dedupe_str_list(scope.allowed_doc_types)
    if "*" not in doc_types:
        if not doc_types:
            clauses.append("1 = 0")
        else:
            dt_binds: list[str] = []
            for idx, dt in enumerate(doc_types):
                bind = f"scope_doc_type_{idx}"
                dt_binds.append(f":{bind}")
                params[bind] = dt
            clauses.append(f"{a}.doc_type IN ({', '.join(dt_binds)})")

    # 3. allowed_kb_levels
    kb_levels = _dedupe_str_list(scope.allowed_kb_levels)
    if "*" not in kb_levels:
        if not kb_levels:
            clauses.append("1 = 0")
        else:
            lvl_binds: list[str] = []
            for idx, lvl in enumerate(kb_levels):
                bind = f"scope_kb_level_{idx}"
                lvl_binds.append(f":{bind}")
                params[bind] = lvl
            clauses.append(f"{a}.kb_level IN ({', '.join(lvl_binds)})")

    # 4. Episodic inclusion & cross-project episodic isolation
    if not scope.include_episodic:
        clauses.append(f"({a}.doc_type != :scope_ep_doc_type AND {a}.authority != :scope_ep_authority)")
        params["scope_ep_doc_type"] = "episodic_note"
        params["scope_ep_authority"] = "episodic"
    elif not (scope.cross_project_read == "portfolio" and allow_cross_project_episodic):
        active_project = _normalize_optional_str(scope.project_id)
        params["scope_ep_doc_type"] = "episodic_note"
        params["scope_ep_authority"] = "episodic"
        if active_project is not None:
            params["scope_ep_project_id"] = active_project
            clauses.append(
                f"(({a}.doc_type != :scope_ep_doc_type AND {a}.authority != :scope_ep_authority) "
                f"OR {a}.project_id = :scope_ep_project_id)"
            )
        else:
            clauses.append(f"({a}.doc_type != :scope_ep_doc_type AND {a}.authority != :scope_ep_authority)")

    # 5. Module narrowing (keeps project-wide NULL module rows and unrelated doc_types visible)
    active_module = _normalize_optional_str(scope.module_id)
    if active_module is not None:
        mod_dt_binds: list[str] = []
        for idx, dt in enumerate(_MODULE_SCOPED_DOC_TYPES):
            bind = f"scope_mod_dt_{idx}"
            mod_dt_binds.append(f":{bind}")
            params[bind] = dt
        params["scope_module_id"] = active_module
        clauses.append(
            f"({a}.doc_type NOT IN ({', '.join(mod_dt_binds)}) "
            f"OR {a}.module_id = :scope_module_id OR {a}.module_id IS NULL)"
        )

    # 6. Feature narrowing (keeps project-wide NULL feature rows and non-feature doc_types visible)
    active_feature = _normalize_optional_str(scope.feature_id)
    if active_feature is not None:
        feat_dt_binds: list[str] = []
        for idx, dt in enumerate(_FEATURE_SCOPED_DOC_TYPES):
            bind = f"scope_feat_dt_{idx}"
            feat_dt_binds.append(f":{bind}")
            params[bind] = dt
        params["scope_feature_id"] = active_feature
        clauses.append(
            f"({a}.doc_type NOT IN ({', '.join(feat_dt_binds)}) "
            f"OR {a}.feature_id = :scope_feature_id OR {a}.feature_id IS NULL)"
        )

    where_sql = " AND ".join(clauses) if clauses else "1 = 1"
    return where_sql, params
