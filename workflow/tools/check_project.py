#!/usr/bin/env python3
"""Audits a consumer repo's workflow/project.yaml, AGENTS.md, and policy alignment."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config, parse_yaml
from workflow.tools.validate_handoff import ISO8601_UTC_RE, normalize_repo_path

VALID_PROJECT_TYPES = frozenset({"game", "library", "android"})
VALID_MATURITY_TIERS = frozenset({"T0", "T1", "T2", "T3"})
VALID_GIT_HOSTS = frozenset({"gitlab", "github"})
VALID_MR_MODES = frozenset({"gitlab_push_options", "gh_cli", "manual"})
VALID_BUDGET_POSTURES = frozenset({"zero_cost_first", "indie_lean", "commercial_custom"})
VALID_PLAYTEST_TIERS = frozenset({"local", "budget", "balanced", "frontier"})
PLAYTEST_TOP_KEYS = frozenset({"enabled", "aspect1_deterministic", "aspect2_qualitative", "fsm_hooks"})
PLAYTEST_A1_KEYS = frozenset(
    {"enabled", "command", "report_path", "seed_count", "timeout_seconds", "hard_fail_thresholds"}
)
PLAYTEST_A1_THRESHOLD_KEYS = frozenset(
    {
        "max_invariant_violations",
        "max_rollback_desyncs",
        "max_crashes",
        "max_softlocks",
        "min_bot_completion_rate",
    }
)
PLAYTEST_A2_KEYS = frozenset(
    {
        "enabled",
        "pitch_path",
        "persona_panel",
        "persona_overrides_path",
        "scenarios",
        "digest_token_budget",
        "model_tier",
        "local_endpoint",
        "local_model",
        "use_context_cache",
        "use_batch_api",
        "spend_ceiling_per_run_usd",
        "spend_ceiling_monthly_usd",
        "live_probe_max_calls",
        "output_dir",
    }
)
PLAYTEST_PANEL_KEYS = frozenset({"target_niche", "adjacent_skeptics"})
PLAYTEST_SCENARIO_KEYS = frozenset({"id", "name", "description", "report_path", "keyframe_dir"})
PLAYTEST_FSM_HOOK_KEYS = frozenset(
    {
        "aspect1_in_verifying",
        "aspect1_blocks_reviewing",
        "aspect2_milestone_only",
        "aspect2_blocks_engineering_loop",
        "aspect2_trigger_gates",
    }
)
ASSET_PROFILE_KEYS = frozenset(
    {
        "manifest_path",
        "art_bible_path",
        "universe_canon_ref",
        "engine",
        "preferred_formats",
        "style_pillars",
        "allowed_licenses",
        "disallowed_licenses",
        "budget_posture",
        "custom_asset_classes",
    }
)
VALID_VECTOR_BACKENDS = frozenset({"none", "sqlite_blob", "sqlite_vec", "lancedb"})
VALID_MODALITIES = frozenset({"text", "image", "audio"})
KNOWLEDGE_MEMORY_KEYS = frozenset(
    {"enabled", "vector_backend", "modalities", "index_interfaces", "interface_roots", "episodic_ttl_days"}
)
VALID_CROSS_PROJECT_READ = frozenset({"none", "universe", "portfolio"})
VALID_DOC_TYPES = frozenset(
    {
        "*",
        "strategic_doc",
        "design_doc",
        "epic",
        "spec",
        "adr",
        "art_bible",
        "qa_doc",
        "ci_doc",
        "user_doc",
        "workflow_doc",
        "game_asset",
        "game_asset_profile",
        "interface_contract",
        "episodic_note",
    }
)
VALID_KB_LEVELS = frozenset({"*", "L0", "L1", "L2", "L3", "asset", "interface", "episodic"})
KNOWLEDGE_READ_KEYS = frozenset(
    {"cross_project_read", "allowed_doc_types", "allowed_kb_levels", "include_episodic", "max_fetch_tokens"}
)

VALID_MILESTONE_TIERS = frozenset({"M0", "M1", "M2", "M3", "M4"})
VALID_ASSET_MEDIA = frozenset(
    {
        "2d_sprite",
        "2d_illustration",
        "gui_hud",
        "3d_model",
        "animation",
        "vfx",
        "sfx",
        "music",
        "ambient",
        "voice",
        "cutscene",
        "font_shader_misc",
    }
)
VALID_ASSET_STATUSES = frozenset(
    {"missing", "tier0_placeholder", "candidate_found", "in_production", "ready", "deferred"}
)
VALID_ACQUISITION_LANES = frozenset(
    {
        "tier0_procedural",
        "local_open_weight",
        "cloud_ai_api",
        "hybrid_3d_cleanup",
        "ready_made_store",
        "human_outsource",
    }
)
VALID_FEASIBILITIES = frozenset({"high", "medium", "low", "not_recommended"})
VALID_CONSISTENCY_RISKS = frozenset({"low", "medium", "high"})
VALID_FIT_VERDICTS = frozenset({"direct_fit", "needs_adaptation", "prototype_only", "rejected"})
VALID_PERMANENCE_SCOPES = frozenset({"none", "game", "universe"})
ASSET_ID_RE = re.compile(r"^[a-z0-9-]+:[a-z0-9_]+:[a-z0-9-]+$")
SHA256_HEX_RE = re.compile(r"^[a-f0-9]{64}$")

VALID_ROTOSCOPE_MODES = frozenset(
    {
        "reference_only",
        "video_to_mocap",
        "traced_2d",
        "propagated_2d",
        "generative_video",
        "engine_render",
        "fully_automated_2d",
    }
)
VALID_CAPTURE_SOURCE_TYPES = frozenset(
    {"self_filmed", "third_party_filmed", "licensed_stock", "engine_render"}
)
VALID_CONSENT_STATUSES = frozenset({"not_required", "pending", "cleared", "withdrawn"})
VALID_SERVICE_TIERS = frozenset({"local", "paid"})
VALID_SERVICE_QUALIFICATIONS = frozenset({"qualified", "untested", "rejected"})
VALID_HUMAN_REVIEW_POLICIES = frozenset({"required", "sampled", "waived"})
VALID_REVIEW_GATE_VALUES = frozenset({"pending", "pass", "fail"})
VALID_REVIEW_GATE_VALUES_WITH_WAIVED = frozenset({"pending", "pass", "fail", "waived"})

ROTOSCOPE_TOP_KEYS = frozenset(
    {"mode", "captures", "likeness", "style_lock", "tools", "generative_ai_used", "review"}
)
ROTOSCOPE_TOP_REQUIRED = ROTOSCOPE_TOP_KEYS
CAPTURE_KEYS = frozenset({"capture_id", "source_type", "sha256", "private_storage_ref", "fps"})
CAPTURE_REQUIRED = CAPTURE_KEYS
TOOL_KEYS = frozenset({"name", "version", "license", "weights_sha256", "service"})
TOOL_REQUIRED = frozenset({"name", "version", "license", "service"})
SERVICE_KEYS = frozenset({"tier", "qualification"})
SERVICE_REQUIRED = SERVICE_KEYS
LIKENESS_KEYS = frozenset(
    {
        "consent_status",
        "consent_ref",
        "subject_is_minor",
        "guardian_consent_ref",
        "recognizable",
        "cloud_processing_allowed",
        "opt_ins",
    }
)
LIKENESS_REQUIRED = frozenset(
    {"consent_status", "recognizable", "cloud_processing_allowed", "opt_ins"}
)
OPT_IN_KEYS = frozenset(
    {"commercial_game", "trailers", "cross_project_reuse", "cloud_processing", "model_training"}
)
OPT_IN_REQUIRED = OPT_IN_KEYS
STYLE_LOCK_KEYS = frozenset({"art_bible_path", "art_bible_commit", "palette_ref", "target_fps"})
STYLE_LOCK_REQUIRED = STYLE_LOCK_KEYS
REVIEW_KEYS = frozenset(
    {
        "human_review_policy",
        "waiver_ref",
        "human_keyframe_pass",
        "final_human_pass",
        "temporal_consistency",
        "silhouette_readability",
        "anti_ai_look",
    }
)
REVIEW_REQUIRED = frozenset({"human_review_policy"})

MANIFEST_TOP_KEYS = frozenset(
    {"schema_version", "project_id", "project_name", "universe", "updated_at", "target_milestone", "assets"}
)
MANIFEST_TOP_REQUIRED = frozenset(
    {"schema_version", "project_id", "project_name", "updated_at", "target_milestone", "assets"}
)
ASSET_ENTRY_KEYS = frozenset(
    {
        "id",
        "name",
        "asset_class",
        "medium",
        "milestone_tier",
        "status",
        "quantity",
        "summary",
        "characteristics",
        "style",
        "tier0_fallback",
        "generation_options",
        "ready_made_candidates",
        "selected_lane",
        "repo_paths",
        "provenance",
        "tags",
        "feature_refs",
        "rotoscope",
    }
)
ASSET_ENTRY_REQUIRED = frozenset(
    {"id", "name", "asset_class", "medium", "milestone_tier", "status", "summary", "tier0_fallback"}
)
CHARACTERISTICS_KEYS = frozenset(
    {"format", "dimensions_or_budget", "engine_notes", "loop_or_rig", "accessibility_notes"}
)
STYLE_KEYS = frozenset({"palette_mood", "style_tags", "reference_paths", "permanence_scope", "permanence_ref"})
GEN_OPTION_KEYS = frozenset(
    {"lane", "feasibility", "estimated_cost_usd", "estimated_effort", "consistency_risk", "notes"}
)
GEN_OPTION_REQUIRED = frozenset(
    {"lane", "feasibility", "estimated_cost_usd", "estimated_effort", "consistency_risk"}
)
CANDIDATE_KEYS = frozenset({"title", "source", "url", "license", "price_usd", "fit_verdict", "adaptation_notes"})
CANDIDATE_REQUIRED = frozenset({"title", "source", "license", "fit_verdict"})
PROVENANCE_KEYS = frozenset({"source", "license", "attribution_required", "credit_text", "cleared_at"})
PROVENANCE_REQUIRED = frozenset({"source", "license", "attribution_required"})


def _is_non_empty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _in_enum(val: Any, allowed: frozenset[str]) -> bool:
    return isinstance(val, str) and val in allowed


def _validate_knowledge_memory(km: Any) -> list[str]:
    """Validate raw knowledge_memory configuration block."""
    if not isinstance(km, dict):
        return ["knowledge_memory must be a mapping"]
    errors: list[str] = []
    for k in km:
        if k not in KNOWLEDGE_MEMORY_KEYS:
            errors.append(f"unknown key in knowledge_memory: {k}")
    for bool_key in ("enabled", "index_interfaces"):
        if bool_key in km and not isinstance(km[bool_key], bool):
            errors.append(f"knowledge_memory.{bool_key} must be a boolean")
    if "vector_backend" in km and not _in_enum(km["vector_backend"], VALID_VECTOR_BACKENDS):
        errors.append(f"knowledge_memory.vector_backend must be one of {sorted(VALID_VECTOR_BACKENDS)}")
    if "modalities" in km:
        mods = km["modalities"]
        if not isinstance(mods, list) or len(mods) == 0 or any(not _in_enum(m, VALID_MODALITIES) for m in mods):
            errors.append(f"knowledge_memory.modalities must be a non-empty list of {sorted(VALID_MODALITIES)}")
    if "interface_roots" in km:
        roots = km["interface_roots"]
        if not isinstance(roots, list):
            errors.append("knowledge_memory.interface_roots must be a list of repo-relative paths")
        else:
            for idx, root in enumerate(roots):
                _, path_err = normalize_repo_path(root)
                if path_err:
                    errors.append(f"knowledge_memory.interface_roots[{idx}]: {path_err}")
    if "episodic_ttl_days" in km:
        ttl = km["episodic_ttl_days"]
        if isinstance(ttl, bool) or not isinstance(ttl, int) or ttl < 1:
            errors.append("knowledge_memory.episodic_ttl_days must be an integer >= 1")
    return errors


def _validate_access_overrides(ao: Any) -> list[str]:
    """Validate access_overrides.<role>.knowledge_read configuration blocks."""
    if not isinstance(ao, dict):
        return ["access_overrides must be a mapping"]
    errors: list[str] = []
    for role_name, ov in ao.items():
        if not isinstance(ov, dict):
            errors.append(f"access_overrides.{role_name} must be a mapping")
            continue
        if "knowledge_read" not in ov:
            continue
        kr = ov["knowledge_read"]
        ctx = f"access_overrides.{role_name}.knowledge_read"
        if not isinstance(kr, dict):
            errors.append(f"{ctx} must be a mapping")
            continue
        for k in kr:
            if k not in KNOWLEDGE_READ_KEYS:
                errors.append(f"unknown key in {ctx}: {k}")
        if "cross_project_read" in kr and not _in_enum(kr["cross_project_read"], VALID_CROSS_PROJECT_READ):
            errors.append(f"{ctx}.cross_project_read must be one of {sorted(VALID_CROSS_PROJECT_READ)}")
        if "allowed_doc_types" in kr:
            dts = kr["allowed_doc_types"]
            if not isinstance(dts, list) or any(not _in_enum(dt, VALID_DOC_TYPES) for dt in dts):
                errors.append(f"{ctx}.allowed_doc_types must be a list of {sorted(VALID_DOC_TYPES)}")
        if "allowed_kb_levels" in kr:
            lvls = kr["allowed_kb_levels"]
            if not isinstance(lvls, list) or any(not _in_enum(lv, VALID_KB_LEVELS) for lv in lvls):
                errors.append(f"{ctx}.allowed_kb_levels must be a list of {sorted(VALID_KB_LEVELS)}")
        if "include_episodic" in kr and not isinstance(kr["include_episodic"], bool):
            errors.append(f"{ctx}.include_episodic must be a boolean")
        if "max_fetch_tokens" in kr:
            mft = kr["max_fetch_tokens"]
            if isinstance(mft, bool) or not isinstance(mft, int) or mft < 1:
                errors.append(f"{ctx}.max_fetch_tokens must be an integer >= 1")
    return errors


def validate_project_config_dict(raw: dict[str, Any]) -> list[str]:
    """Validate raw parsed workflow/project.yaml dictionary against V2 schema rules."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        return ["project config root must be a mapping"]
    if raw.get("schema_version") != 2:
        errors.append("schema_version must be 2")
    for req in ("project_id", "project_name", "project_type"):
        if not isinstance(raw.get(req), str) or not str(raw.get(req)).strip():
            errors.append(f"missing or empty required field: {req}")
    if not _in_enum(raw.get("project_type"), VALID_PROJECT_TYPES):
        errors.append(f"project_type must be one of {sorted(VALID_PROJECT_TYPES)}")
    if "maturity_tier" in raw and not _in_enum(raw["maturity_tier"], VALID_MATURITY_TIERS):
        errors.append(f"maturity_tier must be one of {sorted(VALID_MATURITY_TIERS)}")
    if "git" in raw and isinstance(raw["git"], dict):
        if "host" in raw["git"] and not _in_enum(raw["git"]["host"], VALID_GIT_HOSTS):
            errors.append(f"git.host must be one of {sorted(VALID_GIT_HOSTS)}")
        if "mr_mode" in raw["git"] and not _in_enum(raw["git"]["mr_mode"], VALID_MR_MODES):
            errors.append(f"git.mr_mode must be one of {sorted(VALID_MR_MODES)}")
    if "preference_memory" in raw and isinstance(raw["preference_memory"], dict):
        thresh = raw["preference_memory"].get("auto_resolve_confidence_threshold")
        if thresh is not None and (not isinstance(thresh, (int, float)) or not (0.0 <= float(thresh) <= 1.0)):
            errors.append("preference_memory.auto_resolve_confidence_threshold must be between 0.0 and 1.0")
    if "flags" in raw:
        if not isinstance(raw["flags"], dict):
            errors.append("flags must be a mapping")
        else:
            bool_flags = {
                "GIT_ENABLED",
                "GIT_REQUIRE_FEATURE_BRANCH",
                "GIT_MR_ON_PUSH",
                "GIT_CHAIN_BRANCH_ALLOWED",
                "AUTO_ESCALATE_MODEL_TIER",
                "STRICT_HANDOFF_VALIDATION",
                "STRICT_ACCESS_CAN_WRITE",
            }
            int_flags = {"MAX_DEBUG_RETRIES", "MAX_REVIEW_RETRIES"}
            for k, v in raw["flags"].items():
                if k in bool_flags and not isinstance(v, bool):
                    errors.append(f"flags.{k} must be a boolean, got {type(v).__name__}")
                elif k in int_flags and (isinstance(v, bool) or not isinstance(v, int) or v < 0):
                    errors.append(f"flags.{k} must be an integer >= 0")
                elif k == "GIT_TARGET_BRANCH" and (not isinstance(v, str) or not v.strip()):
                    errors.append("flags.GIT_TARGET_BRANCH must be a non-empty string")
                elif k not in bool_flags and k not in int_flags and k != "GIT_TARGET_BRANCH":
                    errors.append(f"unknown flag in flags: {k}")
    if "asset_profile" in raw:
        ap = raw["asset_profile"]
        if not isinstance(ap, dict):
            errors.append("asset_profile must be a mapping")
        else:
            for k in ap:
                if k not in ASSET_PROFILE_KEYS:
                    if k == "target_milestone":
                        errors.append(
                            "asset_profile.target_milestone is forbidden (target_milestone belongs in asset-manifest.yaml)"
                        )
                    else:
                        errors.append(f"unknown key in asset_profile: {k}")
            if "manifest_path" in ap:
                _, path_err = normalize_repo_path(ap["manifest_path"])
                if path_err:
                    errors.append(f"asset_profile.manifest_path: {path_err}")
            if "art_bible_path" in ap and ap["art_bible_path"] is not None:
                _, path_err = normalize_repo_path(ap["art_bible_path"])
                if path_err:
                    errors.append(f"asset_profile.art_bible_path: {path_err}")
            for opt_str_key in ("universe_canon_ref", "engine"):
                if opt_str_key in ap and ap[opt_str_key] is not None:
                    if not isinstance(ap[opt_str_key], str) or not ap[opt_str_key].strip():
                        errors.append(f"asset_profile.{opt_str_key} must be a non-empty string or null")
            if "budget_posture" in ap and not _in_enum(ap["budget_posture"], VALID_BUDGET_POSTURES):
                errors.append(f"asset_profile.budget_posture must be one of {sorted(VALID_BUDGET_POSTURES)}")
            if "preferred_formats" in ap:
                pf = ap["preferred_formats"]
                if not isinstance(pf, dict):
                    errors.append("asset_profile.preferred_formats must be a mapping")
                else:
                    for fk, fv in pf.items():
                        if not isinstance(fk, str) or not fk.strip() or not isinstance(fv, str) or not fv.strip():
                            errors.append(f"asset_profile.preferred_formats.{fk} must be a non-empty string")
            for list_key in ("style_pillars", "allowed_licenses", "disallowed_licenses", "custom_asset_classes"):
                if list_key in ap:
                    lv = ap[list_key]
                    if not isinstance(lv, list) or any(not isinstance(item, str) or not item.strip() for item in lv):
                        errors.append(f"asset_profile.{list_key} must be a list of non-empty strings")
    if "knowledge_memory" in raw:
        errors.extend(_validate_knowledge_memory(raw["knowledge_memory"]))
    if "access_overrides" in raw:
        errors.extend(_validate_access_overrides(raw["access_overrides"]))
    if "playtest" in raw:
        _validate_playtest_block(raw["playtest"], errors)
    return errors


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _validate_playtest_block(pt: Any, errors: list[str]) -> None:
    if not isinstance(pt, dict):
        errors.append("playtest must be a mapping")
        return
    for k in pt:
        if k not in PLAYTEST_TOP_KEYS:
            errors.append(f"unknown key in playtest: {k}")
    if "enabled" in pt and not isinstance(pt["enabled"], bool):
        errors.append("playtest.enabled must be a boolean")

    if "aspect1_deterministic" in pt:
        a1 = pt["aspect1_deterministic"]
        if not isinstance(a1, dict):
            errors.append("playtest.aspect1_deterministic must be a mapping")
        else:
            for k in a1:
                if k not in PLAYTEST_A1_KEYS:
                    errors.append(f"unknown key in playtest.aspect1_deterministic: {k}")
            if "enabled" in a1 and not isinstance(a1["enabled"], bool):
                errors.append("playtest.aspect1_deterministic.enabled must be a boolean")
            if "command" in a1 and not isinstance(a1["command"], str):
                errors.append("playtest.aspect1_deterministic.command must be a string")
            if "report_path" in a1:
                _, path_err = normalize_repo_path(a1["report_path"])
                if path_err:
                    errors.append(f"playtest.aspect1_deterministic.report_path: {path_err}")
            if "seed_count" in a1 and (not _is_int(a1["seed_count"]) or a1["seed_count"] < 1):
                errors.append("playtest.aspect1_deterministic.seed_count must be an integer >= 1")
            if "timeout_seconds" in a1 and (not _is_int(a1["timeout_seconds"]) or a1["timeout_seconds"] < 1):
                errors.append("playtest.aspect1_deterministic.timeout_seconds must be an integer >= 1")
            if "hard_fail_thresholds" in a1:
                ht = a1["hard_fail_thresholds"]
                if not isinstance(ht, dict):
                    errors.append("playtest.aspect1_deterministic.hard_fail_thresholds must be a mapping")
                else:
                    for hk in ht:
                        if hk not in PLAYTEST_A1_THRESHOLD_KEYS:
                            errors.append(f"unknown key in playtest.aspect1_deterministic.hard_fail_thresholds: {hk}")
                    for ik in ("max_invariant_violations", "max_rollback_desyncs", "max_crashes", "max_softlocks"):
                        if ik in ht and (not _is_int(ht[ik]) or ht[ik] < 0):
                            errors.append(f"playtest.aspect1_deterministic.hard_fail_thresholds.{ik} must be integer >= 0")
                    if "min_bot_completion_rate" in ht:
                        rate = ht["min_bot_completion_rate"]
                        if not _is_num(rate) or not (0.0 <= float(rate) <= 1.0):
                            errors.append(
                                "playtest.aspect1_deterministic.hard_fail_thresholds.min_bot_completion_rate must be between 0.0 and 1.0"
                            )

    if "aspect2_qualitative" in pt:
        a2 = pt["aspect2_qualitative"]
        if not isinstance(a2, dict):
            errors.append("playtest.aspect2_qualitative must be a mapping")
        else:
            for k in a2:
                if k not in PLAYTEST_A2_KEYS:
                    errors.append(f"unknown key in playtest.aspect2_qualitative: {k}")
            for bk in ("enabled", "use_context_cache", "use_batch_api"):
                if bk in a2 and not isinstance(a2[bk], bool):
                    errors.append(f"playtest.aspect2_qualitative.{bk} must be a boolean")
            for pk in ("pitch_path", "persona_overrides_path"):
                if pk in a2 and a2[pk] is not None:
                    _, path_err = normalize_repo_path(a2[pk])
                    if path_err:
                        errors.append(f"playtest.aspect2_qualitative.{pk}: {path_err}")
            if "output_dir" in a2:
                _, path_err = normalize_repo_path(a2["output_dir"])
                if path_err:
                    errors.append(f"playtest.aspect2_qualitative.output_dir: {path_err}")
            if "digest_token_budget" in a2:
                dtb = a2["digest_token_budget"]
                if not _is_int(dtb) or dtb < 256 or dtb > 5000:
                    errors.append("playtest.aspect2_qualitative.digest_token_budget must be an integer between 256 and 5000")
            if "model_tier" in a2 and not _in_enum(a2["model_tier"], VALID_PLAYTEST_TIERS):
                errors.append(f"playtest.aspect2_qualitative.model_tier must be one of {sorted(VALID_PLAYTEST_TIERS)}")
            if "local_endpoint" in a2 and not _is_non_empty_str(a2["local_endpoint"]):
                errors.append("playtest.aspect2_qualitative.local_endpoint must be a non-empty string")
            if "local_model" in a2 and a2["local_model"] is not None and not _is_non_empty_str(a2["local_model"]):
                errors.append("playtest.aspect2_qualitative.local_model must be a non-empty string or null")
            for sk in ("spend_ceiling_per_run_usd", "spend_ceiling_monthly_usd"):
                if sk in a2 and (not _is_num(a2[sk]) or float(a2[sk]) < 0.0):
                    errors.append(f"playtest.aspect2_qualitative.{sk} must be a number >= 0")
            if "live_probe_max_calls" in a2:
                lpmc = a2["live_probe_max_calls"]
                if not _is_int(lpmc) or lpmc < 1 or lpmc > 15:
                    errors.append("playtest.aspect2_qualitative.live_probe_max_calls must be an integer between 1 and 15")
            if "persona_panel" in a2:
                pp = a2["persona_panel"]
                if not isinstance(pp, dict):
                    errors.append("playtest.aspect2_qualitative.persona_panel must be a mapping")
                else:
                    for pk in pp:
                        if pk not in PLAYTEST_PANEL_KEYS:
                            errors.append(f"unknown key in playtest.aspect2_qualitative.persona_panel: {pk}")
                    for gk in ("target_niche", "adjacent_skeptics"):
                        if gk in pp:
                            gv = pp[gk]
                            if not isinstance(gv, list) or any(not _is_non_empty_str(x) for x in gv):
                                errors.append(
                                    f"playtest.aspect2_qualitative.persona_panel.{gk} must be a list of non-empty strings"
                                )
            if "scenarios" in a2:
                scs = a2["scenarios"]
                if not isinstance(scs, list):
                    errors.append("playtest.aspect2_qualitative.scenarios must be a list")
                else:
                    for sidx, sc in enumerate(scs):
                        sctx = f"playtest.aspect2_qualitative.scenarios[{sidx}]"
                        if not isinstance(sc, dict):
                            errors.append(f"{sctx} must be a mapping")
                            continue
                        for sk in sc:
                            if sk not in PLAYTEST_SCENARIO_KEYS:
                                errors.append(f"unknown key in {sctx}: {sk}")
                        for sreq in ("id", "name"):
                            if not _is_non_empty_str(sc.get(sreq)):
                                errors.append(f"{sctx}.{sreq} must be a non-empty string")
                        if "description" in sc and not isinstance(sc["description"], str):
                            errors.append(f"{sctx}.description must be a string")
                        for spk in ("report_path", "keyframe_dir"):
                            if spk in sc and sc[spk] is not None:
                                _, path_err = normalize_repo_path(sc[spk])
                                if path_err:
                                    errors.append(f"{sctx}.{spk}: {path_err}")

    if "fsm_hooks" in pt:
        fh = pt["fsm_hooks"]
        if not isinstance(fh, dict):
            errors.append("playtest.fsm_hooks must be a mapping")
        else:
            for k in fh:
                if k not in PLAYTEST_FSM_HOOK_KEYS:
                    errors.append(f"unknown key in playtest.fsm_hooks: {k}")
            for bk in ("aspect1_in_verifying", "aspect1_blocks_reviewing"):
                if bk in fh and not isinstance(fh[bk], bool):
                    errors.append(f"playtest.fsm_hooks.{bk} must be a boolean")
            if "aspect2_milestone_only" in fh and fh["aspect2_milestone_only"] is not True:
                errors.append("playtest.fsm_hooks.aspect2_milestone_only must be true")
            if "aspect2_blocks_engineering_loop" in fh and fh["aspect2_blocks_engineering_loop"] is not False:
                errors.append(
                    "playtest.fsm_hooks.aspect2_blocks_engineering_loop must be false (Aspect 2 must never block engineering loops)"
                )
            if "aspect2_trigger_gates" in fh:
                tg = fh["aspect2_trigger_gates"]
                if not isinstance(tg, list) or any(not _is_non_empty_str(x) for x in tg):
                    errors.append("playtest.fsm_hooks.aspect2_trigger_gates must be a list of non-empty strings")


