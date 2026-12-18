# Changelog

## [Unreleased]

## [1.0.0] - 2026-12-18

- Change-Type: initial
- Summary: Provide portable guidance for PostgreSQL and MySQL design, workload diagnosis, migration and recovery.
- Compatibility: First release. No existing component or data format changes. No migration is required.
- Stable-Contract: Review and prepare offline changes from available evidence. Verify the target, role, authorization, failure limits and recovery path before live changes. Report measured results separately from proposed improvements.
- Readiness: Compared trigger boundaries and offline, live and failed-migration scenarios across both READMEs and the engine guides. Checked PostgreSQL 17 and MySQL 8.4 documentation and pinned upstream notices. This is an instruction-only release with no bundled database client.

- Introduce PostgreSQL/MySQL schema review, evidence-based SQL optimization, migration, and operational diagnosis workflows.
- Define explicit triggers and exclusions, aligned English/Chinese usage guidance, and a portable Agent-build boundary.
- Distinguish offline changes from authorized live execution; cover EXPLAIN ANALYZE effects, partial DDL failure, bounded backfills, and verified recovery.
- Add version-aware engine references and pinned attribution to Supabase, PlanetScale, and Jeffallan Skills. No runtime client or automatic database execution is bundled.
