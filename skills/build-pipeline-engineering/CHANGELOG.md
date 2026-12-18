# Changelog

All notable changes to this Skill are documented here.

## [Unreleased]

## [3.0.0] - 2026-12-18

- Change-Type: breaking
- Summary: Add a shared versioned build handoff schema, full build-input identity, lock-maintenance and evidence-level rules, an environment-only validation stage, and platform capability/fault-injection guidance.
- Compatibility: Existing Android/plugin/Windows/Linux build flows, immutable source-ref boundary, variant defaults, protected signing, and GitHub Actions Artifacts default remain supported. Handoffs require new evidence. Local inspection and environment validation do not require upload.
- Breaking-Change: A 2.1.0 pipeline could hand off a source SHA, checksums and an upload result without a locked build-input digest or per-file retrieval evidence. That record cannot establish success in 3.0.0.
- Migration: Inventory locks and signing configuration, include the input digest in manifests, select one uploader, and compare each retrieved digest with the independently verified original. Update consumers to validate the v1 receipt before marking delivery complete. Keep historical receipts unchanged and reconcile pending uploads before retrying.

- Add `build-handoff.schema.json` shared with `source-version-train`: one upload owner, verifiable destination receipt with retrieved-byte digest, and idempotent retries that reuse verified bytes.
- Define a stable build-input digest and require manifests to keep input identity plus output digests; same SHA with different inputs cannot reuse a previous success.
- Add `build-environment-and-identity.md` covering immutable Action/tool/dependency locks, indirect floating sources, cache re-verification, explicit update failure behavior, traceable/input-locked/byte-reproducible levels, and hosted-platform boundaries.
- Separate inspect/configure, validate-environment, build, and upload/publish with evidence states (`configured`, `static-checked`, `environment-ready`, `built`, `install-verified`); unexecuted stages are `unverified`.
- Require host/tool capability checks before assigning platform failures and use disposable fault-injection fixtures; keep platform detail in references.

## [2.1.0] - 2026-09-10

- Change-Type: feature
- Summary: Extend build-pipeline-engineering from 2.0.0 to 2.1.0 with Windows and Linux distributable packaging workflows.
- Compatibility: Existing Android and plugin workflows, immutable source-ref boundaries, variant defaults, and CI artifact destinations remain supported. Windows/Linux packaging adds compatible capabilities; no migration is required.

- Added Windows EXE/MSI/MSIX and portable packaging, plus Linux DEB/RPM/AppImage/archive workflows, with target architecture, runtime dependencies, signing, and install/upgrade/uninstall verification.
- Expanded build inputs and CI evidence for OS/distribution matrices, native versus cross-build constraints, and preservation of Linux file modes and symlinks in uploaded artifacts.
- Added Windows/Linux packaging triggers and excluded standalone format/certificate explanations; preserved Android behavior, immutable source boundaries, and default CI artifact storage.
- Aligned English/Chinese usage documentation and Codex interface guidance. The synchronization ID remains unchanged.

## [2.0.0] - 2026-09-04

- Extracted reproducible distributable builds from the former combined release workflow into a dedicated Skill with a strict source-ref input boundary.
- Added build-variant selection, protected signing, APK/AAB/AAR/JAR/plugin/native packaging, output verification, manifests, checksums, retention, and upload guidance.
- Added focused references for Android applications and components, Gradle plugins, Enter/Flowtime builds, and paired Android submodule builds.
- Added the immutable `build-pipeline-engineering` synchronization ID.
