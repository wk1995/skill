# Bootstrap and platform capability guide

Read this reference during bootstrap or repair of a source version train.

## Platform capability probe

Before writing workflows or secrets, probe the repository's hosting capabilities
with read-only API calls:

- `GET /repos/{owner}/{repo}/rulesets`
- `GET /repos/{owner}/{repo}/branches/{default}/protection`

First rule out missing permissions and rate limits. A plan-specific `403` such as `Upgrade to GitHub Pro or make this repository public` means
the repository plan cannot expose Rulesets or branch protection. Do not pretend
protection was inspected. Choose one explicit exit and record it in the train
configuration and attempt ledger:

1. **Upgrade the plan** so Rulesets/branch protection are available and keep
   `enforcement.platform_gates: true`.
2. **Make the repository public** when that matches the project's policy and
   keep `enforcement.platform_gates: true`.
3. **Self-check mode** (`enforcement.platform_gates: false`) on a repository
   where the user explicitly accepts script-side gates only. Record
   `enforcement.self_check_reason` and the missing capability.

## GitHub App checklist

A GitHub App is the recommended identity when one workflow must automatically
retrigger another. When an App is used:

- Grant minimum repository permissions: **Contents**, **Pull requests**, and
  **Actions** write; **Checks** and **Administration** read.
- Install the App on the single target repository only.
- Never grant protection-rule bypass to the App identity.
- Store `app_id` and the private key in secrets/environments outside repository
  content; use the template secret names (`RELEASE_BOT_APP_ID`,
  `RELEASE_BOT_PRIVATE_KEY`) or document replacements.
- Derive the automation login from `steps.app.outputs.app-slug`; never hand-fill
  a bot name.
- Match the workflow triggers and filters. App events can start workflows.
  With `GITHUB_TOKEN`, PR opened, synchronized or reopened events can need
  manual approval. Use explicit dispatch for unattended continuation.
  See [GitHub workflow triggers](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow).

## GITHUB_TOKEN and explicit handoff

Without an App, the current workflow may use its own `GITHUB_TOKEN` for branch,
PR, merge, and tag writes within that same run. Constraints:

- Do not rely on push, PR, or tag events created by that token to start another
  ordinary workflow.
- When the next stage needs another workflow, call `workflow_dispatch`
  explicitly and require the dispatch call itself to succeed before treating the
  candidate as handed off.
- Insufficient token permissions, protection rejection, or dispatch failure
  preserve the scene, report the stage that must resume, and never downgrade
  into bypassing branch protection.
- Document which stages complete in one run and which require one manual
  continuation or an App identity.

## Self-check mode

When `enforcement.platform_gates: false`, these script-side checks remain
mandatory and are recorded in the durable attempt ledger:

- canonical version validation at every entry;
- version/build-counter policy and candidate-only adjustment rules;
- every repository-defined package exists and matches recorded identity/checksums;
- immutable tag identity, fresh default-branch fetch, and ancestor verification;
- upload receipt validation and idempotent destination handling.

Waived platform checks (required reviews, required checks, protected merge
policy enforcement) are listed with the reason and the ledger records
`platform_gates: false`. When the plan is later upgraded, set it back to `true`
to restore platform-enforced gates without changing the scripts.

## Single-maintainer repositories

GitHub does not allow a PR author to approve their own PR. A single-maintainer
repository must set `code_gates.required_reviewers: 0` (or the equivalent
Ruleset value) and record the self-review path; copying `required_reviewers: 1`
locks the train before its first finalization. This is a documented policy
choice, not a protection bypass: required checks and the finalization ancestry
check still apply.

## Signing credential placement

Packaging/signing material must live in a protected GitHub **environment**
restricted to release branches and requiring approval where available, not in
repository-wide secrets that every workflow can read. Document the environment
name and required reviewers; never print or commit key material.

## First train tag and legacy tag format

When legacy tags use another format (for example zero-padded `v1.00.07` while
canonical trains use `v1.0.8`), record an explicit decision before selecting the
first `B`: preserve the legacy line, switch to canonical `vB` with a recorded
transition note, or stop. Set `source.first_release_tag_transition` and note it
in the ledger so history does not look like a version downgrade.