def _validate_rotoscope_block(block: Any, ctx: str, errors: list[str]) -> None:
    if not isinstance(block, dict):
        errors.append(f"{ctx}.rotoscope must be a mapping")
        return
    for rk in block:
        if rk not in ROTOSCOPE_TOP_KEYS:
            errors.append(f"{ctx}.rotoscope: unknown key: {rk}")
    for rreq in sorted(ROTOSCOPE_TOP_REQUIRED):
        if rreq not in block:
            errors.append(f"{ctx}.rotoscope: missing required field: {rreq}")

    if "mode" in block and not _in_enum(block["mode"], VALID_ROTOSCOPE_MODES):
        errors.append(f"{ctx}.rotoscope.mode must be one of {sorted(VALID_ROTOSCOPE_MODES)}")

    if "generative_ai_used" in block and not isinstance(block["generative_ai_used"], bool):
        errors.append(f"{ctx}.rotoscope.generative_ai_used must be a boolean")

    captures = block.get("captures")
    if "captures" in block:
        if not isinstance(captures, list) or len(captures) < 1:
            errors.append(f"{ctx}.rotoscope.captures must be a non-empty list")
        else:
            for cidx, cap in enumerate(captures):
                cctx = f"{ctx}.rotoscope.captures[{cidx}]"
                if not isinstance(cap, dict):
                    errors.append(f"{cctx} must be a mapping")
                    continue
                for ck in cap:
                    if ck not in CAPTURE_KEYS:
                        errors.append(f"{cctx}: unknown key: {ck}")
                for creq in sorted(CAPTURE_REQUIRED):
                    if creq not in cap:
                        errors.append(f"{cctx}: missing required field: {creq}")
                if "source_type" in cap and not _in_enum(cap["source_type"], VALID_CAPTURE_SOURCE_TYPES):
                    errors.append(f"{cctx}.source_type must be one of {sorted(VALID_CAPTURE_SOURCE_TYPES)}")
                if "capture_id" in cap and not _is_non_empty_str(cap.get("capture_id")):
                    errors.append(f"{cctx}.capture_id must be a non-empty string")
                sha = cap.get("sha256")
                if "sha256" in cap and (not isinstance(sha, str) or not SHA256_HEX_RE.match(sha)):
                    errors.append(f"{cctx}.sha256 must be 64 lowercase hex characters")
                if "private_storage_ref" in cap and not _is_non_empty_str(cap.get("private_storage_ref")):
                    errors.append(f"{cctx}.private_storage_ref must be a non-empty string")
                fps = cap.get("fps")
                if "fps" in cap and (not isinstance(fps, (int, float)) or fps <= 0):
                    errors.append(f"{cctx}.fps must be a number > 0")

    likeness = block.get("likeness")
    if "likeness" in block:
        if not isinstance(likeness, dict):
            errors.append(f"{ctx}.rotoscope.likeness must be a mapping")
        else:
            for lk in likeness:
                if lk not in LIKENESS_KEYS:
                    errors.append(f"{ctx}.rotoscope.likeness: unknown key: {lk}")
            for lreq in sorted(LIKENESS_REQUIRED):
                if lreq not in likeness:
                    errors.append(f"{ctx}.rotoscope.likeness: missing required field: {lreq}")
            if "consent_status" in likeness and not _in_enum(likeness["consent_status"], VALID_CONSENT_STATUSES):
                errors.append(
                    f"{ctx}.rotoscope.likeness.consent_status must be one of {sorted(VALID_CONSENT_STATUSES)}"
                )
            for ref_key in ("consent_ref", "guardian_consent_ref"):
                if ref_key in likeness and likeness[ref_key] is not None and not _is_non_empty_str(likeness[ref_key]):
                    errors.append(f"{ctx}.rotoscope.likeness.{ref_key} must be a non-empty string or null")
            for bool_key in ("recognizable", "cloud_processing_allowed", "subject_is_minor"):
                if bool_key in likeness and not isinstance(likeness[bool_key], bool):
                    errors.append(f"{ctx}.rotoscope.likeness.{bool_key} must be a boolean")
            if likeness.get("subject_is_minor") is True and not _is_non_empty_str(likeness.get("guardian_consent_ref")):
                errors.append(
                    f"{ctx}.rotoscope.likeness.guardian_consent_ref is required when subject_is_minor is true"
                )
            opt_ins = likeness.get("opt_ins")
            if "opt_ins" in likeness:
                if not isinstance(opt_ins, dict):
                    errors.append(f"{ctx}.rotoscope.likeness.opt_ins must be a mapping")
                else:
                    for ok in opt_ins:
                        if ok not in OPT_IN_KEYS:
                            errors.append(f"{ctx}.rotoscope.likeness.opt_ins: unknown key: {ok}")
                    for oreq in sorted(OPT_IN_REQUIRED):
                        if oreq not in opt_ins:
                            errors.append(f"{ctx}.rotoscope.likeness.opt_ins: missing required field: {oreq}")
                    for okey in OPT_IN_KEYS:
                        if okey in opt_ins and not isinstance(opt_ins[okey], bool):
                            errors.append(f"{ctx}.rotoscope.likeness.opt_ins.{okey} must be a boolean")

    style_lock = block.get("style_lock")
    if "style_lock" in block:
        if not isinstance(style_lock, dict):
            errors.append(f"{ctx}.rotoscope.style_lock must be a mapping")
        else:
            for sk in style_lock:
                if sk not in STYLE_LOCK_KEYS:
                    errors.append(f"{ctx}.rotoscope.style_lock: unknown key: {sk}")
            for sreq in sorted(STYLE_LOCK_REQUIRED):
                if sreq not in style_lock:
                    errors.append(f"{ctx}.rotoscope.style_lock: missing required field: {sreq}")
            for path_key in ("art_bible_path", "palette_ref"):
                if path_key in style_lock:
                    _, perr = normalize_repo_path(style_lock[path_key])
                    if perr:
                        errors.append(f"{ctx}.rotoscope.style_lock.{path_key}: {perr}")
            if "art_bible_commit" in style_lock and not _is_non_empty_str(style_lock.get("art_bible_commit")):
                errors.append(f"{ctx}.rotoscope.style_lock.art_bible_commit must be a non-empty string")
            tfps = style_lock.get("target_fps")
            if "target_fps" in style_lock and (not isinstance(tfps, (int, float)) or tfps <= 0):
                errors.append(f"{ctx}.rotoscope.style_lock.target_fps must be a number > 0")

    tools = block.get("tools")
    if "tools" in block:
        if not isinstance(tools, list) or len(tools) < 1:
            errors.append(f"{ctx}.rotoscope.tools must be a non-empty list")
        else:
            paid_tools = False
            for tidx, tool in enumerate(tools):
                tctx = f"{ctx}.rotoscope.tools[{tidx}]"
                if not isinstance(tool, dict):
                    errors.append(f"{tctx} must be a mapping")
                    continue
                for tk in tool:
                    if tk not in TOOL_KEYS:
                        errors.append(f"{tctx}: unknown key: {tk}")
                for treq in sorted(TOOL_REQUIRED):
                    if treq not in tool:
                        errors.append(f"{tctx}: missing required field: {treq}")
                for tstr in ("name", "version", "license"):
                    if tstr in tool and not _is_non_empty_str(tool[tstr]):
                        errors.append(f"{tctx}.{tstr} must be a non-empty string")
                wsha = tool.get("weights_sha256")
                if "weights_sha256" in tool and wsha is not None:
                    if not isinstance(wsha, str) or not SHA256_HEX_RE.match(wsha):
                        errors.append(f"{tctx}.weights_sha256 must be 64 lowercase hex characters or null")
                svc = tool.get("service")
                if "service" in tool:
                    if not isinstance(svc, dict):
                        errors.append(f"{tctx}.service must be a mapping")
                    else:
                        for sk in svc:
                            if sk not in SERVICE_KEYS:
                                errors.append(f"{tctx}.service: unknown key: {sk}")
                        for sreq in sorted(SERVICE_REQUIRED):
                            if sreq not in svc:
                                errors.append(f"{tctx}.service: missing required field: {sreq}")
                        if "tier" in svc and not _in_enum(svc["tier"], VALID_SERVICE_TIERS):
                            errors.append(f"{tctx}.service.tier must be one of {sorted(VALID_SERVICE_TIERS)}")
                        if "qualification" in svc and not _in_enum(svc["qualification"], VALID_SERVICE_QUALIFICATIONS):
                            errors.append(
                                f"{tctx}.service.qualification must be one of {sorted(VALID_SERVICE_QUALIFICATIONS)}"
                            )
                        if svc.get("tier") == "paid":
                            paid_tools = True
            if paid_tools and isinstance(likeness, dict):
                if not likeness.get("cloud_processing_allowed"):
                    errors.append(
                        f"{ctx}.rotoscope: paid service tools require likeness.cloud_processing_allowed true"
                    )
                opt = likeness.get("opt_ins") if isinstance(likeness.get("opt_ins"), dict) else {}
                if opt and not opt.get("cloud_processing"):
                    errors.append(
                        f"{ctx}.rotoscope: paid service tools require likeness.opt_ins.cloud_processing true"
                    )

    review = block.get("review")
    if "review" in block:
        if not isinstance(review, dict):
            errors.append(f"{ctx}.rotoscope.review must be a mapping")
        else:
            for rvk in review:
                if rvk not in REVIEW_KEYS:
                    errors.append(f"{ctx}.rotoscope.review: unknown key: {rvk}")
            for rvreq in sorted(REVIEW_REQUIRED):
                if rvreq not in review:
                    errors.append(f"{ctx}.rotoscope.review: missing required field: {rvreq}")
            if "human_review_policy" in review and not _in_enum(
                review["human_review_policy"], VALID_HUMAN_REVIEW_POLICIES
            ):
                errors.append(
                    f"{ctx}.rotoscope.review.human_review_policy must be one of {sorted(VALID_HUMAN_REVIEW_POLICIES)}"
                )
            if "waiver_ref" in review and review["waiver_ref"] is not None and not _is_non_empty_str(review["waiver_ref"]):
                errors.append(f"{ctx}.rotoscope.review.waiver_ref must be a non-empty string or null")
            if review.get("human_review_policy") == "waived" and not _is_non_empty_str(review.get("waiver_ref")):
                errors.append(f"{ctx}.rotoscope.review.waiver_ref is required when human_review_policy is 'waived'")
            for gate_key in ("temporal_consistency", "silhouette_readability", "anti_ai_look"):
                if gate_key in review and not _in_enum(review[gate_key], VALID_REVIEW_GATE_VALUES):
                    errors.append(
                        f"{ctx}.rotoscope.review.{gate_key} must be one of {sorted(VALID_REVIEW_GATE_VALUES)}"
                    )
            for human_gate in ("human_keyframe_pass", "final_human_pass"):
                if human_gate in review and not _in_enum(review[human_gate], VALID_REVIEW_GATE_VALUES_WITH_WAIVED):
                    errors.append(
                        f"{ctx}.rotoscope.review.{human_gate} must be one of {sorted(VALID_REVIEW_GATE_VALUES_WITH_WAIVED)}"
                    )


