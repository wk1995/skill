# Find and register local repositories

Use these commands from the Skill directory on the target host. Keep the user's original working directory separately for new requirement selection. Registry commands never create a client project, change a checkout or fetch refs.

## Resolve sources before creating worktrees

1. Honor explicit repository paths first. Otherwise look up each requested alias with `python3 -B scripts/repositories.py resolve Android iOS`. The JSON array preserves request order. Use `main_worktree` as the canonical repository and `start_commit` as the starting point for a **new** branch. Honor a per-request local base with `--base-branch main`, resolving separately for different overrides. If the saved base is unset, both branch and commit are null. Resolve the requested ref or established repository default and verify its full commit before proceeding. Existing requested branches keep their own tips.
2. Exit 1 identifies missing names. Resolve known aliases separately. For each missing name, check existing local repository projects and linked folders on the target host, then exact matches under any repository parent directory supplied by the user or project configuration. Verify candidates against Git's main entry and common directory. Collapse multiple references to the same checkout. Ask only for unresolved paths or competing matches. The default **requirement** parent is for outputs, never a repository search path.
3. Exit 2 indicates invalid input, unreadable settings, missing Git, a stale main checkout or unavailable base. Explain the specific issue. Do not silently bind the name to another repository. Verify all sources and destinations before creating any worktree. Recheck each selected ref immediately before creation. Existing requirement repairs and recoveries use their verified layout and snapshot, even if registry defaults have since changed.

## Manage aliases on request

```bash
python3 -B scripts/repositories.py register Android "$HOME/repos/android" --base-branch develop
python3 -B scripts/repositories.py register iOS "$HOME/repos/ios" --base-branch main
python3 -B scripts/repositories.py list
python3 -B scripts/repositories.py resolve Android iOS
python3 -B scripts/repositories.py unregister iOS
```

- When asked to register by name alone, use the discovery steps above. Accept an absolute Git checkout root or a registered linked worktree root. The helper saves the canonical main working tree. A base branch is optional and must exist locally when supplied. Do not infer it from a transient feature branch.
- Aliases compare case-insensitively. Repeating a matching registration is a no-op. Use `--replace` only for a requested change, supplying the full intended mapping including any retained base. For a batch, verify all mappings and conflicts first. Report individual results and retry only missing changes.
- `list` shows stored mappings, including stale paths. Use `resolve` to check them. `unregister` forgets only the alias. The machine-local `repositories.json` lives beside the default parent settings. No registry operation changes that default, a project snapshot or a client registration.
