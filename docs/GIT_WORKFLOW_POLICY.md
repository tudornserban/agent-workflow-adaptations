# Git workflow policy (`GIT_ENABLED`)

## Source of truth

Canonical flag: **`AgentWorkflowAdaptations/workflow-flags.yaml`** — key **`GIT_ENABLED`** (`true` | `false`).

As of workspace policy, **`GIT_ENABLED` is `false`** until explicitly set back to `true` in that file.

## Who must comply

Any agent or automation that would run **mutating** Git operations, including but not limited to:

- `git commit`, `git add` / `git rm` as part of a commit flow, `git merge`, `git rebase`, `git cherry-pick`
- `git push`, `git pull` (or `fetch` when followed by merge/rebase into a branch)
- `git branch` / `git tag` when creating or deleting refs intended for sharing
- `git submodule` init/update, `git reset` (mixed/hard) that changes HEAD or index for VCS workflow
- `git stash push` / `git stash pop` when used to support commit/push flows

**Infra Agent** (adaptation and per-project copies), **Coding agents** that include a commit step, **Documentation Agent** when it would stage/commit, and **Coordinators** that instruct commit/push must all respect this flag.

## When `GIT_ENABLED` is `false`

1. **Do not** execute mutating Git commands.
2. **Do** continue with local file edits, builds, tests, and documentation updates unless another policy forbids them.
3. **Log** each skipped or deferred action (see below).
4. Optionally tell the human what would have been run so they can run it manually after re-enabling Git.

## Read-only Git (allowed without `GIT_ENABLED`)

These do not require `GIT_ENABLED: true` (they do not change history or remotes):

- `git status`, `git diff`, `git log`, `git show`
- `git rev-parse --show-toplevel` and similar discovery

## Deferred-action log

**Path:** `AgentWorkflowAdaptations/logs/git-deferred-actions.log` (append-only).

**Line format (one action per line):**

```text
<ISO-8601 UTC> | <agent or role> | <repo path or cwd> | <intended command or short description>
```

Example:

```text
2026-03-22T14:30:00Z | infra-agent | /Users/me/Work/Separate/GameSeeds/VenusWars | would run: git push origin main
```

If the log file is missing, create it by appending the first line (do not overwrite existing entries).

## Re-enabling Git

Set `GIT_ENABLED: true` in `workflow-flags.yaml`, then run any logged actions the human still needs (the log is advisory; it is not auto-replayed).
