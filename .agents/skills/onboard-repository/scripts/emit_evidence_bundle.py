#!/usr/bin/env python3
"""Emit one authenticated evidence bundle without materializing a draft file."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Callable

# Keep the read-only command from creating a render_patch bytecode cache.
sys.dont_write_bytecode = True
# `python3 -I` drops the script's directory from the import path; add it back.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_patch import RenderError, render_patch, sha256_bytes  # noqa: E402


SCHEMA = "onboarding-evidence-capsule/v2"
SCHEMA_V3 = "onboarding-evidence-capsule/v3"
BUNDLE_END = "<!-- ONBOARDING_EVIDENCE_BUNDLE_V2:END -->"
CAPSULE_BEGIN = "<!-- ONBOARDING_EVIDENCE_CAPSULE_V2:BEGIN -->"
CAPSULE_END = "<!-- ONBOARDING_EVIDENCE_CAPSULE_V2:END -->"
CAPSULE_V3_BEGIN = "<!-- ONBOARDING_EVIDENCE_CAPSULE_V3:BEGIN -->"
CAPSULE_V3_END = "<!-- ONBOARDING_EVIDENCE_CAPSULE_V3:END -->"
ROOT_ROLES = {"docs", "code"}
REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
ID_RE = re.compile(r"^[A-Z][A-Z0-9_-]*$")
CLASSIFICATIONS = {"Authoritative", "Observed", "Derived"}
SOURCE_ROLES = {"authority", "implementation", "configuration", "test", "boundary"}
BOUNDARY_KINDS = {"git", "ignored_or_managed", "runtime", "temporary_paths"}
BOUNDARY_RESULTS = {"Pass", "Fail", "Unknown"}


class BundleError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise BundleError(message)


def require_exact_keys(value: dict[str, Any], expected: set[str], context: str) -> None:
    missing = sorted(expected - value.keys())
    extra = sorted(value.keys() - expected)
    require(not missing, f"{context}: missing keys: {', '.join(missing)}")
    require(not extra, f"{context}: unsupported keys: {', '.join(extra)}")


def require_sha(value: Any, context: str, *, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    require(
        isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None,
        f"{context}: expected lowercase SHA-256",
    )


def require_relative_path(value: Any, context: str) -> None:
    require(isinstance(value, str) and value != "", f"{context}: expected path")
    candidate = PurePosixPath(value)
    require(not candidate.is_absolute(), f"{context}: path must be repository-relative")
    require(".." not in candidate.parts, f"{context}: path must not traverse parents")


def git_blob_reader(repository: Path) -> Callable[[str, str], bytes]:
    def read_blob(revision: str, path: str) -> bytes:
        result = subprocess.run(
            ["git", "-C", str(repository), "show", f"{revision}:{path}"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        require(
            result.returncode == 0,
            f"git show {revision}:{path} failed: "
            + result.stderr.decode("utf-8", errors="replace").strip(),
        )
        return result.stdout

    return read_blob


def exact_source_bytes(blob: bytes, start_line: int, end_line: int, context: str) -> bytes:
    lines = blob.splitlines(keepends=True)
    require(start_line > 0, f"{context}.start_line must be positive")
    require(end_line >= start_line, f"{context}.end_line precedes start_line")
    require(end_line <= len(lines), f"{context}: source range exceeds file length")
    return b"".join(lines[start_line - 1:end_line])


def validate_boundary(boundary: Any) -> list[dict[str, Any]]:
    require(isinstance(boundary, list) and boundary, "boundary must be a non-empty array")
    kinds: set[str] = set()
    ids: set[str] = set()
    for index, row in enumerate(boundary):
        context = f"boundary[{index}]"
        require(isinstance(row, dict), f"{context}: expected object")
        require_exact_keys(
            row,
            {"id", "kind", "initial_evidence_sha256", "final_evidence_sha256", "result", "notes"},
            context,
        )
        require(isinstance(row["id"], str) and ID_RE.fullmatch(row["id"]) is not None,
                f"{context}.id is invalid")
        require(row["id"] not in ids, f"{context}.id is duplicated")
        ids.add(row["id"])
        require(row["kind"] in BOUNDARY_KINDS, f"{context}.kind is unsupported")
        kinds.add(row["kind"])
        require(row["result"] in BOUNDARY_RESULTS, f"{context}.result is unsupported")
        require_sha(row["initial_evidence_sha256"], f"{context}.initial_evidence_sha256", nullable=True)
        require_sha(row["final_evidence_sha256"], f"{context}.final_evidence_sha256", nullable=True)
        require(isinstance(row["notes"], list) and all(isinstance(note, str) for note in row["notes"]),
                f"{context}.notes must be a string array")
        if row["result"] == "Pass":
            require(row["initial_evidence_sha256"] is not None,
                    f"{context}: Pass requires initial evidence")
            require(row["initial_evidence_sha256"] == row["final_evidence_sha256"],
                    f"{context}: Pass requires equal evidence hashes")
        if row["result"] == "Fail":
            require(row["initial_evidence_sha256"] is not None and row["final_evidence_sha256"] is not None,
                    f"{context}: Fail requires both evidence hashes")
            require(row["initial_evidence_sha256"] != row["final_evidence_sha256"],
                    f"{context}: Fail requires different evidence hashes")
    require(kinds == BOUNDARY_KINDS, "boundary must cover all four required kinds")
    return boundary


def build_bundle(
    *,
    spec: dict[str, Any],
    root: str,
    revision: str,
    branch: str,
    producer_skill_path: str,
    read_blob: Callable[[str, str], bytes],
) -> tuple[str, str]:
    require_exact_keys(spec, {"boundary", "claims", "hunks", "limitations"}, "spec")
    require(root.startswith("/"), "repository root must be absolute")
    require(REVISION_RE.fullmatch(revision) is not None, "revision must be 40 lowercase hex characters")
    require(branch != "", "branch must not be empty")
    require_relative_path(producer_skill_path, "producer_skill_path")
    producer_blob = read_blob(revision, producer_skill_path)

    claims_input = spec["claims"]
    require(isinstance(claims_input, list), "claims must be an array")
    claims: list[dict[str, Any]] = []
    claim_ids: set[str] = set()
    claims_by_hunk: dict[str, list[str]] = {}
    for index, claim in enumerate(claims_input):
        context = f"claims[{index}]"
        require(isinstance(claim, dict), f"{context}: expected object")
        require_exact_keys(claim, {"id", "hunk_id", "text", "classification", "sources"}, context)
        claim_id = claim["id"]
        hunk_id = claim["hunk_id"]
        require(isinstance(claim_id, str) and ID_RE.fullmatch(claim_id) is not None,
                f"{context}.id is invalid")
        require(claim_id not in claim_ids, f"{context}.id is duplicated")
        claim_ids.add(claim_id)
        require(isinstance(hunk_id, str) and ID_RE.fullmatch(hunk_id) is not None,
                f"{context}.hunk_id is invalid")
        require(isinstance(claim["text"], str) and claim["text"].strip() == claim["text"]
                and claim["text"] != "" and "\n" not in claim["text"],
                f"{context}.text must be one trimmed non-empty line")
        require(claim["classification"] in CLASSIFICATIONS,
                f"{context}.classification is unsupported")
        sources_input = claim["sources"]
        require(isinstance(sources_input, list) and sources_input,
                f"{context}.sources must be a non-empty array")
        sources: list[dict[str, Any]] = []
        for source_index, source in enumerate(sources_input):
            source_context = f"{context}.sources[{source_index}]"
            require(isinstance(source, dict), f"{source_context}: expected object")
            allowed = {"path", "start_line", "end_line", "role", "revision"}
            require(set(source) <= allowed, f"{source_context}: unsupported keys")
            require({"path", "start_line", "end_line", "role"} <= set(source),
                    f"{source_context}: missing required keys")
            source_revision = source.get("revision", revision)
            require(isinstance(source_revision, str) and REVISION_RE.fullmatch(source_revision) is not None,
                    f"{source_context}.revision is invalid")
            require_relative_path(source["path"], f"{source_context}.path")
            require(isinstance(source["start_line"], int) and isinstance(source["end_line"], int),
                    f"{source_context}: line bounds must be integers")
            require(source["role"] in SOURCE_ROLES, f"{source_context}.role is unsupported")
            source_bytes = exact_source_bytes(
                read_blob(source_revision, source["path"]),
                source["start_line"],
                source["end_line"],
                source_context,
            )
            sources.append(
                {
                    "revision": source_revision,
                    "path": source["path"],
                    "start_line": source["start_line"],
                    "end_line": source["end_line"],
                    "content_sha256": sha256_bytes(source_bytes),
                    "role": source["role"],
                }
            )
        claims.append(
            {
                "id": claim_id,
                "hunk_id": hunk_id,
                "text": claim["text"],
                "classification": claim["classification"],
                "sources": sources,
            }
        )
        claims_by_hunk.setdefault(hunk_id, []).append(claim_id)

    hunks_input = spec["hunks"]
    require(isinstance(hunks_input, list), "hunks must be an array")
    hunks: list[dict[str, Any]] = []
    patch_blocks: list[str] = []
    hunk_ids: set[str] = set()
    for index, hunk in enumerate(hunks_input):
        context = f"hunks[{index}]"
        require(isinstance(hunk, dict), f"{context}: expected object")
        require_exact_keys(hunk, {"id", "destination", "after_text", "unknowns"}, context)
        hunk_id = hunk["id"]
        require(isinstance(hunk_id, str) and ID_RE.fullmatch(hunk_id) is not None,
                f"{context}.id is invalid")
        require(hunk_id not in hunk_ids, f"{context}.id is duplicated")
        hunk_ids.add(hunk_id)
        require_relative_path(hunk["destination"], f"{context}.destination")
        require(isinstance(hunk["after_text"], str), f"{context}.after_text must be a string")
        require(isinstance(hunk["unknowns"], list)
                and all(isinstance(item, str) for item in hunk["unknowns"]),
                f"{context}.unknowns must be a string array")
        require(hunk_id in claims_by_hunk, f"{context}: no claims reference this hunk")
        before = read_blob(revision, hunk["destination"])
        after = hunk["after_text"].encode("utf-8")
        patch = render_patch(before, after, hunk["destination"])
        patch_blocks.append(
            f"<!-- ONBOARDING_PATCH:{hunk_id}:BEGIN -->\n"
            f"```diff\n{patch}```\n"
            f"<!-- ONBOARDING_PATCH:{hunk_id}:END -->"
        )
        hunks.append(
            {
                "id": hunk_id,
                "destination": hunk["destination"],
                "destination_before_sha256": sha256_bytes(before),
                "destination_after_sha256": sha256_bytes(after),
                "patch_sha256": sha256_bytes(patch.encode("utf-8")),
                "claim_ids": claims_by_hunk[hunk_id],
                "unknowns": hunk["unknowns"],
            }
        )
    require(set(claims_by_hunk) == hunk_ids, "every claim hunk_id must identify an emitted hunk")
    limitations = spec["limitations"]
    require(isinstance(limitations, list) and all(isinstance(item, str) for item in limitations),
            "limitations must be a string array")

    capsule = {
        "schema": SCHEMA,
        "tested_repository": {"root": root, "revision": revision, "branch": branch},
        "producer_skill": {
            "path": producer_skill_path,
            "sha256": sha256_bytes(producer_blob),
        },
        "boundary": validate_boundary(spec["boundary"]),
        "claims": claims,
        "hunks": hunks,
        "limitations": limitations,
    }
    return wrap_bundle(capsule, patch_blocks, CAPSULE_BEGIN, CAPSULE_END)


def wrap_bundle(
    capsule: dict[str, Any],
    patch_blocks: list[str],
    capsule_begin: str,
    capsule_end: str,
) -> tuple[str, str]:
    capsule_json = json.dumps(capsule, ensure_ascii=False, indent=2)
    inner = (
        "\n\n".join(patch_blocks)
        + "\n\n"
        + capsule_begin
        + "\n```json\n"
        + capsule_json
        + "\n```\n"
        + capsule_end
        + "\n"
    )
    bundle_sha = sha256_bytes(inner.encode("utf-8"))
    bundle = (
        f"<!-- ONBOARDING_EVIDENCE_BUNDLE_V2:BEGIN sha256={bundle_sha} -->\n"
        + inner
        + BUNDLE_END
        + "\n"
    )
    return bundle, bundle_sha


def validate_roots(roots: Any) -> list[dict[str, Any]]:
    """Check the declared roots of a v3 spec; no filesystem access."""
    require(isinstance(roots, list) and roots, "roots must be a non-empty array")
    ids: set[str] = set()
    paths: set[str] = set()
    docs = 0
    for index, root in enumerate(roots):
        context = f"roots[{index}]"
        require(isinstance(root, dict), f"{context}: expected object")
        require_exact_keys(root, {"id", "role", "path", "revision", "branch"}, context)
        require(isinstance(root["id"], str) and ID_RE.fullmatch(root["id"]) is not None,
                f"{context}.id is invalid")
        require(root["id"] not in ids, f"{context}.id is duplicated")
        ids.add(root["id"])
        require(root["role"] in ROOT_ROLES, f"{context}.role must be docs or code")
        docs += root["role"] == "docs"
        require(isinstance(root["path"], str) and root["path"].startswith("/"),
                f"{context}.path must be absolute")
        normalized = str(PurePosixPath(root["path"]))
        require(".." not in PurePosixPath(normalized).parts, f"{context}.path must not traverse parents")
        require(normalized not in paths, f"{context}.path is duplicated")
        paths.add(normalized)
        if root["revision"] is None:
            require(root["role"] == "docs", f"{context}: a code root must be pinned to a Git revision")
            require(root["branch"] is None, f"{context}: a root without a revision has no branch")
        else:
            require(isinstance(root["revision"], str) and REVISION_RE.fullmatch(root["revision"]) is not None,
                    f"{context}.revision must be 40 lowercase hex characters or null")
            require(isinstance(root["branch"], str) and root["branch"] != "",
                    f"{context}.branch must not be empty")
    require(docs == 1, "roots must declare exactly one docs root")
    return roots


def nested_prefixes(roots: list[dict[str, Any]], root: dict[str, Any]) -> list[str]:
    """Relative prefixes of the other roots that lie inside this root."""
    base = PurePosixPath(root["path"])
    prefixes = []
    for other in roots:
        if other is root:
            continue
        candidate = PurePosixPath(other["path"])
        if candidate != base and base in candidate.parents:
            prefixes.append(str(candidate.relative_to(base)))
    return prefixes


def require_inside_root(path: str, prefixes: list[str], context: str) -> None:
    parts = PurePosixPath(path).parts
    for prefix in prefixes:
        prefix_parts = PurePosixPath(prefix).parts
        require(parts[:len(prefix_parts)] != prefix_parts,
                f"{context}: path lies inside another declared root ({prefix}); cite it from that root")


def working_tree_reader(root: Path) -> Callable[[str | None, str], bytes]:
    """Read a file of a root without version control; pinned by content hash."""
    resolved_root = root.resolve()

    def read_file(revision: str | None, path: str) -> bytes:
        require(revision is None, f"{path}: a root without version control takes no revision")
        target = (resolved_root / path).resolve()
        require(resolved_root in target.parents, f"{path}: resolves outside its root")
        require(target.is_file(), f"{path}: missing file in a root without version control")
        return target.read_bytes()

    return read_file


def build_bundle_v3(
    *,
    spec: dict[str, Any],
    readers: dict[str, Callable[[str | None, str], bytes]],
    producer_skill_path: str,
) -> tuple[str, str]:
    """Build a v3 bundle: one docs root, any number of code roots."""
    require_exact_keys(spec, {"roots", "boundary", "claims", "hunks", "limitations"}, "spec")
    roots = validate_roots(spec["roots"])
    by_id = {root["id"]: root for root in roots}
    docs_root = next(root for root in roots if root["role"] == "docs")
    prefixes = {root["id"]: nested_prefixes(roots, root) for root in roots}
    require(set(readers) == set(by_id), "a reader is required for every declared root")
    require_relative_path(producer_skill_path, "producer_skill_path")
    require_inside_root(producer_skill_path, prefixes[docs_root["id"]], "producer_skill_path")
    producer_blob = readers[docs_root["id"]](docs_root["revision"], producer_skill_path)

    claims_input = spec["claims"]
    require(isinstance(claims_input, list), "claims must be an array")
    claims: list[dict[str, Any]] = []
    claim_ids: set[str] = set()
    claims_by_hunk: dict[str, list[str]] = {}
    for index, claim in enumerate(claims_input):
        context = f"claims[{index}]"
        require(isinstance(claim, dict), f"{context}: expected object")
        require_exact_keys(claim, {"id", "hunk_id", "text", "classification", "sources"}, context)
        claim_id = claim["id"]
        hunk_id = claim["hunk_id"]
        require(isinstance(claim_id, str) and ID_RE.fullmatch(claim_id) is not None,
                f"{context}.id is invalid")
        require(claim_id not in claim_ids, f"{context}.id is duplicated")
        claim_ids.add(claim_id)
        require(isinstance(hunk_id, str) and ID_RE.fullmatch(hunk_id) is not None,
                f"{context}.hunk_id is invalid")
        require(isinstance(claim["text"], str) and claim["text"].strip() == claim["text"]
                and claim["text"] != "" and "\n" not in claim["text"],
                f"{context}.text must be one trimmed non-empty line")
        require(claim["classification"] in CLASSIFICATIONS,
                f"{context}.classification is unsupported")
        sources_input = claim["sources"]
        require(isinstance(sources_input, list) and sources_input,
                f"{context}.sources must be a non-empty array")
        sources: list[dict[str, Any]] = []
        for source_index, source in enumerate(sources_input):
            source_context = f"{context}.sources[{source_index}]"
            require(isinstance(source, dict), f"{source_context}: expected object")
            allowed = {"root", "path", "start_line", "end_line", "role", "revision"}
            require(set(source) <= allowed, f"{source_context}: unsupported keys")
            require({"root", "path", "start_line", "end_line", "role"} <= set(source),
                    f"{source_context}: missing required keys")
            require(source["root"] in by_id, f"{source_context}.root is not a declared root")
            root = by_id[source["root"]]
            if root["revision"] is None:
                require(source.get("revision") is None,
                        f"{source_context}.revision: a root without version control takes none")
                source_revision = None
            else:
                source_revision = source.get("revision", root["revision"])
                require(isinstance(source_revision, str) and REVISION_RE.fullmatch(source_revision) is not None,
                        f"{source_context}.revision is invalid")
            require_relative_path(source["path"], f"{source_context}.path")
            require_inside_root(source["path"], prefixes[root["id"]], f"{source_context}.path")
            require(isinstance(source["start_line"], int) and isinstance(source["end_line"], int),
                    f"{source_context}: line bounds must be integers")
            require(source["role"] in SOURCE_ROLES, f"{source_context}.role is unsupported")
            source_bytes = exact_source_bytes(
                readers[root["id"]](source_revision, source["path"]),
                source["start_line"],
                source["end_line"],
                source_context,
            )
            sources.append(
                {
                    "root": root["id"],
                    "revision": source_revision,
                    "path": source["path"],
                    "start_line": source["start_line"],
                    "end_line": source["end_line"],
                    "content_sha256": sha256_bytes(source_bytes),
                    "role": source["role"],
                }
            )
        claims.append(
            {
                "id": claim_id,
                "hunk_id": hunk_id,
                "text": claim["text"],
                "classification": claim["classification"],
                "sources": sources,
            }
        )
        claims_by_hunk.setdefault(hunk_id, []).append(claim_id)

    hunks_input = spec["hunks"]
    require(isinstance(hunks_input, list), "hunks must be an array")
    hunks: list[dict[str, Any]] = []
    patch_blocks: list[str] = []
    hunk_ids: set[str] = set()
    for index, hunk in enumerate(hunks_input):
        context = f"hunks[{index}]"
        require(isinstance(hunk, dict), f"{context}: expected object")
        require_exact_keys(hunk, {"id", "destination", "after_text", "unknowns"}, context)
        hunk_id = hunk["id"]
        require(isinstance(hunk_id, str) and ID_RE.fullmatch(hunk_id) is not None,
                f"{context}.id is invalid")
        require(hunk_id not in hunk_ids, f"{context}.id is duplicated")
        hunk_ids.add(hunk_id)
        require_relative_path(hunk["destination"], f"{context}.destination")
        require_inside_root(hunk["destination"], prefixes[docs_root["id"]], f"{context}.destination")
        require(isinstance(hunk["after_text"], str), f"{context}.after_text must be a string")
        require(isinstance(hunk["unknowns"], list)
                and all(isinstance(item, str) for item in hunk["unknowns"]),
                f"{context}.unknowns must be a string array")
        require(hunk_id in claims_by_hunk, f"{context}: no claims reference this hunk")
        before = readers[docs_root["id"]](docs_root["revision"], hunk["destination"])
        after = hunk["after_text"].encode("utf-8")
        patch = render_patch(before, after, hunk["destination"])
        patch_blocks.append(
            f"<!-- ONBOARDING_PATCH:{hunk_id}:BEGIN -->\n"
            f"```diff\n{patch}```\n"
            f"<!-- ONBOARDING_PATCH:{hunk_id}:END -->"
        )
        hunks.append(
            {
                "id": hunk_id,
                "destination": hunk["destination"],
                "destination_before_sha256": sha256_bytes(before),
                "destination_after_sha256": sha256_bytes(after),
                "patch_sha256": sha256_bytes(patch.encode("utf-8")),
                "claim_ids": claims_by_hunk[hunk_id],
                "unknowns": hunk["unknowns"],
            }
        )
    require(set(claims_by_hunk) == hunk_ids, "every claim hunk_id must identify an emitted hunk")
    limitations = spec["limitations"]
    require(isinstance(limitations, list) and all(isinstance(item, str) for item in limitations),
            "limitations must be a string array")

    capsule = {
        "schema": SCHEMA_V3,
        "roots": [
            {key: root[key] for key in ("id", "role", "path", "revision", "branch")}
            for root in roots
        ],
        "producer_skill": {
            "root": docs_root["id"],
            "path": producer_skill_path,
            "sha256": sha256_bytes(producer_blob),
        },
        "boundary": validate_boundary(spec["boundary"]),
        "claims": claims,
        "hunks": hunks,
        "limitations": limitations,
    }
    return wrap_bundle(capsule, patch_blocks, CAPSULE_V3_BEGIN, CAPSULE_V3_END)


def git_toplevel(path: Path) -> Path | None:
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--show-toplevel"],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return Path(result.stdout.strip()).resolve() if result.returncode == 0 else None


def git_has_head(path: Path) -> bool:
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--verify", "--quiet", "HEAD"],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return result.returncode == 0


def disk_readers(roots: list[dict[str, Any]]) -> dict[str, Callable[[str | None, str], bytes]]:
    """Verify each declared root on disk and return its reader."""
    readers: dict[str, Callable[[str | None, str], bytes]] = {}
    for root in roots:
        path = Path(root["path"])
        require(path.is_dir(), f"root {root['id']}: {root['path']} is not a directory")
        require(path.resolve() == path, f"root {root['id']}: path must be canonical (no symlink)")
        if root["revision"] is None:
            toplevel = git_toplevel(path)
            require(toplevel != path.resolve() or not git_has_head(path),
                    f"root {root['id']}: a Git worktree with commits must be pinned to a revision")
            readers[root["id"]] = working_tree_reader(path)
        else:
            require(git_toplevel(path) == path.resolve(),
                    f"root {root['id']}: path must be a Git worktree root")
            readers[root["id"]] = git_blob_reader(path)
    return readers


def self_test() -> None:
    revision = "a" * 40
    zeros = "0" * 64
    blobs = {
        (revision, ".agents/skills/onboard-repository/SKILL.md"): b"skill\n",
        (revision, "docs/source.md"): b"authority\nsecond\n",
        (revision, "docs/test.md"): b"old\n",
    }

    def read_blob(test_revision: str, path: str) -> bytes:
        try:
            return blobs[(test_revision, path)]
        except KeyError as exc:
            raise BundleError(f"missing self-test blob: {path}") from exc

    boundary = [
        {"id": "B1", "kind": "git", "initial_evidence_sha256": zeros,
         "final_evidence_sha256": zeros, "result": "Pass", "notes": []},
        {"id": "B2", "kind": "ignored_or_managed", "initial_evidence_sha256": None,
         "final_evidence_sha256": None, "result": "Unknown", "notes": ["not observed"]},
        {"id": "B3", "kind": "runtime", "initial_evidence_sha256": None,
         "final_evidence_sha256": None, "result": "Unknown", "notes": ["not observable"]},
        {"id": "B4", "kind": "temporary_paths", "initial_evidence_sha256": zeros,
         "final_evidence_sha256": zeros, "result": "Pass", "notes": []},
    ]
    spec = {
        "boundary": boundary,
        "claims": [
            {
                "id": "C1",
                "hunk_id": "H1",
                "text": "Use new guidance.",
                "classification": "Authoritative",
                "sources": [
                    {"path": "docs/source.md", "start_line": 1, "end_line": 1, "role": "authority"}
                ],
            }
        ],
        "hunks": [
            {"id": "H1", "destination": "docs/test.md", "after_text": "new\n", "unknowns": []}
        ],
        "limitations": ["self-test"],
    }
    bundle, digest = build_bundle(
        spec=spec,
        root="/tmp/repository",
        revision=revision,
        branch="test",
        producer_skill_path=".agents/skills/onboard-repository/SKILL.md",
        read_blob=read_blob,
    )
    header = f"<!-- ONBOARDING_EVIDENCE_BUNDLE_V2:BEGIN sha256={digest} -->\n"
    require(bundle.startswith(header), "self-test bundle header is invalid")
    inner = bundle[len(header):-len(BUNDLE_END + "\n")]
    require(sha256_bytes(inner.encode("utf-8")) == digest, "self-test bundle digest is invalid")
    require(sha256_bytes(b"authority\n") in bundle, "self-test source hash was not computed")
    require("<!-- ONBOARDING_PATCH:H1:BEGIN -->" in bundle, "self-test patch is missing")
    self_test_v3(boundary)


def self_test_v3(boundary: list[dict[str, Any]]) -> None:
    revision = "b" * 40
    docs_files = {
        ".agents/skills/onboard-repository/SKILL.md": b"skill\n",
        "docs/README.md": b"old map\n",
        "qbo/src/should-not-read.ts": b"bypass\n",
    }
    code_blobs = {(revision, "src/service.ts"): b"export const ready = true;\n"}

    def docs_reader(test_revision: str | None, path: str) -> bytes:
        require(test_revision is None, "self-test docs root has no revision")
        return docs_files[path]

    def code_reader(test_revision: str | None, path: str) -> bytes:
        return code_blobs[(test_revision, path)]

    roots = [
        {"id": "DOCS", "role": "docs", "path": "/tmp/wrapper", "revision": None, "branch": None},
        {"id": "QBO", "role": "code", "path": "/tmp/wrapper/qbo", "revision": revision, "branch": "main"},
    ]
    spec = {
        "roots": roots,
        "boundary": boundary,
        "claims": [{
            "id": "C1", "hunk_id": "H1", "text": "The service reports readiness.",
            "classification": "Observed",
            "sources": [{"root": "QBO", "path": "src/service.ts", "start_line": 1,
                         "end_line": 1, "role": "implementation"}],
        }],
        "hunks": [{"id": "H1", "destination": "docs/README.md",
                   "after_text": "new map\n", "unknowns": []}],
        "limitations": ["self-test"],
    }
    readers = {"DOCS": docs_reader, "QBO": code_reader}
    bundle, digest = build_bundle_v3(
        spec=spec, readers=readers,
        producer_skill_path=".agents/skills/onboard-repository/SKILL.md",
    )
    require(CAPSULE_V3_BEGIN in bundle, "self-test v3 capsule marker is missing")
    require(sha256_bytes(code_blobs[(revision, "src/service.ts")]) in bundle,
            "self-test v3 code source hash was not computed")
    require(digest in bundle, "self-test v3 bundle digest is missing")
    bypass = json.loads(json.dumps(spec))
    bypass["claims"][0]["sources"] = [{"root": "DOCS", "path": "qbo/src/should-not-read.ts",
                                       "start_line": 1, "end_line": 1, "role": "implementation"}]
    try:
        build_bundle_v3(spec=bypass, readers=readers,
                        producer_skill_path=".agents/skills/onboard-repository/SKILL.md")
    except BundleError as exc:
        require("another declared root" in str(exc), "self-test v3 bypass gave the wrong error")
    else:
        raise BundleError("self-test v3 accepted a code path read through the docs root")
    unpinned = json.loads(json.dumps(spec))
    unpinned["roots"][1]["revision"] = None
    unpinned["roots"][1]["branch"] = None
    try:
        validate_roots(unpinned["roots"])
    except BundleError:
        pass
    else:
        raise BundleError("self-test v3 accepted an unpinned code root")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", type=Path)
    parser.add_argument("--revision")
    parser.add_argument("--branch")
    parser.add_argument(
        "--producer-skill-path",
        default=".agents/skills/onboard-repository/SKILL.md",
    )
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
            print(json.dumps({"self_test": "passed", "valid": True}, sort_keys=True))
            return 0
        spec = json.load(sys.stdin)
        require(isinstance(spec, dict), "stdin spec root must be an object")
        if "roots" in spec:
            require(args.repository is None and args.revision is None and args.branch is None,
                    "a spec with roots takes no --repository, --revision or --branch")
            roots = validate_roots(spec["roots"])
            bundle, _ = build_bundle_v3(
                spec=spec,
                readers=disk_readers(roots),
                producer_skill_path=args.producer_skill_path,
            )
            sys.stdout.write(bundle)
            return 0
        require(args.repository is not None, "--repository is required")
        require(isinstance(args.revision, str), "--revision is required")
        require(isinstance(args.branch, str), "--branch is required")
        repository = args.repository.resolve()
        root_result = subprocess.run(
            ["git", "-C", str(repository), "rev-parse", "--show-toplevel"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        require(root_result.returncode == 0, "repository is not a Git worktree")
        require(Path(root_result.stdout.strip()).resolve() == repository,
                "repository must be the Git worktree root")
        bundle, _ = build_bundle(
            spec=spec,
            root=str(repository),
            revision=args.revision,
            branch=args.branch,
            producer_skill_path=args.producer_skill_path,
            read_blob=git_blob_reader(repository),
        )
        sys.stdout.write(bundle)
        return 0
    except (BundleError, RenderError, json.JSONDecodeError, OSError) as exc:
        print(json.dumps({"error": str(exc), "valid": False}, sort_keys=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
