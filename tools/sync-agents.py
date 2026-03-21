#!/usr/bin/env python3
"""
sync-agents.py — Propagate GENERIC-SECTION blocks from base agent templates
to game-specific agent files.

See AgentWorkflowAdaptations/AGENT_SYNC.md for the full convention.

Usage:
  python sync-agents.py               # apply all pending syncs
  python sync-agents.py --dry-run     # preview changes, no writes
  python sync-agents.py --audit       # report drift; exits 1 if any (CI use)
  python sync-agents.py --bootstrap   # smart first-time setup for pre-existing agents:
                                      #   existing sections → wrapped as GAME-SECTION
                                      #   missing sections  → appended as GENERIC
  python sync-agents.py --add-missing # append only missing sections as GENERIC (no header matching)
  python sync-agents.py --list        # list all tracked agents and their status
  python sync-agents.py --agent visual-asset-agent
  python sync-agents.py --game ZodiacWars
  python sync-agents.py --dry-run --game AscendantExpanse --agent visual-asset-agent

Requires: pip install pyyaml
"""

import re
import sys
import argparse
from pathlib import Path

try:
    import yaml
except ImportError:
    print("Missing dependency: pip install pyyaml", file=sys.stderr)
    sys.exit(1)

TOOLS_DIR = Path(__file__).parent.resolve()
AW_ROOT = TOOLS_DIR.parent          # AgentWorkflowAdaptations/
REPO_ROOT = AW_ROOT.parent          # Work/Separate/
MANIFEST_PATH = TOOLS_DIR / "agent-manifest.yaml"

# Matches: <!-- GENERIC-SECTION: id --> ... <!-- END-SECTION: id -->
# The (?P<..>) groups let us reference by name
SECTION_RE = re.compile(
    r"<!-- (?P<kind>GENERIC|GAME)-SECTION: (?P<id>[\w-]+) -->"
    r"(?P<content>.*?)"
    r"<!-- END-SECTION: (?P=id) -->",
    re.DOTALL,
)


# ── Parsing ──────────────────────────────────────────────────────────────────

def parse_sections(text: str) -> dict:
    """Return {section_id: {'kind', 'content', 'full_match'}} for all marked sections."""
    sections = {}
    for m in SECTION_RE.finditer(text):
        sid = m.group("id")
        sections[sid] = {
            "kind": m.group("kind"),
            "content": m.group("content"),
            "full": m.group(0),
        }
    return sections


# ── Mutations ─────────────────────────────────────────────────────────────────

def _wrap(kind: str, sid: str, content: str) -> str:
    return f"<!-- {kind}-SECTION: {sid} -->{content}<!-- END-SECTION: {sid} -->"


def replace_section(text: str, sid: str, new_content: str) -> str:
    """Replace an existing GENERIC or GAME section's content, keeping kind as GENERIC."""
    pattern = re.compile(
        r"<!-- (?:GENERIC|GAME)-SECTION: " + re.escape(sid) + r" -->"
        r".*?"
        r"<!-- END-SECTION: " + re.escape(sid) + r" -->",
        re.DOTALL,
    )
    return pattern.sub(_wrap("GENERIC", sid, new_content), text, count=1)


def append_section(text: str, sid: str, content: str) -> str:
    """Append a new GENERIC section at the end of the file."""
    block = "\n\n" + _wrap("GENERIC", sid, content) + "\n"
    return text.rstrip("\n") + block


# ── Bootstrap helpers ─────────────────────────────────────────────────────────

def extract_section_header(content: str) -> "str | None":
    """Return the first markdown heading line from section content, or None."""
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            return stripped
    return None


def section_is_unmanaged(text: str, header: str) -> bool:
    """
    Return True if `header` appears in `text` but is NOT inside a section marker block.
    """
    # Check if header appears at all
    if header not in text:
        return False
    # Check if any occurrence is inside a marker block
    for m in SECTION_RE.finditer(text):
        if header in m.group("content"):
            return False  # already managed
    return True


