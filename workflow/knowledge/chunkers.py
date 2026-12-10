"""Structure-aware chunkers for Markdown docs, asset manifests, and code interfaces."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from workflow.config_loader import parse_yaml
from workflow.tools.check_project import VALID_ASSET_MEDIA, validate_asset_manifest_dict
from workflow.tools.validate_handoff import normalize_repo_path

MAX_MARKDOWN_CHUNK_CHARS = 3600
MAX_SUMMARY_CHARS = 200

INTERFACE_EXTENSIONS = frozenset(
    {".h", ".hpp", ".hh", ".hxx", ".json", ".yaml", ".yml", ".idl", ".proto", ".md"}
)

_ASSET_REF_RE = re.compile(
    r"\b[a-z0-9-]+:(?:" + "|".join(sorted(VALID_ASSET_MEDIA)) + r"):[a-z0-9-]+\b"
)
_MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")
_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$")
_EXTERNAL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")

_MEDIUM_MODALITY_MAP: dict[str, str] = {
    "2d_sprite": "image",
    "2d_illustration": "image",
    "gui_hud": "image",
    "3d_model": "model_3d",
    "animation": "model_3d",
    "vfx": "image",
    "sfx": "audio",
    "music": "audio",
    "ambient": "audio",
    "voice": "audio",
    "cutscene": "video",
}

_EXT_MODALITY_MAP: dict[str, str] = {
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".svg": "image",
    ".bmp": "image",
    ".ogg": "audio",
    ".wav": "audio",
    ".mp3": "audio",
    ".flac": "audio",
    ".glb": "model_3d",
    ".gltf": "model_3d",
    ".fbx": "model_3d",
    ".obj": "model_3d",
    ".ogv": "video",
    ".mp4": "video",
    ".webm": "video",
}


@dataclass
class ChunkRecord:
    """Canonical or episodic chunk record matching the SQLite ``chunks`` schema."""

    chunk_id: str
    project_id: str
    project_name: str
    project_type: str
    universe: str | None = None
    authority: str = "canonical"
    doc_type: str = "workflow_doc"
    kb_level: str = "L3"
    rel_path: str | None = None
    heading_path: str | None = None
    parent_chunk_id: str | None = None
    module_id: str | None = None
    feature_id: str | None = None
    title: str = ""
    summary: str = ""
    body: str = ""
    embed_text: str = ""
    est_tokens: int = 1
    content_hash: str = ""
    modality: str = "text"
    media_refs_json: str = "[]"
    metadata_json: str = "{}"
    engine: str | None = None
    medium: str | None = None
    asset_class: str | None = None
    milestone_tier: str | None = None
    asset_status: str | None = None
    permanence_scope: str | None = None
    permanence_ref: str | None = None
    selected_lane: str | None = None
    license: str | None = None
    attribution_required: int | None = None
    has_repo_files: int | None = None
    updated_at: str = ""
    tags: list[tuple[str, str]] = field(default_factory=list)
    edges: list[tuple[str, str]] = field(default_factory=list)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file_mtime_iso(path: Path) -> str:
    try:
        ts = path.stat().st_mtime
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except OSError:
        return _utc_now_iso()


def _resolve_contained_path(repo_root: Path, file_path: Path) -> tuple[Path, str]:
    """Resolve ``file_path`` and verify it stays strictly within ``repo_root``."""
    repo = repo_root.resolve()
    resolved = file_path.resolve()
    try:
        rel = resolved.relative_to(repo)
    except ValueError as exc:
        raise ValueError(f"Path {file_path} escapes repository root {repo}") from exc
    return resolved, rel.as_posix()


def _compute_content_hash(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")
    return slug or "section"


def _truncate(text: str, limit: int) -> str:
    cleaned = " ".join(text.split()).strip()
    if len(cleaned) <= limit:
        return cleaned
    if limit <= 3:
        return cleaned[:limit]
    return cleaned[: limit - 3].rstrip() + "..."


def _dedupe_tuples(items: list[tuple[str, str]]) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _as_str_list(val: Any) -> list[str]:
    if isinstance(val, str):
        stripped = val.strip()
        return [stripped] if stripped else []
    if isinstance(val, list):
        return [str(x).strip() for x in val if isinstance(x, (str, int, float)) and str(x).strip()]
    return []


def _infer_module_id_from_path(rel_posix: str) -> str | None:
    parts = rel_posix.split("/")
    for idx, part in enumerate(parts[:-1]):
        if part == "modules" and idx + 1 < len(parts) - 1:
            return parts[idx + 1]
        if part == "core" and idx + 1 < len(parts) - 1 and parts[idx + 1] != "interfaces":
            return parts[idx + 1]
    return None


def _infer_feature_id_from_path(rel_posix: str, specs_dir: str) -> str | None:
    parts = rel_posix.split("/")
    spec_root = specs_dir.strip("/") or "specs"
    if len(parts) >= 3 and parts[0].lower() in {spec_root.lower(), "specs"}:
        return parts[1]
    if len(parts) >= 4 and parts[0].lower() == "docs" and parts[1].lower() == "specs":
        return parts[2]
    return None


def _classify_markdown_path(rel_posix: str, cfg: dict[str, Any]) -> tuple[str, str]:
    p = rel_posix.lower()
    specs_dir = str(cfg.get("specs_dir") or "specs").strip("/").lower()

    if p == "docs/strategic/index.md":
        return "strategic_doc", "L0"
    if p.startswith("docs/strategic/pillars/"):
        return "strategic_doc", "L1"
    if p.startswith("docs/strategic/topics/") or p.startswith("docs/strategic/"):
        return "strategic_doc", "L2"
    if p.startswith("docs/adr/"):
        return "adr", "L3"
    if p.startswith(f"{specs_dir}/") or p.startswith("specs/") or p.startswith("docs/specs/"):
        return "spec", "L3"
    if p.startswith("docs/design/") or p.startswith("docs/architecture/"):
        return "design_doc", "L3"
    if p.startswith("docs/epics/"):
        return "epic", "L3"
    if p.startswith("docs/art/art-bible") or p.startswith("docs/art/art_bible"):
        return "art_bible", "L2"
    if p.startswith("docs/art/") or p.startswith("docs/asset-briefs/"):
        return "design_doc", "L3"
    if p.startswith("docs/qa/"):
        return "qa_doc", "L3"
    if p.startswith("docs/ci/"):
        return "ci_doc", "L3"
    if p.startswith("docs/user/"):
        return "user_doc", "L2"
    if (
        p.startswith("docs/agents/")
        or p.startswith("docs/agentic/")
        or p.startswith("workflow/")
        or p.startswith("skills/")
    ):
        return "workflow_doc", "L3"
    return "workflow_doc", "L3"


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() in ("---", "..."):
            end_idx = idx
            break
    if end_idx is None:
        return {}, text

    fm_raw = "\n".join(lines[1:end_idx])
    body_text = "\n".join(lines[end_idx + 1 :])
    try:
        parsed = parse_yaml(fm_raw)
        if isinstance(parsed, dict):
            return parsed, body_text
    except Exception:
        pass
    return {}, body_text


def _strip_fenced_blocks(text: str) -> str:
    kept: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for line in text.splitlines():
        m = _FENCE_RE.match(line)
        if not in_fence and m:
            in_fence = True
            fence_char = m.group(1)[0]
            fence_len = len(m.group(1))
            continue
        if in_fence:
            if m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len and not m.group(2).strip():
                in_fence = False
            continue
        kept.append(line)
    return "\n".join(kept)


def _summarize_markdown_body(body: str, fallback: str) -> str:
    clean_text = _strip_fenced_blocks(body)
    for raw_line in clean_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line in ("---", "***"):
            continue
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"[*_`>]+", "", line).strip()
        if line:
            return _truncate(line, MAX_SUMMARY_CHARS)
    return _truncate(fallback, MAX_SUMMARY_CHARS)


def _split_oversized_body(body: str, max_chars: int = MAX_MARKDOWN_CHUNK_CHARS) -> list[str]:
    stripped = body.strip()
    if len(stripped) <= max_chars:
        return [stripped]

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", stripped) if p.strip()]
    parts: list[str] = []
    buf: list[str] = []
    buf_len = 0

    def flush_buf() -> None:
        nonlocal buf, buf_len
        if buf:
            parts.append("\n\n".join(buf))
            buf = []
            buf_len = 0

    def split_long_block(block: str) -> list[str]:
        if len(block) <= max_chars:
            return [block]
        line_parts: list[str] = []
        line_buf: list[str] = []
        line_len = 0
        for ln in block.splitlines():
            if len(ln) > max_chars:
                if line_buf:
                    line_parts.append("\n".join(line_buf))
                    line_buf = []
                    line_len = 0
                start = 0
                while start < len(ln):
                    end = min(start + max_chars, len(ln))
                    if end < len(ln):
                        ws = ln.rfind(" ", start + max_chars // 2, end)
                        if ws > start:
                            end = ws
                    piece = ln[start:end].strip()
                    if piece:
                        line_parts.append(piece)
                    start = end
                continue
            added = len(ln) + (1 if line_buf else 0)
            if line_len + added > max_chars and line_buf:
                line_parts.append("\n".join(line_buf))
                line_buf = [ln]
                line_len = len(ln)
            else:
                line_buf.append(ln)
                line_len += added
        if line_buf:
            line_parts.append("\n".join(line_buf))
        return line_parts

    for para in paragraphs:
        if len(para) > max_chars:
            flush_buf()
            parts.extend(split_long_block(para))
            continue
        added = len(para) + (2 if buf else 0)
        if buf_len + added > max_chars and buf:
            flush_buf()
        buf.append(para)
        buf_len += added if buf_len > 0 else len(para)

    flush_buf()
    return parts or [stripped[:max_chars]]


def _extract_markdown_edges(body: str, rel_posix: str) -> list[tuple[str, str]]:
    edges: list[tuple[str, str]] = []
    un_fenced = _strip_fenced_blocks(body)
    base_dir = posixpath.dirname(rel_posix)

    for raw_target in _MD_LINK_RE.findall(un_fenced):
        target = raw_target.strip().strip("<>")
        if not target or target.startswith("#") or _EXTERNAL_SCHEME_RE.match(target):
            continue
        target_path, _, frag = target.partition("#")
        if not target_path:
            continue
        joined = posixpath.join(base_dir, target_path) if base_dir else target_path
        norm = posixpath.normpath(joined.replace("\\", "/"))
        if norm in ("", ".") or norm.startswith("..") or norm.startswith("/"):
            continue
        dst = f"{norm}#{frag}" if frag else norm
        edges.append(("LINKS_TO", dst))

    for asset_id in _ASSET_REF_RE.findall(body):
        edges.append(("REFERENCES_ASSET", asset_id))

    return _dedupe_tuples(edges)


def _normalize_ref(raw_ref: str, rel_posix: str) -> str:
    ref = raw_ref.strip()
    if ref.startswith("./") or ref.startswith("../"):
        base_dir = posixpath.dirname(rel_posix)
        joined = posixpath.join(base_dir, ref) if base_dir else ref
        norm = posixpath.normpath(joined.replace("\\", "/"))
        if not norm.startswith("..") and not norm.startswith("/"):
            return norm
    return ref


def chunk_markdown_file(
    repo_root: Path,
    file_path: Path,
    cfg: dict[str, Any],
    *,
    scan_tag: str = "",
    doc_type_override: str | None = None,
    kb_level_override: str | None = None,
    id_namespace: str = "md",
) -> list[ChunkRecord]:
    """Parse a Markdown file into heading-tree chunks with frontmatter, edges, and splits."""
    resolved, rel_posix = _resolve_contained_path(repo_root, file_path)
    text = resolved.read_text(encoding="utf-8", errors="replace")

    project_id = str(cfg.get("project_id") or repo_root.resolve().name.lower())
    project_name = str(cfg.get("project_name") or project_id)
    project_type = str(cfg.get("project_type") or "game")
    universe = cfg.get("universe") or (cfg.get("asset_profile") or {}).get("universe_canon_ref")
    updated_at = _file_mtime_iso(resolved)

    doc_type, kb_level = _classify_markdown_path(rel_posix, cfg)
    if doc_type_override:
        doc_type = doc_type_override
    if kb_level_override:
        kb_level = kb_level_override

    frontmatter, body_text = _parse_frontmatter(text)
    fm_summary = str(frontmatter.get("summary") or "").strip() if isinstance(frontmatter.get("summary"), str) else ""
    fm_module = str(frontmatter.get("module_id") or "").strip() or None
    fm_feature = str(frontmatter.get("feature_id") or "").strip() or None
    fm_title = str(frontmatter.get("title") or "").strip() or None

    module_id = fm_module or _infer_module_id_from_path(rel_posix)
    feature_id = fm_feature or _infer_feature_id_from_path(rel_posix, str(cfg.get("specs_dir") or "specs"))

    base_tags: list[tuple[str, str]] = []
    for tag in _as_str_list(frontmatter.get("tags")):
        base_tags.append((tag, "tag"))
    if scan_tag.strip():
        base_tags.append((scan_tag.strip(), "scan_root"))
    if module_id:
        base_tags.append((module_id, "module"))
    base_tags = _dedupe_tuples(base_tags)

    fm_edges: list[tuple[str, str]] = []
    for sup in _as_str_list(frontmatter.get("supersedes")):
        fm_edges.append(("SUPERSEDES", _normalize_ref(sup, rel_posix)))
    for dep in _as_str_list(frontmatter.get("depends_on")):
        fm_edges.append(("DEPENDS_ON", _normalize_ref(dep, rel_posix)))

    # Parse sections respecting fenced code blocks
    preamble_lines: list[str] = []
    sections: list[tuple[int, str, list[str]]] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    for line in body_text.splitlines():
        fm = _FENCE_RE.match(line)
        if not in_fence and fm:
            in_fence = True
            fence_char = fm.group(1)[0]
            fence_len = len(fm.group(1))
        elif in_fence:
            if fm and fm.group(1)[0] == fence_char and len(fm.group(1)) >= fence_len and not fm.group(2).strip():
                in_fence = False
        else:
            hm = _HEADING_RE.match(line)
            if hm:
                level = len(hm.group(1))
                heading_title = re.sub(r"\s+#+\s*$", "", hm.group(2)).strip()
                sections.append((level, heading_title, []))
                continue

        if sections:
            sections[-1][2].append(line)
        else:
            preamble_lines.append(line)

    raw_chunks_specs: list[dict[str, Any]] = []
    preamble_text = "\n".join(preamble_lines).strip()
    if preamble_text and (not sections or len(preamble_text) >= 40):
        doc_title = fm_title or Path(rel_posix).stem.replace("-", " ").replace("_", " ").strip() or rel_posix
        raw_chunks_specs.append(
            {
                "base_id": f"{project_id}:{id_namespace}:{rel_posix}#preamble",
                "title": doc_title,
                "heading_path": doc_title,
                "parent_chunk_id": None,
                "body": preamble_text,
                "is_first": True,
            }
        )

    # Build hierarchical heading sections with duplicate disambiguation
    stack: list[tuple[int, str, str, str]] = []  # (level, title, slug_part, chunk_id)
    seen_slug_paths: dict[str, int] = {}

    for idx, (level, heading_title, sec_lines) in enumerate(sections):
        while stack and stack[-1][0] >= level:
            stack.pop()

        parent_chunk_id = stack[-1][3] if stack else None
        heading_path = " > ".join([item[1] for item in stack] + [heading_title])
        base_slug = _slugify(heading_title)
        raw_slug_path = "/".join([item[2] for item in stack] + [base_slug])
        occ = seen_slug_paths.get(raw_slug_path, 0) + 1
        seen_slug_paths[raw_slug_path] = occ
        disambig_slug = base_slug if occ == 1 else f"{base_slug}~{occ}"
        full_slug_path = "/".join([item[2] for item in stack] + [disambig_slug])

        base_id = f"{project_id}:{id_namespace}:{rel_posix}#{full_slug_path}"
        sec_body = "\n".join(sec_lines).strip()
        full_section_text = f"{'#' * level} {heading_title}\n\n{sec_body}".strip() if sec_body else f"{'#' * level} {heading_title}"

        raw_chunks_specs.append(
            {
                "base_id": base_id,
                "title": heading_title,
                "heading_path": heading_path,
                "parent_chunk_id": parent_chunk_id,
                "body": full_section_text,
                "is_first": (len(raw_chunks_specs) == 0 and idx == 0),
            }
        )
        # Update stack with actual first emitted chunk id (handles split sections cleanly)
        split_preview = _split_oversized_body(full_section_text, MAX_MARKDOWN_CHUNK_CHARS)
        first_emitted_id = f"{base_id}#p1" if len(split_preview) > 1 else base_id
        stack.append((level, heading_title, disambig_slug, first_emitted_id))

    if not raw_chunks_specs:
        # Empty markdown file: emit single minimal placeholder chunk
        doc_title = fm_title or Path(rel_posix).stem.replace("-", " ").replace("_", " ").strip() or rel_posix
        raw_chunks_specs.append(
            {
                "base_id": f"{project_id}:{id_namespace}:{rel_posix}#preamble",
                "title": doc_title,
                "heading_path": doc_title,
                "parent_chunk_id": None,
                "body": doc_title,
                "is_first": True,
            }
        )

    records: list[ChunkRecord] = []
    for spec in raw_chunks_specs:
        split_bodies = _split_oversized_body(spec["body"], MAX_MARKDOWN_CHUNK_CHARS)
        multi = len(split_bodies) > 1
        first_part_id = f"{spec['base_id']}#p1" if multi else spec["base_id"]

        for part_idx, part_body in enumerate(split_bodies, start=1):
            chunk_id = f"{spec['base_id']}#p{part_idx}" if multi else spec["base_id"]
            if multi:
                parent_id = spec["parent_chunk_id"] or (first_part_id if part_idx > 1 else None)
            else:
                parent_id = spec["parent_chunk_id"]

            if spec["is_first"] and part_idx == 1 and fm_summary:
                summary = _truncate(fm_summary, MAX_SUMMARY_CHARS)
            else:
                summary = _summarize_markdown_body(part_body, spec["title"])

            edges = _extract_markdown_edges(part_body, rel_posix)
            if spec["is_first"] and part_idx == 1 and fm_edges:
                edges = _dedupe_tuples(fm_edges + edges)

            embed_text = (
                f"{project_name} ({project_id}) | {rel_posix} | {spec['heading_path']}\n"
                f"{part_body}"
            ).strip()
            meta = {"frontmatter_module": fm_module, "frontmatter_feature": fm_feature}
            metadata_json = json.dumps(meta, sort_keys=True, ensure_ascii=False)
            content_hash = _compute_content_hash(
                {
                    "chunk_id": chunk_id,
                    "doc_type": doc_type,
                    "kb_level": kb_level,
                    "universe": universe,
                    "module_id": module_id,
                    "feature_id": feature_id,
                    "parent_chunk_id": parent_id,
                    "title": spec["title"],
                    "heading_path": spec["heading_path"],
                    "summary": summary,
                    "body": part_body,
                    "embed_text": embed_text,
                    "tags": base_tags,
                    "edges": edges,
                    "metadata_json": metadata_json,
                }
            )
            records.append(
                ChunkRecord(
                    chunk_id=chunk_id,
                    project_id=project_id,
                    project_name=project_name,
                    project_type=project_type,
                    universe=universe,
                    authority="canonical",
                    doc_type=doc_type,
                    kb_level=kb_level,
                    rel_path=rel_posix,
                    heading_path=spec["heading_path"],
                    parent_chunk_id=parent_id,
                    module_id=module_id,
                    feature_id=feature_id,
                    title=spec["title"],
                    summary=summary,
                    body=part_body,
                    embed_text=embed_text,
                    est_tokens=max(1, len(part_body) // 4),
                    content_hash=content_hash,
                    modality="text",
                    media_refs_json="[]",
                    metadata_json=metadata_json,
                    updated_at=updated_at,
                    tags=list(base_tags),
                    edges=edges,
                )
            )

    return records


def _compose_asset_embed_text(
    *,
    project_name: str,
    project_id: str,
    universe: str | None,
    engine: str | None,
    asset: dict[str, Any],
) -> str:
    """Render canonical semantic-only embedding text per ROADMAP.md §3."""
    lines: list[str] = [
        f"Game: {project_name} ({project_id}) | Universe: {universe or 'standalone'} | Engine: {engine or 'unspecified'}",
        f"Asset: {asset['name']} | Class: {asset['asset_class']} | Medium: {asset['medium']} | Tier: {asset['milestone_tier']}",
        f"Purpose: {asset['summary']}",
    ]

    chars = asset.get("characteristics") if isinstance(asset.get("characteristics"), dict) else {}
    char_parts: list[str] = []
    for label, key in (
        ("format", "format"),
        ("budget", "dimensions_or_budget"),
        ("engine", "engine_notes"),
        ("rig_or_loop", "loop_or_rig"),
        ("accessibility", "accessibility_notes"),
    ):
        val = chars.get(key)
        if isinstance(val, str) and val.strip():
            char_parts.append(f"{label}={val.strip()}")
    if char_parts:
        lines.append("Characteristics: " + "; ".join(char_parts))

    style = asset.get("style") if isinstance(asset.get("style"), dict) else {}
    style_parts: list[str] = []
    mood = style.get("palette_mood")
    if isinstance(mood, str) and mood.strip():
        style_parts.append(f"mood={mood.strip()}")
    style_tags = _as_str_list(style.get("style_tags"))
    if style_tags:
        style_parts.append(f"tags={', '.join(style_tags)}")
    pscope = str(style.get("permanence_scope") or "none").strip() or "none"
    pref = style.get("permanence_ref")
    pref_str = pref.strip() if isinstance(pref, str) and pref.strip() else "none"
    style_parts.append(f"permanence={pscope} ({pref_str})")
    if style_parts:
        lines.append("Style: " + "; ".join(style_parts))

    t0 = asset.get("tier0_fallback")
    if isinstance(t0, str) and t0.strip():
        lines.append(f"Tier-0 Fallback: {t0.strip()}")

    tags = _as_str_list(asset.get("tags"))
    if tags:
        lines.append(f"Tags: {', '.join(tags)}")

    return "\n".join(lines)


def _infer_media_modality(rel_posix: str, medium: str) -> str:
    ext = Path(rel_posix).suffix.lower()
    if ext in _EXT_MODALITY_MAP:
        return _EXT_MODALITY_MAP[ext]
    return _MEDIUM_MODALITY_MAP.get(medium, "image")


def _asset_profile_slice(asset_cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "art_bible_path": asset_cfg.get("art_bible_path"),
        "universe_canon_ref": asset_cfg.get("universe_canon_ref"),
        "engine": asset_cfg.get("engine"),
        "preferred_formats": asset_cfg.get("preferred_formats") or {},
        "style_pillars": asset_cfg.get("style_pillars") or [],
        "allowed_licenses": asset_cfg.get("allowed_licenses") or [],
        "disallowed_licenses": asset_cfg.get("disallowed_licenses") or [],
        "budget_posture": asset_cfg.get("budget_posture"),
        "custom_asset_classes": asset_cfg.get("custom_asset_classes") or [],
    }


def chunk_asset_manifest(
    repo_root: Path,
    cfg: dict[str, Any],
) -> tuple[list[ChunkRecord], list[str]]:
    """Validate and chunk ``asset-manifest.yaml`` and ``asset_profile`` into ChunkRecords."""
    repo = repo_root.resolve()
    project_id = str(cfg.get("project_id") or repo.name.lower())
    project_name = str(cfg.get("project_name") or project_id)
    project_type = str(cfg.get("project_type") or "game")
    asset_cfg = cfg.get("asset_profile") or {}

    manifest_rel_raw = asset_cfg.get("manifest_path") or "docs/art/asset-manifest.yaml"
    norm_manifest_rel, path_err = normalize_repo_path(str(manifest_rel_raw))
    if path_err or not norm_manifest_rel:
        return [], [f"asset_profile.manifest_path invalid: {path_err}"]

    manifest_candidate = repo / norm_manifest_rel
    has_manifest = manifest_candidate.exists() or manifest_candidate.is_symlink()

    manifest: dict[str, Any] | None = None
    if has_manifest:
        try:
            resolved_manifest = manifest_candidate.resolve()
            resolved_manifest.relative_to(repo)
        except ValueError:
            return [], [f"asset manifest ({norm_manifest_rel}) symlink escapes repository root"]

        if not resolved_manifest.is_file():
            return [], [f"asset manifest ({norm_manifest_rel}) is not a regular file"]

        try:
            raw_text = resolved_manifest.read_text(encoding="utf-8")
            parsed = (
                json.loads(raw_text)
                if resolved_manifest.suffix.lower() == ".json"
                else parse_yaml(raw_text)
            )
        except Exception as exc:
            return [], [f"asset manifest ({norm_manifest_rel}) parse error: {exc}"]

        errs, _ = validate_asset_manifest_dict(
            parsed,
            expected_project_id=project_id,
            expected_universe=asset_cfg.get("universe_canon_ref"),
        )
        if errs:
            return [], errs
        manifest = parsed
    else:
        # Emit profile only when repo is a game or explicitly configured asset profile fields
        has_profile_config = (
            project_type == "game"
            or bool(asset_cfg.get("engine"))
            or bool(asset_cfg.get("style_pillars"))
            or bool(asset_cfg.get("universe_canon_ref"))
            or bool(asset_cfg.get("art_bible_path"))
        )
        if not has_profile_config:
            return [], []

    profile_slice = _asset_profile_slice(asset_cfg)
    engine = asset_cfg.get("engine")
    universe = (
        manifest.get("universe")
        if manifest is not None and manifest.get("universe") is not None
        else asset_cfg.get("universe_canon_ref")
    )
    updated_at = (
        str(manifest["updated_at"])
        if manifest is not None and manifest.get("updated_at")
        else _utc_now_iso()
    )
    rel_for_profile = norm_manifest_rel if has_manifest else (
        "workflow/project.yaml" if (repo / "workflow" / "project.yaml").is_file() else None
    )

    records: list[ChunkRecord] = []

    if manifest is not None:
        m_project_name = str(manifest.get("project_name") or project_name)
        for asset in manifest.get("assets") or []:
            chars = asset.get("characteristics") if isinstance(asset.get("characteristics"), dict) else {}
            style = asset.get("style") if isinstance(asset.get("style"), dict) else {}
            prov = asset.get("provenance") if isinstance(asset.get("provenance"), dict) else None
            repo_paths = _as_str_list(asset.get("repo_paths"))
            style_tags = _as_str_list(style.get("style_tags"))
            tags = _as_str_list(asset.get("tags"))
            feature_refs = _as_str_list(asset.get("feature_refs"))
            pscope = str(style.get("permanence_scope") or "none")
            pref = style.get("permanence_ref")
            license_val = prov.get("license") if prov else None
            attr_req = prov.get("attribution_required") if prov else None
            has_repo_files = len(repo_paths) > 0

            media_refs: list[dict[str, str]] = []
            for rp in repo_paths:
                norm_rp, rp_err = normalize_repo_path(rp)
                if not rp_err and norm_rp:
                    media_refs.append(
                        {"path": norm_rp, "modality": _infer_media_modality(norm_rp, asset["medium"])}
                    )

            content_hash = _compute_content_hash(
                {
                    "asset": asset,
                    "asset_profile": profile_slice,
                    "universe": universe,
                    "project_name": m_project_name,
                }
            )
            embed_text = _compose_asset_embed_text(
                project_name=m_project_name,
                project_id=project_id,
                universe=universe,
                engine=engine,
                asset=asset,
            )

            meta_18 = {
                "doc_type": "game_asset",
                "project_id": project_id,
                "universe": universe,
                "engine": engine,
                "medium": asset["medium"],
                "asset_class": asset["asset_class"],
                "milestone_tier": asset["milestone_tier"],
                "status": asset["status"],
                "permanence_scope": pscope,
                "permanence_ref": pref,
                "selected_lane": asset.get("selected_lane"),
                "license": license_val,
                "attribution_required": attr_req,
                "has_repo_files": has_repo_files,
                "style_tags": style_tags,
                "tags": tags,
                "updated_at": str(manifest["updated_at"]),
                "content_hash": content_hash,
                "quantity": asset.get("quantity", 1),
                "repo_paths": repo_paths,
                "feature_refs": feature_refs,
                "characteristics": chars,
                "style": style,
                "tier0_fallback": asset.get("tier0_fallback"),
                "provenance": prov,
                "generation_options": asset.get("generation_options") or [],
                "ready_made_candidates": asset.get("ready_made_candidates") or [],
            }
            body_lines = [
                embed_text,
                f"Status: {asset['status']} | Selected Lane: {asset.get('selected_lane') or 'none'}",
            ]
            if repo_paths:
                body_lines.append(f"Repo Paths: {', '.join(repo_paths)}")
            if prov:
                body_lines.append(
                    f"Provenance: source={prov.get('source')}; license={license_val}; attribution_required={attr_req}"
                )
            body = "\n".join(body_lines)

            chunk_tags: list[tuple[str, str]] = [(t, "tag") for t in tags] + [(st, "style") for st in style_tags]
            chunk_edges: list[tuple[str, str]] = [("USED_BY_FEATURE", fr) for fr in feature_refs]
            if pref:
                chunk_edges.append(("SHARES_PERMANENCE", str(pref)))

            records.append(
                ChunkRecord(
                    chunk_id=asset["id"],
                    project_id=project_id,
                    project_name=m_project_name,
                    project_type=project_type,
                    universe=universe,
                    authority="canonical",
                    doc_type="game_asset",
                    kb_level="asset",
                    rel_path=norm_manifest_rel,
                    heading_path=f"{asset['medium']} > {asset['asset_class']}",
                    parent_chunk_id=f"{project_id}:asset_profile",
                    title=asset["name"],
                    summary=_truncate(asset["summary"], MAX_SUMMARY_CHARS),
                    body=body,
                    embed_text=embed_text,
                    est_tokens=max(1, len(body) // 4),
                    content_hash=content_hash,
                    modality="text",
                    media_refs_json=json.dumps(media_refs, sort_keys=True),
                    metadata_json=json.dumps(meta_18, sort_keys=True, ensure_ascii=False),
                    engine=engine,
                    medium=asset["medium"],
                    asset_class=asset["asset_class"],
                    milestone_tier=asset["milestone_tier"],
                    asset_status=asset["status"],
                    permanence_scope=pscope,
                    permanence_ref=pref,
                    selected_lane=asset.get("selected_lane"),
                    license=license_val,
                    attribution_required=(1 if attr_req is True else (0 if attr_req is False else None)),
                    has_repo_files=1 if has_repo_files else 0,
                    updated_at=str(manifest["updated_at"]),
                    tags=_dedupe_tuples(chunk_tags),
                    edges=_dedupe_tuples(chunk_edges),
                )
            )

    # Synthesize game_asset_profile chunk (<project_id>:asset_profile)
    art_bible_summary = ""
    art_bible_rel = asset_cfg.get("art_bible_path")
    if isinstance(art_bible_rel, str) and art_bible_rel.strip():
        norm_ab, ab_err = normalize_repo_path(art_bible_rel)
        if not ab_err and norm_ab:
            ab_cand = repo / norm_ab
            if ab_cand.exists() or ab_cand.is_symlink():
                try:
                    resolved_ab = ab_cand.resolve()
                    resolved_ab.relative_to(repo)
                    if resolved_ab.is_file():
                        ab_text = resolved_ab.read_text(encoding="utf-8", errors="replace").strip()
                        art_bible_summary = _truncate(ab_text, 600)
                except ValueError:
                    pass

    pillars = _as_str_list(asset_cfg.get("style_pillars"))
    allowed_lic = _as_str_list(asset_cfg.get("allowed_licenses"))
    disallowed_lic = _as_str_list(asset_cfg.get("disallowed_licenses"))
    profile_lines = [
        f"Game Asset Profile: {project_name} ({project_id})",
        f"Universe: {universe or 'standalone'} | Engine: {engine or 'unspecified'} | Budget Posture: {asset_cfg.get('budget_posture') or 'indie_lean'}",
    ]
    if pillars:
        profile_lines.append(f"Style Pillars: {', '.join(pillars)}")
    if allowed_lic:
        profile_lines.append(f"Allowed Licenses: {', '.join(allowed_lic)}")
    if disallowed_lic:
        profile_lines.append(f"Disallowed Licenses: {', '.join(disallowed_lic)}")
    if art_bible_summary:
        profile_lines.append(f"Art Bible Summary: {art_bible_summary}")
    profile_body = "\n".join(profile_lines)

    profile_hash = _compute_content_hash(
        {
            "chunk_id": f"{project_id}:asset_profile",
            "project_name": project_name,
            "universe": universe,
            "profile": profile_slice,
            "art_bible_summary": art_bible_summary,
        }
    )
    profile_meta = {
        "doc_type": "game_asset_profile",
        "project_id": project_id,
        "universe": universe,
        "engine": engine,
        **profile_slice,
        "manifest_path": norm_manifest_rel,
        "content_hash": profile_hash,
    }
    profile_summary = _truncate(
        art_bible_summary or f"{project_name} asset profile ({engine or 'unspecified'}, {', '.join(pillars) or 'standard'})",
        MAX_SUMMARY_CHARS,
    )
    profile_tags = _dedupe_tuples([(p, "style") for p in pillars])

    records.append(
        ChunkRecord(
            chunk_id=f"{project_id}:asset_profile",
            project_id=project_id,
            project_name=project_name,
            project_type=project_type,
            universe=universe,
            authority="canonical",
            doc_type="game_asset_profile",
            kb_level="asset",
            rel_path=rel_for_profile,
            heading_path="Asset Profile",
            title=f"{project_name} Asset Profile",
            summary=profile_summary,
            body=profile_body,
            embed_text=profile_body,
            est_tokens=max(1, len(profile_body) // 4),
            content_hash=profile_hash,
            modality="text",
            media_refs_json="[]",
            metadata_json=json.dumps(profile_meta, sort_keys=True, ensure_ascii=False),
            engine=engine,
            updated_at=updated_at,
            tags=profile_tags,
        )
    )

    return records, []


def _strip_cpp_comments_and_strings(source: str) -> str:
    """Replace C/C++ comments and string/char literals with spaces while preserving line layout."""
    out: list[str] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            out.append("  ")
            i += 2
            while i < n and source[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if source[i] == "\n" else " ")
                i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            out.append(" ")
            i += 1
            while i < n:
                cur = source[i]
                out.append("\n" if cur == "\n" else " ")
                if cur == "\\" and i + 1 < n:
                    out.append(" ")
                    i += 2
                    continue
                i += 1
                if cur == quote:
                    break
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_brace_blocks(
    source: str,
    keywords: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Extract named brace-delimited blocks (namespace/class/struct/message/interface/enum)."""
    clean = _strip_cpp_comments_and_strings(source)
    kw_parts = []
    for k in keywords:
        if k == "enum":
            kw_parts.append(r"enum\s+(?:class|struct)")
        kw_parts.append(re.escape(k))
    kw_pat = "|".join(kw_parts)
    decl_re = re.compile(rf"\b({kw_pat})\s+([A-Za-z_][A-Za-z0-9_:]*(?<!:))\b")

    blocks: list[dict[str, Any]] = []
    depth = 0
    ns_stack: list[tuple[int, str]] = []  # (open_depth, qualified_name)
    pos = 0
    n = len(clean)

    while pos < n:
        ch = clean[pos]
        if ch == "{":
            depth += 1
            pos += 1
            continue
        if ch == "}":
            depth = max(0, depth - 1)
            while ns_stack and ns_stack[-1][0] > depth:
                ns_stack.pop()
            pos += 1
            continue

        # Only match declarations at top-level (depth 0) or directly inside a namespace
        in_top_or_ns = depth == 0 or (bool(ns_stack) and depth == ns_stack[-1][0])
        if in_top_or_ns and (ch.isalpha() or ch == "_"):
            m = decl_re.match(clean, pos)
            if m:
                kind, name = m.group(1), m.group(2)
                scan = m.end()
                found_open: int | None = None
                while scan < n:
                    sc = clean[scan]
                    if sc == ";":
                        break
                    if sc == "{":
                        found_open = scan
                        break
                    scan += 1
                if found_open is not None:
                    # Find matching closing brace
                    b_depth = 1
                    cur = found_open + 1
                    while cur < n and b_depth > 0:
                        if clean[cur] == "{":
                            b_depth += 1
                        elif clean[cur] == "}":
                            b_depth -= 1
                        cur += 1
                    end_idx = cur
                    if end_idx < n and clean[end_idx] == ";":
                        end_idx += 1
                    parent_ns = ns_stack[-1][1] if ns_stack else None
                    qname = f"{parent_ns}::{name}" if parent_ns else name
                    blocks.append(
                        {
                            "kind": kind,
                            "name": name,
                            "qualified_name": qname,
                            "parent_ns": parent_ns,
                            "text": source[pos:end_idx].strip(),
                        }
                    )
                    if kind == "namespace":
                        depth += 1
                        ns_stack.append((depth, qname))
                        pos = found_open + 1
                        continue
                    pos = end_idx
                    continue
        pos += 1

    return blocks


