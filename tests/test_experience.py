from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "experience.py"
TEMPLATE = ROOT / "assets" / "experience-event-template.json"


def run(store: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", str(CLI), "--store", str(store), *args],
        capture_output=True,
        text=True,
    )


class ExperienceLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = self.root / "experience"
        self.repo = self.root / "product"
        (self.repo / ".ui-os").mkdir(parents=True)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def draft(self, name: str = "event.json", **updates: object) -> Path:
        event = json.loads(TEMPLATE.read_text())
        for key, value in updates.items():
            event[key] = value
        path = self.root / name
        path.write_text(json.dumps(event, ensure_ascii=False), encoding="utf-8")
        return path

    def capture(self, path: Path, *extra: str) -> subprocess.CompletedProcess[str]:
        return run(self.store, "capture", "--event", str(path), *extra)

    def event(self, result: subprocess.CompletedProcess[str]) -> dict:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        return json.loads(Path(payload["event_path"]).read_text())

    def test_capture_query_receipt_and_verify(self) -> None:
        result = self.capture(self.draft(), "--repo", str(self.repo))
        event = self.event(result)
        receipt = self.repo / ".ui-os" / "feedback" / "receipts" / f"{event['id']}.json"
        self.assertTrue(receipt.is_file())
        queried = run(self.store, "query", "--json")
        self.assertEqual(queried.returncode, 0, queried.stderr)
        report = json.loads(queried.stdout)
        self.assertEqual(report["heading"], "Historical Local Experience — NOT current research")
        self.assertEqual(report["events"][0]["id"], event["id"])
        verified = run(self.store, "verify", "--repo", str(self.repo), "--json")
        self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)

    def test_capture_redacts_secret_and_local_path(self) -> None:
        event = json.loads(TEMPLATE.read_text())
        text = "password=hunter2 failed at /Users/alice/private/screen.png"
        event["observation"]["raw_statement"] = text
        event["observation"]["normalized"] = text
        path = self.root / "secret.json"
        path.write_text(json.dumps(event))
        recorded = self.event(self.capture(path))
        self.assertNotIn("hunter2", recorded["observation"]["raw_statement"])
        self.assertNotIn("/Users/alice", recorded["observation"]["raw_statement"])
        self.assertTrue(recorded["privacy"]["redacted"])

    def test_record_feedback_convenience_command(self) -> None:
        result = run(
            self.store,
            "record-feedback",
            "--statement", "The window feels too sparse.",
            "--normalized", "Desktop utility lacks sufficient visual hierarchy.",
            "--category", "hierarchy",
            "--product-id", "sample-app",
            "--product-class", "desktop-utility",
            "--target", "windows",
        )
        event = self.event(result)
        self.assertEqual(event["context"]["targets"], ["windows"])
        self.assertEqual(event["observation"]["raw_statement"], "The window feels too sparse.")
        self.assertEqual(event["assessment"]["evidence_grade"], "raw")

    def test_identical_retry_is_idempotent_and_semantic_duplicate_is_distinct(self) -> None:
        path = self.draft()
        first = self.event(self.capture(path))
        retry = self.capture(path)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(json.loads(retry.stdout)["status"], "existing")
        changed = json.loads(path.read_text())
        changed["observation"]["raw_statement"] += " More detail."
        path.write_text(json.dumps(changed))
        duplicate = self.capture(path)
        self.assertEqual(duplicate.returncode, 3)
        self.assertEqual(json.loads(duplicate.stdout)["event_id"], first["id"])

    def test_user_feedback_cannot_claim_policy_or_independent_validation(self) -> None:
        event = json.loads(TEMPLATE.read_text())
        event["assessment"]["evidence_grade"] = "promoted_policy"
        path = self.root / "bad.json"
        path.write_text(json.dumps(event))
        result = self.capture(path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot create promoted_policy", result.stderr)

    def test_artifact_is_content_addressed_and_tamper_fails(self) -> None:
        artifact = self.repo / "capture.png"
        artifact.write_bytes(b"not-a-real-png-but-stable-evidence")
        event = self.event(self.capture(self.draft(), "--artifact", str(artifact), "--repo", str(self.repo)))
        evidence = event["evidence"][0]
        self.assertEqual(evidence["sha256"], hashlib.sha256(artifact.read_bytes()).hexdigest())
        obj = self.store / evidence["object_path"]
        obj.write_bytes(b"tampered")
        result = run(self.store, "verify", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("object hash mismatch", result.stdout)

    def test_event_content_tamper_fails_verify(self) -> None:
        event = self.event(self.capture(self.draft()))
        path = next(path for path in (self.store / "events").glob("*/*/*.json") if path.stem == event["id"])
        altered = json.loads(path.read_text())
        altered["observation"]["normalized"] = "Silently altered interpretation."
        path.write_text(json.dumps(altered))
        result = run(self.store, "verify", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("event id/content hash mismatch", result.stdout)

    def test_rehash_and_rename_cannot_rewrite_indexed_history(self) -> None:
        event = self.event(self.capture(self.draft()))
        original = next(path for path in (self.store / "events").glob("*/*/*.json") if path.stem == event["id"])
        altered = json.loads(original.read_text())
        altered["observation"]["normalized"] = "Rewritten history with a self-consistent identifier."
        helper = __import__("importlib.util").util.spec_from_file_location("uios_experience", CLI)
        module = __import__("importlib.util").util.module_from_spec(helper)
        helper.loader.exec_module(module)
        altered["id"] = module.event_id_for(altered)
        rewritten = original.with_name(f"{altered['id']}.json")
        original.unlink()
        rewritten.write_text(json.dumps(altered))
        result = run(self.store, "verify", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("integrity index", result.stdout)

    def test_deleted_or_rewritten_integrity_index_fails_closed(self) -> None:
        self.event(self.capture(self.draft()))
        index = self.store / "integrity" / "event-index.json"
        original = json.loads(index.read_text())
        index.unlink()
        missing = run(self.store, "verify", "--json")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("integrity index is missing", missing.stdout)
        index.write_text(json.dumps(original))
        rewritten = json.loads(index.read_text())
        rewritten["events"] = {}
        index.write_text(json.dumps(rewritten))
        forged = run(self.store, "verify", "--json")
        self.assertEqual(forged.returncode, 1)
        self.assertIn("signature mismatch", forged.stdout)

    def test_nested_event_directory_symlink_is_rejected(self) -> None:
        outside = self.root / "outside-nested"
        (outside / "08").mkdir(parents=True)
        (self.store / "events").mkdir(parents=True)
        (self.store / "events" / "2026").symlink_to(outside, target_is_directory=True)
        result = run(self.store, "verify", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("event year directory must not be a symlink", result.stdout)

    def test_pending_append_journal_recovers_complete_event(self) -> None:
        self.event(self.capture(self.draft()))
        # Simulate a second event that was atomically published before the index update.
        event = json.loads(TEMPLATE.read_text())
        event["context"]["product_id"] = "recovery-product"
        event["observation"]["raw_statement"] = "Recovery event"
        event["observation"]["normalized"] = "Recovery event"
        event["schema_version"] = "uios.experience/v0.3"
        event["recorded_at"] = "2026-08-13T03:00:00Z"
        spec = __import__("importlib.util").util.spec_from_file_location("uios_experience_recovery", CLI)
        module = __import__("importlib.util").util.module_from_spec(spec)
        spec.loader.exec_module(module)
        event["id"] = module.event_id_for(event)
        event_path = self.store / "events" / "2026" / "08" / f"{event['id']}.json"
        event_path.parent.mkdir(parents=True, exist_ok=True)
        event_bytes = module.canonical_bytes(event)
        event_path.write_bytes(event_bytes)
        pending = self.store / "integrity" / "pending-event.json"
        pending.write_bytes(module.canonical_bytes({
            "schema_version": "uios.experience-pending/v0.3",
            "event_id": event["id"], "event_path": str(event_path.relative_to(self.store)),
            "event_sha256": hashlib.sha256(event_bytes).hexdigest(),
        }))
        result = run(self.store, "verify", "--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(pending.exists())
        self.assertEqual(json.loads(result.stdout)["events"], 2)

    def test_event_and_derived_directory_symlink_escape_are_rejected(self) -> None:
        outside = self.root / "outside-dirs"
        outside.mkdir()
        self.store.mkdir()
        (self.store / "events").symlink_to(outside, target_is_directory=True)
        captured = self.capture(self.draft())
        self.assertEqual(captured.returncode, 2)
        self.assertIn("events directory must not be a symlink", captured.stderr)
        self.assertEqual(list(outside.iterdir()), [])

        (self.store / "events").unlink()
        self.event(self.capture(self.draft("safe.json")))
        (self.store / "derived").symlink_to(outside, target_is_directory=True)
        triage = run(self.store, "triage", "--json")
        self.assertEqual(triage.returncode, 2)
        self.assertTrue("escapes its root" in triage.stderr or "parent must not be a symlink" in triage.stderr)
        self.assertEqual(list(outside.iterdir()), [])

    def test_leaf_object_symlink_is_rejected_before_recording(self) -> None:
        artifact = self.repo / "leaf.bin"
        artifact.write_bytes(b"leaf-symlink")
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        destination = self.store / "objects" / digest[:2] / digest
        destination.parent.mkdir(parents=True)
        backing = self.store / "backing-object"
        backing.write_bytes(artifact.read_bytes())
        destination.symlink_to(backing)
        result = self.capture(self.draft(), "--artifact", str(artifact), "--repo", str(self.repo))
        self.assertEqual(result.returncode, 2)
        self.assertIn("must not be a symlink", result.stderr)
        self.assertEqual(list((self.store / "events").glob("*/*/*.json")), [])

    def test_predeclared_missing_object_cannot_poison_store(self) -> None:
        event = json.loads(TEMPLATE.read_text())
        digest = "a" * 64
        event["evidence"] = [{
            "kind": "screenshot", "sha256": digest,
            "object_path": f"objects/aa/{digest}",
            "source_ref": None, "reproduction": None,
        }]
        path = self.root / "missing-object.json"
        path.write_text(json.dumps(event))
        result = self.capture(path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("predeclared evidence object is missing", result.stderr)
        self.assertEqual(list((self.store / "events").glob("*/*/*.json")), [])

    def test_placeholder_evidence_cannot_claim_independent_validation(self) -> None:
        event = json.loads(TEMPLATE.read_text())
        event["kind"] = "verifier_finding"
        event["actor"] = {"type": "independent_verifier", "role": "isolated-ui-verifier"}
        event["scope"] = "project"
        event["assessment"]["evidence_grade"] = "independently_validated"
        event["assessment"]["generalization"] = "candidate"
        event["evidence"] = [{"kind": "verifier_report", "sha256": None, "object_path": None, "source_ref": None, "reproduction": None}]
        path = self.root / "placeholder.json"
        path.write_text(json.dumps(event))
        result = self.capture(path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("must bind a stored object or reproduction", result.stderr)

    def test_bearer_and_windows_path_are_redacted(self) -> None:
        event = json.loads(TEMPLATE.read_text())
        text = r"Bearer abcdefghijklmnop at C:\\Users\\Alice\\private\\capture.png"
        event["observation"]["raw_statement"] = text
        event["observation"]["normalized"] = text
        path = self.root / "windows-secret.json"
        path.write_text(json.dumps(event))
        recorded = self.event(self.capture(path))
        statement = recorded["observation"]["raw_statement"]
        self.assertNotIn("abcdefghijklmnop", statement)
        self.assertNotIn("Alice", statement)

    def test_object_and_receipt_parent_symlink_escape_are_rejected(self) -> None:
        artifact = self.repo / "artifact.bin"
        artifact.write_bytes(b"symlink-escape-check")
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        outside = self.root / "outside"
        outside.mkdir()
        (self.store / "objects").mkdir(parents=True)
        (self.store / "objects" / digest[:2]).symlink_to(outside, target_is_directory=True)
        result = self.capture(self.draft(), "--artifact", str(artifact), "--repo", str(self.repo))
        self.assertEqual(result.returncode, 2)
        self.assertTrue("parent must not be a symlink" in result.stderr or "escapes its root" in result.stderr)
        self.assertEqual(list(outside.iterdir()), [])

        # A repo-local feedback directory cannot redirect receipts outside the repo either.
        (self.store / "objects" / digest[:2]).unlink()
        feedback = self.repo / ".ui-os" / "feedback"
        feedback.symlink_to(outside, target_is_directory=True)
        result = self.capture(self.draft("receipt.json"), "--repo", str(self.repo))
        self.assertEqual(result.returncode, 2)
        self.assertTrue("parent must not be a symlink" in result.stderr or "escapes its root" in result.stderr)

    def test_actor_and_content_addressed_evidence_are_required_for_independent_claim(self) -> None:
        event = json.loads(TEMPLATE.read_text())
        event["kind"] = "verifier_finding"
        event["actor"] = {"type": "user", "role": "not-a-verifier"}
        event["scope"] = "cross_product_candidate"
        event["assessment"]["evidence_grade"] = "independently_validated"
        event["assessment"]["generalization"] = "candidate"
        event["evidence"] = [{"kind": "verifier_report", "sha256": None, "object_path": None, "source_ref": None, "reproduction": "trust me"}]
        path = self.root / "forged-independent.json"
        path.write_text(json.dumps(event))
        result = self.capture(path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("requires actor.type independent_verifier", result.stderr)
        self.assertIn("require content-addressed evidence", result.stderr)

    def test_fallback_rejects_nested_type_errors_without_jsonschema(self) -> None:
        event = json.loads(TEMPLATE.read_text())
        event["context"]["product_id"] = 123
        event["observation"]["raw_statement"] = 456
        event["evidence"] = [{"kind": "log", "sha256": None, "object_path": None, "source_ref": 1, "reproduction": 2}]
        path = self.root / "bad-types.json"
        path.write_text(json.dumps(event))
        result = self.capture(path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("context.product_id must be a string or null", result.stderr)
        self.assertIn("observation text must be non-empty", result.stderr)
        self.assertIn("source_ref must be a string or null", result.stderr)

    def test_external_artifact_requires_opt_in_and_symlink_is_rejected(self) -> None:
        outside = self.root / "outside.log"
        outside.write_text("evidence")
        denied = self.capture(self.draft(), "--artifact", str(outside), "--repo", str(self.repo))
        self.assertEqual(denied.returncode, 2)
        self.assertIn("--allow-external-artifact", denied.stderr)
        link = self.repo / "link.log"
        link.symlink_to(outside)
        denied_link = self.capture(self.draft("second.json"), "--artifact", str(link), "--repo", str(self.repo))
        self.assertEqual(denied_link.returncode, 2)
        self.assertIn("symlinks are not accepted", denied_link.stderr)

    def test_outcome_requires_existing_link_and_does_not_mutate_original(self) -> None:
        original = self.event(self.capture(self.draft()))
        original_path = next(path for path in (self.store / "events").glob("*/*/*.json") if path.stem == original["id"])
        before = original_path.read_bytes()
        outcome = json.loads(TEMPLATE.read_text())
        outcome["kind"] = "outcome"
        outcome["actor"] = {"type": "independent_verifier", "role": "isolated-ui-verifier"}
        outcome["scope"] = "project"
        outcome["assessment"]["evidence_grade"] = "supported"
        outcome["assessment"]["generalization"] = "context_limited"
        outcome["links"]["resolves"] = [original["id"]]
        path = self.root / "outcome.json"
        path.write_text(json.dumps(outcome))
        self.event(self.capture(path))
        self.assertEqual(original_path.read_bytes(), before)
        outcome["links"]["resolves"] = ["uxe_00000000000000000000"]
        path.write_text(json.dumps(outcome))
        failed = self.capture(path)
        self.assertEqual(failed.returncode, 2)
        self.assertIn("unknown event", failed.stderr)

    def test_outcome_cannot_resolve_another_outcome(self) -> None:
        original = self.event(self.capture(self.draft()))
        outcome = json.loads(TEMPLATE.read_text())
        outcome["kind"] = "outcome"
        outcome["scope"] = "project"
        outcome["actor"] = {"type": "independent_verifier", "role": "isolated-ui-verifier"}
        outcome["links"]["resolves"] = [original["id"]]
        first_path = self.root / "outcome-one.json"
        first_path.write_text(json.dumps(outcome))
        first = self.event(self.capture(first_path))
        outcome["links"]["resolves"] = [first["id"]]
        outcome["observation"]["raw_statement"] += " second"
        second_path = self.root / "outcome-two.json"
        second_path.write_text(json.dumps(outcome))
        result = self.capture(second_path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("outcome cannot resolve event kind outcome", result.stderr)

    def test_personal_preference_never_enters_policy_refresh_queue(self) -> None:
        base = json.loads(TEMPLATE.read_text())
        for index in range(2):
            event = json.loads(json.dumps(base))
            event["context"]["product_id"] = f"product-{index}"
            event["observation"]["raw_statement"] += f" {index}"
            path = self.root / f"personal-{index}.json"
            path.write_text(json.dumps(event))
            self.event(self.capture(path))
        triage = run(self.store, "triage", "--json")
        self.assertEqual(triage.returncode, 0, triage.stderr)
        report = json.loads(triage.stdout)
        self.assertEqual(report["refresh_queue"], [])
        self.assertTrue(all(item["candidate_kind"] == "preference_profile_candidate" for item in report["clusters"]))

    def test_outcome_and_correction_do_not_count_as_occurrences(self) -> None:
        original = self.event(self.capture(self.draft()))
        for kind, relation in (("outcome", "resolves"), ("correction", "supersedes")):
            event = json.loads(TEMPLATE.read_text())
            event["kind"] = kind
            event["scope"] = "project"
            event["actor"] = {"type": "curator", "role": "experience-curator"}
            event["links"][relation] = [original["id"]]
            path = self.root / f"{kind}.json"
            path.write_text(json.dumps(event))
            self.event(self.capture(path))
        result = run(self.store, "triage", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["refresh_queue"], [])
        self.assertTrue(all(cluster["occurrences"] == 0 for cluster in report["clusters"]))

    def test_malformed_null_invalid_datetime_and_nan_timeout_fail_cleanly(self) -> None:
        for field in ("observation", "context", "privacy"):
            event = json.loads(TEMPLATE.read_text())
            event[field] = None
            path = self.root / f"null-{field}.json"
            path.write_text(json.dumps(event))
            result = self.capture(path)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
        timeout = subprocess.run(
            ["python3", str(CLI), "--store", str(self.store), "--lock-timeout", "nan", "verify"],
            capture_output=True, text=True, timeout=2,
        )
        self.assertEqual(timeout.returncode, 2)
        self.assertIn("finite non-negative", timeout.stderr)

        recorded = self.event(self.capture(self.draft("date.json")))
        path = next(path for path in (self.store / "events").glob("*/*/*.json") if path.stem == recorded["id"])
        value = json.loads(path.read_text())
        value["recorded_at"] = "2026-08-not-a-date"
        path.write_text(json.dumps(value))
        verified = run(self.store, "verify", "--json")
        self.assertEqual(verified.returncode, 1)
        self.assertIn("invalid recorded_at date-time", verified.stdout)

    def test_concurrent_identical_capture_creates_one_event(self) -> None:
        path = self.draft()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.capture(path), range(8)))
        self.assertTrue(all(result.returncode == 0 for result in results), [(r.returncode, r.stderr) for r in results])
        self.assertEqual(len(list((self.store / "events").glob("*/*/*.json"))), 1)

    def test_default_store_is_outside_plugin_cache(self) -> None:
        env = os.environ.copy()
        env["CODEX_HOME"] = str(self.root / "codex-home")
        result = subprocess.run(
            ["python3", str(CLI), "store-info"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        store = json.loads(result.stdout)["store"]
        self.assertEqual(store, str((self.root / "codex-home" / "ui-quality-os" / "experience").resolve()))
        self.assertNotIn("plugins/cache", store)

    def test_skill_contract_keeps_learning_and_promotion_roles_separate(self) -> None:
        orchestrate = (ROOT / "skills" / "uios-orchestrate" / "SKILL.md").read_text()
        verify = (ROOT / "skills" / "uios-verify" / "SKILL.md").read_text()
        feedback = (ROOT / "skills" / "uios-feedback" / "SKILL.md").read_text()
        refresh = (ROOT / "skills" / "uios-refresh" / "SKILL.md").read_text()
        self.assertIn("$uios-feedback", orchestrate)
        self.assertIn("Historical Local Experience — NOT current research", orchestrate)
        self.assertIn("do not write", verify)
        self.assertIn("Never automatically approve/apply", feedback)
        self.assertIn("Never approve/apply your own candidate", refresh)

    def test_plugin_contains_no_product_specific_coupling(self) -> None:
        forbidden = ("mh3g", "save converter", "monster hunter", "azahar")
        scanned = []
        for folder in (ROOT / "skills", ROOT / "references", ROOT / "schemas", ROOT / "scripts"):
            scanned.extend(path for path in folder.rglob("*") if path.is_file())
        body = "\n".join(path.read_text(errors="ignore").lower() for path in scanned)
        for token in forbidden:
            self.assertNotIn(token, body)


if __name__ == "__main__":
    unittest.main()
