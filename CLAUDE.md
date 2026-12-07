# Project Rules

<!-- HARNESS:BEGIN -->
## Harness

Claude Code does not auto-load `AGENTS.md`. Import that single canonical
project instruction source. Keep this bare `@` line outside backticks so the
import remains active.

@AGENTS.md

Claude Code does not discover Harness skills under `.agents/skills/`. When the
user explicitly invokes `$<name>`, read `.agents/skills/<name>/SKILL.md` and
follow it; never invoke one otherwise.
<!-- HARNESS:END -->
