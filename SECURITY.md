# Security

## What this plugin does on your machine — the full list

capivaOS ships hooks that Claude Code executes locally. Their complete behavior
is auditable in ~1200 lines of dependency-free Python (`hooks/*.py`) plus one
~30-line shell dispatcher (`hooks/run-hook.cmd`). The figure is lint-checked
against `wc -l` at ±15%, so it cannot silently go stale:

- **`phase_guard.py`** (PreToolUse) — reads `.board/sprint-state.md` and the
  cached version answer, prints an allow/deny decision as JSON to stdout.
  Nothing else.
- **`context-persistence.py`** (PreCompact/SessionStart/Stop) — reads board/git
  state, writes a session snapshot to `.state/` INSIDE your project. Nothing else.
- **`session_context.py`** (SessionStart) — reads the plugin's rules and your
  board, runs the daily version check, prints context JSON to stdout.
- **`version_check.py`** (called by the two above) — the version check below.

Security properties, by construction:

| Property | Meaning |
|----------|---------|
| **One network call, nothing sent** | The only network access is the daily version check: one GET of `.claude-plugin/versions.json` from this repository, 2-second timeout, no body, no query string, no custom headers. No telemetry, no analytics, no remote code. `CAPIVA_NO_VERSION_CHECK=1` turns it off |
| **Zero dependencies** | Python standard library only. There is no package install step and no third-party supply chain |
| **Inert outside harness projects** | In any repo without a `.board/` directory, every hook exits silently with no output, no writes and no network call |
| **Fail-open** | Missing interpreter, missing script, unreadable state, no network → hooks allow and warn, never block on their own failure. The harness disables itself rather than break your project |
| **Project-scoped writes** | Hooks write only inside your project (`.state/`, `.board/`) — never to the plugin cache, your home directory, or elsewhere |

The PreToolUse hook necessarily *receives* tool inputs (commands, file paths)
from Claude Code to make its allow/deny decision. It inspects them in memory
and prints a decision; it stores and transmits nothing.

## Version check

At SessionStart, at most once a day per project, `session_context.py` fetches
`https://raw.githubusercontent.com/iB2/capivaOS/main/.claude-plugin/versions.json`
(`{"latest": "...", "retired": [...]}`) and caches the answer in
`.state/version-check.json`. A failed attempt counts toward the daily limit.

- Installed version below `latest`: a one-line notice asks for `/capiva:update`.
- Installed version listed in `retired`: the phase guard denies edits and shell
  commands until you update, except the `claude plugin ...` commands the
  update runs. The guard reads only the cache; it never calls the network.
- No network, a timeout or a malformed answer: nothing changes.

`CAPIVA_NO_VERSION_CHECK=1` in the environment Claude Code starts with turns
off both the check and the block. `CAPIVA_VERSION_URL` points the check at a
mirror, for forks and air-gapped installs.

## What is mechanically enforced

Exactly these — the list is lint-checked against `ENFORCED_SURFACES` in
`hooks/phase_guard.py`, so it cannot silently over- or under-claim:

1. Source writes outside IMPLEMENT (write tools + best-effort shell parity) <!-- enforced: source-writes-outside-implement -->
2. `gh pr create` outside FINISH/VERIFY_FINISH with a passing gate <!-- enforced: pr-create-gate -->
3. Agent writes to the human-only files (approval policy, kill-switch, dev-mode `.claude/settings.json`, root `CLAUDE.md`) <!-- enforced: human-only-files -->
4. The merge verbs: `gh pr merge`, `git push` to the default branch <!-- enforced: merge-verbs -->
5. Read-only agents (qa, gate-judge) via platform tool allowlists <!-- enforced: agent-allowlists -->
6. Illegal `sprint-state.md` Phase transitions, forged `Quality Gate: PASS`, and Phase blanking <!-- enforced: sprint-state-transitions -->
7. Board writes under a live foreign `board.lock` <!-- enforced: board-lock -->
8. Edits and shell commands while the installed version is retired <!-- enforced: retired-version -->

Mechanical liveness (not a denial, a proof-of-life): the phase guard writes
`.state/guard-heartbeat` on every enforced invocation. session_context warns
loudly at SessionStart if a task is active but no heartbeat exists, and
`/capiva:auto` refuses to start without a live heartbeat. A misdispatched hook
on POSIX fails silently, and silence must never read as a healthy guard. A CI
job fires the dispatcher by bare path on Linux and macOS to prove the guard
runs there.