def extract_markdown_section(text: str, header: str) -> str:
    """
    Extract the full markdown section starting at `header` (including the header line),
    ending at the next heading of equal or higher level, or end of file.
    Stops at section marker comments too.
    """
    header_level = len(header) - len(header.lstrip("#"))
    # Find the header in text (match as a line)
    pattern = re.compile(r"^" + re.escape(header) + r"\s*$", re.MULTILINE)
    m = pattern.search(text)
    if not m:
        return ""

    start = m.start()

    # Find where the section ends: next heading of same or higher level, or a section marker
    end_patterns = [
        re.compile(r"^#{1," + str(header_level) + r"} ", re.MULTILINE),
        re.compile(r"<!-- (?:GENERIC|GAME)-SECTION:"),
    ]

    end = len(text)
    for ep in end_patterns:
        em = ep.search(text, m.end())
        if em and em.start() < end:
            end = em.start()

    # Trim trailing blank lines but keep one trailing newline
    content = text[start:end].rstrip("\n")
    return content


def wrap_existing_section(text: str, header: str, sid: str) -> str:
    """
    Wrap an unmanaged section (identified by its header) with GAME-SECTION markers.
    """
    section_content = extract_markdown_section(text, header)
    if not section_content:
        return text

    wrapped = f"<!-- GAME-SECTION: {sid} -->\n{section_content}\n<!-- END-SECTION: {sid} -->"
    # Replace the raw section text with the wrapped version
    return text.replace(section_content, wrapped, 1)


def bootstrap_file(
    base_path: Path,
    game_path: Path,
    *,
    dry_run: bool = False,
) -> tuple[bool, list[tuple[str, str]]]:
    """
    Smart first-time setup for a pre-existing game agent.

    For each GENERIC section in the base:
    - If already has a marker: skip (already managed)
    - If section header exists in game agent (unmanaged): wrap as GAME-SECTION
    - If section header is absent: append the base's content as GENERIC
    """
    if not game_path.exists():
        return False, [(STATUS_SKIPPED, "agent file not found")]

    base_text = base_path.read_text(encoding="utf-8")
    game_text = game_path.read_text(encoding="utf-8")

    base_secs = parse_sections(base_text)
    game_secs = parse_sections(game_text)

    generics = {sid: s for sid, s in base_secs.items() if s["kind"] == "GENERIC"}

    report: list[tuple[str, str]] = []
    new_text = game_text
    changed = False

    for sid, base_s in generics.items():
        if sid in game_secs:
            report.append((STATUS_OVERRIDE if game_secs[sid]["kind"] == "GAME" else STATUS_IN_SYNC, sid))
            continue

        header = extract_section_header(base_s["content"])

        if header and section_is_unmanaged(new_text, header):
            # Section exists in game agent — wrap it as GAME-SECTION (preserve game content)
            report.append((STATUS_WRAPPED, sid))
            new_text = wrap_existing_section(new_text, header, sid)
            changed = True
        else:
            # Section absent — import base's version as GENERIC
            report.append((STATUS_ADDED, sid))
            new_text = append_section(new_text, sid, base_s["content"])
            changed = True

    if changed and not dry_run:
        game_path.write_text(new_text, encoding="utf-8")

    return changed, report


# ── Core sync logic ───────────────────────────────────────────────────────────

STATUS_IN_SYNC  = "IN-SYNC"
STATUS_UPDATE   = "UPDATE"
STATUS_MISSING  = "MISSING"
STATUS_ADDED    = "ADDED"
STATUS_OVERRIDE = "OVERRIDE"
STATUS_SKIPPED  = "SKIPPED"    # game agent doesn't exist
STATUS_WRAPPED  = "WRAPPED"    # existing section wrapped as GAME-SECTION (bootstrap)


