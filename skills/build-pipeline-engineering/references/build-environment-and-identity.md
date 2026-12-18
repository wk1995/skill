# Build identity, locking, and environment evidence

Use this reference when a pipeline must be checked rather than merely described
as configured. It applies only to the build stages this Skill owns; source
version changes, PRs, tags, and protection rules stay with
`source-version-train` and the project's existing policy.

## Shared handoff contract

`build-handoff.schema.json` is the versioned (`schema_version: 1`) interface
shared with `source-version-train`. The project must declare one upload owner:

- **build uploads**: the build implementation uploads the verified files once
  and returns a receipt with destination/run/artifact ID, retention, and
  retrieved-byte digest. The source train consumes that receipt and never
  uploads to the same destination again.
- **publish uploads**: the build implementation returns verified files and the
  publish implementation uploads them once. A green build job, an existing
  file, or a bare upload API success is not a receipt.

Retries consume the original verified bytes and receipt; they never rebuild for
another destination. An uncertain upload is reconciled against its destination
receipt or idempotency key before resending. `destination_receipt.verified`
requires the retrieved bytes to match the pre-upload SHA-256 of each declared
artifact.

Produce one receipt per uploaded bundle and destination. Give each file a
unique name and record its own `retrieved_sha256`. Write the project's exact
version and an explicit variant (use `not-applicable` for an unvaried target).
The schema checks structure. Before accepting a success, the consumer must
also match the repository, source, version, targets, build input digest, owner
and destination to its independent request. Compare `expected_artifacts` and
the unique file names to the active matrix. Reject missing or duplicate files,
different destinations, sizes or digests, unmet signing policy and missing
required gates. A failed or uncertain transfer records a reason and never
permits release. Preserve the original bytes and reconcile the destination.

## Full build identity

`build_input_digest` is a stable digest over every declared input that can
change delivered bytes:

- resolved source commit SHA (a branch is recorded only when explicitly requested);
- target OS/distribution/baseline, architecture/ABI, package format, and variant;
- non-source build parameters and flags;
- toolchain, compiler/SDK/packager versions and download digests;
- dependency lock digest and external inputs (models, submodules, generated sources);
- signing configuration identity (never the secret material itself).

The same source SHA with different inputs is a different build identity and
cannot reuse a previous success. Identical inputs reuse the verified original
bytes. A manifest keeps both the input identity and final output digests. Fixed
versions are not claimed to be byte-reproducible when signing timestamps, PDF
metadata, or comparable fields change bytes; a byte-reproducibility claim
requires an actual digest comparison of a rebuild.

## Locking maintenance loop

Lock only what the project actually uses, and keep the lock verifiable:

- Pin Actions to immutable commit SHAs, language runtimes to full versions, and
  compilers/SDKs/packagers to explicit versions with download digests. Verify
  the version and path actually executed by the build.
- Identify indirect floating sources when relevant: Python build isolation and
  unpinned pip/setuptools/wheel/transitive dependencies, sdist temporary build
  dependencies, global .NET/WiX/NuGet configuration, and host-provided browsers,
  fonts, or system tools. Do not invent locks for unused stacks.
- Prefer native package-manager locks and integrity mechanisms. When a snapshot
  repository is chosen, verify signature, package versions, availability, and
  dependency closure; metadata from a different time is not proof that the
  snapshot was usable.
- Check consistency across lock files, workflow-consumed values, the executed
  toolchain, and the manifest. A restored cache still requires digest
  verification; a cache hit is not evidence.
- Define an explicit update step, its verification, and failure behavior. A
  missing or invalid lock must block, not silently fall back to the latest
  source. Existing successful receipts, original packages, and tags are
  immutable when a lock is refreshed.

## Lock levels and hosted-platform boundary

Report one of three evidence levels, not a single ambiguous "reproducible" label:

1. **Traceable** — actual source, host, toolchain, and outputs are recorded.
2. **Input-locked** — versions, digests, and input selection are verifiable.
3. **Byte-reproducible** — a rebuild with the same inputs was compared by output
   digest.

A hosted label such as `ubuntu-22.04` is not a fixed complete VM image. A host
image drift check may be a strict project gate when chosen, but it does not
promise that a historical image remains schedulable; when unavailable, block or
follow an explicit project review decision. Long-term replay requiring a
self-hosted or custom pinned image stays inside the user's infrastructure scope;
do not migrate infrastructure automatically. Snapshot dates, retention windows
such as 90 days, particular tool versions, and strict validation policies are
project choices, never cross-project defaults.

## Environment-only validation mode

Inspect/configure, validate-environment, build, and upload/publish are separate
boundaries. Configuring a workflow does not authorize dispatching remote CI,
installing a product, or uploading an artifact.

Offer an optional **validate-environment** entry that checks dependency
downloads, digests, tool versions, and module/tool imports without invoking the
application packaging or publishing path. Record evidence states separately:

| State | Meaning |
| --- | --- |
| `configured` | files/settings written; nothing executed |
| `static-checked` | syntax/schema/contract checks passed |
| `environment-ready` | dependency/tool checks passed on the stated host |
| `built` | required outputs verified on that host |
| `install-verified` | install/upgrade/uninstall checks passed on a target |

A stage that did not execute is `unverified`; it never inherits a prior stage's
success. A new environment remains `pending` on its coordinator until executed
there. macOS simulation never marks Windows or Linux environment checks ready.

## Platform test capability and fault injection

Check host/tool capability before assigning a failure. For example GNU
`rm --one-file-system` is not available in BSD `rm` on macOS; an unsupported
flag is a tooling gap, not a product regression. Report unexecuted and failed
checks distinctly and never skip a required platform gate by relabeling it.

Provide disposable fault-injection examples for digest mismatch, cache
pollution, missing input, environment drift, hash-lock/workflow disagreement,
and uncertain upload. Use temporary directories and simulated destinations; no
real tag, release, or product package is created. Keep the SKILL entry focused
on routing, invariants, and output evidence, and keep platform-specific and
maintenance detail in references.

### Disposable checks

Use two fixture files in an empty temporary workspace and a fake destination
that counts uploads. Keep the original manifest outside the staging directory.

| Injected condition | Expected result |
| --- | --- |
| Flip a byte of the second downloaded file | Reject the receipt even if the first file matches. |
| Replace a cached tool while keeping its cache key | Reject the digest before running it. |
| Remove a declared external input | Stop before packaging. |
| Simulate a different compiler on the same host label | Report drift and leave environment verification pending. |
| Change the workflow download but retain its old lock | Fail verification without updating the lock. |
| Lose the response after the fake destination records the upload | Read back the receipt, verify both files and retry. The upload count stays one. |
