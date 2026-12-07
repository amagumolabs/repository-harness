---
name: onboard-repository
description: Use only when the user explicitly invokes `$onboard-repository`. Inspect an unfamiliar repository, trace one operational path, identify missing capabilities, and propose evidence-backed knowledge improvements. The first pass is read-only; apply exact approved items only within the requested scope.
disable-model-invocation: true
---

# onboard-repository (Claude Code entry point)

This file only makes the Harness skill `onboard-repository` visible to Claude Code. The skill
itself lives at `.agents/skills/onboard-repository/SKILL.md`, in the repository root that
holds this `.claude/` directory.

1. Typing `/onboard-repository` is the explicit `$onboard-repository` invocation that the skill requires.
2. Read `.agents/skills/onboard-repository/SKILL.md` in full and follow it exactly.
3. Resolve every relative path it names (`scripts/`, `references/`) from
   `.agents/skills/onboard-repository/`, not from this directory.
4. Treat any arguments given with the command as arguments to that skill.
