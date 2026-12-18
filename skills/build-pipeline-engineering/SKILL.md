---
name: build-pipeline-engineering
description: Configure, validate, run, and troubleshoot reproducible distributable builds from an exact source ref for Android, Windows, Linux, and plugins, including environment-only validation, build-input identity, verified upload receipts, installer/package selection, CI, signing, runtime dependencies, verification, manifests, checksums, and uploads. For variant-based builds default to release; for CI output default to GitHub Actions Artifacts. Do not use for requirement branches, PR integration, source version changes, or tag creation.
metadata:
  sync_id: "build-pipeline-engineering"
  version: "3.0.0"
  urls:
    - type: repository
      value: https://github.com/wk1995/skill.git
    - type: source
      value: skills/build-pipeline-engineering
  triggering:
    include:
      - Validate a packaging environment without building, or verify build inputs and destination receipts for an artifact handoff.
      - The user asks to configure or troubleshoot CI that builds, signs, packages, verifies, or uploads software outputs for a selected build variant.
      - The task produces APK, AAB, AAR, JAR, Gradle plugin, native, mapping, metadata, checksum, or archive outputs from a specified source ref.
      - The user asks to package source for Windows as an EXE installer, MSI, MSIX, or portable bundle, or for Linux as DEB, RPM, AppImage, or tar archives, including target architecture, runtime dependencies, and installation validation.
      - The user asks to build a signed Android package or store build outputs in GitHub Actions Artifacts or another explicit destination.
    exclude:
      - The task selects requirements for a version, creates feature, dev_<version>, or publish_<version> branches or PRs, changes source version metadata, merges code, or creates release tags; use source-version-train for that source lifecycle.
      - The request is a normal compile or test used only to validate a code edit and does not retain a distributable artifact.
      - The request only manages copies or metadata of Skills; use sync-skills instead.
      - The request only compares installer formats or explains certificates without preparing, configuring, running, or troubleshooting a distributable build.
---

# Build Pipeline Engineering

Turn one exact source ref and build variant into verified, traceable outputs. This Skill owns build environments, CI configuration, variant selection, packaging, signing, validation, manifests, checksums, retention, and uploads. It does not own how source code reaches that ref.

## Boundary Contract

Input:

- Repository and immutable commit SHA or verified tag. A branch is acceptable only when the user explicitly requests a branch build; record the resolved commit.
- Output target, OS baseline/distribution, architecture, package format, and build variant. For targets with variants, use the requested variant; default to `release` only when none is supplied, mapping to the build system's spelling (for example, `Release`).
- Build/version metadata already present in source or supplied as non-source build inputs.

Output:

- Exact build command and environment.
- Produced artifact paths, identity, signatures, metadata, and checksums.
- Upload destination and retention evidence.
- Source-ref-to-artifact traceability.

If the required source ref, version commit, branch promotion, or tag does not exist, stop at that boundary and use `source-version-train` for the source train. Never create or modify a source branch, PR, version file, merge, or tag to make an artifact build proceed.

## Start Here

1. Identify the output target, source ref, local or CI execution environment, requested build variant, and signing requirements. For targets with variants, default to `release` when omitted. For desktop/server packages, also establish the supported OS/distribution, CPU architecture, installer versus portable output, runtime bundling, and install/upgrade behavior. Infer inputs from repository configuration first; ask only for missing choices that affect the deliverable.
2. Inspect build files, wrapper/toolchain versions, CI workflows, output paths, and existing secret references.
3. Read only the applicable reference:
   - [references/build-pipeline-model.md](references/build-pipeline-model.md) for a new or cross-target pipeline.
   - [references/build-environment-and-identity.md](references/build-environment-and-identity.md) for build identity, lock maintenance, evidence states, and environment-only validation.
   - [references/windows-app-build.md](references/windows-app-build.md) for Windows EXE/MSI/MSIX installers, portable bundles, Authenticode signing, and installation tests.
   - [references/linux-app-build.md](references/linux-app-build.md) for Linux DEB/RPM/AppImage/archives, distribution and ABI compatibility, package signing, and installation tests.
   - [references/android-app-build.md](references/android-app-build.md) for APK/AAB and Android signing.
   - [references/android-component-build.md](references/android-component-build.md) for AAR, SDK, Maven, or component outputs.
   - [references/gradle-plugin-build.md](references/gradle-plugin-build.md) for Gradle plugin outputs.
   - [references/enter-flowtime-build.md](references/enter-flowtime-build.md) for the Enter Flowtime packaging conventions.
   - [references/paired-android-submodule-build.md](references/paired-android-submodule-build.md) for parent/child builds with pinned native outputs.
4. Establish the build contract, upload ownership, and evidence states before changing CI or running the selected build.

## Artifact Build Contract

- **Source:** immutable commit/tag and checkout verification.
- **Toolchain:** runner OS, Java/Gradle/AGP or other versions, download digests, caches, and dependency locks; verify the versions actually executed.
- **Platform:** target OS/distribution baseline, architecture, package format, host-versus-target constraints, bundled versus external runtimes, and the installation/upgrade test environment.
- **Build inputs:** module, requested variant (default `release` where variants apply), tasks, and permitted non-source parameters.
- **Signing:** secret names, protected environment, keystore/certificate identity, and verification command. Never print or commit secrets.
- **Outputs:** exact paths and required companion files such as mapping, POM, metadata, or symbols.
- **Identity:** version read from source and any build/run number, plus a stable `build_input_digest` covering source SHA, target, non-source parameters, toolchain/dependency locks, external inputs, and signing configuration. Same SHA with different inputs is a different build; verify rather than edit source.
- **Integrity:** signature checks, checksums, manifest, input identity and final output digests, and source SHA embedded in build evidence. Do not claim byte reproducibility without an actual rebuild digest comparison.
- **Destination:** GitHub Actions Artifacts by default for CI, including artifact name and retention; use another destination only when explicitly requested or already configured. Declare one upload owner and use the shared [handoff schema](references/build-handoff.schema.json) so the same artifact is never uploaded twice.
- **Failure policy:** which missing or invalid output stops the job and which optional telemetry may warn.

