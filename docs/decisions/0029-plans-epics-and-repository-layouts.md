# 0029 Plans, Epics, And Repository Layouts

Date: 2026-12-07

## Status

Accepted by the product owner on 2026-12-07. Implementation is active on
`amagumo/edition-0.2.0`.

## Context

Harness v2 makes one execution plan the primary task artifact
(`docs/plans/active/` then `completed/`, `docs/templates/exec-plan.md`) and
tells agents not to create parallel story, design, validation, and trace
documents for the same work. Protocol v1 kept story packets under
`docs/stories/epics/` with status in `harness.db`. Decision 0027 removed that
database, so story status written on disk now has no owner. In
`qbo-nestjs-ama`, `docs/stories/` holds 296 files whose status table still
points at the removed matrix, and many stories stay `planned` forever.

Trials of the Amagumo `/ama-flow` workflow (US-060 to US-065) showed three
gaps that the single-plan model does not cover:

1. A feature that becomes several tickets, built by several people, does not
   fit one plan: the file grows past 1,000 lines, two developers edit it at
   once, and one `## Resume` cannot track several tickets.
2. Nothing breaks a feature into tickets before phase A, and domain facts
   (legacy schema) lived only in personal memory, which blocked a phase A.
3. Knowledge stays trapped in plans. In `bo-harness`, a 44-line field mapping
   and 85 lines of decisions sit in an active plan while `product/` holds 65
   lines, so moving the plan to `completed/` hides them.

Consumer repositories also come in three layouts. About half of Amagumo
projects may commit Harness documents and AI files into the client repository;
the other half must keep them out of the client's sight:

| Layout | Example | Shape |
|---|---|---|
| Co-located | projects that may commit docs | Docs and code in one Git repository |
| Wrapper with Git | `qbo-nestjs-ama` | Private Git repository holding docs; the client code is a separate Git repository inside it (`qbo/`, excluded through `.git/info/exclude`) |
| Wrapper without Git | `bo-harness` | Docs root has no version control (its decision 0001); client repositories inside it |

A Git submodule does not help the wrapper case: the superproject stores only a
gitlink, so `git show <rev>:qbo/<path>` still fails.

The `/ama-flow` Small and Full paths have been tested across several trials.
This decision must not change them.

## Decision

Harness core stays workflow-neutral: it installs no task lifecycle. Sections 1
and 6 change what Harness installs. Sections 2 to 5 and 7 are owned by the
Amagumo workflow (`/ama-flow`), which writes them into a repository's plans
when the repository adopts it; another workflow may choose differently.

### 1. Documentation tree

```text
docs/
  product/      current behaviour by capability; true now
  reference/    domain facts: schemas, external systems, glossaries   (new)
  decisions/    lasting choices
  patterns/  runbooks/  templates/
  plans/
    active/     work in progress only
    completed/  history worth keeping
```

- No `docs/stories/`. The backlog, assignment, and status live in the tracker
  (Jira). The content an agent needs to build a story lives in the repository.
- `reference/` is optional and created on first use. Facts that outlive a
  change move there from plans.

### 2. Three sizes

| Size | When | Plan | Process |
|---|---|---|---|
| Small | 1 file or an obvious cause, no design choice, no change to an API, schema, contract, or data | none (Harness's ephemeral plan) | 1 session, no record |
| Full | anything else that fits 1 ticket | 1 plan | phases A to E |
| Epic | more than 1 ticket, several people building in parallel, or a plan estimated above about 600 lines | 1 epic plan, plus 1 plan per story | Analyze once, then each story runs as a Full change |

- Small and Full are the existing `/ama-flow` sizes and do not change. Full
  is Harness's default: one feature, one plan, work split into independently
  verifiable groups under `Progress`.
- Epic wraps Full; it does not replace it. The epic plan qualifies as a
  separate document because it has independent long-term value: the shared
  design and the order of the stories.
- The agent picks the size at step 0 and says why in 1 or 2 lines; the person
  only speaks up to disagree.

### 3. File names

All plans stay flat in `active/` and `completed/`; no subdirectories.

| Kind | Name | Example |
|---|---|---|
| Standalone change | `<YYYY-MM-DD>-<slug>.md` | `2026-12-05-zoho-sync-timeout.md` |
| Epic | `E<nn>-<slug>.epic.md` | `E09-price-search.epic.md` |
| Story | `E<nn>.<mm>-<slug>.md` | `E09.03-quote-only-flags.md` |

- `E<nn>` is the next free number in the repository, so it exists before a
  tracker key does. The tracker key goes in `## Status`.
- `<mm>` matches the story's row number in the epic and is never reused.
- A slug has at most three words; the full title is the file's `#` heading.
- The first line under `## Status` names the kind:
  `Type: change | epic | story <mm> of <epic file>`.

### 4. Contents

- **Epic plan:** `Status`, `Outcome`, `Context` (links to `reference/` and
  `decisions/`), `Approach` (design shared by every story), `Open Questions`,
  and `Stories`: one row per story with number, tracker key, dependencies, and
  a brief (acceptance criteria, scope, code areas touched). The epic plan does
  not track story status: a story is done when its plan is in `completed/`,
  and live status is in the tracker. The epic plan changes only when the
  shared design changes.
- **Story or change plan:** the existing exec-plan template, plus the
  workflow's own sections (for `/ama-flow`, its record skeleton with
  `## Resume`), plus `### Handoff` under `## Result`: what was really built,
  real interfaces, and deviations from the epic's `Approach`.
