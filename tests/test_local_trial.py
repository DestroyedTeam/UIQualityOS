from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import plistlib
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("local_trial_under_test", ROOT / "scripts/local_trial.py")
TRIAL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TRIAL)


class LocalTrialTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.repo = self.root / "product"
        self.repo.mkdir()
        self.app = self.root / "Example.app"
        (self.app / "Contents").mkdir(parents=True)
        (self.app / "Contents/main.jar").write_bytes(b"exact packaged build")
        self.build = self.root / "build.jar"
        self.build.write_bytes(b"exact packaged build")
        self.rollback = self.root / "rollback.zip"
        with zipfile.ZipFile(self.rollback, "w") as archive:
            archive.writestr("Example.app/Contents/Info.plist", plistlib.dumps({"CFBundleIdentifier": "test.example"}))
        self.data = self.root / "data-backup"
        self.data.mkdir()
        (self.data / "db.backup").write_bytes(b"preserved test-only data")
        self.log = self.root / "install.log"
        self.log.write_text("Fixture installer completed a reversible local installation.")
        self.authorization = self.root / "user-instruction.txt"
        self.authorization.write_text("Fixture user explicitly requests a local development trial, not release.")
        self.args = SimpleNamespace(repo=self.repo, app=self.app, run="fixture-i1", build_artifact=self.build,
                                    installed_artifact="Contents/main.jar", rollback_archive=self.rollback,
                                    data_backup=self.data, install_log=self.log, authorization_file=self.authorization,
                                    tasks_report=None, store=self.root / "local-records")
        self.plan = {"scope": "implementation_only", "sha256": "a" * 64, "run_id": "fixture-i1", "capability_release_blockers": ["unverified native AT"]}
        self.measured = {"bundle_sha256": "b" * 64, "bundle_id": "test.example", "path": str(self.app), "codesign_valid": True}
        self.addCleanup(patch.stopall)
        patch.object(TRIAL, "native", return_value=self.measured).start()
        patch.object(TRIAL, "plan_check", return_value=self.plan).start()
        original = TRIAL.module
        patch.object(TRIAL, "module", side_effect=lambda name: SimpleNamespace(git_state=lambda repo: ("fixture-revision", False)) if name == "fidelity" else original(name)).start()

    def recorded(self) -> Path:
        return Path(TRIAL.record(self.args)["record"])

    def test_real_file_bindings_do_not_install_or_promote_a_trial(self):
        before = (self.app / "Contents/main.jar").read_bytes()
        path = self.recorded()
        value = TRIAL.verify(path)
        self.assertTrue(value["local_record_valid"])
        self.assertFalse(value["native_ui_observed"])
        self.assertFalse(value["machine_parity_passed"])
        self.assertFalse(value["release_eligible"])
        self.assertEqual((self.app / "Contents/main.jar").read_bytes(), before)
        self.assertFalse((self.repo / ".ui-os").exists())

    def test_wrong_packaged_build_cannot_be_recorded(self):
        self.build.write_bytes(b"different executable resource")
        with self.assertRaisesRegex(ValueError, "does not exactly match"):
            self.recorded()
        self.assertFalse(self.args.store.exists())

    def test_backup_mutation_is_detected(self):
        path = self.recorded()
        (self.data / "db.backup").write_text("changed")
        with self.assertRaisesRegex(ValueError, "data_backup"):
            TRIAL.verify(path)

    def test_changed_app_or_plan_invalidates_record(self):
        path = self.recorded()
        with patch.object(TRIAL, "native", return_value={**self.measured, "bundle_sha256": "c" * 64}):
            with self.assertRaisesRegex(ValueError, "installed app changed"):
                TRIAL.verify(path)
        with patch.object(TRIAL, "plan_check", return_value={**self.plan, "sha256": "d" * 64}):
            with self.assertRaisesRegex(ValueError, "plan is stale"):
                TRIAL.verify(path)

    def test_even_rehashed_local_record_cannot_assert_release(self):
        path = self.recorded()
        value = json.loads(path.read_text())
        for flag in ("release_authoritative", "machine_parity_passed", "release_eligible"):
            modified = copy.deepcopy(value)
            modified[flag] = True
            path.write_bytes(TRIAL.canonical(modified))
            path.with_name("record.sha256").write_text(TRIAL.sha(path))
            with self.assertRaisesRegex(ValueError, "formal parity"):
                TRIAL.load_record(path)

    def test_unrelated_rollback_and_path_traversal_fail(self):
        with self.assertRaisesRegex(ValueError, "same product"):
            TRIAL.check_archive(self.rollback, "other.product")
        with zipfile.ZipFile(self.rollback, "a") as archive:
            archive.writestr("../escape", "bad")
        with self.assertRaisesRegex(ValueError, "unsafe"):
            TRIAL.check_archive(self.rollback, "test.example")
        with self.assertRaises(ValueError):
            TRIAL.safe_installed_artifact(self.app, "../build.jar")

    def test_no_missing_authorization_or_product_record_store(self):
        self.authorization.write_text("")
        with self.assertRaisesRegex(ValueError, "empty evidence"):
            self.recorded()
        self.authorization.write_text("Fixture user explicitly requests a local development trial.")
        for store in (self.repo / "records", self.app / "Contents/records"):
            with self.subTest(store=store):
                self.args.store = store
                with self.assertRaisesRegex(ValueError, "outside product"):
                    self.recorded()
                self.assertFalse(store.exists())


if __name__ == "__main__":
    unittest.main()
