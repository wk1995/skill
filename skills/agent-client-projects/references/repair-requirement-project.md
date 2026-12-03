# Repair an Existing Requirement Project

Update the existing local project in place. Use its current source folders, primary source, and host as the starting inventory.

## Plan the Entire Change

1. Identify the project unambiguously and inspect every attached source. Resolve the requirement root using the Skill's directory settings. For each source, use its canonical Git root, common Git directory, and `git worktree list --porcelain -z` to identify its repository and distinguish the main checkout from linked worktrees. Resolve unexpected source types or inaccessible paths before replacing them.
2. Map each source to its final path and branch or detached commit. Keep a correctly placed linked worktree in place. Every requirement source must be a linked worktree created from the repository's main working tree, so replace each attached main checkout with its planned worktree. For a main checkout, identify the corresponding requirement worktree or plan a new one from the intended requirement branch or starting ref. Apply the Skill's worktree branch rules. The main checkout keeps its own path and branch. Resolve ambiguous starting refs with the user. For a corresponding linked worktree outside the root, plan to move it into the requirement root if it belongs to this requirement. Never move a linked worktree that another client project registration references; leave it in place and create a separate worktree for this requirement, asking for a new branch when the shared worktree occupies the required one. Resolve an ambiguously owned worktree with the user before relocating it.
3. Check the full mapping before any write. Use the Skill's naming rules for new worktrees and destinations, preserving an existing worktree basename when it fits. Check containment, path aliases, occupied destinations, and branch occupancy for the entire plan. A move destination must be absent, including as an empty or dangling path. Verify that the client can edit the existing project's sources before relocating worktrees it currently references.

## Pause on Uncommitted Changes

Check each current source checkout and every existing linked worktree selected for reuse or relocation. Run `git --no-optional-locks -C <checkout> status --porcelain=v1 --untracked-files=all --ignore-submodules=none`. If any reports staged, unstaged, or untracked changes, pause the entire repair and report the paths and status. A failed status check also prevents repair. Before this check passes for the full plan, leave folders, worktrees, branches, and client sources untouched. Resume only after the user resolves the changes and the complete preflight passes again.

## Apply and Verify

1. Recheck checkout status and destinations before each Git mutation, using the verified current paths as worktrees move. Create missing worktrees with the Skill's creation commands. Move an existing linked worktree with `git -C <main-tree> worktree move -- <old-path> <new-path>` so its Git registration follows the files. If Git refuses a move, report the reason and the actual state. Use Git's move safeguards for locked worktrees, submodules, and collisions.
2. Verify the complete final set before changing project sources. Every final path must be inside the requirement root and match the intended repository, worktree registration, and branch or detached commit. Apply the Skill's submodule checks when the replacement needs initialized submodules. Check again for uncommitted changes before changing the client. Map the original primary source to its replacement unless the user selected a different primary.
3. Edit the existing client project's source folders. Replace main checkout and obsolete path references with their verified worktree paths. Confirm that the same project now lists the exact final set and the intended primary source. Report the final paths and which checkouts were created, reused, or moved.

If interrupted, reread the client settings and Git registrations. Use the original mapping to recognize completed moves or additions on retry. When a later step fails, keep created worktrees available for retry. Restore a moved worktree to its old path only when the client still points there, the new path is unreferenced, and the reverse move has passed the status and destination checks. If a new dirty checkout or another conflict prevents recovery, pause and report the current paths and client references so the repair can resume from the actual state.

[Git worktree move and its constraints](https://git-scm.com/docs/git-worktree)
