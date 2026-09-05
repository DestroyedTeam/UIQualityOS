from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_fidelity as fixtures

ROOT = Path(__file__).resolve().parents[1]
FIDELITY = runpy.run_path(str(ROOT / "scripts/fidelity.py"))
UIOS = runpy.run_path(str(ROOT / "scripts/ui_os.py"))
TRIAL = runpy.run_path(str(ROOT / "scripts/local_trial.py"))


class PhaseReadinessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Own this fixture's keys: another collected suite may already have
        # torn down the base class's temporary key directory.
        cls.fixture_type = type("PhaseFixture", (fixtures.FidelityCLITest,), {})
        cls.fixture_type.setUpClass()

    @classmethod
    def tearDownClass(cls):
        cls.fixture_type.tearDownClass()

    def setUp(self):
        self.fixture = self.fixture_type()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)

    def test_local_trial_uses_the_real_immutable_plan_projection(self):
        self.fixture.plan()
        plan = TRIAL["plan_check"](self.fixture.repo, self.fixture.run_id)
        self.assertEqual(plan["delivery_targets"], ["macos"])
        self.assertEqual(plan["design_run_id"], self.fixture.design_run_id)
        self.assertGreater(plan["planned_cells"], 0)
        self.assertEqual(plan["project_targets"], ["macos"])

    def test_design_contract_keeps_truth_when_runtime_root_is_missing(self):
        command = FIDELITY["cmd_verify_contract"]
        with patch.dict(command.__globals__, {"pinned_trust_root": lambda *_: (_ for _ in ()).throw(FIDELITY["FidelityError"]("fixture trust root missing"))}):
            for design_only in (True, False):
                output = io.StringIO()
                with redirect_stdout(output):
                    result = command(SimpleNamespace(repo=str(self.fixture.repo), json=True, design_only=design_only))
                report = json.loads(output.getvalue())
                self.assertEqual(report["valid"], design_only)
                self.assertEqual(result, 0 if design_only else 1)
                if design_only:
                    self.assertFalse(report["runtime_trust_root_available"])
                    self.assertFalse(report["release_authoritative"])

    def test_stale_runtime_evidence_does_not_erase_valid_design_authorization(self):
        path = self.fixture.repo / ".ui-os/evidence/manifest.json"
        evidence = json.loads(path.read_text())
        evidence["project"]["id"] = "historical-product-id"
        path.write_text(json.dumps(evidence))
        errors, report = UIOS["validate_project"](self.fixture.repo.resolve())
        self.assertTrue(any("evidence project id mismatch" in item for item in errors))
        for field in ("contract_ready", "direction_selected", "design_package_ready", "handoff_ready", "implementation_authorized"):
            self.assertTrue(report["readiness"][field], field)
        for field in ("implementation_bound", "machine_parity_passed", "release_eligible"):
            self.assertFalse(report["readiness"][field], field)

    def test_tampered_design_still_blocks_design_and_runtime(self):
        (self.fixture.design_run / "direction-lock.json").write_text("{}")
        _errors, report = UIOS["validate_project"](self.fixture.repo.resolve())
        self.assertFalse(report["readiness"]["implementation_authorized"])
        self.assertFalse(report["readiness"]["release_eligible"])


if __name__ == "__main__":
    unittest.main()
