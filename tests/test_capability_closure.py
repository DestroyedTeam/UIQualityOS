from __future__ import annotations
import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import test_capability_stage as stage_fixtures

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(
        "closure_test_" + name, ROOT / "scripts" / f"{name}.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


C = load("capability_closure")
D = load("design_delivery")
F = load("fidelity")


class ClosureGuardTests(unittest.TestCase):
    """Small isolated contract fixtures; they are not production frozen receipts."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name).resolve()
        self.parent = self.repo / "parent"
        self.parent.mkdir()
        self.run = self.repo / "successor"
        self.run.mkdir()
        self.stage = {
            "runtime_obligations": [
                {"id": "native-at", "target": "windows", "gate": "accessibility"}
            ]
        }
        self.context = {"targets": ["windows", "macos"], "mode": "standard"}
        self.fit = {
            "schema_version": "uios.style-fit/v0.4",
            "hard_gates": [{"id": "accessibility", "status": "pass"}],
            "selection": {"selected_by": "human-user:owner"},
        }
        self.contract = {
            "cells": [
                {
                    "target": "windows",
                    "surface": "main",
                    "state": "ready",
                    "environment_id": "win",
                    "required_lanes": sorted(F.KNOWN_LANES),
                    "comparison_policy_id": "exact",
                }
            ],
            "comparison_policies": [{"id": "exact", "pixel_delta": 0}],
            "release_policy": {"attestation_trust_root_sha256": "a" * 64},
        }
        # Use the canonical CAS format, not a filename-only assertion.
        raw = b"fixture native AT evidence\n"
        sha = F.sha_bytes(raw)
        p = self.run / f"objects/{sha[:2]}/{sha}"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
        self.proof = {
            "id": "native-at-proof",
            "kind": "accessibility_spec",
            "path": p.relative_to(self.run).as_posix(),
            "sha256": sha,
            "size_bytes": len(raw),
            "targets": ["windows"],
        }
        self.revision = {
            "schema_version": "uios.capability-closure/v0.9",
            "parent_run_id": "parent",
            "initiator": "implementation-agent:builder",
            "parent_lock_sha256": "b" * 64,
            "parent_package_sha256": "c" * 64,
            "parent_stage_sha256": F.sha_json(self.stage),
            "resolutions": [
                {
                    "obligation_id": "native-at",
                    "target": "windows",
                    "evidence_artifact_ids": ["native-at-proof"],
                    "verification_note": "An isolated reviewer inspected the actual target accessibility evidence.",
                }
            ],
            "resolution_receipt_ref": None,
        }
        self.package = {
            "schema_version": "uios.design-package/v0.9",
            "capability_closure": self.revision,
            "artifacts": [self.proof],
        }
        self.parent_mock = patch.object(
            C,
            "parent_docs",
            return_value=(
                self.parent,
                self.context,
                {"capability_stage": self.stage},
                {},
            ),
        )
        self.parent_mock.start()
        self.addCleanup(self.parent_mock.stop)

        def contracts(d, repo, run, p):
            return (copy.deepcopy(self.contract), "d" * 64)

        self.contract_mock = patch.object(C, "contract", side_effect=contracts)
        self.contract_mock.start()
        self.addCleanup(self.contract_mock.stop)

    def expected(self):
        return C.expected_receipt(
            D, self.repo, self.run, self.context, self.fit, self.package
        )

    def test_complete_resolution_request_is_unsigned_not_a_release(self):
        expected, _ = self.expected()
        self.assertEqual(expected["resolutions"], self.revision["resolutions"])
        self.assertNotIn("attestation", expected)
        self.assertIn(
            "receipt is missing",
            " ".join(
                C.validate(D, self.repo, self.run, self.context, self.fit, self.package)
            ),
        )

    def test_no_empty_or_dropped_or_wrong_target_obligations(self):
        for resolutions in [
            [],
            [dict(self.revision["resolutions"][0], obligation_id="unrelated")],
            [dict(self.revision["resolutions"][0], target="macos")],
        ]:
            with (
                self.subTest(resolutions=resolutions),
                patch.dict(self.revision, {"resolutions": resolutions}),
                self.assertRaises(ValueError),
            ):
                self.expected()

    def test_no_not_applicable_or_staged_auto_promotion(self):
        for fit in [
            dict(self.fit, capability_stage=self.stage),
            dict(
                self.fit,
                hard_gates=[{"id": "accessibility", "status": "not_applicable"}],
            ),
        ]:
            with self.subTest(fit=fit), self.assertRaises(ValueError):
                C.expected_receipt(
                    D, self.repo, self.run, self.context, fit, self.package
                )

    def test_zero_tolerance_and_lanes_and_cells_cannot_be_weakened(self):
        for mutation in ["tolerance", "lane", "cell", "policy-switch"]:
            new = copy.deepcopy(self.contract)
            if mutation == "tolerance":
                new["comparison_policies"][0]["pixel_delta"] = 1
            if mutation == "lane":
                new["cells"][0]["required_lanes"].remove("visual")
            if mutation == "cell":
                new["cells"] = []
            if mutation == "policy-switch":
                new["cells"][0]["comparison_policy_id"] = "looser-existing-policy"
            with (
                self.subTest(mutation=mutation),
                patch.object(
                    C,
                    "contract",
                    side_effect=lambda d, repo, run, p: (
                        new if run == self.run else self.contract,
                        "d" * 64,
                    ),
                ),
                self.assertRaises(ValueError),
            ):
                self.expected()

    def test_stale_artifact_or_unscoped_evidence_is_rejected(self):
        self.proof["targets"] = []
        with self.assertRaisesRegex(ValueError, "target-scoped"):
            self.expected()
        self.proof["targets"] = ["windows"]
        (self.run / self.proof["path"]).write_text("changed")
        with self.assertRaises(Exception):
            self.expected()

    def test_self_approval_and_stale_receipt_fail_before_any_trust_service(self):
        expected, _ = self.expected()
        for identity in [
            "implementation-agent:builder",
            "independent-agent:builder",
            "human-designer:owner",
        ]:
            receipt = {
                **expected,
                "reviewer": identity,
                "issued_at": F.now_iso(),
                "findings": [
                    "Detailed independent verification must be performed, not generated."
                ],
                "attestation": {},
            }
            raw = F.canonical_bytes(receipt)
            sha = F.sha_bytes(raw)
            path = self.run / f"objects/{sha[:2]}/{sha}"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            self.revision["resolution_receipt_ref"] = {
                "path": path.relative_to(self.run).as_posix(),
                "sha256": sha,
                "size_bytes": len(raw),
                "media_type": "application/json",
            }
            with self.subTest(identity=identity):
                self.assertIn(
                    "independent",
                    " ".join(
                        C.validate(
                            D, self.repo, self.run, self.context, self.fit, self.package
                        )
                    ),
                )

    def test_public_key_signature_check_cannot_be_bypassed_by_pass_field(self):
        expected, _ = self.expected()
        receipt = {
            **expected,
            "reviewer": "independent-agent:other",
            "issued_at": F.now_iso(),
            "findings": ["Actual verifier report would be required on matching roots."],
            "attestation": {},
            "pass": True,
        }
        raw = F.canonical_bytes(receipt)
        sha = F.sha_bytes(raw)
        path = self.run / f"objects/{sha[:2]}/{sha}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        self.revision["resolution_receipt_ref"] = {
            "path": path.relative_to(self.run).as_posix(),
            "sha256": sha,
            "size_bytes": len(raw),
            "media_type": "application/json",
        }
        self.assertIn(
            "stale",
            " ".join(
                C.validate(D, self.repo, self.run, self.context, self.fit, self.package)
            ),
        )

    def test_real_rsa_enrollment_and_closure_signature_then_tamper(self):
        import test_fidelity as fx

        data = self.repo / "isolated-authority"
        keys = {}
        for name in ["root", "reviewer"]:
            path = self.repo / (name + ".pem")
            fx.openssl(
                "genpkey",
                "-algorithm",
                "RSA",
                "-pkeyopt",
                "rsa_keygen_bits:2048",
                "-out",
                str(path),
            )
            keys[name] = (path, fx.rsa_info(path))
        root = {
            "schema_version": "uios.trust-root/v0.5",
            "algorithm": "rsa-pkcs1v15-sha256",
            **keys["root"][1],
        }
        root_path = data / "attestation/trust-root.json"
        root_path.parent.mkdir(parents=True)
        root_path.write_bytes(F.canonical_bytes(root))
        self.contract["release_policy"]["attestation_trust_root_sha256"] = F.sha_file(
            root_path
        )
        identity = "independent-agent:separate-reviewer"
        enrollment = {
            "schema_version": "uios.identity-enrollment/v0.5",
            "identity": identity,
            "role": "reviewer",
            "trust_level": "root_attested",
            "verification": {"scheme": "rsa-pkcs1v15-sha256", **keys["reviewer"][1]},
        }
        enrolled = fx.rsa_attest(
            enrollment,
            "identity-enrollment",
            keys["root"][0],
            keys["root"][1]["key_id"],
        )
        enrolled["trust_attestation"] = enrolled.pop("attestation")
        path = data / "attestation/reviewers/separate-reviewer/enrollment.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(F.canonical_bytes(enrolled))
        expected, _ = self.expected()
        payload = {
            **expected,
            "reviewer": identity,
            "issued_at": F.now_iso(),
            "findings": [
                "Fixture reviewer inspected exact target obligation artifacts, not production UI."
            ],
        }
        receipt = fx.rsa_attest(
            payload,
            "capability-resolution",
            keys["reviewer"][0],
            keys["reviewer"][1]["key_id"],
        )

        def attach_bytes(value):
            raw = F.canonical_bytes(value)
            digest = F.sha_bytes(raw)
            rel = f"objects/{digest[:2]}/{digest}"
            p = self.run / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(raw)
            self.revision["resolution_receipt_ref"] = {
                "path": rel,
                "sha256": digest,
                "size_bytes": len(raw),
                "media_type": "application/json",
            }

        with patch.dict(
            os.environ, {"UIOS_TEST_MODE": "1", "UIOS_DATA_HOME": str(data)}
        ):
            attach_bytes(receipt)
            self.assertEqual(
                C.validate(
                    D, self.repo, self.run, self.context, self.fit, self.package
                ),
                [],
            )
            receipt["findings"] = [
                "Changed findings with a newly computed CAS hash must not preserve approval."
            ]
            attach_bytes(receipt)
            self.assertIn(
                "signature is invalid",
                " ".join(
                    C.validate(
                        D, self.repo, self.run, self.context, self.fit, self.package
                    )
                ),
            )
            self.contract["release_policy"]["attestation_trust_root_sha256"] = "e" * 64
            self.assertTrue(
                C.validate(D, self.repo, self.run, self.context, self.fit, self.package)
            )


class ClosureCopyTests(unittest.TestCase):
    def test_begin_preserves_original_and_keeps_stage_pending(self):
        fixture = stage_fixtures.CapabilityStageTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        repo = fixture.repo
        run = fixture.run
        for doc, name in [
            (fixture.fit, "style-fit.json"),
            (fixture.package, "package.json"),
        ]:
            (run / name).write_text(json.dumps(doc))
        (run / "direction-lock.json").write_text(
            '{"test_only":"parent already validated by isolated test seam"}'
        )
        docs = (
            run,
            {},
            fixture.taxonomy,
            fixture.context,
            fixture.catalog,
            fixture.fit,
            fixture.package,
        )
        before = D.tree_sha256(run, allow_authoring_links=True)
        # Parent-validation trust seam only; the actual clone, binding sync and
        # byte preservation are exercised. This does not establish design QA.
        native = C.module
        d = C.module("design_delivery")
        with (
            patch.object(d, "validate_run", return_value=([], {"frozen": True}, docs)),
            patch.object(
                C,
                "module",
                side_effect=lambda name: (
                    d if name == "design_delivery" else native(name)
                ),
            ),
        ):
            value = C.begin(
                SimpleNamespace(
                    repo=str(repo),
                    from_run=run.name,
                    new_run="closure-copy",
                    initiator="implementation-agent:builder",
                )
            )
            self.assertFalse(value["implementation_authorized"])
            self.assertEqual(D.tree_sha256(run, allow_authoring_links=True), before)
            child = Path(value["new_run"])
            fit = json.loads((child / "style-fit.json").read_text())
            package = json.loads((child / "package.json").read_text())
            self.assertEqual(fit["capability_stage"], fixture.stage)
            self.assertEqual(fit["selection"]["status"], "pending")
            self.assertFalse((child / "direction-lock.json").exists())
            self.assertEqual(package["capability_closure"]["resolutions"], [])
            with self.assertRaisesRegex(ValueError, "already exists"):
                C.begin(
                    SimpleNamespace(
                        repo=str(repo),
                        from_run=run.name,
                        new_run="closure-copy",
                        initiator="implementation-agent:builder",
                    )
                )


if __name__ == "__main__":
    unittest.main()