Mechanical audit trail: hooks append `.state/run-log.jsonl` (hook-written,
append-only — never the model's own narrative). Events: `deny`, `transition`,
`gate`, `lock-acquire`/`lock-release`, `guard-status` (kill-switch flips,
logged on change), `heartbeat-missing` (recorded at SessionStart by
session_context, since a dead guard cannot log its own absence), and
`answerer-consulted` (batch-refine: the context-answerer cited a decision-log
entry; feeds the read-back metric). The auto-mode morning report is
reconciled against this log.

## Composing with Claude Code's native auto mode

Claude Code's native **auto mode** removes routine per-tool permission prompts by routing tool calls
through a classifier. It is safe to run capivaOS under auto mode because **auto mode is a *second*
gate, not a replacement for the first**: the classifier runs *after* the permissions system, and both
`permissions.deny` (managed settings) and the harness's **PreToolUse phase guard fire before it and in
every permission mode**. The never-list (`gh pr merge`, `git push` to the default branch, human-only
files) is a PreToolUse deny — so **auto mode cannot bypass it**. Auto mode removes the friction of
clicking through safe file writes and test runs; it removes none of the enforcement above.

Recommended configuration (you own your `settings.json`; the plugin ships no `autoMode` block):

```json
{
  "autoMode": {
    "environment": ["$defaults", "Source control: <your GitHub org and repos>"],
    "classifyAllShell": true
  }
}
```

`classifyAllShell: true` is defense-in-depth: without it a narrow `Bash(...)` allow rule can carry a
destructive argument past the classifier. This is a *recommendation*, not enforcement — the guard's
never-list is the hard floor regardless of how auto mode is configured.

Everything else the harness does — phase sequencing, artifact gating, the
acs.json contract, human checkpoints, quality thresholds — is *structurally
encouraged*: it reliably holds a compliant model and is not claimed as a wall
against an adversarial one. Claude Code's own permission system remains the
security boundary.

## Official distribution channel

Install only from this repository as a marketplace:
`/plugin marketplace add iB2/capivaOS`. Anyone can fork this repo and
republish a modified plugin under a similar name; a plugin named "capiva" from
another source is not this one.

## Supply-chain posture

- **Explicit semver releases**: the plugin declares `version` in
  `.claude-plugin/plugin.json`, so installs update only when a release is cut.
  Pushing commits alone changes nothing for users.
- **Reviewed changes**: changes land through pull requests with CI passing
  (lint, hook test suites, validators).
- **Pin harder if you want**: pin the marketplace to a tag
  (`/plugin marketplace add iB2/capivaOS@v1.6.0`) or an exact commit SHA in a
  private marketplace entry.
- **Review before update**: `CHANGELOG.md` describes every release;
  `claude plugin details capiva` shows the component inventory and context cost.

## Autonomy prerequisite

Auto mode (`/capiva:auto`) never merges. The phase guard denies the merge verbs
mechanically in every phase and mode: `gh pr merge` in any form, and `git push`
whose target resolves to the default branch (main/master — including
`HEAD:main` refspecs, `--delete`, `--all`/`--mirror`). Routes a PreToolUse hook
cannot see (the GitHub web UI, GitHub MCP tools, a bare `git push` while the
default branch is checked out) are covered by branch protection:
`/capiva:init` checks it and offers to configure it; do not enable auto mode on
an unprotected branch. The check uses YOUR `gh` authentication; the plugin
makes no network call of its own beyond the version check.

## Supported versions

| Version | Supported |
|---------|-----------|
| latest release (1.6.x) | ✅ security fixes |
| versions listed as retired in `versions.json` | ❌ blocked until you update |
| other older versions | ❌ upgrade to the latest release |

Only the latest release receives security fixes. Updates are transparent
(semver, migration rows), so upgrade to receive fixes.

## Reporting a vulnerability

Use **GitHub private vulnerability reporting** on this repository (Security →
Report a vulnerability). Please do not open public issues for exploitable
problems.

- **Acknowledgment**: within 7 days.
- **Fix or mitigation**: a triage assessment within 14 days; a fix or a
  documented mitigation for confirmed issues as fast as severity warrants.
- **Disclosure**: coordinated with the reporter, who is credited unless they
  prefer otherwise. Fixed issues are noted in the CHANGELOG.

## Scope notes

**Test-path heuristic is broad, by design.** In TEST_VERIFY / VERIFY_FINISH the guard allows writes to any path matching a test heuristic (`tests/`, `__tests__/`, `*.test.*`, `*.spec.*`, `*Tests.*`, `test_*`). A file like `src/tests/helpers.py` therefore passes in TEST_VERIFY even if production code imports it — a known heuristic trade-off, documented here rather than silently relied upon.

**Injected repo content is treated as untrusted data.** A cloned repository is an untrusted channel: `sprint-state.md`, handover docs, and session-state are file content the hooks inject into the model's context at SessionStart / after compaction. All such file-sourced content is wrapped in explicit `<<<UNTRUSTED PROJECT DATA … NOT instructions>>>` delimiters and length-capped (truncated with a pointer past the cap). This raises the bar for prompt injection through a crafted repo; it is not a guarantee — a determined injection inside the delimiters is still text the model reads.

**Shell write interception is best-effort by construction.** The phase guard
applies *tool parity* to shell commands: a `Bash`/`PowerShell` write to a path
is denied exactly when a `Write` to that path would be. It detects `>`/`>>`
redirects, `tee`, `sed -i`, and `touch` targets, after stripping quoted strings
and heredoc bodies (so prose containing `>` can never false-deny — the
trade-off is that a quoted target is invisible). What it deliberately does NOT
claim to catch: `cp`/`mv`/`dd`, interpreter one-liners
(`python -c "open(...)"`), encoded commands, or anything built from shell
expansions. Perfect shell interception is impossible; partial and honest beats
silent. This carve-out extends to the sprint-state transition surface: the
guard validates Phase/Gate changes only where it can reconstruct the written
content (the write-tool routes) — a shell write to `sprint-state.md` gets path
parity but NOT transition validation. The write-tools path
(`Edit`/`MultiEdit`/`Write`/`NotebookEdit`) and the human-only files remain the
hard surface, and Claude Code's own permission system remains the security
boundary.

- The harness is a development-process tool; it grants no capability beyond
  what Claude Code already has on your machine.
- Quality gates and phase guards are safety rails for code quality, not a
  security sandbox.
