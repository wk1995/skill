# Find and register local repositories

Use these commands from the Skill directory on the target host. Keep the user's original working directory separately for new requirement selection. Alias management and lookup are offline. Only the separate `fetch-main` command updates remote-tracking refs. None of these commands create client projects or switch checkouts.

## Resolve sources before creating worktrees

1. Honor explicit repository paths first. Otherwise look up each requested alias with `python3 -B scripts/repositories.py resolve Android iOS`. The JSON array preserves request order. Use `main_worktree` as the canonical repository and `start_commit` as the starting point for a **new** branch. Honor a per-request local base with `--base-branch main`, resolving separately for different overrides. If the saved base is unset, both branch and commit are null. For new branches this selects the latest `origin/main` unless a starting ref was explicitly requested. Apply the same default to explicit paths and discovered repositories. Existing requested branches keep their own tips.
2. Exit 1 identifies missing names. Resolve known aliases separately. For each missing name, check existing local repository projects and linked folders on the target host, then exact matches under any repository parent directory supplied by the user or project configuration. Verify candidates against Git's main entry and common directory. Collapse multiple references to the same checkout. Ask only for unresolved paths or competing matches. The default **requirement** parent is for outputs, never a repository search path.
3. Exit 2 indicates invalid input, unreadable settings, missing Git, a stale main checkout or unavailable base. Explain the specific issue. Do not silently bind the name to another repository. Verify all sources and destinations before creating any worktree. Recheck each selected ref immediately before creation. Existing requirement repairs and recoveries use their verified layout and snapshot, even if registry defaults have since changed.

## Start B from inside A

When the request names a new requirement but omits repositories, run this read-only lookup from the Skill directory:

```bash
python3 -B scripts/repositories.py from-current --cwd "<original-absolute-directory>"
```

- The helper searches upward for A's `.agent-client-project.json`, including from inside a worktree. It verifies every linked checkout against its saved main working tree and Git common directory. Map each distinct `main_worktree` to a fresh worktree in B. Map `primary_main_worktree` to B's matching worktree. Explicit repository choices replace the inferred set.
- Read `base_ref` independently for each repository. A consistent registered local base is honored. Otherwise an unconfigured repository needs a fresh `origin/main` fetch after preflight. A null `start_commit` is pending that fetch. Never use A's worktree as the main checkout or run recovery to create B. Use a starting ref from A only on explicit request.
- Missing or conflicting evidence stops inference. If A has no snapshot, use the verified active client's complete source set and Git registrations to identify A's root and main checkouts. Do not infer the entire set from one focused checkout. Resolve ambiguous sources or defaults before writing. Do not repair A implicitly.
- Select B's root with the original working directory. Keep B outside A and A outside B. Check the new project name and sources independently and attach only B's root and B's worktrees. Use the new-project creation workflow, including the fetch below, even if A has uncommitted work.

## Refresh default bases

1. For each **new branch**, prefer the user's explicit starting ref, then the alias's saved local base, then `origin/main`. A requested feature branch name does not select a base. A request for `origin/main` always requires a fresh fetch. An explicit local `main` uses `refs/heads/main`. Skip this step for existing branches, detached checkouts, audits, previews, repairs, recovery and registration alone.
2. After checking all paths, client registrations and branch conflicts, pass only the canonical main checkout paths that need `origin/main`. Skip the command if none do. For example:

   ```bash
   python3 -B scripts/repositories.py fetch-main "$HOME/repos/android" "$HOME/repos/ios"
   ```

   This fetches `refs/heads/main` from each `origin` into `refs/remotes/origin/main` without switching branches or pulling into the main checkout. Use the returned `start_commit` for each `main_worktree`. Never pass `origin/main` to the local-only `--base-branch` option.
3. On failure (exit 2), stop before creating any worktrees. Earlier remote-tracking refs may have refreshed. Report the affected repository and retry the fetch after the issue is resolved, or use a user-specified alternative. Never fall back to cached refs, local `main` or `HEAD`. Recheck every ref against its selected commit before creation. If a ref moved, refresh the plan.

## Manage aliases on request

```bash
python3 -B scripts/repositories.py register Android "$HOME/repos/android"
python3 -B scripts/repositories.py register iOS "$HOME/repos/ios"
python3 -B scripts/repositories.py list
python3 -B scripts/repositories.py resolve Android iOS
python3 -B scripts/repositories.py unregister iOS
```

- When asked to register by name alone, use the discovery steps above. Accept an absolute Git checkout root or a registered linked worktree root. The helper saves the canonical main working tree. A base branch is optional and must exist locally when supplied. Do not infer it from a transient feature branch.
- Aliases compare case-insensitively. Repeating a matching registration is a no-op. Use `--replace` only for a requested change, supplying the full intended mapping including any retained base. For a batch, verify all mappings and conflicts first. Report individual results and retry only missing changes.
- `list` shows stored mappings, including stale paths. Use `resolve` to check them. `unregister` forgets only the alias. The machine-local `repositories.json` lives beside the default parent settings. No registry operation changes that default, a project snapshot or a client registration.
