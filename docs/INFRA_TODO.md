# Infra backlog and SSH notes

Living checklist for workspace-level infrastructure. Add dated items as needed.

## SSH: `game` vs `gitlab-game`

Use **two host aliases** so Git never targets the deployment box by mistake:

| `Host` in `~/.ssh/config` | Use for | Typical `HostName` |
|----------------------------|---------|-------------------|
| **`game`** | **Deployment** — `ssh`, `rsync`, `scp` to the game server (e.g. Hetzner VPS). | Server IP or DNS (e.g. `89.167.105.97`) |
| **`gitlab-game`** | **GitLab Git over SSH** — `git clone`, `git fetch`, `git push`. | `gitlab.com` |

Git remotes for GitLab projects should look like:

`git@gitlab-game:gamedev4680743/<project-path>.git`

**Today:** both entries may use the **same** `IdentityFile` if that is the only key you have registered for GitLab and you reuse it for the server. Example:

```sshconfig
# Temporary: one key for both — see TODO below.
Host game
  HostName 89.167.105.97
  User deploy
  IdentityFile ~/.ssh/game_ed25519

Host gitlab-game
  HostName gitlab.com
  User git
  IdentityFile ~/.ssh/game_ed25519
```

Adjust `User`, paths, and hostname to match your setup.

### TODO — split deployment and GitLab keys

- [ ] **Use different key pairs** for **`game`** (server access) and **`gitlab-game`** (GitLab). Same key for both increases blast radius: compromise of one context exposes the other; GitLab and the VPS should not share one long-lived identity.
- [ ] Register the **GitLab-only** public key in GitLab (user SSH keys or deploy keys per repo).
- [ ] Install the **server-only** public key in `authorized_keys` (or your provisioning flow) on the VPS — not in GitLab.
- [ ] Rotate after split: remove the old shared key from GitLab and the server once both new keys work.

Related: **`docs/WORKSPACE_REPOS_AND_DEPS.md`** (remotes table, PAT vs SSH).

## Other infra TODOs

_Add rows here as backlog items appear._

| Item | Notes |
|------|--------|
| **Remote `workspace-agent` MCP on Hetzner VPS (`game`)** | Option 1 from multi-machine KB sync discussion: once the Hetzner VPS is updated, host `mcp/workspace_agent_mcp/server.py` over Streamable HTTP/HTTPS (behind Tailscale/auth token) with shallow repo mirrors + webhook/cron `kb index` so remote cloud agents get full cross-game canonical search without cloning all repos. |
