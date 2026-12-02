# Contributing to capivaOS

Issues and pull requests are welcome. Review is best-effort, so for a large
change, open an issue that describes the problem first. Report security
problems through the process in [SECURITY.md](SECURITY.md), not in public
issues.

## Running the checks locally

Everything CI runs, all stdlib-only Python 3.10+, nothing to install:

```
python scripts/harness_lint.py --self-test   # the linter proves it catches seeded drift
python scripts/harness_lint.py               # cross-reference and parity checks
python scripts/validate_impl_report.py --self-test
python scripts/validate_decisions.py --self-test
python scripts/validate_review_packet.py --self-test
python scripts/validate_feature_doc.py --self-test
python scripts/public_guard.py --self-test
python scripts/bump_version.py --check       # release contract
python hooks/tests/scenario_phase_guard.py   # guard deny/allow scenarios
python hooks/tests/scenario_plugin_hooks.py  # dispatcher, injection, persistence
python hooks/tests/scenario_state_machine.py # transitions, lane predicate, gate routing
python hooks/tests/scenario_version_check.py # daily version check and retired block
```

The scenario files are deliberately not named `test_*.py`: `pytest` would
collect zero tests and exit green. They are self-contained runners.

`scripts/public_guard.py <denylist>` scans every tracked file for patterns
you keep outside the repository (names, hosts, anything that must not be
published). Run it before you publish a fork.

## House rules CI holds you to

1. **Claim and code land in the same commit.** Anything described as
   "mechanically enforced" must exist in `ENFORCED_SURFACES`
   (`hooks/phase_guard.py`) with its `<!-- enforced: X -->` markers in
   README and SECURITY.md, its deny logic, and its scenarios. Lint check 13
   fails a partial landing in either direction.
2. **A bug class found is a lint check added.** Every check ships with a
   seeded fragment in `--self-test` proving it catches what it claims.
3. **Fail-open is the posture.** Hooks never block a session on their own
   failure: reads fail open loudly, missing interpreters exit 0.
4. **Zero dependencies, one network call.** Hooks and scripts use the Python
   standard library only. The daily version check is the only network access
   anything shipped makes.
5. **Schema changes need a migration row** in
   `skills/update-project/SKILL.md` in the same release.
   `bump_version.py --check` blocks the release without it.
6. **Rules state themselves.** A skill, rule or hook says the rule and its
   reason where it applies; it never points to a document users do not have.
   Lint check 15 enforces it.

## Most useful contributions

- Running the harness on a real project and reporting where it fought you.
- A new blueprint (Go, Java, Rails…), validated with
  `python scripts/harness_lint.py --check-blueprint <dir>`.
- A deny bypass that is not among SECURITY.md's documented limits.