def _rotoscope_ready_errors(ctx: str, rotoscope: dict[str, Any]) -> list[str]:
    """Blocking readiness checks for rotoscope-backed assets (status ready)."""
    out: list[str] = []
    likeness = rotoscope.get("likeness")
    if not isinstance(likeness, dict):
        out.append(f"{ctx}: rotoscope asset status 'ready' requires rotoscope.likeness")
        return out
    cstatus = likeness.get("consent_status")
    if cstatus in ("pending", "withdrawn"):
        out.append(f"{ctx}: rotoscope asset status 'ready' requires cleared consent (got {cstatus!r})")
    if cstatus == "cleared" and not _is_non_empty_str(likeness.get("consent_ref")):
        out.append(f"{ctx}: rotoscope asset status 'ready' requires consent_ref when consent_status is 'cleared'")
    if cstatus not in ("not_required", "cleared"):
        out.append(f"{ctx}: rotoscope asset status 'ready' requires consent_status 'cleared' or 'not_required'")

    if likeness.get("subject_is_minor") is True and not _is_non_empty_str(likeness.get("guardian_consent_ref")):
        out.append(f"{ctx}: rotoscope asset status 'ready' requires guardian_consent_ref for minor subjects")

    if not isinstance(rotoscope.get("style_lock"), dict):
        out.append(f"{ctx}: rotoscope asset status 'ready' requires rotoscope.style_lock")

    review = rotoscope.get("review")
    if not isinstance(review, dict):
        out.append(f"{ctx}: rotoscope asset status 'ready' requires rotoscope.review")
        return out

    policy = review.get("human_review_policy", "required")
    auto_gates = ("temporal_consistency", "silhouette_readability", "anti_ai_look")
    for gate in auto_gates:
        if review.get(gate) != "pass":
            out.append(f"{ctx}: rotoscope asset status 'ready' requires review.{gate} 'pass'")

    if policy == "waived":
        if not _is_non_empty_str(review.get("waiver_ref")):
            out.append(f"{ctx}: rotoscope asset status 'ready' with waived human review requires waiver_ref")
    elif policy == "required":
        for hg in ("human_keyframe_pass", "final_human_pass"):
            if review.get(hg) != "pass":
                out.append(f"{ctx}: rotoscope asset status 'ready' requires review.{hg} 'pass' when human_review_policy is 'required'")
    elif policy == "sampled":
        if review.get("human_keyframe_pass") not in ("pass", "waived") or review.get("final_human_pass") not in (
            "pass",
            "waived",
        ):
            out.append(
                f"{ctx}: rotoscope asset status 'ready' with sampled policy requires human passes 'pass' or 'waived'"
            )

    return out


