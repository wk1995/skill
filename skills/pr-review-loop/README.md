# PR Review Loop

Language: **English** | [中文](README.zh-CN.md)

`pr-review-loop` reviews a named pull request. An authenticated PR author can
review, fix, push, and repeat when a project-scoped Skill or policy applies, or
a machine-wide policy lists that repository. `max_rounds` limits completed
reviews; the independent `comment` switch controls PR comments. The Skill
defines the review workflow. Full fixes require regression evidence and CI
coverage. Commit attribution follows project policy.

## How To Use It

Name one pull request and any review focus:

```text
Review PR #25.
Review https://github.com/<owner>/<repo>/pull/42 and fix confirmed findings.
Review PR #25 for leaked tokens without changing code.
Continue the review loop on this PR.
```

A full loop reviews an exact base/head pair, fixes verified findings, pushes,
and reviews the new pair while cycles remain. The user's requested criteria are
checked first. Repository review standards and project documentation supply
other applicable checks. Conflicts and skipped checks are reported.

For every confirmed finding, the first fix round must add or update a regression
test (or equivalent executable check) that fails before the fix and passes
after it, and ensure CI runs it. A finding without regression evidence and a
matching CI check is only partially fixed; static checks cannot replace tests
for executable behavior. This requirement is not limited to multi-round loops.

## Policy And Review Modes

Generate project settings beside the project's `pr-review-loop/SKILL.md` and
add that exact path to the project's `.gitignore` by default. In this repository
the path is `<project-root>/skills/pr-review-loop/pr-review-loop.yml`. To share the
settings with the project, remove the ignore rule and commit the file. A tracked
policy is read from the PR base, so a PR cannot authorize itself by changing
its policy. An untracked local policy must predate the review. Neither form is
copied into a general Agent build or another Skill copy. A committed
`<project-root>/.pr-review-loop.yml` from the PR base remains a fallback for
existing projects when the Skill-adjacent file is absent.
A project-scoped Skill discovered for the active Agent platform by
`metadata.sync_id: pr-review-loop` also applies to its own project. Neither
needs `comment_targets` for its own repository. A selected project Skill does
not inherit a machine-wide policy when its adjacent `pr-review-loop.yml` is
absent. When no project Skill exists, use the shared machine policy and require a
matching `projects` entry or legacy `comment_targets` entry for the fix loop.

Every Agent platform reads one shared machine policy:
`$XDG_STATE_HOME/skill/pr-review-loop.yml`, or
`$HOME/.local/state/skill/pr-review-loop.yml` when unset. Do not place a new
machine policy beside an installed Skill. On the first review under `1.0.0`,
an adjacent `pr-review-loop.yml` in a supported Agent Skill root is copied to
that shared path when the shared file is absent and every such legacy file has
identical content. An existing shared file is kept, and differing legacy files
are reported instead of merged. Policy selection is the Skill-adjacent project
file, then a legacy root policy from the PR base, then the shared machine file.
The PR cannot add its own project Skill or policy for its review; only a
pre-existing local file, the base policy, or the pre-existing shared machine
policy governs.

This release changes machine-policy precedence: an existing shared file now wins over an installed adjacent file. Before reviewing, compare those files and explicitly select the intended comment targets and limits in the shared file; see the [breaking release and migration](CHANGELOG.md).

```yaml
comment: false
max_rounds: 10
review_retries: 3
```

For the shared machine policy, use the [per-project policy example](assets/pr-review-loop.machine.example.yml).
The `projects` mapping identifies repositories by `host/owner/repo`. Each entry
may override `comment`, `max_rounds`, and `review_retries` independently;
omitted values come from `defaults`, then legacy top-level keys, then built-in
defaults. A matching entry permits a fix loop even when its `comment` is false.
For example, a project without `comment`, `max_rounds`, or `review_retries`
uses the corresponding key in `defaults`.
The old `comment_targets` list remains supported as a target list. Duplicate
normalized project keys or invalid values do not authorize comments or fixes.

`comment: true` enables PR comments and `false` or an omitted key disables
them. `max_rounds` never changes this decision. The user's explicit comment
preference for this review takes priority. The selected project policy decides
its repository's comment setting even if it omits the key, without inheriting an
install's grant. For the shared machine policy, effective `comment: true` applies
only to a repository matched by `projects` or `comment_targets`; an explicit
request to comment may permit an unlisted repository, but does not enable its
fix loop. A matching entry alone does not enable comments. See [the project
example](assets/pr-review-loop.example.yml).

Machine-wide targets are normalized to `host/owner/repo`, ignoring scheme,
`user@`, case, trailing slash, and `.git`. Only a remote identifying the PR's
own repository counts; a fork remote does not. If no such remote can be
verified, the target does not match.

Fixing also requires the authenticated hosting account to be the PR author,
positive `max_rounds`, push access, and no request to avoid code changes.
Unknown or different account, missing project or machine-wide eligibility,
`max_rounds: 0`, or a read-only request means one review with no edits, commits,
or pushes. Commenting in either mode depends only on its separate decision.
Every posted comment starts with `[<platform>][<model>]`. Prefer the
authenticated account belonging to the running AI agent/platform when posting;
never impersonate the PR author or another account, and report when only the
user's account was available. Commit attribution is not decided here: the
`git-commit-message` policy and its preflight are the sole authority for commit
prefixes, including when attribution is disabled. If that Skill is unavailable,
follow repository conventions and report the fallback. A failed required
preflight blocks the commit. Partial fixes stop the loop before another review.

## Review Cycles And Stopping

`max_rounds` counts completed reviews, including a clean review. Its default is
10. `0` means one read-only review and no fix loop; `1` permits one review and
its fix, but no review of the pushed head; `10` permits at most ten reviews.
The loop stops early on a clean review. When it reaches the limit after a fix,
it reports that the pushed head has not been re-reviewed. Failed attempts do
not count; `review_retries` defaults to three further attempts and does not
turn a failed attempt into a pass. Invalid limit values never start a fix loop.

If some findings cannot be fixed, the loop first completes and verifies the
fixable ones, pushes only when there is a verified change, then stops and
reports the unresolved findings. With no change, it stops without inventing an
empty commit. Comments are posted only when the independent policy enables
them; otherwise results remain in the conversation report.

An earlier passing result may be reused only when the PR base and head, this
review's criteria and scope, applicable standards, and evidence that the checks
ran are all unchanged. A new requested check or a changed base requires a new
review even when the head commit is unchanged. See [SKILL.md](SKILL.md) for the
full workflow and stop conditions.

## When It Triggers

- A specific PR is named and the user requests review.
- The user asks to review and fix, or continue reviewing after a fix, when the
  account, project or machine-wide target, and round limit permit the loop.
- The user requests a single review that may comment under the separate policy.

## When It Does Not Trigger

- No PR is identified; only a local diff, branch, file, or snippet needs review.
- The user wants only a local or in-conversation report, or forbids both PR
  comments and code changes.
- The task only administers a PR, such as creating, approving, or merging it.
- The task only resolves conflicts, rebases, repairs a worktree, or changes the
  review standard without requesting a PR review.
