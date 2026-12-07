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

## Repository-Owned Truth

The repository's README, product documents, architecture, code, tests, CI,
runtime signals, and application behavior remain authoritative. Harness does
not overwrite those with upstream product assumptions.

## Task Workflow

The repository owns how tasks are planned and delivered. When it adopts a
workflow, declare it in a `## Task Workflow` section of `AGENTS.md`, outside
the Harness block: the skill or steps, the check command, and where records
live. Harness does not choose one.
