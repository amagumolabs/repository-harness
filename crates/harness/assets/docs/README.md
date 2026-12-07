# Documentation Map

Start with the smallest authoritative surface. This map is installed by
Harness; extend it with the repository's own documents.

## Harness Guidance

- `WORKFLOW.md`: repository understanding, missing capabilities, authority,
  and evidence.
- `decisions/`: lasting choices future work must inherit.
- `plans/`: optional locations for plans requested by the user or the
  repository's workflow.
- [`patterns/encoding-invariants.md`](patterns/encoding-invariants.md): turn
  accepted architecture, reliability, security, and quality rules into native
  mechanical validation.
- `templates/`: optional decision, plan, runbook, and Harness-improvement
  structures.
- `product/`: the place for current product behavior.
- `reference/`: optional, created on first use, for domain facts that outlive
  any one change, such as a legacy schema or an external system's contract.

## Repository-Owned Truth

The repository's README, product documents, architecture, code, tests, CI,
runtime signals, and application behavior remain authoritative. Harness does
not overwrite those with upstream product assumptions.

## Task Workflow

The repository owns how tasks are planned and delivered. When it adopts a
workflow, declare it in a `## Task Workflow` section of `AGENTS.md`, outside
the Harness block: the skill or steps, the check command, and where records
live. Harness does not choose one.

## Repository Layout

When documents and code do not share one Git repository, declare it in a
`## Layout` section of `AGENTS.md`, outside the Harness block: the docs root
(and whether it has version control) and each code root. A code root owned by
a client receives code only: never commit docs, plans, or AI files there, and
treat documentation inside it as read-only reference. Without the section,
documents and code share this repository.
