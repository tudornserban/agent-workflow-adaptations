# Workspace Git remotes and dependencies

**Agent Git gate:** Mutating Git from agents is controlled by **`GIT_ENABLED`** in **`AgentWorkflowAdaptations/workflow-flags.yaml`** (see **`AgentWorkflowAdaptations/docs/GIT_WORKFLOW_POLICY.md`**). Deferred actions are logged under **`AgentWorkflowAdaptations/logs/git-deferred-actions.log`**.

Single reference for Behaviour Machine / Separate layout: where each project lives on GitLab, how to clone, and how **CoreEngine** and **Godot** fit in.

## Agentic MCP (Cursor)

- **Server:** [`mcp/workspace_agent_mcp/server.py`](../mcp/workspace_agent_mcp/server.py) — KB search/get, handoff validation, audit append, profiler tools.
- **Setup:** [`mcp/workspace_agent_mcp/README.md`](../mcp/workspace_agent_mcp/README.md) — Python 3.10+, `SEPARATE_WORKSPACE_ROOT`, Cursor JSON snippet.

## GitLab HTTPS vs deployment SSH

| Credential | Typical `.env` vars | Used for |
|------------|---------------------|----------|
| **GitLab** | `GITLAB_USERNAME`, `GITLAB_PAT` | `git clone` / `git push` over **HTTPS** to `gitlab.com`. Prefer the **`tools/git-credential-gitlab-env.sh`** helper so the PAT is not stored in remote URLs. See **`tools/README.md`**. |
| **Hetzner / production** | `SSH_KEY` (e.g. repo `game` file), `DEPLOYMENT_SERVER` | **`ssh`**, **`rsync`**, **`scp`** to the game server — **not** for GitLab. |

Do not use the deployment private key as your Git identity for GitLab; keep PAT + HTTPS (or a **separate** SSH key registered in GitLab) for repository access.

**SSH host aliases:** use **`game`** for the deployment server and **`gitlab-game`** for GitLab Git URLs (`git@gitlab-game:…`). Same key may be used for both only as a stopgap — see **`docs/INFRA_TODO.md`**.

## GitLab URLs

| Local path (in this workspace) | GitLab project |
|-------------------------------|----------------|
| `portal` | `gamedev4680743/gameseeds-portal` |
| `tools` | `gamedev4680743/separate-workspace-tools` |
| `GameSeeds/AscendantExpanse` | `gamedev4680743/behaviour-machine-games/ascendant-expanse` |
| `GameSeeds/DynamicGO` | `gamedev4680743/behaviour-machine-games/dynamic-go` |
| `GameSeeds/RationalInsanity` | `gamedev4680743/behaviour-machine-games/rational-insanity` |
| `GameSeeds/SwordDistrict` | `gamedev4680743/behaviour-machine-games/sword-district` |
| `GameSeeds/ZodiacWars` | `gamedev4680743/behaviour-machine-games/zodiac-wars` |
| `GameSeeds/VenusWars` | `gamedev4680743/behaviour-machine-games/VenusWars` |
| `CoreEngine` | `gamedev4680743/coreengine` |
| `Apps/MouthPiece` | `gamedev4680743/apps/mouthpiece` |
| `GodotShared` | `gamedev4680743/godotshared` |
| `AgentWorkflowAdaptations` | `gamedev4680743/agent-workflow-adaptations` |

SSH remote form: `git@gitlab.com:<path>.git` or, with a GitLab-only SSH host alias, `git@gitlab-game:<path>.git` (see **`docs/INFRA_TODO.md`**).  
HTTPS: `https://gitlab.com/<path>.git`

## Recommended clone layout (CoreEngine consumers)

**ZodiacWars**, **RationalInsanity**, **VenusWars**, and **AscendantExpanse** embed CoreEngine via CMake `add_subdirectory`. CMake resolves:

1. `../../CoreEngine` — when the game sits under `.../GameSeeds/<game>/` next to a shared `CoreEngine` folder (this workspace or submodule umbrella).
2. `../CoreEngine` — when you clone the game repo and clone **coreengine** as a **sibling** directory (typical single-repo checkout).

Example (flat, two repos):

```text
~/dev/
  CoreEngine/          # clone gamedev4680743/coreengine
  ZodiacWars/          # clone behaviour-machine-games/zodiac-wars
```

