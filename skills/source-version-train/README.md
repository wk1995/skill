# Source Version Train

Language: **English** | [中文](README.zh-CN.md)

`source-version-train` carries a requirement branch through a version-scoped integration branch, a visible publication pull request, and a hidden release candidate, then calls packaging and publication before tagging the exact packaged commit. Every package the repository declares must exist before the tag and the default-branch merge; a repository with no package flow may merge without a tag. It checks configurable PR gates, verifies build receipts and merge history, and supports local recovery before conditional cleanup. The Skill orchestrates source only: `build-pipeline-engineering` supplies packaging when it is available, and publication defaults to GitHub Actions Artifacts without naming other channels.

## How To Use It

Provide the repository, the requirement or branch names, the version, and the source stage you want when known:

```text
Use source-version-train to create a feature branch for this requirement.
Select feature/login and feature/report for dev_1.4.0.
Show which requirement PRs are ready for code integration.
Promote the approved code to publish_1.4.0 and finalize its source tag.
```

The Skill resolves the default branch, holds requirement branches until a version is selected, checks PR readiness, and initializes every repository-owned version value from the selected target. Integration and publication branch names come only from the repository's `integration_template` and `publish_template`, which default to `dev_<version>` and `publish_<version>`; a repository may replace either template, and no separate prefix is applied.

For 4.0, replace the old unconditional cleanup setting with separate pre-tag failure and verified-finalization switches. Move hidden refs to `refs/release-candidates/` and read merged requirements as `integrated`. Run `python3 scripts/code_release_train.py inventory --config .release/code-release-train.yml` from the Skill with a project config path. Use the [helper guide](references/code-train-contract.md#finalization-verification-helper) for diagnostics, local recovery, and cleanup. Cleanup deletes remote refs only after explicit authorization and verification.

The operating procedure, gates, retry and recovery rules, and finalization verification live in [SKILL.md](SKILL.md). The branch, gate, packaging, publication, tag, and finalization requirements are in the [code train contract](references/code-train-contract.md). Neither is repeated here.

## When It Triggers

Use this Skill for requirement branches, version scope selection, `dev_<version>` integration, a visible protected `publish_<version>` branch, the hidden release candidate, code gates, source version metadata, or source tags.

## When It Does Not Trigger

Do not use this Skill to implement signing, packaging, checksum generation, output retention, or a single publish destination. Use `build-pipeline-engineering` for the packaging implementation. It also does not trigger for ordinary code editing without the version-train lifecycle.
