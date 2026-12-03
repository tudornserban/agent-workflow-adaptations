# Workspace Git Remotes, Canonical GitHub Hosting & Dependencies

## Agent Git Gate
Mutating Git operations are controlled by `effective_GIT_ENABLED` (see [`GIT_WORKFLOW_POLICY.md`](GIT_WORKFLOW_POLICY.md)).

## `AgentWorkflowAdaptations` Hosting & Consumption
- **Canonical GitHub repo (single source of truth):** `https://github.com/tudornserban/agent-workflow-adaptations.git` (`main`) — used by PRs, standalone clones, `.gitmodules`, GitHub Actions, and bootstrap lockfiles without local SSH host aliases.
- **Optional GitLab mirror:** `git@gitlab-game:gamedev4680743/agent-workflow-adaptations.git` (`main`) — synced from GitHub `main` when desired.
- **Consumer discovery order:** `--workflow-root` → `$AGENT_WORKFLOW_ROOT` → `external/AgentWorkflowAdaptations` → `../../AgentWorkflowAdaptations` → `../AgentWorkflowAdaptations`.
- **Bootstrap option:** `python3 scripts/workflow.py --bootstrap` clones/checks out the commit pinned in `workflow/workflow.lock.json` from the canonical GitHub repository.

## Portfolio Repositories

> **Policy:** GitHub (`host: github`, `mr_mode: gh_cli`) is the target canonical single source of truth across all projects; legacy GitLab remotes below remain optional mirrors during migration.

| Local Path (`Separate/`) | Project Type | Canonical Target / Existing Remotes | Stack |
|--------------------------|--------------|-------------------------------------|-------|
| `AgentWorkflowAdaptations` | engine | GitHub `tudornserban/agent-workflow-adaptations` (canonical) + GitLab mirror | Python 3.10+ stdlib, MCP |
| `CoreEngine` | `library` | GitHub `tudornserban/coreengine` (canonical) + GitLab mirror | C++17, CMake, Ninja, CTest |
| `GameSeeds/RiotJam` | `game` | GitHub + `external/coreengine` submodule | C++17, CoreEngine |
| `GameSeeds/ChooseYourDestiny` | `game` | GitHub + `external/CoreEngine` submodule | C++17, UE 5.8, CoreEngine |
| `GameSeeds/DynamicGO` | `game` | GitHub target (legacy GitLab `gamedev4680743/behaviour-machine-games/dynamic-go` mirror) | C++17, CoreEngine, Raylib, Web TS, Godot 4 |
| `GameSeeds/ZodiacWars` | `game` | GitHub target (legacy GitLab `gamedev4680743/behaviour-machine-games/zodiac-wars` mirror) | C++17, CoreEngine, Raylib, Godot 4 |
| `GameSeeds/misspellcasters` | `game` | GitHub + `external/coreengine` submodule | C++17, CoreEngine, Godot 4 |
| `GameSeeds/AscendantExpanse` | `game` | GitHub target (legacy GitLab `gamedev4680743/behaviour-machine-games/ascendant-expanse` mirror) | C++17, CoreEngine, Raylib |
| `GameSeeds/SwordDistrict` | `game` | GitHub target (legacy GitLab `gamedev4680743/behaviour-machine-games/sword-district` mirror) | Godot 4.4, GDScript, C++17, CoreEngine |
| `GameSeeds/VenusWars` | `game` | GitHub target (legacy GitLab `gamedev4680743/behaviour-machine-games/VenusWars` mirror) | C++17, CoreEngine, CMake |
| `GameSeeds/RationalInsanity` | `game` | GitHub `tudornserban/rationalinsanity` (canonical) + GitLab mirror | C++17, CoreEngine (pinned lockfile) |
| `Apps/MouthPiece` | `android` | GitHub target (legacy GitLab `gamedev4680743/apps/mouthpiece` mirror) | Kotlin, Jetpack Compose, Gradle |

## MCP Servers
- **Personal memory (`memory`):** Live MCP server (`memory_core`, `memory_search`, `memory_get`, `memory_propose`, `taste_profile`, `taste_rank`, `taste_log_choice`).
- **Workspace workflow (`workspace-agent`):** [`mcp/workspace_agent_mcp/README.md`](../mcp/workspace_agent_mcp/README.md).
