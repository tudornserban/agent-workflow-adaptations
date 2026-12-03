# Git Workflow Policy (`GIT_ENABLED` & Feature-Branch MR/PR)

## 1. Fail-Safe `GIT_ENABLED` Kill-Switch

Mutating Git operations (`commit`, `push`, `merge`, `rebase`, `tag`, `reset`, `submodule update`) are gated by **strict fail-safe AND semantics** across three layers:

```text
effective_GIT_ENABLED =
    env(AGENT_WORKFLOW_GIT_ENABLED)          # false|0|no|off disables without dirtying tracked files
AND AgentWorkflowAdaptations/workflow-flags.yaml : GIT_ENABLED
AND <repo>/workflow/project.yaml : flags.GIT_ENABLED
```

- **Read-only Git** (`git status`, `git diff`, `git log`, `git show`, `git rev-parse`) is always allowed.
- **When `effective_GIT_ENABLED` is `false`:**
  1. Skip the mutating Git command.
  2. Continue local file edits, builds, tests, and docs.
  3. Append a deferral line to `<repo>/workflow/logs/git-deferred-actions.log`:
     `<ISO-8601 UTC> | <role> | <repo_path> | <intended command>`
  4. Mirror to `AgentWorkflowAdaptations/logs/git-deferred-actions.log` **only** in non-submodule umbrella layouts (never dirty a submodule checkout).

## 2. Feature-Branch & PR/MR Delivery (`workflow/tools/git_mr.py`)

- **Canonical single source of truth:** GitHub (`git.host: github`, `git.mr_mode: gh_cli`) is the default across all V2 projects and starter templates; GitLab may be synced as an optional mirror.
- Direct commits or pushes to `target_branch` (`main`) are forbidden when `git.require_feature_branch: true`.
- Supported `git.mr_mode` options in `workflow/project.yaml`:
  - `gh_cli` *(default)* — `git push -u <remote> <branch>` followed by `gh pr create --base <target> --head <branch> ...`
  - `gitlab_push_options` *(optional mirror / legacy GitLab)* — `git push -u <remote> <branch> -o merge_request.create -o merge_request.target=<target> -o merge_request.title=...`
  - `manual` — pushes the feature branch only.
- Check readiness anytime via `python3 scripts/workflow.py git-mr check` or preview with `git-mr push-mr --title "..." --dry-run`.