For Windows/Linux packages, capture application ID/name, publisher/maintainer, existing version, icons, licenses, assets, install scope, privileges, shortcuts/desktop integration, services/autostart, and upgrade/uninstall/data-retention behavior as applicable. Preserve configured choices; do not add privileged integration or change package identity merely to make a build succeed.

## Configure CI

Prefer repository-owned workflows and scripts. For a new GitHub Actions pipeline with no requested destination, expose or honor the requested variant and default it to `release` where variants apply:

1. Check out the requested ref and record `git rev-parse HEAD`.
2. Install the pinned toolchain and restore safe caches.
3. Load signing material only from protected Actions secrets or environments.
4. Build once, verify the outputs and signatures, and generate a manifest plus checksums that includes the build-input digest.
5. Upload the verified files with `actions/upload-artifact` (or the declared publish implementation), using a traceable name and explicit retention. Verify retrieved bytes or equivalent integrity evidence and record the receipt before any downstream source tag.

For an OS/architecture/package matrix, resolve one source commit for all jobs, pin each toolchain with version and download digest, isolate caches and staging outputs by target, and use unique artifact names containing OS, architecture, format, variant, and source/run identity. Prefer a native target runner unless the chosen toolchain explicitly supports cross-building; packaging success alone does not verify target runtime compatibility. Preserve Linux executable modes and symlinks in a tar archive or native package before artifact upload, and verify the extracted/downloaded result. A restored cache still requires digest verification.

Do not add branch creation, PR management, version commits, merging, or tag creation to an artifact workflow. A tag-triggered workflow may consume a tag but must never create, move, or delete it.

## Execute or Troubleshoot a Build

1. Resolve the requested ref to an exact commit and ensure the worktree or CI checkout matches it.
2. Select the stage boundary: inspect/configure, validate-environment, build, or upload/publish. Configuration alone never authorizes remote build, installation, or upload. An environment-only validation checks downloads, digests, tool versions, and imports without packaging or publishing. Stop at the requested stage. For upload-only requests, validate the existing files and receipt before any transfer and skip the build.
3. Run the repository's existing build entry point; do not invent a parallel build path without explaining why.
4. Verify every required artifact exists, has the expected version/variant/architecture, and is signed when required. For installers and Linux packages, inspect payload metadata and exercise the applicable install, launch, upgrade, and uninstall contract in a disposable target environment. Record unavailable checks explicitly; do not call a package installation-verified without target execution.
5. Generate or validate the build manifest and checksums, including build-input identity.
6. When upload is authorized, only the declared upload owner sends the verified files. Do not rebuild separately for another destination; retries consume the original bytes and receipt after reconciling uncertain uploads.
7. Report source ref, commands, artifacts, signatures, checksums, build-input digest, destination/retrieved-byte receipt, retention, and any stage recorded as unverified, skipped, or failed. A stage that did not run never inherits an earlier success.

For Android app retries, preserve the source ref. If a higher `versionCode` requires a source change, stop and return that work to the source lifecycle instead of editing it here.

## Handoff, Identity, And Evidence

Use [the build environment and identity reference](references/build-environment-and-identity.md) for the full rules. In short:

- One upload owner per artifact (`build` with a receipt, or `publish` uploading build's verified files). The shared [handoff schema](references/build-handoff.schema.json) is versioned and consumed by `source-version-train`; retries never rebuild or resend a successful destination.
- Build identity is the source SHA plus target, variant, output-affecting parameters, toolchain/dependency locks, external inputs, and signing configuration. Identical inputs reuse verified bytes; differing inputs cannot reuse a success.
- Lock maintenance is a closed loop: pin immutable Actions/tool versions and digests, account for indirect floating sources actually used, verify lock/workflow/tool/manifest agreement, re-verify restored caches, and fail on missing or invalid locks instead of silently using latest.
- Report traceable, input-locked, or byte-reproducible as distinct evidence levels. Hosted runner labels are not fixed VM images; long-term replay infrastructure changes stay within user authorization.
- `validate-environment` is an optional read-only stage for dependency/tool verification without packaging or publishing. Record `configured`, `static-checked`, `environment-ready`, `built`, and `install-verified` separately; unexecuted stages are `unverified`.
- Platform tests check host/tool capability first (for example GNU-only `rm --one-file-system` on macOS is a tooling gap), and fault-injection examples use temporary directories and simulated destinations.

## Remote-Write Safety

Configuring a workflow in the requested repository is an implementation change. Dispatching remote CI, uploading to a registry/store, or replacing retention settings is a separate remote action: state the exact run and destination before doing it and require that it is within the user's request.

Follow `git-account-safety` for repository and GitHub operations. Never expose signing material, overwrite an immutable published version, silently change the source ref, enable signing or add a destination without authorization, or claim success without verifying uploaded artifact evidence. Do not modify application versions, branches, PRs, tags, or protection rules to make a build succeed.

## Output Shape

For a pipeline plan or audit, report the source input, build matrix, signing setup, outputs, default or explicit destination, required secrets, validation, and failure behavior.

For an executed build, report the resolved source commit, run URL or local environment, produced files, verification results, checksums/manifest, upload destination, retention, and anything requiring follow-up.
