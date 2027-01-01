---
name: itch-butler-release
description: Headless itch.io build-push workflow using itch.io butler CLI for routine game updates (HTML5, Windows, macOS, Linux), keeping storefront copy/art/theme on human handover (with browser automation as backup).
---

# itch.io Butler Build-Push Workflow

## When to Use
Load whenever pushing a new playable build (HTML5 web export, desktop build, hotfix, or playtest update) to an existing itch.io project. Most releases only update the **playable build** (fast, headless `butler push`); storefront copy, cover/banner/background art, screenshots, and theme edits remain under `skills/storefront-publishing-handover/SKILL.md` (`human_handover` default, `browser_automation` backup).

## 1. Install & One-Time Auth (macOS / Linux / CI)
- **macOS (Apple Silicon / Intel):** Install from itch.io's official Broth CDN (note: Homebrew's `butler` cask is a different app by ManyTricks — do **not** use `brew install --cask butler`):
  ```bash
  # Apple Silicon: darwin-arm64 | Intel: darwin-amd64
  mkdir -p ~/.local/lib/butler ~/.local/bin
  curl -fsSL "https://broth.itch.zone/butler/darwin-arm64/LATEST/archive/default" -o /tmp/butler.zip
  unzip -qo /tmp/butler.zip -d ~/.local/lib/butler && rm -f /tmp/butler.zip
  chmod +x ~/.local/lib/butler/butler && ln -sf ~/.local/lib/butler/butler ~/.local/bin/butler
  butler -V
  ```
- **Local Auth (one-time interactive login):** Run `butler login` in your terminal (opens browser OAuth once and stores credentials in `~/.config/itch/butler_creds`).
- **Headless CI Auth:** Set `BUTLER_API_KEY` environment variable from itch.io → Account Settings → API keys.

## 2. Standard Channel Naming
| Platform | Recommended Channel | Notes |
| :--- | :--- | :--- |
| HTML5 / WebGL | `html5` | Upload the unpacked directory containing `index.html` (never a double-zipped folder); tick *"This file will be played in the browser"* once on itch.io. |
| Windows | `windows` | Unpacked directory or executable bundle. |
| macOS | `macos` | `.app` bundle directory. |
| Linux | `linux` | Unpacked directory with executable permissions preserved. |

## 3. Safe Push Protocol (Preflight → Dry-Run → Confirmed Push)
Use the portable template at `workflow/templates/push_itch_butler.sh` (copied to `<repo>/scripts/push_itch_butler.sh`):

1. **Preflight & Dry-Run (always safe, zero network mutation):**
   ```bash
   bash scripts/push_itch_butler.sh --dry-run
   ```
   Verifies `butler` is installed, target `<user>/<game>:<channel>` resolves cleanly, build directory exists (with `index.html` for `html5`), `butler validate <build_dir>` passes, and prints the exact push command.
2. **Check Live Channel Status (read-only, requires auth):**
   ```bash
   bash scripts/push_itch_butler.sh --status
   ```
3. **Confirmed Headless Push (`external_publishing` gate — requires explicit human request):**
   ```bash
   bash scripts/push_itch_butler.sh --push --version v2.2.1
   ```
   Add `--build` to run the project's local export script first (`bash scripts/push_itch_butler.sh --build --push --version v2.2.1`).

## 4. Guardrails
- **Never auto-push** to itch.io without explicit human approval (`external_publishing` hard-escalate domain).
- **Never change page visibility** — `butler push` updates only the target build channel and preserves existing Restricted / Draft / Public visibility.
- **No secrets in repo:** Never store `BUTLER_API_KEY` or `butler_creds` in git or project YAML.
