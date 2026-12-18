# Build pipeline model

Use this reference when designing a new build pipeline or when the target does not fit a more specific reference.

## Target types

| Target | Typical outputs | Default CI destination | Key risk |
| --- | --- | --- | --- |
| Android app | APK, AAB, mapping, metadata | GitHub Actions Artifacts | signing, variant, `versionCode` |
| Android component | AAR, POM, module metadata, sources/docs | GitHub Actions Artifacts | coordinates and dependency metadata |
| Gradle plugin | implementation JAR, marker, POM | GitHub Actions Artifacts | marker and compatibility mismatch |
| Native component | SO/framework/archive, manifest | GitHub Actions Artifacts | toolchain and ABI mismatch |
| Windows application | EXE installer, MSI, MSIX, portable ZIP, symbols | GitHub Actions Artifacts | installer identity, runtime/architecture, signing and upgrade behavior |
| Linux application | DEB, RPM, AppImage, tar archive, debug symbols | GitHub Actions Artifacts | distribution/libc baseline, dependencies, permissions and package lifecycle |
| Other package | platform-specific bundle | GitHub Actions Artifacts | missing target-specific validation |

An explicitly requested registry, store, or repository overrides the default destination, but it does not change the source boundary.

## Durable invariants

- Resolve the requested source ref to one exact commit and record it in build evidence.
- Honor the requested build variant. For targets with variants, when none is supplied, use `release` (or the build system's equivalent) and report that default explicitly.
- Read version identity from source or declared build inputs; never commit version changes from this workflow.
- Pin the toolchain and use repository-owned build scripts when available.
- Load credentials only from protected secret stores and never expose them in logs or artifacts.
- Build once, verify once, and upload that verified output under one declared upload owner rather than rebuilding or resending per destination. Consume the versioned handoff receipt; retrieved bytes must match the verified pre-upload digest.
- Build identity is a stable digest over source SHA, target OS/ABI/format/variant, output-affecting non-source parameters, toolchain/dependency locks, external inputs, and signing configuration. Same SHA with different inputs cannot reuse a success; identical inputs reuse the verified original bytes.
- Lock only inputs the project actually uses: immutable Action commits, full runtime/compiler/SDK/packager versions with download digests, native dependency locks or verified snapshot repositories. A restored cache still needs digest verification; a missing/invalid lock fails closed.
- Report traceable, input-locked, and byte-reproducible as distinct levels. Hosted image labels are not fixed VM images and strict drift checks are project choices, not cross-project guarantees.
- Generate a manifest and checksums from the final signed/packaged bytes, sufficient to connect each output to source, variant, toolchain, workflow run, and build-input digest. Include OS/distribution baseline, architecture, package format, runtime policy, signer or explicit unsigned status, file size, SHA-256, and verification results for Windows/Linux targets. Do not claim byte reproducibility without a digest comparison of a rebuild.
- An artifact workflow may consume a tag but never creates, moves, or deletes source tags or branches.

## Contract checklist

- Which commit or tag is the immutable input?
- What runner, toolchain, dependency locks, and cache keys are required?
- What exact task or script produces each output?
- Which variant, ABI, flavor, or publication is expected? For targets with variants, if omitted, has `release` been recorded as the default?
- Which OS/distribution versions, architectures, package formats, runtime dependencies, and installation scopes are supported? Read the [Windows](windows-app-build.md) or [Linux](linux-app-build.md) reference for those targets.
- Which clean-install, launch, upgrade, silent-install, and uninstall checks apply, and where will they execute without relying on the build machine's dependencies?
- Which secrets and protected environment provide signing?
- How are signature, metadata, and artifact version verified?
- Which companion outputs—mapping, symbols, POM, module metadata, manifest—are mandatory?
- What artifact name and retention period are used in GitHub Actions Artifacts?
- Which failures are blocking, and which optional uploads may warn?

## Failure semantics

- Source-ref mismatch, missing toolchain, build failure, signature failure, or required-output mismatch blocks upload.
- Upload failure or an unverified receipt means the artifact run is incomplete even if local packaging succeeded. An uncertain upload is reconciled, not resent blindly.
- Optional telemetry or symbol upload may warn only when repository policy explicitly makes it non-blocking.
- A retry uses the same resolved source commit and build-input digest. If a source version change is required, stop and return it to the source lifecycle.
- Environment-only validation is not a build: unexecuted stages are recorded as unverified and cannot inherit success from another host or earlier stage.
