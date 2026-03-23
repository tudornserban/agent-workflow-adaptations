# Workspace Git remotes and dependencies

**Agent Git gate:** Mutating Git from agents is controlled by **`GIT_ENABLED`** in **`AgentWorkflowAdaptations/workflow-flags.yaml`** (see **`AgentWorkflowAdaptations/docs/GIT_WORKFLOW_POLICY.md`**). Deferred actions are logged under **`AgentWorkflowAdaptations/logs/git-deferred-actions.log`**.

Single reference for Behaviour Machine / Separate layout: where each project lives on GitLab, how to clone, and how **CoreEngine** and **Godot** fit in.

## GitLab URLs

| Local path (in this workspace) | GitLab project |
|-------------------------------|----------------|
| `GameSeeds/AscendantExpanse` | `gamedev4680743/behaviour-machine-games/ascendant-expanse` |
| `GameSeeds/DynamicGO` | `gamedev4680743/behaviour-machine-games/dynamic-go` |
| `GameSeeds/RationalInsanity` | `gamedev4680743/behaviour-machine-games/rational-insanity` |
| `GameSeeds/SwordDistrict` | `gamedev4680743/behaviour-machine-games/sword-district` |
| `GameSeeds/ZodiacWars` | `gamedev4680743/behaviour-machine-games/zodiac-wars` |
| `VenusWars` | `gamedev4680743/behaviour-machine-games/VenusWars` |
| `CoreEngine` | `gamedev4680743/coreengine` |
| `Apps/MouthPiece` | `gamedev4680743/apps/mouthpiece` |
| `GodotShared` | `gamedev4680743/godotshared` |
| `AgentWorkflowAdaptations` | `gamedev4680743/agent-workflow-adaptations` |

SSH remote form: `git@gitlab.com:<path>.git`  
HTTPS: `https://gitlab.com/<path>.git`

## Recommended clone layout (CoreEngine consumers)

**ZodiacWars** and **RationalInsanity** embed CoreEngine via CMake `add_subdirectory`. CMake resolves:

1. `../../CoreEngine` — when the game sits under `.../GameSeeds/<game>/` next to a shared `CoreEngine` folder (this workspace).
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

## Godot

- **SwordDistrict** is Godot **4.4** (`project.godot`). CI should use a Godot 4.x image or a pinned headless export; extend `.gitlab-ci.yml` when the runner has Godot installed.

## DynamicGO (CMake + FetchContent)

- Pulls **Raylib**, **GoogleTest**, **Asio**, **Crow** via CMake `FetchContent` — no separate Git submodule for those.
- Deployment host and SSH key paths are **not** committed; use CI variables and local `.env` only.

## MouthPiece (Android)

- Standard Gradle project; keep `local.properties` and keystores out of git (see `.gitignore`).

## Ops (from workspace `.env`)

- Deployment server IP and SSH key path live in **`.env`** (gitignored). Do not commit PATs, SSH private keys, or `https://…:token@…` remotes—use `git@gitlab.com:…` plus ssh-agent or a credential helper after the first push.

## Scripts

- `Separate/tools/workspace-git-bootstrap.sh` (this multi-repo workspace, not inside a single project clone) — sets `origin` to SSH URLs after the first authenticated push.
