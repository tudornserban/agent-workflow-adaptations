# Agent Sync System

Separate agent files per game + a propagation script that keeps generic sections in sync across all of them. No runtime inheritance, no fragile dependencies — just plain markdown files with opt-in sync markers.

## The Problem

Base agent templates define generic behaviour (production workflow, skills list, constraint rules). Game agents customise those templates. When you improve the base — add a skill, tighten a constraint, fix a workflow step — you want that change to propagate to every game agent automatically, without touching game-specific content.

## How It Works

Sections in agent files are wrapped in HTML comment markers:

```markdown
<!-- GENERIC-SECTION: mandatory-skills -->
## Mandatory Skills

1. **`visual-asset-production`** — Primary production skill
...
<!-- END-SECTION: mandatory-skills -->
```

The sync script reads the base agent's `GENERIC-SECTION` blocks and propagates them to all game agents listed in the manifest. Game agents can opt out of syncing a specific section by changing its marker to `GAME-SECTION`:

```markdown
<!-- GAME-SECTION: mandatory-skills -->
## Mandatory Skills

1. **`visual-asset-production`** — Primary production skill
2. **`zodiacwars-faction-palette`** — Game-specific palette checker  ← override
...
<!-- END-SECTION: mandatory-skills -->
```

Content **without markers** is never touched by the script.

## Marker Convention

| Marker | In base agent | In game agent |
|--------|--------------|---------------|
| `GENERIC-SECTION` | Marks content that CAN be synced | Will be overwritten by base's version |
| `GAME-SECTION` | Not used in base | Game-specific override — never synced |
| *(no marker)* | Template / placeholder content | Game-specific content — never touched |

### Section ID Format

Section IDs are lowercase slugs: `mandatory-skills`, `production-workflow`, `what-you-do-not-do`, `skills`, `gap-categories`. Pick descriptive names that are unique within the file.

## Script Usage

The script lives at `AgentWorkflowAdaptations/tools/sync-agents.py`. Paths in the manifest are relative to the workspace root (`Work/Separate/`).

```bash
# Check what would change (safe, no writes)
python AgentWorkflowAdaptations/tools/sync-agents.py --dry-run

# Apply all pending syncs
python AgentWorkflowAdaptations/tools/sync-agents.py

# Show drift report (exits 1 if any drift — useful in CI)
python AgentWorkflowAdaptations/tools/sync-agents.py --audit

# Sync only one agent type
python AgentWorkflowAdaptations/tools/sync-agents.py --agent visual-asset-agent

# Sync only one game
python AgentWorkflowAdaptations/tools/sync-agents.py --game ZodiacWars

# Add missing GENERIC sections to game agents (appends at end of file)
python AgentWorkflowAdaptations/tools/sync-agents.py --add-missing

# List all tracked agents and their sync status
python AgentWorkflowAdaptations/tools/sync-agents.py --list

# Combine flags
python AgentWorkflowAdaptations/tools/sync-agents.py --dry-run --game AscendantExpanse --agent visual-asset-agent
```

### Requires

```bash
pip install pyyaml
```

## Workflow: Updating a Generic Section

1. Edit the section in the base agent (`AgentWorkflowAdaptations/agents/<agent>.md`).
2. Run `--dry-run` to preview the diff across all games.
3. Run without flags to apply.
4. Commit the base agent AND all updated game agents together (or defer commits while **`GIT_ENABLED`** is `false` in `AgentWorkflowAdaptations/workflow-flags.yaml` — see `docs/GIT_WORKFLOW_POLICY.md`).

## Workflow: Adding a New Generic Section to the Base

1. Add the section to the base agent, wrapped in `GENERIC-SECTION` markers.
2. Run `--add-missing --dry-run` to see which game agents are missing it.
3. Run `--add-missing` to append it to those agents (at end of file).
4. Move the appended section to the right place in each game agent if order matters.
5. Commit all changes.

## Workflow: Creating a New Game Agent from Base

1. Copy the base agent to the game's `.cursor/agents/` directory.
2. Fill in the `<!-- SPECIALISE: ... -->` placeholder sections.
3. Add the game agent path to `AgentWorkflowAdaptations/tools/agent-manifest.yaml`.
4. Run `--audit` to confirm GENERIC sections are in sync.

## Workflow: Game Agent Needs to Override a Generic Section

1. In the game agent, change the section's opening marker from `GENERIC-SECTION` to `GAME-SECTION`.
2. Edit the content freely.
3. The script will now skip this section permanently.

## What Gets Marked GENERIC vs Not

### GENERIC (safe to sync automatically)
- Mandatory skills list
- Production workflow (step-by-step)
- "What You Do NOT Do" constraints
- Skills reference list
- Gap categories and schema (strategic agent)
- State machine definition (workflow architect)
- Audit checklists (workflow architect)
- Anti-patterns (workflow architect)

### Not marked (game customises these)
- Frontmatter (`name:`, `description:`, `model:`)
- Opening identity paragraph ("You are the X Agent for Y game")
- Primary reference documents (game-specific paths)
- Asset types / animation types / audio categories (game may have different types)
- Art direction constraints (game-specific style rules)
- Shared universe protocol (game-specific)
- Output locations (game-specific paths)
- Game-specific knowledge base facts (strategic agent)

## Manifest

`AgentWorkflowAdaptations/tools/agent-manifest.yaml` maps base agent names to game agent file paths. Paths are relative to the workspace root. Set `path: null` for agents not yet created for a game.

## Audit in CI (Optional)

Add to your pre-commit or CI script:

```bash
python AgentWorkflowAdaptations/tools/sync-agents.py --audit --quiet
```

Exits 0 if all GENERIC sections are in sync or game-overridden. Exits 1 on any unintended drift.
