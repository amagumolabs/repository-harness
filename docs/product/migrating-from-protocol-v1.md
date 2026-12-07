# Migrating From Protocol V1

A repository installed with the former SQLite `harness-cli` (protocol v1) keeps
working files that tell agents to run commands that no longer exist. The
current installer does not delete them (decision 0027), so the migration is a
short, explicit local step owned by the repository.

## 1. Install The Current Core

From the repository root:

```bash
curl -fsSL "https://raw.githubusercontent.com/amagumolabs/repository-harness/main/scripts/install-harness.sh?$(date +%s)" |
  bash -s -- --merge --yes
```

`--merge` keeps every existing file, replaces the marked Harness block in
`AGENTS.md` after a backup, moves any project section that sat inside the old
markers (for example a language rule) below the new block, and creates or
refreshes `CLAUDE.md` so Claude Code imports `AGENTS.md`. Pass `--no-claude`
to leave `CLAUDE.md` alone. Backups go to `.harness-backup/<timestamp>/`.

## 2. Read What `doctor` Reports

```bash
scripts/bin/harness doctor
```

`note` lines never fail the check. They name what still steers agents to the
old protocol: `scripts/bin/harness-cli`, `harness.db`, and `harness-cli`
mentions in `AGENTS.md`, `CLAUDE.md` or `docs/README.md`. They also report a
missing `## Task Workflow` section and a missing `@AGENTS.md` import.

## 3. Rewrite Or Remove The Leftovers

The repository decides; this list is what a v1 install usually left behind.

| Leftover | Usual action |
| --- | --- |
| `docs/README.md` (the v1 map, kept by `--merge`) | Replace it with a map of this repository. The new `AGENTS.md` block sends agents there first. |
| Sections of `AGENTS.md` outside the block that use v1 lanes, story packets or `harness-cli decision add` | Rewrite them as a `## Task Workflow` section naming the workflow the team uses, its check command and where records live. |
| `docs/HARNESS.md`, `FEATURE_INTAKE.md`, `CONTEXT_RULES.md`, `TOOL_REGISTRY.md`, `TRACE_SPEC.md`, `IMPROVEMENT_PROTOCOL.md`, `HARNESS_*.md` | Delete, or move under `docs/archive/` with a line saying they are historical. Agents read anything named "HARNESS" as current policy. |
| `docs/decisions/README.md`, `docs/product/README.md`, `docs/templates/story.md` and other templates that call `harness-cli` | Remove the `harness-cli` steps. |
| `scripts/README.md`, `scripts/schema/*.sql`, `scripts/bin/harness-cli`, `harness.db` | Delete when nothing else uses them. |
| Project skills or hooks under `.claude/` that call `harness-cli` | Rewrite the step or drop it. |
| Historical records such as `docs/stories/**` | Keep. They are records, not instructions. |

## 4. Check Again

Run `scripts/bin/harness doctor` until no `protocol_v1` note remains, then
commit the migration as one change so it can be reviewed and reverted whole.
Commit before running `$onboard-repository`: it reads documentation and its
own skill files from the committed revision and stops while they have
uncommitted changes.
