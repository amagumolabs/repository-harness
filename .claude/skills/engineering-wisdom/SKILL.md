---
name: engineering-wisdom
description: Use only when the user explicitly invokes `$engineering-wisdom`. Provide repository-grounded engineering advice using contextual heuristics. Advice does not establish repository policy or authorize an architecture rewrite.
disable-model-invocation: true
---

# engineering-wisdom (Claude Code entry point)

This file only makes the Harness skill `engineering-wisdom` visible to Claude Code. The skill
itself lives at `.agents/skills/engineering-wisdom/SKILL.md`, in the repository root that
holds this `.claude/` directory.

1. Typing `/engineering-wisdom` is the explicit `$engineering-wisdom` invocation that the skill requires.
2. Read `.agents/skills/engineering-wisdom/SKILL.md` in full and follow it exactly.
3. Resolve every relative path it names (`scripts/`, `references/`) from
   `.agents/skills/engineering-wisdom/`, not from this directory.
4. Treat any arguments given with the command as arguments to that skill.
