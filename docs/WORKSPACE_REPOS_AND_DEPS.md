# Workspace Git Remotes, Public Mirror & Dependencies

## Agent Git Gate
Mutating Git operations are controlled by `effective_GIT_ENABLED` (see [`GIT_WORKFLOW_POLICY.md`](GIT_WORKFLOW_POLICY.md)).

## `AgentWorkflowAdaptations` Hosting & Consumption
- **Primary GitLab remote (`origin`):** `git@gitlab-game:gamedev4680743/agent-workflow-adaptations.git` (`main`)
- **Public GitHub mirror (`github`):** `https://github.com/tudornserban/agent-workflow-adaptations.git` (`main`) — used by standalone clones, `.gitmodules`, GitHub Actions, and GitLab CI without local SSH host aliases.
- **Consumer discovery order:** `--workflow-root` → `$AGENT_WORKFLOW_ROOT` → `external/AgentWorkflowAdaptations` → `../../AgentWorkflowAdaptations` → `../AgentWorkflowAdaptations`.
- **Bootstrap option:** `python3 scripts/workflow.py --bootstrap` clones/checks out the commit pinned in `workflow/workflow.lock.json` from the public GitHub mirror.

## Portfolio Repositories

| Local Path (`Separate/`) | Project Type | Primary Host / Remote | Stack |
|--------------------------|--------------|-----------------------|-------|
| `AgentWorkflowAdaptations` | engine | GitLab `gamedev4680743/agent-workflow-adaptations` + GitHub `tudornserban/agent-workflow-adaptations` | Python 3.10+ stdlib, MCP |
| `CoreEngine` | `library` | GitHub `tudornserban/coreengine` + GitLab `gamedev4680743/coreengine` | C++17, CMake, Ninja, CTest |
| `GameSeeds/RiotJam` | `game` | GitHub + `external/coreengine` submodule | C++17, CoreEngine |
| `GameSeeds/ChooseYourDestiny` | `game` | GitHub + `external/CoreEngine` submodule | C++17, UE 5.8, CoreEngine |
| `GameSeeds/DynamicGO` | `game` | GitLab `gamedev4680743/behaviour-machine-games/dynamic-go` | C++17, CoreEngine, Raylib, Web TS, Godot 4 |
| `GameSeeds/ZodiacWars` | `game` | GitLab `gamedev4680743/behaviour-machine-games/zodiac-wars` | C++17, CoreEngine, Raylib, Godot 4 |
| `GameSeeds/misspellcasters` | `game` | GitHub + `external/coreengine` submodule | C++17, CoreEngine, Godot 4 |
| `GameSeeds/AscendantExpanse` | `game` | GitLab `gamedev4680743/behaviour-machine-games/ascendant-expanse` | C++17, CoreEngine, Raylib |
| `GameSeeds/SwordDistrict` | `game` | GitLab `gamedev4680743/behaviour-machine-games/sword-district` | Godot 4.4, GDScript, C++17, CoreEngine |
| `GameSeeds/VenusWars` | `game` | GitLab `gamedev4680743/behaviour-machine-games/VenusWars` | C++17, CoreEngine, CMake |
| `GameSeeds/RationalInsanity` | `game` | GitHub `tudornserban/rationalinsanity` + GitLab sync | C++17, CoreEngine (pinned lockfile) |
| `Apps/MouthPiece` | `android` | GitLab `gamedev4680743/apps/mouthpiece` | Kotlin, Jetpack Compose, Gradle |

## MCP Servers
- **Personal memory (`memory`):** Live MCP server (`memory_core`, `memory_search`, `memory_get`, `memory_propose`, `taste_profile`, `taste_rank`, `taste_log_choice`).
- **Workspace workflow (`workspace-agent`):** [`mcp/workspace_agent_mcp/README.md`](../mcp/workspace_agent_mcp/README.md).
