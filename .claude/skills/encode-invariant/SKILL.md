---
name: encode-invariant
description: Use only when the user explicitly invokes `$encode-invariant`. Convert accepted repository rules into native mechanical validation with positive and negative proof. Do not infer policy from conventions, code patterns, tests, defaults, or undocumented preferences.
disable-model-invocation: true
---

# encode-invariant (Claude Code entry point)

This file only makes the Harness skill `encode-invariant` visible to Claude Code. The skill
itself lives at `.agents/skills/encode-invariant/SKILL.md`, in the repository root that
holds this `.claude/` directory.

1. Typing `/encode-invariant` is the explicit `$encode-invariant` invocation that the skill requires.
2. Read `.agents/skills/encode-invariant/SKILL.md` in full and follow it exactly.
3. Resolve every relative path it names (`scripts/`, `references/`) from
   `.agents/skills/encode-invariant/`, not from this directory.
4. Treat any arguments given with the command as arguments to that skill.
