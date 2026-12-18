# Changelog

All notable changes to this Skill are documented here.

## [Unreleased]

## [4.0.0] - 2026-12-18

- Change-Type: breaking
- Summary: Add configurable inventory templates/prefixes and required checks, explicit candidate cleanup switches, non-branch hidden candidate refs, capability-probe bootstrap guidance, fast-forward finalization, GITHUB_TOKEN handoff limits, Linux/extensible artifact declarations, shared build handoff and attempt-record schemas, and read-only verification and diagnostics, local bundle recovery, and conditional remote cleanup.
- Compatibility: Canonical `major.minor.patch` versions, read-only inventory defaults (`dev_{version}`, `feature/`, `bugfix/`), contract states, finalization verification, and packaging/publish interface boundaries remain supported. Inventory now reports `integrated` instead of the undocumented `merged` state. New optional CLI flags and helpers preserve default behavior.
- Breaking-Change: `delete_release_candidate_after_attempt` is removed and replaced by `delete_untagged_failed_candidate` and `delete_candidate_after_verified_finalization`; the hidden release candidate now lives under `refs/release-candidates/` instead of a branch name under `refs/heads/`. Existing project configs copying the old template key or pushing candidates to `refs/heads/` must update.
- Migration: Consume `integrated` instead of `merged`, retain verifiable per-file receipts and a candidate bundle, and supply the recorded baseline and train IDs to the cleanup helper. Rename the old deletion key to the two conditional switches, set `release_candidate_template` to `refs/release-candidates/{version}/{attempt}`, move any live candidate refs, and configure `enforcement`, `build_counter`, `build_handoff`, and `declared_artifacts` as needed. Repositories without a build counter keep `build_counter.enabled: false`.

### Inventory and configuration

- `scripts/code_release_train.py` accepts `--config`, `--integration-template`, `--requirement-prefixes`, `--publish-template`, `--finalization-template`, and `--required-checks`; templates accept only the `{version}` placeholder and fail closed otherwise.
- Inventory maps merged requirement PRs to contract state `integrated`, distinguishes CheckRun and StatusContext success/failure/pending/cancelled/skipped/missing states, and never makes a branch ready with a missing or skipped required check.

### Lifecycle and handoff

- Add explicit cleanup switches, non-PR hidden candidate refs, and a reusable helper that refuses to delete a tagged candidate before verified finalization.
- Document build-counter initialization and stable candidate adjustment, direct fast-forward finalization without `finalize_B`, `GITHUB_TOKEN` same-run writes with explicit `workflow_dispatch` handoff, and durable attempt records independent of candidate branches.
- Add the bootstrap/platform capability guide (403 exits, App permissions, self-check mode, single-maintainer review count, environment signing credentials, legacy tag transitions), shared build handoff and attempt-record schemas, Linux/extensible artifact declarations, build-input digest, and CI contract-test template.

### Verification and cleanup helpers

- Add `scripts/release_safety.py` with read-only finalization verification (fresh fetch, peeled tag, ancestor, legal merge tree), atomic compare-and-swap cleanup, attempt-record validation, hidden candidate ref resolution, and read-only doctor checks.
- Add a Linux/Windows example and disposable Git contract tests for template/status mapping, cleanup switch safety, forged-merge rejection, safe cleanup, record validation, doctor blockers, and byte-preserving Git plumbing.

## [3.0.1] - 2026-12-14

- Change-Type: fix
- Summary: Replace the step-by-step restatement in both READMEs with purpose, usage, and trigger sections that link to `SKILL.md` and the contract, and publish the pending finalization, publication-policy, and tag-identity corrections under this release.
- Compatibility: Documented triggers, non-triggers, procedure, inputs, outputs, and safety rules are unchanged; the release also carries corrections that restore previously documented behavior, and a repository that copied the earlier configuration template must apply its corrected visible-branch push setting.

### Documentation

- `README.md` and `README.zh-CN.md` now keep purpose, usage examples, triggers, and non-triggers, and link to `SKILL.md` and `references/code-train-contract.md` instead of restating the branch, candidate, packaging, publication, and finalization state machine.
- Both language versions state the same rules, so a procedure change no longer needs synchronized edits in four places.
- Regenerated the root Skill catalogs with `scripts/skill_catalog.py --write`.

### Previously unreleased corrections

