# Evidence Capsule v3

Use v3 when documents and code do not share one Git repository: the
repository's `AGENTS.md` has a `## Layout` section naming code roots, or the
docs root has no version control. A repository whose docs and code share one
Git repository keeps using v2 (`references/evidence-capsule-v2.md`). Read v2
first: patch markers, hash definitions, vocabularies, and referential rules are
unchanged. This file lists only what v3 adds.

## Roots

A v3 spec declares every root the evidence touches:

```json
{
  "roots": [
    {"id": "DOCS", "role": "docs", "path": "/abs/wrapper", "revision": "<40 hex>", "branch": "main"},
    {"id": "QBO", "role": "code", "path": "/abs/wrapper/qbo", "revision": "<40 hex>", "branch": "develop"},
    {"id": "LEGACY", "role": "code", "path": "/abs/quotations-back-office", "revision": "<40 hex>", "branch": "master"}
  ],
  "boundary": [],
  "claims": [],
  "hunks": [],
  "limitations": []
}
```

- Exactly one `docs` root. It holds the producer skill and every patch
  destination. Any number of `code` roots, including roots outside the docs
  root, such as a read-only legacy checkout.
- Each root with Git is its worktree root, pinned to the full revision and
  branch captured in the initial boundary, never a later `HEAD`.
- A docs root without version control has `"revision": null` and
  `"branch": null`. Its files are pinned by content hash only, so validation
  fails if they change after emission. A Git worktree with commits must be
  pinned; `null` is only for a root with no Git or no commit. A code root is
  always pinned.
- A path is relative to its own root and never reaches into another declared
  root: `qbo/src/x.ts` read through the docs root is refused; cite
  `src/x.ts` from the `QBO` root.

## Spec and capsule differences from v2

- The spec carries `roots`; the emitter takes no `--repository`,
  `--revision`, or `--branch`.
- Every source names its `root`. `revision` is optional and defaults to that
  root's revision; it must be absent for a root without version control.
- Hunks name no root: destinations are always in the docs root.
- The capsule has `roots` (same fields as the spec) instead of
  `tested_repository`; `producer_skill` gains `"root"`; every source carries
  `root` and `revision` (`null` for a root without version control).
- Schema `onboarding-evidence-capsule/v3`, wrapped in
  `<!-- ONBOARDING_EVIDENCE_CAPSULE_V3:BEGIN -->` and `:END -->` markers. The
  bundle envelope stays `ONBOARDING_EVIDENCE_BUNDLE_V2`.

## Boundary

The four boundary kinds stay. The `git` row covers every root together: hash
the normalized status of each Git root in root order and, for a root without
version control, a content-sensitive per-file inventory of the files the run
could touch; name each root covered in `notes`. A root that could not be
observed makes the row `Unknown`.

## Commands

```text
<non-materializing command that prints the v3 JSON spec> |
  python3 .agents/skills/onboard-repository/scripts/emit_evidence_bundle.py
```

```text
<command that prints the complete after image> |
  python3 .agents/skills/onboard-repository/scripts/render_patch.py \
    --repository <docs-root> --working-tree --destination <path> --hunk-id H1
```

Use `--working-tree` only for a docs root without version control; otherwise
pass `--revision` as in v2.

The validator reads the roots from the capsule; `--repository`, when given,
must be the docs root.