def validate_asset_manifest_dict(
    raw: Any,
    *,
    expected_project_id: str | None = None,
    expected_universe: str | None = None,
) -> tuple[list[str], list[str]]:
    """Validate parsed docs/art/asset-manifest.yaml dict; return (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(raw, dict):
        return ["asset manifest root must be a mapping"], warnings

    for k in raw:
        if k not in MANIFEST_TOP_KEYS:
            errors.append(f"asset manifest: unknown top-level key: {k}")
    for req in sorted(MANIFEST_TOP_REQUIRED):
        if req not in raw:
            errors.append(f"asset manifest: missing required top-level field: {req}")

    if "schema_version" in raw and (isinstance(raw["schema_version"], bool) or raw["schema_version"] != 1):
        errors.append("asset manifest: schema_version must be 1")

    proj_id = raw.get("project_id")
    if "project_id" in raw and not _is_non_empty_str(proj_id):
        errors.append("asset manifest: project_id must be a non-empty string")
    elif expected_project_id and _is_non_empty_str(proj_id) and proj_id != expected_project_id:
        errors.append(
            f"asset manifest: project_id {proj_id!r} does not match project.yaml project_id {expected_project_id!r}"
        )

    if "project_name" in raw and not _is_non_empty_str(raw.get("project_name")):
        errors.append("asset manifest: project_name must be a non-empty string")

    if "universe" in raw and raw["universe"] is not None and not _is_non_empty_str(raw["universe"]):
        errors.append("asset manifest: universe must be a non-empty string or null")
    elif expected_universe and raw.get("universe") is not None and raw.get("universe") != expected_universe:
        warnings.append(
            f"asset manifest: universe {raw.get('universe')!r} differs from asset_profile.universe_canon_ref {expected_universe!r}"
        )

    if "updated_at" in raw:
        upd = raw["updated_at"]
        if not isinstance(upd, str) or not ISO8601_UTC_RE.match(upd):
            errors.append("asset manifest: updated_at must be an ISO-8601 UTC timestamp")

    if "target_milestone" in raw and not _in_enum(raw["target_milestone"], VALID_MILESTONE_TIERS):
        errors.append(f"asset manifest: target_milestone must be one of {sorted(VALID_MILESTONE_TIERS)}")

    assets = raw.get("assets")
    if "assets" in raw and not isinstance(assets, list):
        errors.append("asset manifest: assets must be a list")
        return errors, warnings

    seen_ids: set[str] = set()
    for idx, entry in enumerate(assets or []):
        ctx = f"asset manifest: assets[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{ctx} must be a mapping")
            continue
        for k in entry:
            if k not in ASSET_ENTRY_KEYS:
                errors.append(f"{ctx}: unknown key: {k}")
        for req in sorted(ASSET_ENTRY_REQUIRED):
            if req not in entry:
                errors.append(f"{ctx}: missing required field: {req}")

        aid = entry.get("id")
        medium = entry.get("medium")
        if "id" in entry:
            if not isinstance(aid, str) or not ASSET_ID_RE.match(aid):
                errors.append(f"{ctx}.id must match '<project_id>:<medium>:<slug>', got {aid!r}")
            else:
                if aid in seen_ids:
                    errors.append(f"{ctx}.id duplicate asset id: {aid!r}")
                seen_ids.add(aid)
                parts = aid.split(":")
                if _is_non_empty_str(proj_id) and parts[0] != proj_id:
                    errors.append(f"{ctx}.id {aid!r} prefix {parts[0]!r} does not match project_id {proj_id!r}")
                if isinstance(medium, str) and medium in VALID_ASSET_MEDIA and parts[1] != medium:
                    errors.append(f"{ctx}.id {aid!r} medium segment {parts[1]!r} does not match medium {medium!r}")

        for req_str in ("name", "asset_class", "summary", "tier0_fallback"):
            if req_str in entry and not _is_non_empty_str(entry[req_str]):
                errors.append(f"{ctx}.{req_str} must be a non-empty string")

        if "medium" in entry and not _in_enum(medium, VALID_ASSET_MEDIA):
            errors.append(f"{ctx}.medium must be one of {sorted(VALID_ASSET_MEDIA)}")
        if "milestone_tier" in entry and not _in_enum(entry["milestone_tier"], VALID_MILESTONE_TIERS):
            errors.append(f"{ctx}.milestone_tier must be one of {sorted(VALID_MILESTONE_TIERS)}")
        if "status" in entry and not _in_enum(entry["status"], VALID_ASSET_STATUSES):
            errors.append(f"{ctx}.status must be one of {sorted(VALID_ASSET_STATUSES)}")

        if "quantity" in entry:
            qty = entry["quantity"]
            if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
                errors.append(f"{ctx}.quantity must be an integer >= 1")

        if "characteristics" in entry:
            chars = entry["characteristics"]
            if not isinstance(chars, dict):
                errors.append(f"{ctx}.characteristics must be a mapping")
            else:
                for ck, cv in chars.items():
                    if ck not in CHARACTERISTICS_KEYS:
                        errors.append(f"{ctx}.characteristics: unknown key: {ck}")
                    elif cv is not None and not _is_non_empty_str(cv):
                        errors.append(f"{ctx}.characteristics.{ck} must be a non-empty string or null")

        if "style" in entry:
            st = entry["style"]
            if not isinstance(st, dict):
                errors.append(f"{ctx}.style must be a mapping")
            else:
                for sk in st:
                    if sk not in STYLE_KEYS:
                        errors.append(f"{ctx}.style: unknown key: {sk}")
                if "palette_mood" in st and st["palette_mood"] is not None and not _is_non_empty_str(st["palette_mood"]):
                    errors.append(f"{ctx}.style.palette_mood must be a non-empty string or null")
                if "style_tags" in st:
                    stags = st["style_tags"]
                    if not isinstance(stags, list) or any(not _is_non_empty_str(t) for t in stags):
                        errors.append(f"{ctx}.style.style_tags must be a list of non-empty strings")
                if "reference_paths" in st:
                    rpaths = st["reference_paths"]
                    if not isinstance(rpaths, list):
                        errors.append(f"{ctx}.style.reference_paths must be a list of repo-relative paths")
                    else:
                        for rp in rpaths:
                            _, perr = normalize_repo_path(rp)
                            if perr:
                                errors.append(f"{ctx}.style.reference_paths: {perr}")
                pscope = st.get("permanence_scope", "none")
                if "permanence_scope" in st and not _in_enum(pscope, VALID_PERMANENCE_SCOPES):
                    errors.append(f"{ctx}.style.permanence_scope must be one of {sorted(VALID_PERMANENCE_SCOPES)}")
                pref = st.get("permanence_ref")
                if "permanence_ref" in st and pref is not None and not _is_non_empty_str(pref):
                    errors.append(f"{ctx}.style.permanence_ref must be a non-empty string or null")
                if pscope == "universe" and not _is_non_empty_str(pref):
                    errors.append(f"{ctx}.style.permanence_ref is required when permanence_scope is 'universe'")

        if "generation_options" in entry:
            gopts = entry["generation_options"]
            if not isinstance(gopts, list):
                errors.append(f"{ctx}.generation_options must be a list")
            else:
                for gidx, gopt in enumerate(gopts):
                    gctx = f"{ctx}.generation_options[{gidx}]"
                    if not isinstance(gopt, dict):
                        errors.append(f"{gctx} must be a mapping")
                        continue
                    for gk in gopt:
                        if gk not in GEN_OPTION_KEYS:
                            errors.append(f"{gctx}: unknown key: {gk}")
                    for greq in sorted(GEN_OPTION_REQUIRED):
                        if greq not in gopt:
                            errors.append(f"{gctx}: missing required field: {greq}")
                    if "lane" in gopt and not _in_enum(gopt["lane"], VALID_ACQUISITION_LANES):
                        errors.append(f"{gctx}.lane must be one of {sorted(VALID_ACQUISITION_LANES)}")
                    if "feasibility" in gopt and not _in_enum(gopt["feasibility"], VALID_FEASIBILITIES):
                        errors.append(f"{gctx}.feasibility must be one of {sorted(VALID_FEASIBILITIES)}")
                    if "consistency_risk" in gopt and not _in_enum(gopt["consistency_risk"], VALID_CONSISTENCY_RISKS):
                        errors.append(f"{gctx}.consistency_risk must be one of {sorted(VALID_CONSISTENCY_RISKS)}")
                    for gstr in ("estimated_cost_usd", "estimated_effort"):
                        if gstr in gopt and not _is_non_empty_str(gopt[gstr]):
                            errors.append(f"{gctx}.{gstr} must be a non-empty string")
                    if "notes" in gopt and gopt["notes"] is not None and not isinstance(gopt["notes"], str):
                        errors.append(f"{gctx}.notes must be a string or null")

        if "ready_made_candidates" in entry:
            cands = entry["ready_made_candidates"]
            if not isinstance(cands, list):
                errors.append(f"{ctx}.ready_made_candidates must be a list")
            else:
                for cidx, cand in enumerate(cands):
                    cctx = f"{ctx}.ready_made_candidates[{cidx}]"
                    if not isinstance(cand, dict):
                        errors.append(f"{cctx} must be a mapping")
                        continue
                    for ck in cand:
                        if ck not in CANDIDATE_KEYS:
                            errors.append(f"{cctx}: unknown key: {ck}")
                    for creq in sorted(CANDIDATE_REQUIRED):
                        if creq not in cand:
                            errors.append(f"{cctx}: missing required field: {creq}")
                    for cstr in ("title", "source", "license"):
                        if cstr in cand and not _is_non_empty_str(cand[cstr]):
                            errors.append(f"{cctx}.{cstr} must be a non-empty string")
                    if "fit_verdict" in cand and not _in_enum(cand["fit_verdict"], VALID_FIT_VERDICTS):
                        errors.append(f"{cctx}.fit_verdict must be one of {sorted(VALID_FIT_VERDICTS)}")
                    for opt_str in ("url", "price_usd", "adaptation_notes"):
                        if opt_str in cand and cand[opt_str] is not None and not isinstance(cand[opt_str], str):
                            errors.append(f"{cctx}.{opt_str} must be a string or null")

        if "selected_lane" in entry and entry["selected_lane"] is not None:
            if not _in_enum(entry["selected_lane"], VALID_ACQUISITION_LANES):
                errors.append(f"{ctx}.selected_lane must be one of {sorted(VALID_ACQUISITION_LANES)} or null")

        if "repo_paths" in entry:
            rpaths = entry["repo_paths"]
            if not isinstance(rpaths, list):
                errors.append(f"{ctx}.repo_paths must be a list")
            else:
                for rp in rpaths:
                    _, perr = normalize_repo_path(rp)
                    if perr:
                        errors.append(f"{ctx}.repo_paths: {perr}")

        if "provenance" in entry and entry["provenance"] is not None:
            prov = entry["provenance"]
            if not isinstance(prov, dict):
                errors.append(f"{ctx}.provenance must be a mapping or null")
            else:
                for pk in prov:
                    if pk not in PROVENANCE_KEYS:
                        errors.append(f"{ctx}.provenance: unknown key: {pk}")
                for preq in sorted(PROVENANCE_REQUIRED):
                    if preq not in prov:
                        errors.append(f"{ctx}.provenance: missing required field: {preq}")
                for pstr in ("source", "license"):
                    if pstr in prov and not _is_non_empty_str(prov[pstr]):
                        errors.append(f"{ctx}.provenance.{pstr} must be a non-empty string")
                if "attribution_required" in prov and not isinstance(prov["attribution_required"], bool):
                    errors.append(f"{ctx}.provenance.attribution_required must be a boolean")
                if "credit_text" in prov and prov["credit_text"] is not None and not isinstance(prov["credit_text"], str):
                    errors.append(f"{ctx}.provenance.credit_text must be a string or null")
                if "cleared_at" in prov and prov["cleared_at"] is not None:
                    ca = prov["cleared_at"]
                    if not isinstance(ca, str) or not ISO8601_UTC_RE.match(ca):
                        errors.append(f"{ctx}.provenance.cleared_at must be an ISO-8601 UTC timestamp or null")

        for list_str_key in ("tags", "feature_refs"):
            if list_str_key in entry:
                lv = entry[list_str_key]
                if not isinstance(lv, list) or any(not _is_non_empty_str(x) for x in lv):
                    errors.append(f"{ctx}.{list_str_key} must be a list of non-empty strings")

        if "rotoscope" in entry:
            rs = entry["rotoscope"]
            _validate_rotoscope_block(rs, ctx, errors)

        # Completeness warnings (non-blocking nudges)
        if entry.get("status") == "ready":
            if not entry.get("repo_paths"):
                warnings.append(f"{ctx} ({aid}): status is 'ready' but repo_paths is empty")
            if entry.get("provenance") is None:
                warnings.append(f"{ctx} ({aid}): status is 'ready' but provenance is null")
            if isinstance(entry.get("rotoscope"), dict):
                errors.extend(_rotoscope_ready_errors(ctx, entry["rotoscope"]))

    return errors, warnings


def audit_project(repo_root: Path, workflow_root: Path | None = None) -> dict[str, Any]:
    repo = repo_root.resolve()
    errors: list[str] = []
    warnings: list[str] = []
    raw_project: dict[str, Any] | None = None

    try:
        cfg = load_project_config(repo, workflow_root=workflow_root)
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "project_id": repo.name.lower(),
            "project_type": None,
            "workflow_root": str(workflow_root) if workflow_root else None,
            "knowledge_index_enabled": False,
            "knowledge_memory_enabled": False,
            "module_workflow_enabled": False,
            "errors": [str(exc)],
            "warnings": [],
        }
    proj_path_str = (cfg.get("_meta") or {}).get("project_config_path")
    if not proj_path_str:
        errors.append("No workflow/project.yaml (or workflow/project.json / workflow.yaml) found")
    else:
        raw_path = Path(proj_path_str)
        raw_text = raw_path.read_text(encoding="utf-8")
        raw_parsed = json.loads(raw_text) if raw_path.suffix == ".json" else parse_yaml(raw_text)
        if isinstance(raw_parsed, dict):
            raw_project = raw_parsed
        errors.extend(validate_project_config_dict(raw_parsed))

    agents_md = repo / "AGENTS.md"
    if not agents_md.is_file():
        warnings.append("Root AGENTS.md not found")
    else:
        agents_text = agents_md.read_text(encoding="utf-8", errors="replace")
        if "memory_core" not in agents_text:
            warnings.append("AGENTS.md does not reference memory_core (Personal memory MCP rule)")

    if (repo / "workflow" / "workflow-flags.yaml").is_file():
        warnings.append("Legacy consumer workflow/workflow-flags.yaml still exists; fold into workflow/project.yaml:flags")

    mod_cfg = cfg.get("module_workflow") or {}
    if bool(mod_cfg.get("enabled", False)):
        reg = str(mod_cfg.get("registry_path") or "").strip()
        if reg and not (repo / reg).is_file():
            warnings.append(f"module_workflow.registry_path not found yet: {reg}")

    asset_cfg = cfg.get("asset_profile") or {}
    manifest_rel = asset_cfg.get("manifest_path") or "docs/art/asset-manifest.yaml"
    raw_ap = (raw_project or {}).get("asset_profile")
    has_explicit_manifest_path = isinstance(raw_ap, dict) and "manifest_path" in raw_ap
    norm_manifest_rel, manifest_path_err = normalize_repo_path(manifest_rel) if isinstance(manifest_rel, str) else (None, "invalid path")
    if norm_manifest_rel and not manifest_path_err:
        manifest_file = repo / norm_manifest_rel
        if manifest_file.exists() or manifest_file.is_symlink():
            try:
                resolved_manifest = manifest_file.resolve()
                resolved_manifest.relative_to(repo)
            except ValueError:
                errors.append(
                    f"asset manifest ({norm_manifest_rel}) symlink escapes repository root: {resolved_manifest}"
                )
            else:
                if resolved_manifest.is_file():
                    try:
                        m_text = resolved_manifest.read_text(encoding="utf-8")
                        m_raw = (
                            json.loads(m_text)
                            if resolved_manifest.suffix.lower() == ".json"
                            else parse_yaml(m_text)
                        )
                    except (ValueError, json.JSONDecodeError) as exc:
                        errors.append(f"asset manifest ({norm_manifest_rel}) parse error: {exc}")
                    else:
                        m_errs, m_warns = validate_asset_manifest_dict(
                            m_raw,
                            expected_project_id=cfg.get("project_id"),
                            expected_universe=asset_cfg.get("universe_canon_ref"),
                        )
                        errors.extend(m_errs)
                        warnings.extend(m_warns)
        elif has_explicit_manifest_path:
            warnings.append(f"asset_profile.manifest_path not found yet: {norm_manifest_rel}")

    km_cfg = cfg.get("knowledge_memory") or {}
    km_enabled = bool(km_cfg.get("enabled", True)) if isinstance(km_cfg, dict) else False
    if isinstance(km_cfg, dict):
        if km_cfg.get("vector_backend") == "lancedb":
            warnings.append(
                "knowledge_memory.vector_backend is 'lancedb' (optional plugin not installed in v1; runtime will fall back to SQLite)"
            )
        raw_modalities = km_cfg.get("modalities")
        if isinstance(raw_modalities, list):
            extra_modalities = [m for m in raw_modalities if m != "text"]
            if extra_modalities:
                warnings.append(
                    f"knowledge_memory.modalities includes {extra_modalities} (multimodal embedders are optional future plugins; runtime will index 'text' only)"
                )
        elif raw_modalities is not None:
            if not any("knowledge_memory.modalities" in e for e in errors):
                errors.append(
                    f"knowledge_memory.modalities must be a non-empty list of {sorted(VALID_MODALITIES)}"
                )

    return {
        "ok": len(errors) == 0,
        "project_id": cfg.get("project_id"),
        "project_type": cfg.get("project_type"),
        "workflow_root": (cfg.get("_meta") or {}).get("workflow_root"),
        "knowledge_index_enabled": bool((cfg.get("knowledge_index") or {}).get("enabled", True)),
        "knowledge_memory_enabled": km_enabled,
        "module_workflow_enabled": bool(mod_cfg.get("enabled", False)),
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit a consumer repository's V2 workflow setup.")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    args = parser.parse_args(argv)

    res = audit_project(Path(args.repo_root), workflow_root=args.workflow_root)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
