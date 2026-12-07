# 0030 Repository Survey Pass For Brownfield Onboarding

Date: 2026-12-07

## Status

Proposed

## Context

Decision 0026 installed `$onboard-repository`: one operational path per pass,
a read-only first pass, and an apply pass only after exact approval. The pass
is reliable but narrow.

A blank brownfield trial on a client frontend (React, about 1,100 source
files, almost no docs; report `harness-trial-reports/onboard-fe-blank.md` in
the owner's workspace, 2026-12-07) showed three costs of using it as the first
onboarding step:

1. **One pass covers one path.** A repository with thin docs has several
   paths (build and test, add a feature, call a backend, auth, deploy). Each
   needs its own propose, approve, apply cycle (about $1.5 to $1.9 per pass
   with Opus). The owner expected one onboarding to produce a usable map.
2. **Per-path passes record cheap facts.** The build and test pass proposed 17
   bullets of build and CI mechanics. A fresh agent with that section and a
   control agent without it passed the same replay criteria, on both Opus and
   Sonnet, at the same cost. Those facts sit in three small files
   (`package.json`, `README.md`, the CI file) and a fresh agent rederives them
   in about five turns.
3. **Proposals do not stack.** The evidence capsule pins the docs root at its
   Git revision. The second pass built its patch from committed `AGENTS.md`
   and ignored the first pass's applied but uncommitted section, so applying
   it required a recompute or a commit in between.

The architecture pass, by contrast, found facts spread across many files that
a fresh agent cannot rederive cheaply: a route marked `auth: true` with no
`permissions` is open to every signed-in user, new permissions reach two roles
automatically, two requester styles coexist with different error envelopes.
That is the knowledge worth writing down first.

## Decision

Proposed, not yet accepted:

1. Add a **survey mode** to `$onboard-repository` (`$onboard-repository
   survey`), not a third skill. It reuses the same safety contract, read-only
   first pass, evidence capsule v3 and exact-approval apply pass.
2. A survey covers the whole repository in breadth instead of one path in
   depth. Its first pass produces one proposed map with these parts: stack and
   entry points, module layout, cross-cutting boundaries (routing,
   authorization, backend access, state, errors), the commands that build and
   test the code, traps (behaviour that is easy to get wrong), and the
   decisions the owner must make. Each claim keeps an evidence classification
   and a source.
3. **Rederivability filter.** A survey leaves out a fact when a fresh agent
   can read it from one manifest or configuration file in a few turns, unless
   getting it wrong is costly or dangerous (for example, a command that hangs
   or deploys). It keeps facts that need several files, git history or a run
   to establish.
4. **Target.** The map goes to a consumer-owned file, `docs/repository-map.md`,
   with one line in `AGENTS.md` pointing at it. It never goes into a code root
   of a wrapper layout or inside the managed markers.
5. **Stacking.** The apply pass ends by proposing a documentation-only commit
   of the approved change (the commit itself still waits for the owner). A
   later pass whose docs root has uncommitted changes in a target file stops
   and asks the owner to commit or discard them, instead of patching against
   the committed revision.
6. The per-path mode stays as it is, for going deeper on a path that agents
   keep getting wrong after the survey.
7. **Acceptance measure.** A survey is judged by a replay against a control
   copy without the map, on a lighter model, for a task that crosses several
   modules. The map must save turns or prevent a mistake the control makes.

## Alternatives Considered

1. **Keep per-path passes only.** Rejected: the trial needed several passes
   for a partial map and the first one recorded redundant facts.
2. **A separate `$survey-repository` skill.** Rejected for now: it would
   duplicate the safety contract, capsule and validator, and grow the default
   core that decision 0020 keeps small.
3. **Generate an architecture document without evidence pinning.** Rejected:
   decision 0026 kept pinning because unsupported clauses were otherwise
   promoted as fact.
4. **Several paths in one per-path pass.** Rejected: the operational table is
   built for one path, and several tables in one capsule make the approval
   harder to read than one map.

## Consequences

Positive:

- One survey, one approval, one write gives a blank brownfield repository a
  first map.
- The map holds knowledge that saves work instead of repeating manifests.
- Passes stack predictably.

Tradeoffs:

- A breadth pass has a larger capsule and a longer approval read.
- The rederivability filter is a judgement; replay with a control is the only
  check that it was right.
- The skill grows a second mode with its own instructions and tests.

## Follow-Up

- If accepted: write the survey section of `SKILL.md`, extend the emitter and
  validator only where the map needs it, and trial it on the blank frontend
  fixture with a Sonnet replay against a control.
- Stacking (point 5) is already applied to the per-path mode, independent of
  this decision: `onboard-repository` stops its first pass while agent-facing
  docs or its own files are uncommitted in a Git docs root, and its apply pass
  ends by proposing a documentation-only commit.