- Clarify the separate protected finalization PR, correct the template's visible-branch push setting, and retain original candidate identity across publication retries and already-tagged resumes.
- Apply the one-success publication policy consistently to configured destinations and require the sole fallback only when no destinations are configured.
- Isolate remote tag/ancestry checks from fetch mappings, replacement refs, and grafts; cover unchanged refs and false-ancestry rejection with regression fixtures.

## [3.0.0] - 2026-10-28

- Change-Type: breaking
- Summary: Generalize the source train beyond Android, initialize versions when a train is created, and finalize the exact packaged and published commit through a verified default-branch merge.
- Compatibility: The immutable sync ID `android-code-release-train`, requirement selection, reviewed source gates, and source/packaging interface boundary remain. This release consolidates the pending branch changes since the published `2.0.0`; the intermediate branch version entries are not separate releases.
- Breaking-Change: Previously a new `dev/<version>` could retain default-branch versions until promotion to `release/<version>`, and accepted source could merge and be tagged before distribution. New trains initialize all repository-owned version values immediately, default to `dev_<version>` and a protected visible `publish_<version>` PR, then create a hidden rebased candidate. Every declared package must exist and publication must pass before tagging; a repository with no package flow may merge without a tag. Finalization must preserve the original tagged commit in default-branch history.
- Migration: Replace Android-only Skill references with `source-version-train` while retaining the sync ID. Migrate new-train branch conventions, PR targets, protection, and workflows from `dev/**` and `release/**` to the resolved integration/publication templates. Configure the repository's version policy and declared packages, preserve initialized versions through publication, and use a commit-preserving protected merge plus remote identity/ancestry verification. Validate and reuse legacy trains without rebumping, rewriting history, or recreating their established publication branch.

### Train initialization and routing

- Discover repository-owned version sources and initialize every maintained value from a freshly fetched default-branch baseline. Use a trusted lifecycle helper when available or equivalent Git/file operations when none exists.
- Reuse verified integration branches without another version increment; record the pre-initialization baseline for publication branches created in advance.
- Resolve branch names only from `integration_template` and `publish_template`, defaulting to `dev_<version>` and `publish_<version>` without an additional prefix. Keep publication changes behind a reviewed PR.
- Require canonical `major.minor.patch` versions, including rejection of leading zeroes, independently at selection, initialization, reuse, and tagging.

### Candidate, packaging, and publication

- Generalize the Skill name and workflow to non-Android repositories without changing the synchronization identity.
- Preserve the visible publication branch and rebase its merged source onto a hidden candidate. Apply permitted build-number adjustments only after rebase and rerun candidate gates before packaging.
- Discover every repository-defined platform package instead of assuming Android. Missing, failed, or never-run package outputs block tagging and the default-branch merge; a green job without its required files is a failure. A repository with no package flow skips publication and merges without a tag.
- Use available `build-pipeline-engineering` for the packaging interface. Default publication to GitHub Actions Artifacts; repository-configured destinations use one-success by default unless a stricter policy is selected.
- Record publication results per exact commit and destination. Retries skip successful destinations and send only to failed or unattempted destinations.

### Tag identity, ancestry, and recovery

- Tag the exact packaged/published candidate and finalize with a merge commit or a policy-permitted true fast-forward. Reject squash, rebase-and-merge, cherry-pick, and post-package candidate rewriting; an incompatible protected merge policy stops the flow before publication.
- Freshly fetch the remote tag and default branch, compare the peeled tag to the recorded candidate SHA, and require `git merge-base --is-ancestor` before reporting completion or cleaning up. Repeat the check on already-merged retry paths; shallow history, missing Git, fetch failures, mismatched tags, and missing ancestry cannot pass.
- Keep `dev_<version>` through packaging and publication. Delete an untagged failed candidate, but retain an existing tag and all involved branches when merge or finalization verification fails. Repair through a protected PR that preserves the original tagged commit; never move or recreate the tag. Clean up only after verification succeeds and retain the visible publication branch.

## [2.0.0] - 2026-09-04

- Split the former combined Android release workflow into a source-only code train with explicit boundaries around requirement branches, version integration, release promotion, default-branch synchronization, and immutable source tags.
- Moved signing, packaging, artifact verification, and uploads to `build-pipeline-engineering` so code readiness cannot be confused with artifact readiness.
- Scoped branch inventory to the selected GitHub repository, deduplicated matching refs, and treated closed pull requests as development state rather than active integration candidates.
- Added the immutable `android-code-release-train` synchronization ID.
