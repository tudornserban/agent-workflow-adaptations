"""Shared base persona loader, override merger, and panel resolver (stdlib only)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from workflow.config_loader import discover_workflow_root, parse_yaml

REQUIRED_PERSONA_FIELDS = (
    "primary_motivation",
    "session_time_budget",
    "friction_triggers",
    "ownership_expectations",
    "anti_sycophancy_skepticism",
)


def _validate_persona_dict(persona_id: str, data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError(f"Persona {persona_id!r} must be a mapping")
    out = dict(data)
    out.setdefault("id", persona_id)
    out.setdefault("display_name", persona_id.replace("_", " ").title())
    out.setdefault("preferred_evidence_signals", [])
    for field in REQUIRED_PERSONA_FIELDS:
        val = out.get(field)
        if field == "friction_triggers":
            if not isinstance(val, list) or not val or not all(isinstance(x, str) and x.strip() for x in val):
                raise ValueError(f"Persona {persona_id!r} field 'friction_triggers' must be a non-empty list of strings")
        else:
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"Persona {persona_id!r} field {field!r} must be a non-empty string")
    return out


def load_base_archetypes(workflow_root: Path | None = None) -> dict[str, dict[str, Any]]:
    """Load the 12 shared base archetypes from workflow/playtest/personas/base_archetypes.yaml."""
    wf_root = workflow_root or discover_workflow_root(Path(__file__).resolve().parents[2])
    path = wf_root / "workflow" / "playtest" / "personas" / "base_archetypes.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"Base archetypes file not found: {path}")
    parsed = parse_yaml(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict) or not isinstance(parsed.get("archetypes"), dict):
        raise ValueError(f"Invalid base_archetypes.yaml structure in {path}")
    result: dict[str, dict[str, Any]] = {}
    for pid, pdata in parsed["archetypes"].items():
        result[str(pid)] = _validate_persona_dict(str(pid), pdata)
    return result


def load_personas(repo_root: Path, config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Load base archetypes and merge optional game-specific persona overrides."""
    meta = config.get("_meta") or {}
    wf_root = Path(meta["workflow_root"]) if meta.get("workflow_root") else None
    personas = load_base_archetypes(workflow_root=wf_root)

    a2 = ((config.get("playtest") or {}).get("aspect2_qualitative")) or {}
    ov_rel = a2.get("persona_overrides_path")
    if isinstance(ov_rel, str) and ov_rel.strip():
        ov_path = (repo_root.resolve() / ov_rel).resolve()
        try:
            ov_path.relative_to(repo_root.resolve())
        except ValueError as exc:
            raise ValueError(f"persona_overrides_path escapes repository root: {ov_rel}") from exc
        if not ov_path.is_file():
            raise FileNotFoundError(f"persona_overrides_path not found: {ov_path}")
        raw_ov = parse_yaml(ov_path.read_text(encoding="utf-8"))
        if not isinstance(raw_ov, dict):
            raise ValueError(f"persona_overrides_path must contain a top-level mapping: {ov_path}")
        ov_map = raw_ov.get("personas") if isinstance(raw_ov.get("personas"), dict) else raw_ov.get("archetypes")
        if not isinstance(ov_map, dict):
            raise ValueError(f"persona_overrides_path must define a 'personas' or 'archetypes' mapping: {ov_path}")
        for pid, ov_data in ov_map.items():
            if not isinstance(ov_data, dict):
                raise ValueError(f"Override for persona {pid!r} must be a mapping")
            base = dict(personas.get(str(pid), {}))
            for k, v in ov_data.items():
                if k == "add_friction_triggers" and isinstance(v, list):
                    existing = list(base.get("friction_triggers") or [])
                    base["friction_triggers"] = existing + [x for x in v if x not in existing]
                else:
                    base[k] = v
            personas[str(pid)] = _validate_persona_dict(str(pid), base)
    return personas


def resolve_panel(
    personas: dict[str, dict[str, Any]],
    config: dict[str, Any],
) -> list[tuple[str, dict[str, Any]]]:
    """Resolve ordered (panel_group, persona_dict) pairs from playtest.aspect2_qualitative.persona_panel."""
    a2 = ((config.get("playtest") or {}).get("aspect2_qualitative")) or {}
    panel_cfg = a2.get("persona_panel") or {}
    target_ids = list(panel_cfg.get("target_niche") or [])
    skeptic_ids = list(panel_cfg.get("adjacent_skeptics") or [])
    if not target_ids and not skeptic_ids:
        raise ValueError("playtest.aspect2_qualitative.persona_panel must specify at least one persona")

    resolved: list[tuple[str, dict[str, Any]]] = []
    for group_name, id_list in (("target_niche", target_ids), ("adjacent_skeptics", skeptic_ids)):
        panel_group = "target_niche" if group_name == "target_niche" else "adjacent_skeptic"
        for pid in id_list:
            if pid not in personas:
                raise ValueError(
                    f"Unknown persona {pid!r} in persona_panel.{group_name}; available: {', '.join(sorted(personas))}"
                )
            resolved.append((panel_group, personas[pid]))
    return resolved
