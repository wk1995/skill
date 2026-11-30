# Changelog

## [Unreleased]

- Add `plan-adopt` for existing forks. It inventories same-name branch histories, preserves existing personal defaults where possible, and reports naming or history conflicts without changing refs, settings or stored profiles. Existing commands and state formats remain compatible.
- Validate native Fork readiness, destination default and bootstrap names before publishing refs. Enforce snapshot side and Tag selection on apply and resume, recheck restored refs and default, and preserve completed or pending integration publication records when abort is requested.
- Recheck destination branch namespaces before sync writes and after personal integration validation so new aliases or ref-path conflicts can stop publication earlier.
- Development validation uses isolated local bare repositories and controlled GitHub adapter fixtures. A live GitHub fork/default-setting workflow remains unverified; no production test repositories are created implicitly.

## [0.0.1] - 2026-11-06

- Change-Type: initial
- Summary: Introduce selected-branch Fork initialization with an independent personal default, immutable authorized plans, manual same-name fast-forward synchronization, separately reviewed personal integration, and self-contained Git bundle preservation and offline restoration.
- Compatibility: Development-only provisional version; re-evaluate and assign the release version when this branch is merged into the default branch. No previous Skill or state schema is migrated. Requires Python 3.11+, Git 2.45+ and macOS/Linux for writes. GitHub.com operations additionally require gh with the correct account and permissions. Local-provider fixtures exercise real Git; live GitHub mutation and native Windows behavior are not certified. Merge/cherry-pick candidates require review and a policy-compliant commit before resume; rebase of merge histories is rejected instead of silently flattening it.
