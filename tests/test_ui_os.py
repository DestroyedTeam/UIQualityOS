from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "ui_os.py"


def run(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", str(CLI), *args],
        capture_output=True,
        text=True,
        check=check,
    )


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class UIOSCLITests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name) / "sample-product"
        self.repo.mkdir()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def init(self, design_mode: str = "standard") -> None:
        result = run(
            "init",
            str(self.repo),
            "--targets",
            "web,macos,android,windows,linux-generic",
            "--design-mode",
            design_mode,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def allow_state(self, state_id: str = "empty") -> None:
        uios = self.repo / ".ui-os"
        flows_path = uios / "flows.json"
        flows = json.loads(flows_path.read_text())
        flows["states"].append({
            "id": state_id,
            "scope": "surface",
            "severity": "info",
            "blocks": [],
            "recovery": ["continue"],
            "presentation": {
                "allowed_hosts": ["main"],
                "max_primary_instances": 1,
                "global_banner": "forbidden",
            },
        })
        flows_path.write_text(json.dumps(flows, indent=2) + "\n")
        manifest_path = uios / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["inputs"]["flows_sha256"] = sha(flows_path)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    def add_artifact(self, name: str, payload: bytes) -> tuple[str, str]:
        path = self.repo / ".ui-os" / "evidence" / "objects" / name
        path.write_bytes(payload)
        return f"objects/{name}", sha(path)

    def upgrade_evidence_v03(self) -> None:
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["schema_version"] = "uios.evidence/v0.3"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    @staticmethod
    def load_cli_module():
        spec = importlib.util.spec_from_file_location("uios_cli_under_test", CLI)
        if spec is None or spec.loader is None:
            raise AssertionError("could not load ui_os.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_init_and_validate(self) -> None:
        self.init()
        result = run("validate", str(self.repo), "--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["verifier_status"], "pending_pilot")
        self.assertEqual(report["verdicts"]["release"], "blocked")
        self.assertEqual(len(report["targets"]), 5)
        self.assertEqual(report["design_requirement"], "standard")
        self.assertTrue(report["readiness"]["contract_ready"])
        self.assertFalse(report["readiness"]["implementation_candidate"])
        uios = self.repo / ".ui-os"
        self.assertEqual(json.loads((uios / "project.json").read_text())["schema_version"], "uios.project/v0.2")
        self.assertEqual(
            json.loads((uios / "evidence" / "manifest.json").read_text())["schema_version"],
            "uios.evidence/v0.2",
        )

    def test_incremental_scope_never_becomes_product_wide_release(self) -> None:
        self.init()
        module = self.load_cli_module()
        run = self.repo / ".ui-os" / "design" / "runs" / "extension-run"
        run.mkdir(parents=True)
        context = {
            "schema_version": "uios.design-context/v0.5",
            "delivery_scope": {
                "delivery_targets": ["macos"],
                "deferred_targets": [
                    {"target": "web", "reason": "not delivered"},
                    {"target": "android", "reason": "not delivered"},
                    {"target": "windows", "reason": "not delivered"},
                    {"target": "linux-generic", "reason": "not delivered"},
                ],
                "release_claim": "scoped_only",
            },
            "direction_extension": {
                "strategy": "approved_direction_extension",
                "parent": {"run_id": "parent-run"},
            },
        }
        (run / "context.json").write_text(json.dumps(context) + "\n")
        issues: list[str] = []
        scope = module.inspect_active_design_scope(
            self.repo.resolve(),
            {"run_id": "extension-run"},
            ["web", "macos", "android", "windows", "linux-generic"],
            issues,
        )
        self.assertEqual(issues, [])
        self.assertEqual(scope["delivery_targets"], ["macos"])
        self.assertEqual(
            scope["deferred_targets"],
            ["web", "android", "windows", "linux-generic"],
        )
        self.assertFalse(
            module.product_scope_complete(
                scope, ["web", "macos", "android", "windows", "linux-generic"]
            )
        )
        self.assertTrue(
            module.product_scope_complete(
                {
                    "delivery_targets": ["macos", "windows"],
                    "deferred_targets": [],
                    "release_claim": "product_wide",
                },
                ["macos", "windows"],
            )
        )

    def test_unknown_target_is_rejected(self) -> None:
        result = run("init", str(self.repo), "--targets", "macos,beos")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unsupported targets", result.stderr)

    def test_stale_contract_hash_fails(self) -> None:
        self.init()
        project_path = self.repo / ".ui-os" / "project.json"
        project = json.loads(project_path.read_text())
        project["product"]["critical_jobs"].append("finish-task")
        project_path.write_text(json.dumps(project, indent=2) + "\n")
        result = run("validate", str(self.repo))
        self.assertEqual(result.returncode, 1)
        self.assertIn("stale evidence input contract_sha256", result.stdout)

    def test_stdlib_schema_fallback_rejects_unknown_project_property(self) -> None:
        self.init("mechanical")
        project_path = self.repo / ".ui-os" / "project.json"
        project = json.loads(project_path.read_text())
        project["agent_can_claim_anything"] = True
        project_path.write_text(json.dumps(project, indent=2) + "\n")
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["inputs"]["contract_sha256"] = sha(project_path)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        module = self.load_cli_module()
        real_import = __import__

        def import_without_jsonschema(name, *args, **kwargs):
            if name == "jsonschema":
                raise ImportError("forced missing jsonschema")
            return real_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=import_without_jsonschema):
            errors, summary = module.validate_project(self.repo.resolve())
        self.assertFalse(summary["readiness"]["contract_ready"])
        self.assertIn("additional property 'agent_can_claim_anything' is not allowed", " ".join(errors))

    def test_non_global_banner_is_rejected(self) -> None:
        self.init()
        uios = self.repo / ".ui-os"
        flows_path = uios / "flows.json"
        flows = json.loads(flows_path.read_text())
        flows["states"] = [{
            "id": "optional-data.missing",
            "scope": "section",
            "severity": "advisory",
            "blocks": ["write.optional"],
            "recovery": ["configure.optional", "skip.optional"],
            "presentation": {
                "allowed_hosts": ["components.optional"],
                "max_primary_instances": 1,
                "global_banner": "allowed"
            }
        }]
        flows_path.write_text(json.dumps(flows, indent=2) + "\n")
        manifest_path = uios / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["inputs"]["flows_sha256"] = sha(flows_path)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        result = run("validate", str(self.repo))
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot allow a global banner outside global scope", result.stdout)

    def test_path_traversal_is_rejected(self) -> None:
        self.init()
        uios = self.repo / ".ui-os"
        manifest_path = uios / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["cells"] = [{
            "id": "history.empty.default",
            "target": "macos",
            "state": "empty",
            "artifacts": [{"kind": "screenshot", "path": "../escape.png", "sha256": "0" * 64}],
            "machine_status": "pending"
        }]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        result = run("validate", str(self.repo))
        self.assertEqual(result.returncode, 1)
        self.assertIn("unsafe artifact path", result.stdout)

    def test_artifact_tampering_is_rejected(self) -> None:
        self.init()
        self.allow_state()
        uios = self.repo / ".ui-os"
        evidence_root = uios / "evidence"
        artifact = evidence_root / "objects" / "screen.txt"
        artifact.write_text("approved-candidate")
        manifest_path = evidence_root / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["cells"] = [{
            "id": "history.empty.default",
            "target": "macos",
            "state": "empty",
            "artifacts": [{"kind": "log", "path": "objects/screen.txt", "sha256": sha(artifact)}],
            "machine_status": "pass"
        }]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        first = run("validate", str(self.repo))
        self.assertEqual(first.returncode, 0, first.stdout)
        artifact.write_text("tampered")
        second = run("validate", str(self.repo))
        self.assertEqual(second.returncode, 1)
        self.assertIn("artifact hash mismatch", second.stdout)

    def test_material_project_without_design_handoff_is_not_candidate(self) -> None:
        self.init()
        result = run("report", str(self.repo), "--json")
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertTrue(report["contract_ready"])
        self.assertFalse(report["direction_selected"])
        self.assertFalse(report["design_package_ready"])
        self.assertFalse(report["handoff_ready"])
        self.assertFalse(report["implementation_candidate"])
        self.assertFalse(report["candidate_ready"])
        self.assertFalse(report["independently_verified"])
        self.assertFalse(report["human_accepted"])
        self.assertFalse(report["verified"])

    def test_mechanical_without_canonical_contract_requires_migration(self) -> None:
        self.init("mechanical")
        result = run("report", str(self.repo), "--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["contract_ready"])
        self.assertTrue(report["direction_selected"])
        self.assertTrue(report["design_package_ready"])
        self.assertTrue(report["handoff_ready"])
        self.assertFalse(report["implementation_authorized"])
        self.assertFalse(report["implementation_bound"])
        self.assertFalse(report["implementation_candidate"])
        self.assertFalse(report["candidate_ready"])
        self.assertFalse(report["parity_evidence_complete"])
        self.assertFalse(report["machine_parity_passed"])
        self.assertFalse(report["fidelity_verified"])
        self.assertFalse(report["independently_verified"])
        self.assertIn("fidelity_contract_migration_required", " ".join(report["readiness_issues"]))

    def test_empty_unsupported_cell_and_claimed_pass_are_rejected(self) -> None:
        self.init("mechanical")
        self.allow_state()
        self.upgrade_evidence_v03()
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["cells"] = [{
            "id": "web.empty.default",
            "target": "web",
            "state": "empty",
            "artifacts": [],
            "machine_status": "unsupported",
        }]
        manifest["verdicts"] = {
            "machine": "pass",
            "independent_ai": "pass",
            "human": "pass",
            "release": "eligible",
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        result = run("report", str(self.repo), "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        joined = " ".join(report["errors"])
        self.assertIn("at least one artifact", joined)
        self.assertIn("machine_status must be pass", joined)
        self.assertIn("claims release=eligible", joined)
        self.assertFalse(report["verified"])

    def test_unknown_cell_target_and_state_are_rejected(self) -> None:
        self.init("mechanical")
        self.upgrade_evidence_v03()
        rel, digest = self.add_artifact("probe.log", b"runtime evidence\n")
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["cells"] = [{
            "id": "unknown.target.state",
            "target": "beos",
            "state": "imaginary",
            "artifacts": [{"kind": "log", "path": rel, "sha256": digest}],
            "machine_status": "pass",
        }]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        result = run("validate", str(self.repo))
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown project target", result.stdout)
        self.assertIn("unknown flow/fidelity state", result.stdout)

    def test_plain_text_cannot_masquerade_as_screenshot(self) -> None:
        self.init("mechanical")
        self.allow_state()
        self.upgrade_evidence_v03()
        rel, digest = self.add_artifact("fake.png", b"this is a text report, not an image")
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["cells"] = [{
            "id": "web.empty.default",
            "target": "web",
            "state": "empty",
            "artifacts": [{"kind": "screenshot", "path": rel, "sha256": digest}],
            "machine_status": "pass",
        }]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        result = run("validate", str(self.repo))
        self.assertEqual(result.returncode, 1)
        self.assertIn("must contain PNG, JPEG, WebP, or GIF image bytes", result.stdout)

    def test_duplicate_evidence_cell_is_rejected(self) -> None:
        self.init("mechanical")
        self.allow_state()
        self.upgrade_evidence_v03()
        rel, digest = self.add_artifact("valid.log", b"runtime evidence\n")
        cell = {
            "id": "web.empty.default",
            "target": "web",
            "state": "empty",
            "artifacts": [{"kind": "log", "path": rel, "sha256": digest}],
            "machine_status": "pass",
        }
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["cells"] = [cell, dict(cell)]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        result = run("validate", str(self.repo))
        self.assertEqual(result.returncode, 1)
        self.assertIn("duplicate evidence cell id", result.stdout)

    def test_null_or_stale_git_revision_and_dirty_state_are_rejected(self) -> None:
        subprocess.run(["git", "-C", str(self.repo), "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "uios@example.test"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "UIOS Test"], check=True)
        (self.repo / "README.md").write_text("fixture\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-m", "fixture"], check=True, capture_output=True)
        self.init("mechanical")
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["project"]["revision"] = None
        manifest["project"]["dirty"] = False
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        (self.repo / "untracked-source.txt").write_text("dirty implementation source\n")
        result = run("validate", str(self.repo))
        self.assertEqual(result.returncode, 1)
        self.assertIn("stale evidence revision", result.stdout)
        self.assertIn("stale evidence dirty state", result.stdout)

    def test_cherry_pick_revision_change_invalidates_evidence(self) -> None:
        subprocess.run(["git", "-C", str(self.repo), "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "uios@example.test"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "UIOS Test"], check=True)
        (self.repo / "README.md").write_text("first revision\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-m", "first"], check=True, capture_output=True)
        self.init("mechanical")
        (self.repo / "README.md").write_text("second revision\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-m", "second"], check=True, capture_output=True)
        result = run("validate", str(self.repo))
        self.assertEqual(result.returncode, 1)
        self.assertIn("stale evidence revision", result.stdout)

    def test_human_and_manifest_verdicts_cannot_override_machine_failure(self) -> None:
        self.init("mechanical")
        project_path = self.repo / ".ui-os" / "project.json"
        project = json.loads(project_path.read_text())
        project["status"]["verifier_status"] = "pass"
        project_path.write_text(json.dumps(project, indent=2) + "\n")
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["inputs"]["contract_sha256"] = sha(project_path)
        manifest["verdicts"] = {
            "machine": "fail",
            "independent_ai": "pass",
            "human": "pass",
            "release": "eligible",
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        result = run("report", str(self.repo), "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertFalse(report["machine_parity_passed"])
        self.assertFalse(report["human_accepted"])
        self.assertFalse(report["release_eligible"])
        self.assertFalse(report["verified"])

    def test_fabricated_active_hashes_are_rejected(self) -> None:
        self.init("mechanical")
        fidelity = self.repo / ".ui-os" / "fidelity"
        run_dir = fidelity / "runs" / "fake-v1"
        run_dir.mkdir(parents=True)
        for name in ("contract.json", "candidate.json", "evidence.json", "review.json"):
            (run_dir / name).write_text("{}\n")
        active = {
            "schema_version": "uios.fidelity-active/v0.5",
            "run_id": "fake-v1",
            "contract_sha256": "0" * 64,
            "candidate_sha256": "1" * 64,
            "evidence_sha256": "2" * 64,
            "review_sha256": "3" * 64,
            "human_receipt_sha256": None,
            "paths": {
                "run": "runs/fake-v1",
                "contract": "runs/fake-v1/contract.json",
                "candidate": "runs/fake-v1/candidate.json",
                "evidence": "runs/fake-v1/evidence.json",
                "review_receipt": "runs/fake-v1/review.json",
            },
        }
        (fidelity / "active.json").write_text(json.dumps(active, indent=2) + "\n")
        result = run("report", str(self.repo), "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertIn("fidelity active hash mismatch", " ".join(report["errors"]))
        self.assertFalse(report["implementation_bound"])
        self.assertFalse(report["verified"])

    def test_release_check_recomputes_and_blocks_without_active_fidelity(self) -> None:
        self.init("mechanical")
        result = run("release-check", str(self.repo), "--require-human", "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertFalse(report["release_eligible"])
        self.assertIn("computed fidelity readiness is not release eligible", report["errors"])
        self.assertIn("a bound, verified human acceptance receipt is required", report["errors"])

    def test_provisional_comparison_cannot_activate_or_release(self) -> None:
        fidelity_test_path = ROOT / "tests" / "test_fidelity.py"
        spec = importlib.util.spec_from_file_location("uios_fidelity_fixture", fidelity_test_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader if spec else None)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        fixture_class = module.FidelityCLITest
        fixture = fixture_class("test_exact_comparison_is_provisional_and_cannot_activate")
        previous_data_home = os.environ.get("UIOS_DATA_HOME")
        previous_test_mode = os.environ.get("UIOS_TEST_MODE")
        class_ready = False
        fixture_ready = False
        try:
            # Dynamically loading a unittest.TestCase does not run its class
            # lifecycle for us.  The fidelity fixture provisions its RSA trust
            # roots in setUpClass, so exercise that lifecycle explicitly.
            fixture_class.setUpClass()
            class_ready = True
            fixture.setUp()
            fixture_ready = True
            os.environ["UIOS_DATA_HOME"] = str(fixture.data)
            os.environ["UIOS_TEST_MODE"] = "1"

            # The fixture already contains a reviewed/frozen/active canonical
            # design package and fidelity contract.  It therefore authorizes
            # implementation, but is not a candidate until one is registered.
            authorized_only = run("report", str(fixture.repo), "--json")
            self.assertEqual(authorized_only.returncode, 0, authorized_only.stdout + authorized_only.stderr)
            preimplementation = json.loads(authorized_only.stdout)
            self.assertTrue(preimplementation["implementation_authorized"])
            self.assertFalse(preimplementation["implementation_bound"])
            self.assertFalse(preimplementation["candidate_ready"])

            candidate = fixture.bootstrap()
            verified = fixture.capture_and_verify(candidate, ok=False)
            self.assertTrue(verified["comparison_passed"])
            self.assertFalse(verified["release_authoritative"])
            self.assertFalse(verified["machine_parity_passed"])
            self.assertFalse(verified["valid"])
            self.assertIn("provisional", " ".join(verified["errors"]))
            review_path = fixture.review_receipt()
            blocked_activation = fixture.cli(
                "activate",
                str(fixture.repo),
                "--run",
                fixture.run_id,
                "--review-receipt",
                review_path,
                ok=False,
            )
            self.assertEqual(blocked_activation.returncode, 2)
            self.assertFalse((fixture.repo / ".ui-os" / "fidelity" / "active.json").exists())

            reported = run("report", str(fixture.repo), "--json")
            self.assertEqual(reported.returncode, 0, reported.stdout + reported.stderr)
            report = json.loads(reported.stdout)
            self.assertTrue(report["implementation_authorized"])
            for key in (
                "implementation_bound",
                "parity_evidence_complete",
                "comparison_passed",
                "release_authoritative",
                "machine_parity_passed",
                "fidelity_verified",
                "human_accepted",
                "release_eligible",
                "candidate_ready",
                "verified",
            ):
                self.assertFalse(report[key], key)
            released = run("release-check", str(fixture.repo), "--require-human", "--json")
            self.assertEqual(released.returncode, 1)
            release_report = json.loads(released.stdout)
            self.assertFalse(release_report["release_eligible"])
            self.assertIn(
                "a recomputed release-authoritative fidelity capture is required",
                release_report["errors"],
            )
        finally:
            if previous_data_home is None:
                os.environ.pop("UIOS_DATA_HOME", None)
            else:
                os.environ["UIOS_DATA_HOME"] = previous_data_home
            if previous_test_mode is None:
                os.environ.pop("UIOS_TEST_MODE", None)
            else:
                os.environ["UIOS_TEST_MODE"] = previous_test_mode
            if fixture_ready:
                fixture.tearDown()
            if class_ready:
                fixture_class.tearDownClass()

    def test_fabricated_old_active_cannot_promote_provisional_evidence(self) -> None:
        fidelity_test_path = ROOT / "tests" / "test_fidelity.py"
        spec = importlib.util.spec_from_file_location("uios_fidelity_old_active_fixture", fidelity_test_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader if spec else None)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        fixture_class = module.FidelityCLITest
        fixture = fixture_class("test_exact_comparison_is_provisional_and_cannot_activate")
        previous_data_home = os.environ.get("UIOS_DATA_HOME")
        previous_test_mode = os.environ.get("UIOS_TEST_MODE")
        class_ready = False
        fixture_ready = False
        try:
            fixture_class.setUpClass()
            class_ready = True
            fixture.setUp()
            fixture_ready = True
            os.environ["UIOS_DATA_HOME"] = str(fixture.data)
            os.environ["UIOS_TEST_MODE"] = "1"

            candidate = fixture.bootstrap()
            verified = fixture.capture_and_verify(candidate, ok=False)
            self.assertTrue(verified["comparison_passed"])
            self.assertFalse(verified["release_authoritative"])
            review_path = fixture.review_receipt()
            fixture.cli(
                "activate",
                str(fixture.repo),
                "--run",
                fixture.run_id,
                "--review-receipt",
                review_path,
                ok=False,
            )

            # Simulate a legacy activator that wrote a perfectly
            # content-addressed active record while trusting comparison_passed
            # as machine/release authority. UIOS must invoke the current core
            # verifier and reject that historical promotion.
            uios = fixture.repo / ".ui-os"
            fidelity_root = uios / "fidelity"
            run_root = fidelity_root / "runs" / fixture.run_id
            review_file = Path(review_path).resolve()
            active = {
                "schema_version": "uios.fidelity-active/v0.5",
                "run_id": fixture.run_id,
                "contract_sha256": sha(run_root / "contract.json"),
                "candidate_sha256": sha(run_root / "candidate.json"),
                "evidence_sha256": sha(run_root / "evidence.json"),
                "review_sha256": sha(review_file),
                "human_receipt_sha256": None,
                "paths": {
                    "run": f"runs/{fixture.run_id}",
                    "contract": f"runs/{fixture.run_id}/contract.json",
                    "candidate": f"runs/{fixture.run_id}/candidate.json",
                    "evidence": f"runs/{fixture.run_id}/evidence.json",
                    "review_receipt": review_file.relative_to(fidelity_root.resolve()).as_posix(),
                },
            }
            (fidelity_root / "active.json").write_text(json.dumps(active, indent=2) + "\n")
            manifest_path = uios / "evidence" / "manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["schema_version"] = "uios.evidence/v0.3"
            manifest["inputs"].update({
                "fidelity_contract_sha256": active["contract_sha256"],
                "implementation_candidate_sha256": active["candidate_sha256"],
                "fidelity_evidence_sha256": active["evidence_sha256"],
                "fidelity_review_sha256": active["review_sha256"],
            })
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

            reported = run("report", str(fixture.repo), "--json")
            self.assertEqual(reported.returncode, 1)
            report = json.loads(reported.stdout)
            self.assertTrue(report["comparison_passed"])
            self.assertFalse(report["release_authoritative"])
            for key in (
                "implementation_bound",
                "machine_parity_passed",
                "fidelity_verified",
                "human_accepted",
                "release_eligible",
                "candidate_ready",
                "verified",
            ):
                self.assertFalse(report[key], key)
            self.assertIn("release_authoritative", " ".join(report["errors"]))
            released = run("release-check", str(fixture.repo), "--require-human", "--json")
            self.assertEqual(released.returncode, 1)
            self.assertFalse(json.loads(released.stdout)["release_eligible"])
        finally:
            if previous_data_home is None:
                os.environ.pop("UIOS_DATA_HOME", None)
            else:
                os.environ["UIOS_DATA_HOME"] = previous_data_home
            if previous_test_mode is None:
                os.environ.pop("UIOS_TEST_MODE", None)
            else:
                os.environ["UIOS_TEST_MODE"] = previous_test_mode
            if fixture_ready:
                fixture.tearDown()
            if class_ready:
                fixture_class.tearDownClass()

    def test_legacy_v01_project_remains_structurally_valid(self) -> None:
        self.init()
        uios = self.repo / ".ui-os"
        project_path = uios / "project.json"
        project = json.loads(project_path.read_text())
        project["schema_version"] = "uios.project/v0.1"
        project.pop("design")
        project_path.write_text(json.dumps(project, indent=2) + "\n")
        manifest_path = uios / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["schema_version"] = "uios.evidence/v0.1"
        manifest["inputs"]["contract_sha256"] = sha(project_path)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

        validated = run("validate", str(self.repo), "--json")
        self.assertEqual(validated.returncode, 0, validated.stdout + validated.stderr)
        summary = json.loads(validated.stdout)
        self.assertEqual(summary["design_requirement"], "legacy_unspecified")
        self.assertTrue(summary["readiness"]["contract_ready"])
        self.assertFalse(summary["readiness"]["implementation_candidate"])
        self.assertIn("migrate", " ".join(summary["readiness_issues"]))

    def test_legacy_v02_pending_cell_remains_structurally_compatible_but_not_ready(self) -> None:
        self.init()
        self.allow_state()
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["schema_version"] = "uios.evidence/v0.2"
        manifest["cells"] = [{
            "id": "web.empty.legacy",
            "target": "web",
            "state": "empty",
            "artifacts": [],
            "machine_status": "pending",
        }]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        result = run("report", str(self.repo), "--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report["implementation_bound"])
        self.assertFalse(report["fidelity_verified"])
        self.assertFalse(report["release_eligible"])

    def test_self_consistent_fake_active_design_hashes_are_rejected(self) -> None:
        self.init()
        uios = self.repo / ".ui-os"
        project_path = uios / "project.json"
        project = json.loads(project_path.read_text())
        active = {
            "run_id": "direction-20260813",
            "direction_lock_sha256": "a" * 64,
            "style_fit_sha256": "b" * 64,
            "design_package_sha256": "c" * 64,
            "design_review_sha256": "d" * 64,
        }
        project["design"]["active"] = active
        project_path.write_text(json.dumps(project, indent=2) + "\n")
        manifest_path = uios / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["inputs"]["contract_sha256"] = sha(project_path)
        manifest["inputs"].update({key: active[key] for key in active if key.endswith("_sha256")})
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

        fake = run("validate", str(self.repo))
        self.assertEqual(fake.returncode, 1)
        self.assertIn("active design artifact missing", fake.stdout)

    def test_active_design_binding_must_match_evidence_hashes(self) -> None:
        self.init()
        uios = self.repo / ".ui-os"
        project_path = uios / "project.json"
        project = json.loads(project_path.read_text())
        active = {
            "run_id": "direction-20260813",
            "direction_lock_sha256": "a" * 64,
            "style_fit_sha256": "b" * 64,
            "design_package_sha256": "c" * 64,
            "design_review_sha256": "d" * 64,
        }
        project["design"]["active"] = active
        project_path.write_text(json.dumps(project, indent=2) + "\n")
        manifest_path = uios / "evidence" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["inputs"]["contract_sha256"] = sha(project_path)
        manifest["inputs"].update({key: active[key] for key in active if key.endswith("_sha256")})
        manifest["inputs"]["style_fit_sha256"] = "e" * 64
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        stale = run("validate", str(self.repo))
        self.assertEqual(stale.returncode, 1)
        self.assertIn("stale evidence input style_fit_sha256", stale.stdout)

    def test_symlinked_evidence_manifest_is_rejected(self) -> None:
        self.init("mechanical")
        manifest_path = self.repo / ".ui-os" / "evidence" / "manifest.json"
        external = Path(self.temp.name) / "external-manifest.json"
        external.write_bytes(manifest_path.read_bytes())
        manifest_path.unlink()
        os.symlink(external, manifest_path)
        result = run("validate", str(self.repo))
        self.assertEqual(result.returncode, 2)
        self.assertIn("symlink is not allowed", result.stderr)

    def test_symlinked_uios_tree_is_rejected(self) -> None:
        self.init("mechanical")
        original = self.repo / ".ui-os"
        external = Path(self.temp.name) / "external-ui-os"
        original.rename(external)
        os.symlink(external, original)
        result = run("report", str(self.repo), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("symlink is not allowed", result.stderr)


if __name__ == "__main__":
    unittest.main()
