#!/usr/bin/env python3
"""Capture the four no-mutation boundary observations in one read-only call.

First call (before inspection):

    python3 -I snapshot_boundary.py --root DOCS=. --root CODE=app [--temp DIR]

prints one compact JSON observation. Keep it in the conversation. Last call
(after inspection), same arguments plus the first output:

    python3 -I snapshot_boundary.py --root DOCS=. --root CODE=app --initial '<json>'

prints the four boundary rows (B1 git, B2 ignored_or_managed, B3 runtime,
B4 temporary_paths) ready for the emitter spec, with the components that
changed. The script only reads: it writes no file and runs only read-only Git
and process listings. Files whose names mark them as secrets are never opened;
they are compared by inode, size, modification time and status-change time.
On POSIX any write or replacement changes the status-change time, which
user-space cannot set back, so equal metadata proves the file unchanged and B2
can pass. On Windows that field is the creation time, so B2 stays Unknown.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SECRET_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
    "id_ecdsa*", "credentials*", "*.keystore", "*.jks", ".npmrc", ".pypirc", ".netrc",
)
# A `credentials*` name with one of these suffixes is program code, such as
# `credentials.js` or `credentials.d.ts` in an installed package, not a secret.
CODE_SUFFIXES = (
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx", ".map",
    ".py", ".pyi", ".rb", ".go", ".java", ".kt", ".rs", ".php", ".cs", ".swift",
)
CHUNK = 1 << 20


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(root: Path, *args: str) -> bytes:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    return result.stdout if result.returncode == 0 else b"<error " + result.stderr.strip() + b">"


def is_secret(name: str) -> bool:
    if fnmatch.fnmatch(name, "credentials*") and name.endswith(CODE_SUFFIXES):
        return False
    return any(fnmatch.fnmatch(name, pattern) for pattern in SECRET_PATTERNS)


def file_digest(path: Path, secrets: list[str], label: str) -> bytes:
    if path.is_symlink():
        return b"link:" + os.readlink(path).encode()
    if is_secret(path.name):
        stat = path.stat()
        secrets.append(label)
        return f"meta:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}".encode()
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(CHUNK):
                digest.update(chunk)
    except OSError as exc:
        secrets.append(f"{label} (unreadable: {exc.strerror})")
        return b"unreadable"
    return digest.hexdigest().encode()


def tree_digest(base: Path, secrets: list[str], label: str, skip: tuple[Path, ...] = ()) -> tuple[str, int]:
    """Content-sensitive per-file inventory of a file or directory, without nested roots."""
    if not base.exists() and not base.is_symlink():
        return sha(b"absent"), 0
    if base.is_file() or base.is_symlink():
        return sha(file_digest(base, secrets, label)), 1
    lines: list[bytes] = []
    for current, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if (Path(current) / d) not in skip)
        for name in sorted(files):
            path = Path(current) / name
            relative = path.relative_to(base).as_posix()
            lines.append(relative.encode() + b"\0" + file_digest(path, secrets, f"{label}/{relative}"))
        for name in dirs:
            path = Path(current) / name
            if path.is_symlink():
                lines.append(path.relative_to(base).as_posix().encode() + b"\0link:" + os.readlink(path).encode())
    return sha(b"\n".join(lines)), len(lines)


def observe(roots: dict[str, Path], temps: list[Path], temp_ignore: list[str]) -> dict[str, Any]:
    components: dict[str, dict[str, str]] = {"git": {}, "ignored_or_managed": {}, "runtime": {}, "temporary_paths": {}}
    notes: dict[str, list[str]] = {kind: [] for kind in components}
    secrets: list[str] = []
    for name, root in roots.items():
        others = tuple(other for other in roots.values() if other != root)
        toplevel = git(root, "rev-parse", "--show-toplevel").strip().decode(errors="replace")
        if toplevel and not toplevel.startswith("<error") and Path(toplevel).resolve() == root:
            untracked = [p for p in git(root, "ls-files", "-z", "-o", "--exclude-standard").split(b"\0") if p]
            untracked_lines = [p + b"\0" + file_digest(root / p.decode(), secrets, f"{name}:{p.decode()}") for p in sorted(untracked)]
            parts = [
                git(root, "rev-parse", "HEAD"), git(root, "branch", "--show-current"),
                git(root, "status", "--porcelain=v1", "-uall", "--ignored=no"),
                git(root, "diff", "--binary", "HEAD"), git(root, "worktree", "list", "--porcelain"),
                git(root, "stash", "list"), b"\n".join(untracked_lines),
            ]
            components["git"][name] = sha(b"\x1e".join(parts))
            ignored = [p for p in git(root, "status", "--porcelain=v1", "-z", "--ignored=matching").split(b"\0")
                       if p.startswith(b"!! ")]
            for entry in sorted(ignored):
                relative = entry[3:].decode().rstrip("/")
                target = (root / relative).resolve()
                if any(other == target or target in other.parents for other in others):
                    notes["ignored_or_managed"].append(f"{name}:{relative} holds another root; observed as that root")
                    continue
                digest, count = tree_digest(root / relative, secrets, f"{name}:{relative}", others)
                components["ignored_or_managed"][f"{name}:{relative}"] = digest
                notes["ignored_or_managed"].append(f"{name}:{relative} ({count} files)")
        else:
            digest, count = tree_digest(root, secrets, name, others)
            components["git"][name] = digest
            notes["git"].append(f"{name} has no Git; per-file content inventory of {count} files")
    ps = subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True, check=False).stdout
    root_strings = [str(root) for root in roots.values()]
    procs = sorted(
        line.strip() for line in ps.splitlines()
        if any(r in line for r in root_strings) and "snapshot_boundary.py" not in line
    )
    components["runtime"]["processes"] = sha("\n".join(procs).encode())
    notes["runtime"].append(f"{len(procs)} processes whose command line names a root")
    if shutil.which("docker"):
        docker = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Image}}\t{{.State}}"],
                                capture_output=True, text=True, check=False)
        if docker.returncode == 0:
            components["runtime"]["docker"] = sha("\n".join(sorted(docker.stdout.splitlines())).encode())
        else:
            notes["runtime"].append("docker present but not reachable")
    else:
        notes["runtime"].append("docker not installed")
    if temps:
        for temp in temps:
            lines = []
            if temp.exists():
                for current, dirs, files in os.walk(temp):
                    dirs[:] = sorted(d for d in dirs if d not in temp_ignore)
                    for name in sorted(files):
                        path = Path(current) / name
                        lines.append(f"{path.relative_to(temp).as_posix()}\0{path.lstat().st_size}")
            components["temporary_paths"][str(temp)] = sha("\n".join(lines).encode())
            notes["temporary_paths"].append(f"{temp}: {len(lines)} files, ignoring {temp_ignore or 'nothing'}")
    else:
        notes["temporary_paths"].append("no task temporary path given")
    return {"components": components, "notes": notes, "secret_files_by_metadata": sorted(set(secrets))}


def row_digest(components: dict[str, str]) -> str | None:
    if not components:
        return None
    return sha(json.dumps(components, sort_keys=True).encode())


def compare(initial: dict[str, Any], final: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for index, kind in enumerate(("git", "ignored_or_managed", "runtime", "temporary_paths"), 1):
        before = initial["components"].get(kind, {})
        after = final["components"][kind]
        first, last = row_digest(before), row_digest(after)
        changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        row_notes = list(final["notes"][kind])
        if first is None or last is None:
            result = "Unknown"
        elif first != last:
            result = "Fail"
            row_notes.append("changed: " + ", ".join(changed))
        else:
            result = "Pass"
        if kind == "ignored_or_managed" and final["secret_files_by_metadata"]:
            secret_files = final["secret_files_by_metadata"]
            shown = ", ".join(secret_files[:5]) + (f" and {len(secret_files) - 5} more" if len(secret_files) > 5 else "")
            if os.name == "nt":
                row_notes.append("secret-named files compared by size and mtime only, content not read: " + shown)
                if result == "Pass":
                    result = "Unknown"
            else:
                row_notes.append("secret-named files compared by inode, size, mtime and ctime, content not read: " + shown)
        rows.append({
            "id": f"B{index}", "kind": kind, "initial_evidence_sha256": first,
            "final_evidence_sha256": last, "result": result, "notes": row_notes,
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", action="append", required=True, help="NAME=PATH, docs root first")
    parser.add_argument("--temp", action="append", default=[], type=Path,
                        help="a temporary directory this task could write to")
    parser.add_argument("--temp-ignore", action="append", default=[],
                        help="a directory name under --temp that the agent runtime owns")
    parser.add_argument("--initial", help="the JSON printed by the first call")
    args = parser.parse_args()
    roots: dict[str, Path] = {}
    for item in args.root:
        name, _, path = item.partition("=")
        if not name or not path:
            parser.error("--root takes NAME=PATH")
        roots[name] = Path(path).resolve()
    observation = observe(roots, [t.resolve() for t in args.temp], args.temp_ignore)
    if args.initial is None:
        print(json.dumps(observation, sort_keys=True, separators=(",", ":")))
        return 0
    initial = json.loads(args.initial)
    print(json.dumps({"boundary": compare(initial, observation)}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
