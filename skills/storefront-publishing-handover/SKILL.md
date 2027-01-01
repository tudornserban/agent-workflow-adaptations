---
name: storefront-publishing-handover
description: Cost-aware Stage 4 storefront publishing protocol for game-marketing: use headless CLI/API where supported, default to a structured human upload handover packet when no write API exists (e.g., itch.io page metadata/art/theme), and reserve browser/computer-use automation as an explicit opt-in alternative.
---

# Storefront Publishing Handover Protocol

## When to Use
Load when `game-marketing` reaches **Stage 4 (Publishing / Upload)** of a storefront pipeline (itch.io, Steam, etc.) after the mandatory **Stage 3 Human Visual Approval Gate** has passed.

## 1. Three-Tier Cost-Aware Publishing Hierarchy

Never default to expensive browser / computer-use automation for routine storefront uploads when a cheaper, deterministic path exists. Resolve Stage 4 strictly in this order:

| Priority | Mode (`publishing_mode`) | When to Use | Cost & Risk |
| :---: | :--- | :--- | :--- |
| **1** | `headless_cli` | Platform provides an official headless CLI or write API for the target operation (e.g., `butler push` for itch.io game builds/channels; `steamcmd` for Steam depots). | Zero computer-use tokens; fast, repeatable, CI-ready. |
| **2 (Default)** | `human_handover` | Platform has **no** public write API for store metadata, cover art, screenshots, or theme editing (e.g., itch.io Edit Game & Edit Theme; Steamworks Store Page graphical assets/copy). | Zero computer-use tokens; ~2–3 minutes of clean drag-and-drop by the human creator using numbered files and copy-paste blocks. |
| **3 (Opt-In)** | `browser_automation` | Human **explicitly requests** full end-to-end browser/computer-use automation (e.g., batch updates across many titles or hands-free demo). | High token cost; requires explicit opt-in **after** Stage 3 visual approval and strict visibility lock. |

### Platform Reality Reference
- **itch.io:**
  - **Builds / Channels (`headless_cli`):** Use `skills/itch-butler-release/SKILL.md` and `workflow/templates/push_itch_butler.sh` (`butler push <build_dir> <user>/<game>:<channel>` — supports delta patches, validation, and CI/CD). This is the primary workflow for routine game updates.
  - **Storefront Copy, Cover, Header Banner, Background, Screenshots, Theme Hexes (`human_handover` default):** itch.io has **no** official write API and `butler` cannot edit page metadata or themes. Deliver the Human Upload Handover Packet unless the human explicitly opts into `browser_automation` as backup.
- **Steam (Steamworks):**
  - **Depots / Builds (`headless_cli`):** Use `steamcmd` + VDF build scripts.
  - **Store Capsules, Screenshots, Description, Tags (`human_handover` default):** Deliver numbered capsule/screenshot files + copy-paste metadata packet unless explicitly asked otherwise.

## 2. Human Upload Handover Packet Contract (`human_handover`)

When `publishing_mode` resolves to `human_handover`, produce two concrete deliverables in the project's `docs/marketing/` directory:

### A. Numbered Upload-Ready Folder (`docs/marketing/upload_ready/`)
Copy approved visual assets into `docs/marketing/upload_ready/` with **zero-padded sequential prefixes and exact dimensions** so the creator can upload top-to-bottom without hunting:
- `01_cover_630x500.png`
- `02_header_banner_960x250.png`
- `03_page_background_1920x1080.jpg`
- `04_embed_bg_1280x720.png` *(HTML5/WebGL click-to-play Embed Background matching the default `1280×720` viewport; keep the center zone uncluttered and softly dimmed behind itch.io's centered **Run game** button)*
- `05_screenshot_1_<slug>_1280x720.png`
- `06_screenshot_2_<slug>_1280x720.png`
- *(continue sequentially for all approved screenshots)*

### B. Versioned Handover Guide (`docs/marketing/<platform>_upload_handover_vX.Y.md`)
Must include:
1. **Direct Clickable Links:** Live game URL, Creator Dashboard URL, and exact navigation path (e.g., `Edit game` and `View page → Edit theme`).
2. **Visibility Guardrail Banner:** Explicit reminder of the intended visibility setting (e.g., *"Keep Visibility = Restricted"*).
3. **Upload-Order File Table:** Clickable `file://` links to `docs/marketing/upload_ready/*` mapped 1:1 to each form slot (Cover, Embed Background + default viewport `1280×720` for HTML5, Screenshots 1–N, Header Banner, Background + alignment/repeat settings).
4. **Copy-Paste Metadata & Theme Hexes:** Exact code-fenced blocks for Title, ≤100-char Tagline, Genre, comma-separated Tags, Theme Editor hex values (BG / BG2 / Text / Link / Button), and full formatted Description.
5. **Optional Headless Build Command:** Ready-to-run `butler push` (or `steamcmd`) snippet for the playable build archive when a local build exists.

## 3. Opt-In Browser Automation Guardrails (`browser_automation`)

Only execute when the human explicitly requests automated browser upload:
1. Require explicit Stage 3 approval of all copy, theme hexes, and visual assets first.
2. Stage approved files in the browser subagent's upload sandbox (`browser_sandbox/uploads/`).
3. **Never change visibility** (`Draft` / `Restricted` / `Public`) unless the human explicitly instructs a visibility transition.
4. Visually verify the saved live page and report exact changes made.
