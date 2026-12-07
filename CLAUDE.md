# Project Rules

<!-- HARNESS:BEGIN -->
## Harness

Claude Code does not auto-load `AGENTS.md`. Import that single canonical
project instruction source. Keep this bare `@` line outside backticks so the
import remains active.

@AGENTS.md

Harness skills live under `.agents/skills/`. Each has a Claude Code entry
point under `.claude/skills/`, invoked explicitly as `/<name>`. When the user
explicitly invokes `$<name>` instead, read `.agents/skills/<name>/SKILL.md` and
follow it; never invoke one otherwise.
<!-- HARNESS:END -->