Override anytime: `cmake -DCOREENGINE_ROOT=/path/to/CoreEngine ...`.

## CoreEngine

- **Remote:** [coreengine](https://gitlab.com/gamedev4680743/coreengine) (`gamedev4680743/coreengine`).
- Shared C++ RTS core; games link the `coreengine` static library.

### Submodule?

**No game repo currently lists CoreEngine (or GodotShared) as a Git submodule** (no `.gitmodules` in consumers). Standalone checkout is supported by **CMake path discovery** and **manual clone**:

| Game | CoreEngine resolution |
|------|------------------------|
| ZodiacWars, RationalInsanity, VenusWars | `../../CoreEngine` (under `…/GameSeeds/<game>/` next to workspace `CoreEngine/`) or `../CoreEngine` (flat: game repo and CoreEngine as siblings). Override: `-DCOREENGINE_ROOT`. |
| AscendantExpanse | Same as above (aligned with the other seeds). Override: `-DCOREENGINE_ROOT`. |
| DynamicGO, SwordDistrict, MouthPiece | Do not embed CoreEngine in CMake the same way (different stacks). |

To get a **one-command** clone with CoreEngine inside the game tree, you would add a submodule (for example `ThirdParty/CoreEngine`) and set `COREENGINE_ROOT` / CMake `add_subdirectory` to that path — not set up today.

## GodotShared

- **Remote:** [godotshared](https://gitlab.com/gamedev4680743/godotshared) (`gamedev4680743/godotshared`).
- **Not a submodule** in SwordDistrict, DynamicGO, or other Godot projects here. **`GodotShared/SETUP.md`** describes **copying** shared addons (e.g. GUT) into each game’s `addons/` folder. Optional future improvement: submodule at `addons/godotshared` or a thin wrapper script — not wired in-repo yet.

## Godot

- **SwordDistrict** is Godot **4.4** (`project.godot`). CI should use a Godot 4.x image or a pinned headless export; extend `.gitlab-ci.yml` when the runner has Godot installed.

## DynamicGO (CMake + FetchContent)

- Pulls **Raylib**, **GoogleTest**, **Asio**, **Crow** via CMake `FetchContent` — no separate Git submodule for those.
- Deployment host and SSH key paths are **not** committed; use CI variables and local `.env` only.

## MouthPiece (Android)

- Standard Gradle project; keep `local.properties` and keystores out of git (see `.gitignore`).

## Ops (from workspace `.env`)

- Deployment server IP and SSH key path live in **`.env`** (gitignored). Do not commit PATs, SSH private keys, or `https://…:token@…` remotes—use `git@gitlab.com:…` plus ssh-agent or a credential helper after the first push.

## Umbrella repository (one repo, submodule links)

To replicate the full workspace tree with **links** to each existing GitLab project, use a parent repo whose only job is **submodules** at the same paths as Separate, with **VenusWars** under **`GameSeeds/VenusWars`**.

- **Bootstrap:** `tools/separate-unified-umbrella/bootstrap.sh` from the **`separate-workspace-tools`** clone at **`Separate/tools/`** — run in an empty directory (or fresh `git init`) to register all submodules.
- **Details:** `tools/separate-unified-umbrella/README.md` in the same repo.
- **Build note:** The VenusWars CMake project resolves **CoreEngine** from `../../CoreEngine` when checked out as `GameSeeds/VenusWars`, or `../CoreEngine` when the game repo sits next to CoreEngine (flat clone).

## Scripts (`tools` repository)

- Clone: `git@gitlab.com:gamedev4680743/separate-workspace-tools.git` → check out as **`Separate/tools`** next to the other repos (or set **`WORKSPACE_ROOT`** when running scripts from another path).
- **`workspace-git-bootstrap.sh`** — sets `origin` to SSH URLs for each repo under the workspace root after the first authenticated push.
- **`separate-unified-umbrella/bootstrap.sh`** — create the submodule umbrella layout (see above); includes **`portal`** and **`tools`** submodules when using the current script.

## Catalog site (`portal` repository)

- Clone: `gamedev4680743/gameseeds-portal` → **`Separate/portal`**. Build and deploy: **`portal/docs/PORTAL_AND_PAGES.md`**.