def sync_file(
    base_path: Path,
    game_path: Path,
    *,
    dry_run: bool = False,
    add_missing: bool = False,
) -> tuple[bool, list[tuple[str, str]]]:
    """
    Sync GENERIC sections from base_path into game_path.

    Returns (changed: bool, report: [(status, section_id), ...])
    """
    if not game_path.exists():
        return False, [(STATUS_SKIPPED, "agent file not found")]

    base_text = base_path.read_text(encoding="utf-8")
    game_text = game_path.read_text(encoding="utf-8")

    base_secs = parse_sections(base_text)
    game_secs = parse_sections(game_text)

    # Only propagate sections marked GENERIC in the base
    generics = {sid: s for sid, s in base_secs.items() if s["kind"] == "GENERIC"}

    report: list[tuple[str, str]] = []
    new_text = game_text
    changed = False

    for sid, base_s in generics.items():
        if sid in game_secs:
            game_s = game_secs[sid]
            if game_s["kind"] == "GAME":
                report.append((STATUS_OVERRIDE, sid))
                continue
            if game_s["content"] == base_s["content"]:
                report.append((STATUS_IN_SYNC, sid))
                continue
            # Content differs — update
            report.append((STATUS_UPDATE, sid))
            new_text = replace_section(new_text, sid, base_s["content"])
            changed = True
        else:
            if add_missing:
                report.append((STATUS_ADDED, sid))
                new_text = append_section(new_text, sid, base_s["content"])
                changed = True
            else:
                report.append((STATUS_MISSING, sid))

    if changed and not dry_run:
        game_path.write_text(new_text, encoding="utf-8")

    return changed, report


# ── Output helpers ─────────────────────────────────────────────────────────────

STATUS_ICON = {
    STATUS_IN_SYNC:  "✓",
    STATUS_UPDATE:   "↑",
    STATUS_MISSING:  "?",
    STATUS_ADDED:    "+",
    STATUS_OVERRIDE: "○",
    STATUS_SKIPPED:  "—",
    STATUS_WRAPPED:  "⊙",
}

STATUS_COLOUR = {
    STATUS_IN_SYNC:  "\033[32m",   # green
    STATUS_UPDATE:   "\033[33m",   # yellow
    STATUS_MISSING:  "\033[90m",   # grey
    STATUS_ADDED:    "\033[36m",   # cyan
    STATUS_OVERRIDE: "\033[34m",   # blue
    STATUS_SKIPPED:  "\033[90m",   # grey
    STATUS_WRAPPED:  "\033[35m",   # magenta
}
RESET = "\033[0m"


def coloured(status: str, text: str, use_colour: bool) -> str:
    if not use_colour:
        return text
    return STATUS_COLOUR.get(status, "") + text + RESET


def print_report(
    agent_name: str,
    game_name: str,
    report: list[tuple[str, str]],
    *,
    changed: bool,
    mode: str,
    use_colour: bool,
    quiet: bool,
):
    noisy_statuses = (STATUS_UPDATE, STATUS_ADDED, STATUS_MISSING, STATUS_WRAPPED)
    if quiet and not any(s in noisy_statuses for s, _ in report):
        return

    label = f"[{agent_name}] {game_name}"
    if mode == "audit":
        suffix = "AUDIT"
    elif mode == "bootstrap":
        suffix = "BOOTSTRAP" if changed else "ok"
    elif mode == "dry-run":
        suffix = "DRY-RUN"
    else:
        suffix = "UPDATED" if changed else "ok"

    print(f"\n{label}  ({suffix})")
    for status, sid in report:
        icon = STATUS_ICON.get(status, " ")
        line = f"  {icon}  {status:<10} {sid}"
        print(coloured(status, line, use_colour))


# ── Main ──────────────────────────────────────────────────────────────────────

def load_manifest() -> dict:
    if not MANIFEST_PATH.exists():
        print(f"Manifest not found: {MANIFEST_PATH}", file=sys.stderr)
        sys.exit(1)
    return yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8"))