- **Size rule:** `Status` and `Resume` come first so a resume reads the top of
  the file. Content that stays true after the change moves to `reference/`,
  `product/`, or `decisions/` and the plan links it.

### 5. Lifecycle

1. **Analyze** (once per epic): break the need into stories, explain the
   split, write the epic plan, record new facts in `reference/`, open needed
   decisions as `Proposed`, draft tracker tickets. No story plan is created.
2. **Start a story:** create its plan from the brief and continue as a normal
   change.
3. **Finish a story:** update `product/` where behaviour changed, accept its
   decisions, move the story plan to `completed/`.
4. **Finish the epic:** move the epic plan to `completed/`. Nothing is
   deleted: story and change plans stay in `completed/`, which agents do not
   read by default. A repository may prune it by hand; that is the
   repository's choice, not a workflow step.

### 6. Repository layouts

A repository declares its layout in an `## Layout` section of `AGENTS.md`,
outside the Harness block. No section means co-located.

```markdown
## Layout
- Docs root: . (this repository) | . (no version control)
- Code roots: qbo/ (separate Git repository, client-owned)
- Never commit docs, plans, or AI files into a client-owned code root.
```

Documentation inside a client-owned code root (for example `ecodropapi/docs`)
is reference material and is never written by an agent.

### 7. `/ama-flow` changes (Amagumo workflow, outside this repository)

The person still types only `/ama-flow`, `/ama-flow <ticket or need>`, or
`/ama-flow resume`. No new command.

- **Routing at start**, after the existing record lookup, which is unchanged:
  1. A record matching the request: resume, as today.
  2. An active epic plan matching the request (tracker key, epic code, or
     slug): take the named story, or the next story whose dependencies are in
     `completed/` and which has no plan yet, and start its phase A.
  3. Nothing matches: step 0 sizes the request. Small and Full run exactly as
     today. A third size, **Epic** (section 2 criteria), runs **Analyze**
     automatically and stops at its gate with the epic plan.
  4. `/ama-flow` alone with no open record but an active epic: list the ready
     stories, one line each, and ask which to start.
- **Phase A fast path:** a story brief already counts as a ticket holding
  acceptance criteria, which step 1 already handles (skip
  `development:need-to-spec` drafting, confront with code). Added: read the
  `### Handoff` of each dependency, and stop only when the code contradicts
  the brief or the epic's `Approach`.
- **Record location:** rule 2 of `references/record.md` takes the file names
  of section 3.
- **Phase E:** when `docs/product/` exists, update the capability file the
  change affected; write `### Handoff` for a story; propose moving the epic
  plan when its last story completes.
- **Layout:** commits of code go to the code root, records and decisions to
  the docs root, as `## Layout` says.

### 8. Onboarding skill

`onboard-repository` evidence capsules gain one docs root, which may have no
Git, and a list of code roots, each with its own revision and branch. Every
evidence row names its root. Patches target the docs root only; without Git
there, a patch is pinned by file hash instead of revision. This is a capsule
format change (v3) with self-tests for all three layouts.

## What Does Not Change

- The `/ama-flow` Small and Full paths, their phases, gates, record skeleton,
  and checks. Only routing before step 0, one input to phase A step 1, and
  three phase E bullets are added.
- The Harness exec-plan template, the optional `plans/` locations, and the
  workflow-neutral installed `plans/` READMEs.
- The installer's core file set. Only the installed `docs/README.md` changes:
  it names the optional `reference/` location and the `## Layout` section.

## Alternatives Considered

1. **Keep v1 story packets** (`docs/stories/epics/`, several files per story).
   Rejected: status on disk drifts with no owner, information is duplicated
   across `overview`, `design`, `breakdown`, and `jira-drafts`, and open
   stories accumulate in the agent's search space.
2. **One plan per feature, always** (pure Harness v2). Kept as the default but
   rejected as the only shape: it fails the multi-ticket, multi-developer, and
   size cases above.
3. **A folder per epic** holding its plan, design, and stories. Rejected after
   review as harder to read and harder to move than flat names.
4. **Create every story plan at analyze time.** Rejected: slices and tests
   written before earlier stories merge are stale, and unstarted plans fill
   `active/`.
5. **Date prefixes on epics and stories.** Rejected: a leading date sorts by
   time and breaks the grouping by epic; the date is in `## Status` and Git.
6. **An explicit `/ama-flow analyze` command.** Rejected by the product owner:
   people should not have to remember commands.
7. **Delete story and change plans once the epic or change completes**,
   keeping only migrations and architectural transitions. Rejected: nothing
   checks that lasting content was moved out of a plan first, a deleted plan
   survives only in Git history where agents and newcomers rarely look,
   `Handoff` and `Validation` are the fastest trail when a bug appears months
   later, and the deletion rule would be one more workflow step to test.
8. **General N-root support only when a second wrapper repository appears.**
   Rejected: wrapper layouts are about half of projects, and a legacy
   read-only checkout already makes `qbo` a multi-root case.

## Consequences

- Trials needed only for what is new: the Epic route and Analyze, the phase A
  fast path on a story, the phase E product update, the wrapper installer
  path, and onboarding on all three layouts. Small and Full need no rerun.
- `qbo-nestjs-ama` migrates on its own branch: durable rules from
  `docs/stories/` move to `product/` and `reference/`, E09 becomes an epic
  plan with story plans for work in progress, and `docs/stories/` is deleted.
- `bo-harness` should get a private Git repository at its root so a team can
  share plans; until then it runs single-person.
- Open: the exact line limit (about 600) is a heuristic to tune after trials.
