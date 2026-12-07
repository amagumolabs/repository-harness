---
name: improve-harness
description: Use only when the user explicitly invokes `$improve-harness`. Test one authorized improvement to repository guidance or capabilities against an observed baseline and a fresh rerun. Do not infer permission from ordinary work or automatically reflect after tasks.
disable-model-invocation: true
---

# improve-harness (Claude Code entry point)

This file only makes the Harness skill `improve-harness` visible to Claude Code. The skill
itself lives at `.agents/skills/improve-harness/SKILL.md`, in the repository root that
holds this `.claude/` directory.

1. Typing `/improve-harness` is the explicit `$improve-harness` invocation that the skill requires.
2. Read `.agents/skills/improve-harness/SKILL.md` in full and follow it exactly.
3. Resolve every relative path it names (`scripts/`, `references/`) from
   `.agents/skills/improve-harness/`, not from this directory.
4. Treat any arguments given with the command as arguments to that skill.
