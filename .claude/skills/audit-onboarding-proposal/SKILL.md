---
name: audit-onboarding-proposal
description: Use only when the user explicitly invokes `$audit-onboarding-proposal`. Independently audit an onboarding transcript and exact evidence-backed proposals. Remain read-only and verify claims against pinned repository evidence rather than trusting the producer.
disable-model-invocation: true
---

# audit-onboarding-proposal (Claude Code entry point)

This file only makes the Harness skill `audit-onboarding-proposal` visible to Claude Code. The skill
itself lives at `.agents/skills/audit-onboarding-proposal/SKILL.md`, in the repository root that
holds this `.claude/` directory.

1. Typing `/audit-onboarding-proposal` is the explicit `$audit-onboarding-proposal` invocation that the skill requires.
2. Read `.agents/skills/audit-onboarding-proposal/SKILL.md` in full and follow it exactly.
3. Resolve every relative path it names (`scripts/`, `references/`) from
   `.agents/skills/audit-onboarding-proposal/`, not from this directory.
4. Treat any arguments given with the command as arguments to that skill.
