# Skill Issue Labels

Every Skill in `skills/` owns exactly one issue label so that issues can be
routed to the Skill that has to change. The label set is derived from the
repository, not maintained by hand.

| Property | Value |
| --- | --- |
| Label name | The Skill directory name, which `scripts/skill_catalog.py` already requires to equal `SKILL.md`'s `name` |
| Description | `Issues related to the <name> Skill.` |
| Color | `1D76DB` |
| Owner | `scripts/skill_labels.py`, run by the `skill-labels` workflow |

## Lifecycle

| Repository event | Label effect |
| --- | --- |
| A Skill is added to `skills/` | The label is created after the merge to the default branch |
| A Skill keeps its directory name | No change |
| A Skill is renamed, `metadata.sync_id` unchanged | The label is **renamed**; every issue and pull request that carries it keeps it |
| A Skill is removed | The label becomes an orphan, is reported, and is left in place; deleting it is an explicit `--prune` decision |
| Color or description drifts from the contract | Reported as a note; rewriting it is an explicit `--normalize` decision |
| A label exists whose name is a Skill name but was never managed by the tool | Adopted, so a hand-created label is not duplicated |

## Why A Rename Instead Of A Delete And A Create

Deleting a label removes it from every issue and pull request that uses it, and
a later label with the same name starts empty. Renaming keeps the label object,
so the association survives. The difference was measured on this repository:

| Operation | Resulting labels on an issue that carried the label |
| --- | --- |
| `PATCH /labels/zz-probe-label {"new_name": "zz-probe-label-renamed"}` | `zz-probe-label-renamed` |
| `DELETE /labels/zz-probe-label-renamed` then `POST /labels` with the same name | none |

`metadata.sync_id` is what makes a rename detectable. `AGENTS.md` declares it
immutable, and `scripts/version_guard.py` rejects a changed `sync_id` for a Skill
that still exists. The tool compares `sync_id` values in the current and baseline
Skill trees to distinguish renames from unrelated removals and additions.

```text
old push:  skills/old-name/SKILL.md   metadata.sync_id: stable-id
new push:  skills/new-name/SKILL.md   metadata.sync_id: stable-id
           -> PATCH /labels/old-name {"new_name": "new-name"}
```

## Running It

The workflow reconciles on pushes to the repository's default branch. It uses
the last successful apply as the baseline so a failed or skipped run
can be recovered on the next push. Before the first successful run, the baseline
is the parent of the commit that introduced the workflow. Manual runs preview
changes by default and use the same baseline on the default branch unless an
operator supplies a different one. Applying a plan requires the current
default-branch revision. The CLI looks for intermediate names when a previous
run may have partially applied a rename and plans the complete set of changes
before the first label mutation.

```bash
# What would change against the live repository
python3 scripts/skill_labels.py --repository wk1995/skill --check

# Merge-time behaviour: reconcile, detect renames since the given commit
python3 scripts/skill_labels.py --repository wk1995/skill --base <previous-commit> --apply

# Manual repair
python3 scripts/skill_labels.py --repository wk1995/skill --apply --rename old-name=new-name
python3 scripts/skill_labels.py --repository wk1995/skill --apply --prune
python3 scripts/skill_labels.py --repository wk1995/skill --apply --normalize
```

`--apply` needs a token in `GITHUB_TOKEN` or `GH_TOKEN` with write access to
issues; reads work without one on a public repository.

## Recovery

- **A rename was missed**: use `--base <commit>` with a commit before the rename
  or `--rename old=new` for a managed label. If the destination already exists,
  move it to a temporary name, preserving its associations, then rerun the
  rename. Review the temporary label before deciding whether to retain it or
  migrate its associations.
- **A Skill's old name still belongs to a current Skill**: resolve the ownership
  of the affected labels manually before reconciling this transition. Preserve
  each label's issue associations by moving it through a free name as needed.
  After verifying the associations, manually apply against the current default
  branch with `base` set to `HEAD` to record the repaired state as the baseline.
- **A Skill is retired**: preview the workflow manually with `prune` enabled,
  then choose `apply` to delete the reported orphans. Prune identifies orphans
  by the generated description matching the label's name. Deleted labels
  disappear from all issues and pull requests that carry them.
- **A hand-written label looks wrong**: `--normalize` rewrites the color and
  description of labels whose name matches a Skill.

## Limits

- GitHub rejects label names longer than 50 characters; the tool fails before
  contacting the API when a Skill name exceeds that limit.
- Label names are case-insensitive on GitHub, so a label that differs only by
  letter case is renamed to the Skill's name instead of being duplicated.
- Labels are matched by name, so an unrelated label that happens to share a
  Skill name is adopted rather than duplicated.
- The workflow is driven by the default branch. A Skill rename staged only on a
  branch does not touch labels until it merges.
- Workflow runs are serialized. An API failure can leave a partial plan applied.
  Rerun against the current default branch using the same baseline. Run the CLI
  with `--apply` only when no other label reconciliation is running.