def _build_interface_chunk(
    *,
    chunk_id: str,
    project_id: str,
    project_name: str,
    project_type: str,
    universe: str | None,
    rel_posix: str,
    heading_path: str,
    parent_chunk_id: str | None,
    module_id: str | None,
    title: str,
    body: str,
    updated_at: str,
    tags: list[tuple[str, str]],
    meta: dict[str, Any],
) -> ChunkRecord:
    summary = _summarize_markdown_body(body, title)
    embed_text = f"{project_name} ({project_id}) | {rel_posix} | {heading_path}\n{body}".strip()
    meta_json = json.dumps(meta, sort_keys=True, ensure_ascii=False)
    content_hash = _compute_content_hash(
        {
            "chunk_id": chunk_id,
            "doc_type": "interface_contract",
            "kb_level": "interface",
            "universe": universe,
            "module_id": module_id,
            "parent_chunk_id": parent_chunk_id,
            "title": title,
            "heading_path": heading_path,
            "summary": summary,
            "body": body,
            "embed_text": embed_text,
            "tags": tags,
            "metadata_json": meta_json,
        }
    )
    return ChunkRecord(
        chunk_id=chunk_id,
        project_id=project_id,
        project_name=project_name,
        project_type=project_type,
        universe=universe,
        authority="canonical",
        doc_type="interface_contract",
        kb_level="interface",
        rel_path=rel_posix,
        heading_path=heading_path,
        parent_chunk_id=parent_chunk_id,
        module_id=module_id,
        title=title,
        summary=summary,
        body=body,
        embed_text=embed_text,
        est_tokens=max(1, len(body) // 4),
        content_hash=content_hash,
        modality="text",
        media_refs_json="[]",
        metadata_json=meta_json,
        updated_at=updated_at,
        tags=tags,
    )


def chunk_interface_file(
    repo_root: Path,
    file_path: Path,
    cfg: dict[str, Any],
) -> list[ChunkRecord]:
    """Chunk a code interface, JSON schema, IDL/proto, or module contract file."""
    resolved, rel_posix = _resolve_contained_path(repo_root, file_path)
    ext = resolved.suffix.lower()
    if ext not in INTERFACE_EXTENSIONS:
        return []

    if ext == ".md":
        return chunk_markdown_file(
            repo_root,
            resolved,
            cfg,
            doc_type_override="interface_contract",
            kb_level_override="interface",
            id_namespace="iface",
        )

    text = resolved.read_text(encoding="utf-8", errors="replace")
    project_id = str(cfg.get("project_id") or repo_root.resolve().name.lower())
    project_name = str(cfg.get("project_name") or project_id)
    project_type = str(cfg.get("project_type") or "game")
    universe = cfg.get("universe") or (cfg.get("asset_profile") or {}).get("universe_canon_ref")
    updated_at = _file_mtime_iso(resolved)
    module_id = _infer_module_id_from_path(rel_posix)
    if rel_posix.endswith(".module.json"):
        module_id = module_id or Path(rel_posix).name.removesuffix(".module.json")

    base_tags: list[tuple[str, str]] = [("interface", "tag")]
    if module_id:
        base_tags.append((module_id, "module"))

    file_chunk_id = f"{project_id}:iface:{rel_posix}#file"
    records: list[ChunkRecord] = []

    if ext in (".h", ".hpp", ".hh", ".hxx", ".idl", ".proto"):
        kws = (
            ("namespace", "class", "struct", "enum")
            if ext in (".h", ".hpp", ".hh", ".hxx")
            else ("package", "interface", "message", "service", "struct", "enum")
        )
        blocks = _extract_brace_blocks(text, kws)
        sym_list = ", ".join(b["qualified_name"] for b in blocks) or "none"
        overview_body = text if len(text) <= MAX_MARKDOWN_CHUNK_CHARS else (
            f"Interface file: {rel_posix}\nSymbols: {sym_list}\n\n{text[:2400]}"
        )
        records.append(
            _build_interface_chunk(
                chunk_id=file_chunk_id,
                project_id=project_id,
                project_name=project_name,
                project_type=project_type,
                universe=universe,
                rel_posix=rel_posix,
                heading_path=rel_posix,
                parent_chunk_id=None,
                module_id=module_id,
                title=Path(rel_posix).name,
                body=overview_body,
                updated_at=updated_at,
                tags=list(base_tags),
                meta={"kind": "interface_file", "symbols": [b["qualified_name"] for b in blocks]},
            )
        )
        seen_syms: dict[str, int] = {}
        ns_chunk_ids: dict[str, str] = {}
        for blk in blocks:
            qname = blk["qualified_name"]
            occ = seen_syms.get(qname, 0) + 1
            seen_syms[qname] = occ
            sym_frag = qname if occ == 1 else f"{qname}~{occ}"
            cid = f"{project_id}:iface:{rel_posix}#{sym_frag}"
            if blk["kind"] == "namespace":
                ns_chunk_ids[qname] = cid
            parent_id = ns_chunk_ids.get(blk["parent_ns"]) if blk["parent_ns"] else file_chunk_id
            blk_body = blk["text"]
            if len(blk_body) > MAX_MARKDOWN_CHUNK_CHARS:
                blk_body = blk_body[:MAX_MARKDOWN_CHUNK_CHARS]
            records.append(
                _build_interface_chunk(
                    chunk_id=cid,
                    project_id=project_id,
                    project_name=project_name,
                    project_type=project_type,
                    universe=universe,
                    rel_posix=rel_posix,
                    heading_path=f"{rel_posix} > {qname}",
                    parent_chunk_id=parent_id or file_chunk_id,
                    module_id=module_id,
                    title=f"{blk['kind']} {qname}",
                    body=blk_body,
                    updated_at=updated_at,
                    tags=list(base_tags),
                    meta={"kind": blk["kind"], "symbol": qname},
                )
            )
        return records

    if ext == ".json":
        try:
            doc = json.loads(text)
        except json.JSONDecodeError:
            doc = None

        if isinstance(doc, dict):
            if not module_id and isinstance(doc.get("module_id"), str) and doc["module_id"].strip():
                module_id = doc["module_id"].strip()
                base_tags = _dedupe_tuples(base_tags + [(module_id, "module")])
            schema_title = str(doc.get("title") or Path(rel_posix).name)
            defs = doc.get("$defs") if isinstance(doc.get("$defs"), dict) else doc.get("definitions")
            defs = defs if isinstance(defs, dict) else {}
            props = list((doc.get("properties") or {}).keys()) if isinstance(doc.get("properties"), dict) else []
            required = doc.get("required") if isinstance(doc.get("required"), list) else []
            overview_lines = [
                f"Schema/Contract: {schema_title} ({rel_posix})",
            ]
            if doc.get("description"):
                overview_lines.append(f"Description: {doc['description']}")
            if required:
                overview_lines.append(f"Required: {', '.join(str(x) for x in required)}")
            if props:
                overview_lines.append(f"Properties: {', '.join(str(x) for x in props)}")
            if defs:
                overview_lines.append(f"Definitions ($defs): {', '.join(str(k) for k in defs.keys())}")
            overview_body = "\n".join(overview_lines)
            if len(text) <= MAX_MARKDOWN_CHUNK_CHARS and not defs:
                overview_body = text

            records.append(
                _build_interface_chunk(
                    chunk_id=file_chunk_id,
                    project_id=project_id,
                    project_name=project_name,
                    project_type=project_type,
                    universe=universe,
                    rel_posix=rel_posix,
                    heading_path=schema_title,
                    parent_chunk_id=None,
                    module_id=module_id,
                    title=schema_title,
                    body=overview_body,
                    updated_at=updated_at,
                    tags=list(base_tags),
                    meta={"kind": "json_schema", "defs": list(defs.keys())},
                )
            )
            seen_defs: dict[str, int] = {"file": 1}
            for def_name, def_val in defs.items():
                name_str = str(def_name)
                occ = seen_defs.get(name_str, 0) + 1
                seen_defs[name_str] = occ
                frag = name_str if occ == 1 else f"{name_str}~{occ}"
                def_body = json.dumps({name_str: def_val}, indent=2, ensure_ascii=False)
                if len(def_body) > MAX_MARKDOWN_CHUNK_CHARS:
                    def_body = def_body[:MAX_MARKDOWN_CHUNK_CHARS]
                records.append(
                    _build_interface_chunk(
                        chunk_id=f"{project_id}:iface:{rel_posix}#{frag}",
                        project_id=project_id,
                        project_name=project_name,
                        project_type=project_type,
                        universe=universe,
                        rel_posix=rel_posix,
                        heading_path=f"{schema_title} > $defs > {name_str}",
                        parent_chunk_id=file_chunk_id,
                        module_id=module_id,
                        title=name_str,
                        body=def_body,
                        updated_at=updated_at,
                        tags=list(base_tags),
                        meta={"kind": "json_schema_def", "def_name": name_str},
                    )
                )
            return records

    # Fallback for YAML or unparseable JSON
    body_text = text.strip() or Path(rel_posix).name
    if len(body_text) > MAX_MARKDOWN_CHUNK_CHARS:
        body_text = body_text[:MAX_MARKDOWN_CHUNK_CHARS]
    records.append(
        _build_interface_chunk(
            chunk_id=file_chunk_id,
            project_id=project_id,
            project_name=project_name,
            project_type=project_type,
            universe=universe,
            rel_posix=rel_posix,
            heading_path=rel_posix,
            parent_chunk_id=None,
            module_id=module_id,
            title=Path(rel_posix).name,
            body=body_text,
            updated_at=updated_at,
            tags=list(base_tags),
            meta={"kind": f"interface_{ext.lstrip('.')}"},
        )
    )
    return records
