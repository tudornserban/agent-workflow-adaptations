#!/usr/bin/env bash
# Portable AgentWorkflowAdaptations itch.io butler release helper.
# Copy to <repo>/scripts/push_itch_butler.sh and customize defaults below.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROJECT_YAML="$REPO_ROOT/workflow/project.yaml"

# Defaults (override via env vars or CLI flags)
ITCH_TARGET="${ITCH_TARGET:-}"
CHANNEL="${ITCH_CHANNEL:-html5}"
BUILD_DIR="${ITCH_BUILD_DIR:-$REPO_ROOT/dist/itch-web}"
EXPORT_SCRIPT="${ITCH_EXPORT_SCRIPT:-$REPO_ROOT/scripts/export_itch_web.sh}"
VERSION="${ITCH_VERSION:-}"
MODE="dry-run"
RUN_BUILD=0

usage() {
  cat << 'EOF'
Usage: push_itch_butler.sh [options]

Modes (default: --dry-run):
  --dry-run            Validate butler, build directory, and auth; print push command without uploading.
  --status             Query live itch.io channel status via `butler status` (read-only).
  --push               Push build directory to itch.io via `butler push` (requires explicit intent).

Options:
  --build              Run the project export script before validating/pushing.
  --target USER/GAME   itch.io target slug (auto-derived from workflow/project.yaml page_url if omitted).
  --channel NAME       itch.io channel name (default: html5).
  --dir PATH           Build directory to push (default: dist/itch-web).
  --version VER        Version string passed to `butler push --userversion` (optional).
  -h, --help           Show this help.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) MODE="dry-run"; shift ;;
    --status) MODE="status"; shift ;;
    --push) MODE="push"; shift ;;
    --build) RUN_BUILD=1; shift ;;
    --target) ITCH_TARGET="$2"; shift 2 ;;
    --channel) CHANNEL="$2"; shift 2 ;;
    --dir) BUILD_DIR="$2"; shift 2 ;;
    --version) VERSION="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "ERROR: Unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

# Auto-derive USER/GAME from workflow/project.yaml (feedback_hub.adapters.itch_io.page_url) if not set
if [[ -z "$ITCH_TARGET" && -f "$PROJECT_YAML" ]]; then
  ITCH_TARGET=$(python3 -c 'import re, sys; t = open(sys.argv[1], encoding="utf-8").read(); m = re.search(r"page_url:\s*[\"\x27]?https?://([^./\"\x27]+)\.itch\.io/([^/\s\"\x27]+)", t); print(f"{m.group(1)}/{m.group(2)}" if m else "")' "$PROJECT_YAML")
fi

if [[ -z "$ITCH_TARGET" ]]; then
  echo "ERROR: Could not determine itch.io target (USER/GAME). Pass --target USER/GAME or set feedback_hub.adapters.itch_io.page_url in workflow/project.yaml." >&2
  exit 2
fi

if ! command -v butler >/dev/null 2>&1; then
  echo "ERROR: itch.io 'butler' CLI not found on PATH." >&2
  echo "Install native macOS arm64 binary from https://broth.itch.zone/butler/darwin-arm64/LATEST/archive/default" >&2
  exit 1
fi

if [[ "$RUN_BUILD" -eq 1 ]]; then
  if [[ ! -f "$EXPORT_SCRIPT" ]]; then
    echo "ERROR: Export script not found: $EXPORT_SCRIPT" >&2
    exit 1
  fi
  echo "[butler-workflow] Running export script: $EXPORT_SCRIPT"
  bash "$EXPORT_SCRIPT"
fi

TARGET_SPEC="${ITCH_TARGET}:${CHANNEL}"
echo "[butler-workflow] Butler version : $(butler -V 2>&1 | head -n 1)"
echo "[butler-workflow] Target channel : $TARGET_SPEC"
echo "[butler-workflow] Build dir      : $BUILD_DIR"

has_auth() {
  [[ -n "${BUTLER_API_KEY:-}" ]] || [[ -f "$HOME/.config/itch/butler_creds" ]] || [[ -f "$HOME/Library/Application Support/itch/butler_creds" ]]
}

if [[ "$MODE" == "status" ]]; then
  if ! has_auth; then
    echo "ERROR: Not authenticated with butler. Run 'butler login' once or set BUTLER_API_KEY." >&2
    exit 1
  fi
  exec butler status "$TARGET_SPEC"
fi

if [[ ! -d "$BUILD_DIR" ]]; then
  echo "ERROR: Build directory does not exist: $BUILD_DIR (run with --build or export first)" >&2
  exit 1
fi

if [[ "$CHANNEL" == "html5" && ! -f "$BUILD_DIR/index.html" ]]; then
  echo "ERROR: Channel is 'html5' but $BUILD_DIR/index.html is missing." >&2
  exit 1
fi

echo "[butler-workflow] Validating build directory with 'butler validate'..."
butler validate "$BUILD_DIR"

PUSH_CMD=(butler push "$BUILD_DIR" "$TARGET_SPEC")
if [[ -n "$VERSION" ]]; then
  PUSH_CMD+=(--userversion "$VERSION")
fi

if [[ "$MODE" == "dry-run" ]]; then
  if has_auth; then
    echo "[butler-workflow] Auth status    : READY (credentials found)"
  else
    echo "[butler-workflow] Auth status    : NOT LOGGED IN (run 'butler login' once or export BUTLER_API_KEY)"
  fi
  echo "[butler-workflow] Dry-run OK. Command ready to run:"
  printf '  %q' "${PUSH_CMD[@]}"
  printf '\n'
  exit 0
fi

if ! has_auth; then
  echo "ERROR: Not authenticated with butler. Run 'butler login' once in your terminal or set BUTLER_API_KEY." >&2
  exit 1
fi

echo "[butler-workflow] Pushing build to itch.io..."
"${PUSH_CMD[@]}"
echo "[butler-workflow] Push complete: $TARGET_SPEC"
