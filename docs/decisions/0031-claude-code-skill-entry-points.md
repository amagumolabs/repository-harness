# 0031 Claude Code Skill Entry Points

Date: 2026-12-07

## Status

Accepted and active. Narrowly amends decision 0026.

## Context

Decision 0026 installs the Harness skills under `.agents/skills/` and keeps
them explicit-only through `agents/openai.yaml`
(`allow_implicit_invocation: false`). Codex discovers that directory; Claude
Code does not. Claude Code discovers project skills only under
`.claude/skills/<name>/SKILL.md`.

Until now the Claude side relied on one sentence in the `CLAUDE.md` Harness
block: when the user types `$<name>`, read `.agents/skills/<name>/SKILL.md`
and follow it. That works only while the model remembers the sentence. The
skills do not appear in the `/` menu, there is no name completion, and a
Claude Code user has no way to see which Harness skills exist.

## Decision

1. Each Harness skill gets a Claude Code entry point at
   `.claude/skills/<name>/SKILL.md`, beside its canonical package at
   `.agents/skills/<name>/`.
2. **The entry point is a thin pointer, not a copy.** It carries `name`, the
   same `description` as the canonical skill, and
   `disable-model-invocation: true`. Its body tells the agent to read the
   canonical `SKILL.md` and follow it, resolving relative paths from the
   canonical directory, and states that `/<name>` is the explicit
   `$<name>` invocation the canonical skill requires. Instructions, scripts and
   references live only under `.agents/skills/`.
3. `disable-model-invocation: true` is the Claude Code equivalent of
   `allow_implicit_invocation: false`. Every entry point must carry it, so the
   explicit-only rule of decisions 0026 and 0028 holds on both agents.
4. Entry points for core skills are core managed files. They are listed in
   `scripts/harness-install-files.txt`, embedded in the `harness` binary, and
   updated through the same provenance-aware merge as the rest of the core, on
   Bash and PowerShell alike. The engineering-wisdom entry point belongs to the
   engineering-wisdom add-on manifest.
5. `--no-claude` keeps its meaning: it skips only `CLAUDE.md`. The entry points
   are inert files for agents other than Claude Code.
6. The `CLAUDE.md` Harness block names `/<name>` as the invocation and keeps
   the `$<name>` fallback for sessions that do not load project skills.

## Alternatives Considered

1. **Keep the `CLAUDE.md` sentence only.** Rejected: invocation depends on the
   model remembering it, and the skills stay invisible in the `/` menu.
2. **Symlink `.claude/skills/<name>` to `.agents/skills/<name>`.** Rejected:
   the core payload is embedded as file bytes and installed on Windows too,
   where symlinks need privileges, and the update merge refuses symlinks.
3. **Copy the full skill packages under `.claude/skills/`.** Rejected: two
   copies of every instruction and script would drift.
4. **Move the canonical skills to `.claude/skills/`.** Rejected: Codex would
   lose discovery, and installed consumers would face a path migration.
5. **Gate the entry points behind `--claude`.** Rejected: the binary installs
   the core without profiles, so gating would mean installer-side copies that
   `harness update` never refreshes, and a second profile dimension that
   decision 0020 rejects.

## Consequences

Positive:

- Claude Code users see and invoke Harness skills as `/<name>`.
- The explicit-only rule is enforced by both agents' own metadata.
- One canonical source per skill.

Tradeoffs:

- The core payload grows by one small file per skill.
- Repositories installed with `--no-claude` still receive `.claude/skills/`.
- A wrapper and its canonical skill can drift in `description`; a contract
  test compares them.

## Follow-Up

- A new Harness skill must ship its `.claude/skills/` entry point in the same
  change; the manifest contract test fails otherwise.