def run(args) -> int:
    manifest = load_manifest()
    use_colour = sys.stdout.isatty()

    any_drift = False
    total_changed = 0

    for agent_name, agent_cfg in manifest.get("agents", {}).items():
        if args.agent and agent_name != args.agent:
            continue

        base_rel = agent_cfg.get("base", "")
        base_path = REPO_ROOT / base_rel

        if not base_path.exists():
            if not args.quiet:
                print(f"\nWARNING: Base agent not found: {base_rel}", file=sys.stderr)
            continue

        games = agent_cfg.get("games", {})

        for game_name, game_cfg in games.items():
            if args.game and game_name != args.game:
                continue

            game_rel = (game_cfg or {}).get("path")
            if game_rel is None:
                if args.list:
                    print(f"  {agent_name:<35}  {game_name:<20}  (not created)")
                continue

            game_path = REPO_ROOT / game_rel

            if args.list:
                status = "exists" if game_path.exists() else "MISSING FILE"
                print(f"  {agent_name:<35}  {game_name:<20}  {game_rel}  [{status}]")
                continue

            if args.bootstrap:
                changed, report = bootstrap_file(
                    base_path,
                    game_path,
                    dry_run=args.dry_run,
                )
            elif args.audit:
                changed, report = sync_file(
                    base_path,
                    game_path,
                    dry_run=True,
                    add_missing=False,
                )
            else:
                changed, report = sync_file(
                    base_path,
                    game_path,
                    dry_run=args.dry_run,
                    add_missing=getattr(args, "add_missing", False),
                )

            has_drift = any(s in (STATUS_UPDATE, STATUS_MISSING) for s, _ in report)
            if has_drift:
                any_drift = True
            if changed:
                total_changed += 1

            mode = (
                "audit" if args.audit
                else "bootstrap" if args.bootstrap
                else "dry-run" if args.dry_run
                else "sync"
            )
            print_report(
                agent_name,
                game_name,
                report,
                changed=changed,
                mode=mode,
                use_colour=use_colour,
                quiet=args.quiet,
            )

    if args.list:
        return 0

    if not args.quiet:
        bar = "─" * 50
        if args.dry_run and args.bootstrap:
            print(f"\n{bar}")
            print(f"Bootstrap dry run — no files written.")
            print(f"Run with --bootstrap (no --dry-run) to apply.")
        elif args.dry_run:
            print(f"\n{bar}")
            print(f"Dry run complete. No files written.")
            print(f"Run without --dry-run to apply changes.")
        elif args.bootstrap:
            print(f"\n{bar}")
            print(f"Bootstrap complete — {total_changed} file(s) updated.")
            print(f"⊙ = wrapped as GAME-SECTION (existing content preserved)")
            print(f"+ = imported from base as GENERIC (section was absent)")
        elif args.audit:
            if any_drift:
                print(f"\n{bar}")
                print(f"Audit FAILED — drift detected. Run without --audit to sync.")
            else:
                print(f"\nAudit passed — all GENERIC sections in sync.")
        else:
            print(f"\n{bar}")
            if total_changed:
                print(f"Synced {total_changed} file(s).")
            else:
                print(f"All files already in sync.")

    return 1 if (args.audit and any_drift) else 0


def main():
    parser = argparse.ArgumentParser(
        description="Sync GENERIC sections from base agent templates to game agents.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="Show changes without writing files")
    parser.add_argument("--audit", action="store_true",
                        help="Report drift; exit code 1 if any (for CI)")
    parser.add_argument("--bootstrap", action="store_true",
                        help="Smart first-time setup: wrap existing sections as GAME-SECTION, "
                             "append missing ones as GENERIC. Use with --dry-run to preview.")
    parser.add_argument("--add-missing", action="store_true",
                        help="Append GENERIC sections missing from game agents (no header matching)")
    parser.add_argument("--list", action="store_true",
                        help="List all tracked agent–game pairs and their paths")
    parser.add_argument("--agent", metavar="NAME",
                        help="Only process this base agent name")
    parser.add_argument("--game", metavar="NAME",
                        help="Only process this game")
    parser.add_argument("--quiet", action="store_true",
                        help="Suppress per-section output; only show summary and problems")
    args = parser.parse_args()

    if args.audit and args.dry_run:
        parser.error("--audit and --dry-run are mutually exclusive")
    if args.audit and args.bootstrap:
        parser.error("--audit and --bootstrap are mutually exclusive")
    if args.bootstrap and args.add_missing:
        parser.error("--bootstrap and --add-missing are mutually exclusive")

    sys.exit(run(args))


if __name__ == "__main__":
    main()
