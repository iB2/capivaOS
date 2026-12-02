<p align="center"><img src="docs/assets/capiva-orchestrator.png" alt="capivaOS mascot orchestrating multiple projects" width="420"></p>

# capivaOS — Spec-Driven Development Harness for Claude Code

capivaOS is a Claude Code plugin that runs your work through a fixed pipeline:
a task on a board, an adversarial spec interview, a plan, test-first
implementation, verification and a pull request. A state machine on disk
decides which phase may run, hooks deny the actions a phase does not allow,
and you approve every gate that matters. It works with any stack through
blueprints.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin%20marketplace-5A45FF)](#install)

What it is and is not for: [docs/SCOPE.md](docs/SCOPE.md). Security
properties: [SECURITY.md](SECURITY.md).

## Install

Inside Claude Code:

```
/plugin marketplace add iB2/capivaOS
/plugin install capiva@capiva
```

From a terminal (CI, scripts):

```bash
claude plugin marketplace add iB2/capivaOS
claude plugin install capiva@capiva --scope project
```

To have every teammate prompted to install it, commit this to the repo's
`.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "capiva": { "source": { "source": "github", "repo": "iB2/capivaOS" } }
  },
  "enabledPlugins": { "capiva@capiva": true }
}
```

Offline: clone this repo to a shared path and run
`claude plugin marketplace add /path/to/capivaOS`. Everything works from the
clone; set `CAPIVA_NO_VERSION_CHECK=1` to skip the daily version check too.

## First steps

1. Open the project you want to work on and run `/capiva:init`. It scaffolds
   `.board/` (task board and sprint state) and the docs skeleton, checks your
   project docs, detects your stack and records the blueprint.
2. Write `docs/CONTEXT.md` (your domain glossary) and
   `docs/specs/INTAKE-summary.md` (project scope). Init tells you what is
   missing.
3. Add tasks to `.board/tasks.md`.
4. Run `/sprint`. It picks the next task, chooses the lane and walks you
   through the phases. Each phase stops at its gate and waits for you.

> **Invoking skills.** Claude Code shows plugin skills under their short
> name: type `/sprint`, not `/capiva:sprint`. Only `init` collides with a
> built-in command, so it shows as `/capiva:init`. This README uses the
> namespaced form so the names are unambiguous.

## How it works

```
/capiva:init ─→ IDLE ─→ TRIAGE ─→ GRILL_SPEC ─→ PLAN ─→ IMPLEMENT ─→ TEST_VERIFY ─→ FINISH ─→ IDLE
 🧑 docs                       🧑 approve spec  🧑 approve plan     🧑 review report  🧑 merge

Fast lane (small, low-risk tasks): IDLE ─→ TRIAGE ─→ SPEC_PLAN ─→ IMPLEMENT ─→ VERIFY_FINISH ─→ IDLE
                                                   🧑 one gate                 🧑 one gate
```

1. **Pick a task** from the board. TRIAGE selects the full lane or the fast
   lane (P2/P3, no new files, no schema or architecture change, no new
   dependency).
2. **Grill the spec** until no ambiguity is left. Output: a spec and a
   machine-readable AC list (`acs.json`).
3. **Plan** with current library docs (Context7) into micro-tasks: `PLAN.md`.
4. **Implement** through tool-restricted subagents, test first.
5. **Verify**: integration tests, static analysis, an end-to-end exercise of
   the feature and an adversarial QA review, in a quality report built from
   the AC list.
6. **Ship** a PR that traces every AC. The merge is always yours.

Every phase reads and writes `.board/sprint-state.md`. A skill refuses to run
in the wrong phase, and each phase's artifacts gate the next. Each 🧑 is a
blocking checkpoint: silence is not approval.

For a whole backlog, `/capiva:refine` grills every eligible task in one
attended session and records your approvals. `/capiva:auto` then works the
approved tasks unattended in fresh-context phases. It shows a pre-flight
confirmation, opens PRs and never merges. Pass `unattended` (or set
`- **Auto Preflight**: off` in `.board/harness-config.md`) for scheduled runs.

### What is enforced, and how

**Mechanically enforced**: a hook or the platform denies the action, whatever
the model decides. The list is lint-checked against `ENFORCED_SURFACES` in
`hooks/phase_guard.py`.

| Mechanism | What it denies |
|-----------|----------------|
| **Phase guard: source writes** (PreToolUse) <!-- enforced: source-writes-outside-implement --> | Source writes outside IMPLEMENT (tests also in TEST_VERIFY/VERIFY_FINISH), through Edit/MultiEdit/Write/NotebookEdit and shell writes (redirects, `tee`, `sed -i`, `touch`) |
| **Phase guard: PR gate** <!-- enforced: pr-create-gate --> | `gh pr create` outside FINISH/VERIFY_FINISH or without a passing quality gate |
| **Phase guard: human-only files** <!-- enforced: human-only-files --> | Agent writes, in every phase, to `.board/approval-policy.md`, the kill-switch marker, dev-mode `.claude/settings.json` and root `CLAUDE.md` |
| **Phase guard: merge verbs** <!-- enforced: merge-verbs --> | `gh pr merge` and `git push` to the default branch, in every phase and mode. The merge decision is never delegated to an agent |
| **Phase guard: state transitions** <!-- enforced: sprint-state-transitions --> | Illegal Phase jumps in `sprint-state.md`, a `Quality Gate: PASS` with no report on disk, and a blanked Phase |
| **Phase guard: board lock** <!-- enforced: board-lock --> | Board writes while another live holder has the lock (`board_lock.py`, atomic create) |
| **Phase guard: retired version** <!-- enforced: retired-version --> | Edits and shell commands while the installed plugin version is retired, until you update (see below) |
| **Tool-restricted agents** (platform) <!-- enforced: agent-allowlists --> | qa and gate-judge are read-only by construction, so they cannot change what they review |

**Structurally encouraged**: the pipeline makes the disciplined path the easy
one. These hold a cooperative model; they are not walls against a drifting one.

| Mechanism | What it prevents |
|-----------|------------------|
| Init gate | Running the pipeline without project docs or a blueprint |
| Phase sequencing in skills | Skills running out of order |
| Artifact gates | Advancing without the required outputs |
| `acs.json` contract | ACs dropped silently (status flips are agent-attested, a known residual gap) |
| Human checkpoints | Silence read as approval (the hook enforces only the recorded gate status at PR time) |
| Quality gates | PRs below the thresholds in `rules/quality-gates.md` |

Known limits of the deny surface are listed in [SECURITY.md](SECURITY.md).
Shell interception is best-effort, and merges through the GitHub web UI or
MCP tools are covered by branch protection, not by hooks.

## Version check

At SessionStart, at most once a day per project, the plugin fetches
`.claude-plugin/versions.json` from this repository: one GET, a 2-second
timeout, no data sent. It compares the installed version with the answer:

- **A newer version exists**: one line asks you to run `/capiva:update`.
- **Your version is retired**: the phase guard blocks edits and shell
  commands with a message saying how to update. The update commands
  themselves (`claude plugin ...`) stay allowed.
- **No network or any error**: the session continues as normal.

The answer is cached in `.state/version-check.json` inside your project. To
turn the check off, and with it the retired-version block, start Claude Code
with:

```bash
CAPIVA_NO_VERSION_CHECK=1
```

## Update

```
/capiva:update
```

It refreshes the marketplace, updates the plugin, reloads it and checks the
project schema. When a release changed the scaffolded file formats, it runs
`/capiva:update-project`, whose migrations are idempotent, forward-only and
never destroy your content. Releases are explicit semver; see
[CHANGELOG.md](CHANGELOG.md).

## Uninstall

```
claude plugin uninstall capiva@capiva
claude plugin marketplace remove capiva
```

`.board/`, `.state/` and the `docs/` artifacts stay in your repo as plain
markdown. Without the plugin nothing runs and nothing is enforced; keep them
as your decision history or delete them.

## Skills

| Skill | Phase | Produces |
|-------|-------|----------|
| `/capiva:init` | 0 — Bootstrap | Scaffolded board and docs, blueprint config, schema stamp |
| `/capiva:sprint` | Orchestrator | State transitions, lane selection, the loop |
| `/capiva:refine` | Clustered lane (REFINING) | Batch-grilled backlog with approved specs |
| `/capiva:grill-spec` | 1 — GRILL_SPEC | `docs/specs/TASK-ID-spec.md`, `TASK-ID-acs.json`, CONTEXT.md terms, ADRs |
| `/capiva:plan` | 2 — PLAN | `PLAN.md`, `docs/tech-context/TASK-ID-tech.md` |
| `/capiva:implement` | 3 — IMPLEMENT | Code and tests on a feature branch, validated JSON reports |
| `/capiva:test-verify` | 4 — TEST_VERIFY | `docs/reports/TASK-ID-quality.md`, AC statuses |
| `/capiva:finish` | 5 — FINISH | PR and board update |
| `/capiva:spec-plan` | Fast lane | Spec-lite and plan behind one gate |
| `/capiva:verify-finish` | Fast lane | Verification and PR behind one gate |
| `/capiva:auto` | Unattended | Approved backlog worked to PRs, a review packet, feature docs |
| `/capiva:handover` | Any | `docs/handover/TASK-ID-handover.md` for multi-session work |
| `/capiva:update` | Any | Safe engine update |
| `/capiva:update-project` | Any | Scaffolded-file migration after an update |

Agents: dev, qa and arch work inside the phases; gate-judge, phase-runner and
context-answerer serve auto mode and batch-refine. Each has a
platform-enforced tool allowlist.

## Blueprints

Stack-specific patterns (coding standards, test frameworks, build commands)
live in blueprint reference files; the pipeline itself is universal.

| Blueprint | Stack | Architecture |
|-----------|-------|-------------|
| `dotnet-hexagonal` | .NET 10 / C# 13 | Hexagonal (Ports & Adapters) |
| `python-fastapi` | Python 3.13 / FastAPI | Layered (api → services → repositories → db) |
| `nextjs-typescript` | Node.js 22 / Next.js 15+ / App Router | Feature-based colocation |

`/capiva:init` selects the blueprint. For another stack, create
`capiva-blueprints/<name>/reference.md` in your project with the standard
sections (§project, §stack, §architecture, §coding-standards,
§enterprise-patterns, §test-stack, §static-analysis, §build-commands, §ci-cd,
§qa-checklist, §deviation-rules).

## Requirements

- **Claude Code** with plugin support.
- **Python 3** as `py`, `python` or `python3`. The hooks turn themselves off if
  it is missing.
- **Git** and your stack's toolchain.
- **Context7 MCP**, recommended for current library docs during planning:

  ```json
  {
    "mcpServers": {
      "context7": { "command": "npx", "args": ["-y", "@upstash/context7-mcp@latest"] }
    }
  }
  ```

- **A protected default branch** (PRs required) before you use auto mode.
  `/capiva:init` checks it and offers to configure it.
- **Credentials in the environment** for headless runs (`claude -p` in CI or
  cron).

When something fails, see [docs/troubleshooting.md](docs/troubleshooting.md).

## Contributing

Issues and PRs are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) lists the local
checks CI runs.

## Credits

capivaOS builds on ideas from [Matt Pocock's skills](https://github.com/mattpocock/skills)
(the adversarial spec interview) and [Superpowers](https://github.com/obra/superpowers)
by obra (the SDD and TDD pipeline).

## License

MIT. See [LICENSE](LICENSE).
