# Changelog

All notable changes to capivaOS are recorded here. Versions follow semver;
`.claude-plugin/plugin.json` is the single version source.

## [1.6.0] — 2026-12-01

First curated public release.

- The full spec-driven pipeline: board, adversarial spec interview, plan,
  TDD implementation, verification and PR, with the fast lane, the
  clustered batch-refine lane and the opt-in auto mode.
- Hook-enforced phase guard, sprint-state transition validation, mechanical
  board lock, run-log and guard heartbeat.
- Daily version check at SessionStart: a one-line notice when a newer version
  exists, and a block on retired versions until you update. Turn it off with
  `CAPIVA_NO_VERSION_CHECK=1`.
- Blueprints for .NET hexagonal, Next.js + TypeScript and Python + FastAPI.
- All versions before 1.6.0 are retired.
