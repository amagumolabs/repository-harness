#!/usr/bin/env python3
"""Exercise installed onboarding tools without manufacturing documentation."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[2]
CAPSULE_BEGIN = "<!-- ONBOARDING_EVIDENCE_CAPSULE_V2:BEGIN -->"
CAPSULE_END = "<!-- ONBOARDING_EVIDENCE_CAPSULE_V2:END -->"
BUNDLE_END = "<!-- ONBOARDING_EVIDENCE_BUNDLE_V2:END -->"


class OnboardingEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="harness-onboarding-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.run_command(
            [ROOT / "target/debug/harness", "install", "--directory", self.root]
        )
        (self.root / "src").mkdir()
        (self.root / "src/status.sh").write_text("#!/bin/sh\nprintf 'ready\\n'\n")
        self.run_command(["git", "init", "--quiet", "--initial-branch=test"])
        self.run_command(["git", "add", "."])
        self.run_command([
            "git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
            "commit", "--quiet", "-m", "Pin existing repository knowledge",
        ])
        self.revision = self.run_command(["git", "rev-parse", "HEAD"]).stdout.strip()
        self.emitter = self.root / ".agents/skills/onboard-repository/scripts/emit_evidence_bundle.py"
        self.validator = self.root / ".agents/skills/audit-onboarding-proposal/scripts/validate_evidence_capsule.py"
        self.before = self.snapshot()
        digest = hashlib.sha256(b"fixture boundary observation").hexdigest()
        self.spec = {
            "boundary": [
                {"id": f"B{index}", "kind": kind, "initial_evidence_sha256": digest,
                 "final_evidence_sha256": digest, "result": "Pass", "notes": []}
                for index, kind in enumerate(
                    ("git", "ignored_or_managed", "runtime", "temporary_paths"), 1
                )
            ],
            "claims": [],
            "hunks": [],
            "limitations": ["No backfill is needed for the inspected path."],
        }

    def run_command(self, command, text=None, expected=0):
        environment = os.environ.copy()
        environment.pop("PYTHONDONTWRITEBYTECODE", None)
        result = subprocess.run(
            command, cwd=self.root, input=text, capture_output=True, text=True,
            check=False, env=environment,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def snapshot(self):
        return {
            "files": {
                str(path.relative_to(self.root)): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file()
            },
            "directories": {
                str(path.relative_to(self.root))
                for path in self.root.rglob("*") if path.is_dir()
            },
        }

    def emit(self, expected=0):
        return self.run_command([
            sys.executable, self.emitter, "--repository", self.root,
            "--revision", self.revision, "--branch", "test",
        ], json.dumps(self.spec), expected)

    def validate(self, bundle, expected=0):
        return self.run_command([
            sys.executable, self.validator, "--repository", self.root,
        ], bundle, expected)

    def validate_transcript(self, bundle, expected=0, digest_override=None):
        events = [
            {"type": "response_item", "payload": {
                "type": "custom_tool_call_output", "output": bundle,
            }},
            {"type": "event_msg", "payload": {
                "type": "task_complete", "last_agent_message": "No backfill proposed.",
            }},
        ]
        raw = "".join(json.dumps(event) + "\n" for event in events).encode()
        digest = hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory(prefix="harness-transcript-") as directory:
            transcript = Path(directory) / "session.jsonl"
            transcript.write_bytes(raw)
            result = self.run_command([
                sys.executable, self.validator, "--repository", self.root,
                "--transcript", transcript, "--expected-transcript-sha256",
                digest_override or digest,
            ], expected=expected)
        return result, digest

    def capsule(self, bundle):
        return json.loads(bundle.split(CAPSULE_BEGIN + "\n```json\n", 1)[1]
                          .split("\n```\n" + CAPSULE_END, 1)[0])

    def bundle(self, capsule, prefix=""):
        inner = prefix + CAPSULE_BEGIN + "\n```json\n" + json.dumps(capsule)
        inner += "\n```\n" + CAPSULE_END + "\n"
        digest = hashlib.sha256(inner.encode()).hexdigest()
        return f"<!-- ONBOARDING_EVIDENCE_BUNDLE_V2:BEGIN sha256={digest} -->\n{inner}{BUNDLE_END}\n"

    def test_boundary_snapshot_reads_package_code_named_like_credentials(self):
        (self.root / ".gitignore").write_text("node_modules/\nlocal/\n")
        package = self.root / "node_modules/@scope/types/dist"
        package.mkdir(parents=True)
        (package / "credentials.js").write_text("export {};\n")
        (package / "credentials.d.ts").write_text("export {};\n")
        local = self.root / "local"
        local.mkdir()
        for name in ("credentials", "credentials.json", ".env", "credentials.ini"):
            (local / name).write_text("secret\n")
        script = self.root / ".agents/skills/onboard-repository/scripts/snapshot_boundary.py"
        result = self.run_command([sys.executable, "-I", script, "--root", f"DOCS={self.root}"])
        secrets = json.loads(result.stdout)["secret_files_by_metadata"]
        self.assertEqual(
            sorted(secrets),
            [f"DOCS:local/{name}" for name in
             (".env", "credentials", "credentials.ini", "credentials.json")],
        )

    def test_boundary_snapshot_proves_untouched_secret_files_and_catches_writes(self):
        if os.name == "nt":
            self.skipTest("status-change time is the creation time on Windows")
        (self.root / ".gitignore").write_text("local/\n")
        local = self.root / "local"
        local.mkdir()
        secret = local / ".env"
        secret.write_text("TOKEN=one\n")
        script = self.root / ".agents/skills/onboard-repository/scripts/snapshot_boundary.py"
        command = [sys.executable, "-I", script, "--root", f"DOCS={self.root}"]
        initial = self.run_command(command).stdout.strip()

        def b2():
            rows = json.loads(self.run_command(command + ["--initial", initial]).stdout)["boundary"]
            return next(row for row in rows if row["id"] == "B2")

        untouched = b2()
        self.assertEqual(untouched["result"], "Pass")
        self.assertIn("inode, size, mtime and ctime", " ".join(untouched["notes"]))
        before = secret.stat()
        time.sleep(0.01)
        secret.write_text("TOKEN=one\n")
        os.utime(secret, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(b2()["result"], "Fail")

    def test_no_backfill_roundtrip_creates_no_files(self):
        bundle = self.emit().stdout
        self.assertNotIn("<!-- ONBOARDING_PATCH:", bundle)
        result = json.loads(self.validate(bundle).stdout)
        self.assertTrue(result["valid"])
        self.assertEqual(result["hunk_count"], 0)
        self.assertEqual(result["claim_count"], 0)
        self.assertEqual(result["patch_sha256"], {})
        self.assertEqual(self.snapshot(), self.before)

    def add_proposal(self):
        self.spec["claims"] = [{
            "id": "C1", "hunk_id": "H1", "text": "Task status is implemented in src/status.sh.",
            "classification": "Observed", "sources": [{
                "path": "src/status.sh", "start_line": 1, "end_line": 2,
                "role": "implementation",
            }],
        }]
        self.spec["hunks"] = [{
            "id": "H1", "destination": "AGENTS.md", "unknowns": [],
            "after_text": (self.root / "AGENTS.md").read_text()
                          + "\nSee [task status](src/status.sh).\n",
        }]

    def test_existing_proposal_with_code_evidence_still_passes(self):
        self.add_proposal()
        bundle = self.emit().stdout
        result = json.loads(self.validate(bundle).stdout)
        self.assertEqual(result["hunk_count"], 1)
        source = self.capsule(bundle)["claims"][0]["sources"][0]
        self.assertEqual(source["content_sha256"], hashlib.sha256(
            (self.root / "src/status.sh").read_bytes()).hexdigest())
        self.assertEqual(self.snapshot(), self.before)

    def test_no_backfill_still_requires_complete_boundary(self):
        capsule = self.capsule(self.emit().stdout)
        self.spec["boundary"].pop()
        self.assertIn("boundary must cover", self.emit(expected=1).stderr)
        capsule["boundary"].pop()
        self.assertIn("boundary must cover", self.validate(
            self.bundle(capsule), expected=1).stderr)

    def test_no_backfill_boundary_hash_invariants_still_apply(self):
        capsule = self.capsule(self.emit().stdout)
        self.spec["boundary"][0]["final_evidence_sha256"] = "0" * 64
        self.assertIn("Pass requires equal evidence hashes", self.emit(expected=1).stderr)
        capsule["boundary"][0]["final_evidence_sha256"] = "0" * 64
        self.assertIn("Pass requires equal initial/final evidence hashes", self.validate(
            self.bundle(capsule), expected=1).stderr)
        for row in (self.spec["boundary"][0], capsule["boundary"][0]):
            row["final_evidence_sha256"] = row["initial_evidence_sha256"]
            row["result"] = "Fail"
        self.assertIn("Fail requires different evidence hashes", self.emit(expected=1).stderr)
        self.assertIn("Fail requires different initial/final evidence hashes", self.validate(
            self.bundle(capsule), expected=1).stderr)

    def test_no_backfill_unknown_boundary_is_preserved(self):
        row = self.spec["boundary"][2]
        row.update(result="Unknown", initial_evidence_sha256=None,
                   final_evidence_sha256=None, notes=["Runtime was not observed."])
        bundle = self.emit().stdout
        self.validate(bundle)
        self.assertEqual(self.capsule(bundle)["boundary"][2], row)

    def test_no_backfill_transcript_authentication_still_applies(self):
        bundle = self.emit().stdout
        response, digest = self.validate_transcript(bundle)
        result = json.loads(response.stdout)
        self.assertEqual(result["transcript_sha256"], digest)
        self.assertEqual(result["evidence_source"], "machine_tool_output")
        self.assertEqual(result["hunk_count"], 0)
        response, _ = self.validate_transcript(bundle, expected=1, digest_override="0" * 64)
        self.assertIn("transcript SHA-256 mismatch", response.stderr)
        self.assertEqual(self.snapshot(), self.before)

    def test_no_backfill_requires_the_pinned_repository_root(self):
        capsule = self.capsule(self.emit().stdout)
        capsule["tested_repository"]["root"] = str(self.root / "another-repository")
        self.assertIn("--repository must match tested_repository.root", self.validate(
            self.bundle(capsule), expected=1).stderr)

    def test_no_backfill_still_authenticates_producer(self):
        capsule = self.capsule(self.emit().stdout)
        capsule["producer_skill"]["sha256"] = "0" * 64
        self.assertIn("producer_skill.sha256 does not match", self.validate(
            self.bundle(capsule), expected=1).stderr)

    def test_no_backfill_cannot_hide_a_patch(self):
        capsule = self.capsule(self.emit().stdout)
        patch = "<!-- ONBOARDING_PATCH:H1:BEGIN -->\n```diff\n-hidden\n+change\n```\n<!-- ONBOARDING_PATCH:H1:END -->\n"
        self.assertIn("no-backfill capsule must not contain patch markers", self.validate(
            self.bundle(capsule, patch), expected=1).stderr)

    def test_orphan_claims_and_hunks_remain_invalid(self):
        self.add_proposal()
        capsule = self.capsule(self.emit().stdout)
        hunks = self.spec["hunks"]
        self.spec["hunks"] = []
        self.assertIn("every claim hunk_id", self.emit(expected=1).stderr)
        capsule_without_hunks = dict(capsule, hunks=[])
        self.assertIn("every claim must be referenced", self.validate(
            self.bundle(capsule_without_hunks), expected=1).stderr)
        self.spec["hunks"] = hunks
        self.spec["claims"] = []
        self.assertIn("no claims reference this hunk", self.emit(expected=1).stderr)
        capsule_without_claims = dict(capsule, claims=[])
        self.assertIn("unknown claim C1", self.validate(
            self.bundle(capsule_without_claims), expected=1).stderr)

    def claude_transcript(self, bundle, directory, persist=True, side_text=None):
        if persist:
            side = Path(directory) / "tool-results" / "b1.txt"
            side.parent.mkdir()
            side.write_text(side_text if side_text is not None else bundle)
            preview = bundle.splitlines()[0] + "\n..."
            output = (f"<persisted-output>\nOutput too large (30KB). Full output saved to: {side}\n\n"
                      f"Preview (first 2KB):\n{preview}\n</persisted-output>")
        else:
            output = bundle
        events = [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1"}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": output}]}},
            {"type": "result", "subtype": "success", "result": "done"},
        ]
        raw = "".join(json.dumps(event) + "\n" for event in events).encode()
        transcript = Path(directory) / "session.jsonl"
        transcript.write_bytes(raw)
        return transcript, hashlib.sha256(raw).hexdigest()

    def test_claude_transcript_follows_persisted_output(self):
        bundle = self.emit().stdout
        with tempfile.TemporaryDirectory(prefix="harness-claude-") as directory:
            transcript, digest = self.claude_transcript(bundle, directory)
            result = json.loads(self.run_command([
                sys.executable, self.validator, "--repository", self.root,
                "--transcript", transcript, "--expected-transcript-sha256", digest,
            ]).stdout)
        self.assertEqual(result["evidence_source"], "claude_tool_output")

    def test_claude_persisted_output_must_match_the_preview_digest(self):
        bundle = self.emit().stdout
        other = bundle.replace(bundle.split("sha256=", 1)[1][:64], "0" * 64, 1)
        with tempfile.TemporaryDirectory(prefix="harness-claude-") as directory:
            transcript, digest = self.claude_transcript(bundle, directory, side_text=other)
            result = self.run_command([
                sys.executable, self.validator, "--repository", self.root,
                "--transcript", transcript, "--expected-transcript-sha256", digest,
            ], expected=1)
        self.assertIn("does not match the bundle digest", result.stderr)

    def test_code_source_hash_mismatch_still_fails(self):
        self.add_proposal()
        capsule = self.capsule(self.emit().stdout)
        capsule["claims"][0]["sources"][0]["content_sha256"] = "0" * 64
        self.assertIn("content_sha256 does not match pinned source bytes", self.validate(
            self.bundle(capsule), expected=1).stderr)

    def test_no_backfill_bundle_digest_mismatch_fails(self):
        bundle = self.emit().stdout.replace("No backfill", "Changed backfill")
        self.assertIn("machine bundle SHA-256 does not match", self.validate(
            bundle, expected=1).stderr)

    def test_legacy_v1_still_requires_a_proposal(self):
        capsule = self.capsule(self.emit().stdout)
        capsule["schema"] = "onboarding-evidence-capsule/v1"
        message = CAPSULE_BEGIN.replace("_V2", "_V1") + "\n```json\n"
        message += json.dumps(capsule) + "\n```\n" + CAPSULE_END.replace("_V2", "_V1")
        self.assertIn("v1 claims must be a non-empty array", self.validate(
            message, expected=1).stderr)

    def assert_explicit_skill_policy(self, metadata, skill):
        self.assertEqual(metadata.count("allow_implicit_invocation:"), 1,
                         "skill must declare exactly one invocation policy")
        self.assertIn("allow_implicit_invocation: false", metadata,
                      "skill must require explicit user invocation")
        description = next((line for line in skill.splitlines()
                            if line.startswith("description: ")), "")
        self.assertTrue(description.startswith(
            "description: Use only when the user explicitly invokes"),
                        "skill description must require explicit invocation")

    def test_installed_core_skills_require_explicit_invocation(self):
        skills = self.root / ".agents/skills"
        self.assertEqual({path.name for path in skills.iterdir()}, {
            "onboard-repository", "audit-onboarding-proposal", "improve-harness",
            "encode-invariant",
        })
        for skill in skills.iterdir():
            with self.subTest(skill=skill.name):
                self.assert_explicit_skill_policy(
                    (skill / "agents/openai.yaml").read_text(),
                    (skill / "SKILL.md").read_text(),
                )

    def test_implicit_invocation_policy_is_rejected(self):
        metadata = "policy:\n  allow_implicit_invocation: true\n"
        skill = "Use only when the user explicitly invokes `$example`."
        with self.assertRaisesRegex(AssertionError, "require explicit user invocation"):
            self.assert_explicit_skill_policy(metadata, skill)

    def test_body_instruction_does_not_replace_explicit_description(self):
        metadata = "policy:\n  allow_implicit_invocation: false\n"
        skill = ("---\ndescription: Use when reviewing code.\n---\n"
                 "Use only when the user explicitly invokes `$example`.")
        with self.assertRaisesRegex(AssertionError, "description must require"):
            self.assert_explicit_skill_policy(metadata, skill)

    def test_installed_context_has_no_forced_task_routing(self):
        context = "\n".join((self.root / path).read_text() for path in (
            "AGENTS.md", "docs/WORKFLOW.md", "docs/plans/README.md",
            "docs/plans/active/README.md",
        ))
        for removed in (
            "Select The Work Shape", "### Bounded Change", "Use an ephemeral plan",
            "Create one durable plan when", "Use one `docs/plans/active/`",
            "The plan is the primary task artifact",
        ):
            with self.subTest(removed=removed):
                self.assertTrue(removed not in context, f"context must not force: {removed}")
        self.assertIn("missing capabilities", context)
        self.assertIn("Only invoke a Harness skill when the user explicitly requests it", context)
        self.assertEqual({path.name for path in (self.root / "docs/plans/active").iterdir()},
                         {"README.md"})
        self.assertFalse((self.root / "harness.db").exists())


class WrapperLayoutEvidenceTests(unittest.TestCase):
    """v3: one docs root (with or without Git) and a separate code repository."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="harness-wrapper-")
        self.addCleanup(self.directory.cleanup)
        self.docs = Path(self.directory.name).resolve()
        self.code = self.docs / "client"
        self.run_command([ROOT / "target/debug/harness", "install", "--directory", self.docs])
        self.code.mkdir()
        (self.code / "src").mkdir()
        (self.code / "src/status.sh").write_text("#!/bin/sh\nprintf 'ready\\n'\n")
        self.code_revision = self.commit(self.code)
        self.emitter = self.docs / ".agents/skills/onboard-repository/scripts/emit_evidence_bundle.py"
        self.validator = self.docs / ".agents/skills/audit-onboarding-proposal/scripts/validate_evidence_capsule.py"
        digest = hashlib.sha256(b"fixture boundary observation").hexdigest()
        self.boundary = [
            {"id": f"B{index}", "kind": kind, "initial_evidence_sha256": digest,
             "final_evidence_sha256": digest, "result": "Pass", "notes": []}
            for index, kind in enumerate(
                ("git", "ignored_or_managed", "runtime", "temporary_paths"), 1
            )
        ]

    def run_command(self, command, text=None, expected=0, cwd=None):
        environment = os.environ.copy()
        environment.pop("PYTHONDONTWRITEBYTECODE", None)
        result = subprocess.run(
            command, cwd=cwd or self.docs, input=text, capture_output=True, text=True,
            check=False, env=environment,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def commit(self, directory):
        self.run_command(["git", "init", "--quiet", "--initial-branch=test"], cwd=directory)
        self.run_command(["git", "add", "."], cwd=directory)
        self.run_command([
            "git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
            "commit", "--quiet", "-m", "Pin fixture",
        ], cwd=directory)
        return self.run_command(["git", "rev-parse", "HEAD"], cwd=directory).stdout.strip()

    def commit_docs(self):
        (self.docs / ".git").mkdir(exist_ok=True)
        self.run_command(["git", "init", "--quiet", "--initial-branch=test"])
        exclude = self.docs / ".git/info/exclude"
        exclude.write_text(exclude.read_text() + "client/\n")
        self.run_command(["git", "add", "."])
        self.run_command([
            "git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
            "commit", "--quiet", "-m", "Pin docs",
        ])
        return self.run_command(["git", "rev-parse", "HEAD"]).stdout.strip()

    def spec(self, docs_revision, source_root="CODE", source_path="src/status.sh"):
        return {
            "roots": [
                {"id": "DOCS", "role": "docs", "path": str(self.docs),
                 "revision": docs_revision, "branch": "test" if docs_revision else None},
                {"id": "CODE", "role": "code", "path": str(self.code),
                 "revision": self.code_revision, "branch": "test"},
            ],
            "boundary": self.boundary,
            "claims": [{
                "id": "C1", "hunk_id": "H1", "text": "Task status is implemented in client/src/status.sh.",
                "classification": "Observed", "sources": [{
                    "root": source_root, "path": source_path, "start_line": 1,
                    "end_line": 2, "role": "implementation",
                }],
            }],
            "hunks": [{
                "id": "H1", "destination": "AGENTS.md", "unknowns": [],
                "after_text": (self.docs / "AGENTS.md").read_text()
                              + "\nSee [task status](client/src/status.sh).\n",
            }],
            "limitations": [],
        }

    def emit(self, spec, expected=0):
        return self.run_command([sys.executable, self.emitter], json.dumps(spec), expected)

    def validate(self, bundle, expected=0):
        return self.run_command([sys.executable, self.validator, "--repository", self.docs],
                                bundle, expected)

    def test_wrapper_with_git_pins_code_in_its_own_repository(self):
        spec = self.spec(self.commit_docs())
        bundle = self.emit(spec).stdout
        self.assertIn("ONBOARDING_EVIDENCE_CAPSULE_V3", bundle)
        result = json.loads(self.validate(bundle).stdout)
        self.assertEqual(result["schema"], "onboarding-evidence-capsule/v3")
        self.assertEqual(result["hunk_count"], 1)
        self.assertEqual(result["roots"]["CODE"], self.code_revision)

    def test_wrapper_without_git_pins_docs_by_content(self):
        bundle = self.emit(self.spec(None)).stdout
        self.assertTrue(json.loads(self.validate(bundle).stdout)["valid"])
        agents = self.docs / "AGENTS.md"
        agents.write_text(agents.read_text() + "changed after emission\n")
        self.assertIn("destination_before_sha256 does not match", self.validate(
            bundle, expected=1).stderr)

    def test_code_read_through_the_docs_root_is_refused(self):
        spec = self.spec(None, source_root="DOCS", source_path="client/src/status.sh")
        self.assertIn("another declared root", self.emit(spec, expected=1).stderr)

    def test_code_root_must_be_pinned(self):
        spec = self.spec(None)
        spec["roots"][1].update(revision=None, branch=None)
        self.assertIn("code root must be pinned", self.emit(spec, expected=1).stderr)

    def test_docs_root_with_commits_must_be_pinned(self):
        self.commit_docs()
        self.assertIn("must be pinned to a revision", self.emit(self.spec(None), expected=1).stderr)

    def test_emitter_runs_in_isolated_mode(self):
        result = self.run_command([sys.executable, "-I", self.emitter, "--self-test"])
        self.assertIn('"self_test": "passed"', result.stdout)

    def test_code_evidence_is_read_from_the_pinned_revision(self):
        bundle = self.emit(self.spec(None)).stdout
        (self.code / "src/status.sh").write_text("uncommitted edit\n")
        self.assertTrue(json.loads(self.validate(bundle).stdout)["valid"])


if __name__ == "__main__":
    unittest.main()
