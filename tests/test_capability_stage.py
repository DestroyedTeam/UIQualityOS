from __future__ import annotations

import copy
import json
import runpy
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_design_delivery as fixtures
import test_fidelity as fidelity_fixtures


DESIGN = fixtures.DELIVERY
FIT = DESIGN["validate_style_fit"]
STAGE = DESIGN["validate_capability_stage"]
REVIEW = DESIGN["validate_review"]
FIDELITY = runpy.run_path(str(fixtures.ROOT / "scripts/fidelity.py"))


def obligation(ref: dict, *, target: str = "android", kind: str = "framework_capability") -> dict:
    return {
        "id": "native-screen-reader" if kind != "reference_fallback" else "native-fonts",
        "target": target,
        "gate": "accessibility" if kind != "reference_fallback" else "platform_native",
        "kind": kind,
        "status": "unsupported" if kind != "reference_fallback" else "unverified",
        "stack": "Fixture framework 1.0 / fixture runtime 1.0",
        "source_url": "https://example.org/official-fixture-capability",
        "observed_at": "2026-01-01T00:00:00Z",
        "description": "The target native capability is absent or not yet measured in this fixture.",
        "owner": "implementation-agent:fixture",
        "remediation": "Implement a target bridge or obtain the exact target font and rerender the approved design.",
        "verification": "Independently capture the actual target, review the new design and verify every required lane.",
        "evidence_refs": [ref],
    }


class CapabilityStageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = fixtures.DesignDeliveryTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.repo = self.fixture.repo.resolve()
        self.run = self.fixture.init("standard").resolve()
        self.context, self.catalog, self.fit, self.taxonomy, self.package = [
            json.loads((self.run / name).read_text())
            for name in ("context.json", "catalog.json", "style-fit.json", "taxonomy.json", "package.json")
        ]
        self.ref = DESIGN["cas_ref"](
            self.repo, self.run, self.run / "context.json", source_tool="test-fixture",
            media_type="application/json",
        )
        self.fit["schema_version"] = "uios.style-fit/v0.5"
        for gate in self.fit["hard_gates"]:
            gate["status"] = {"accessibility": "fail", "platform_native": "unknown"}.get(gate["id"], "pass")
            gate["evidence"] = ["fixture-observation"]
            gate["rationale"] = "Original observed gate verdict, not rewritten by staged authorization."
        targets = self.context["targets"]
        self.stage = {
            "schema_version": "uios.capability-stage/v0.1",
            "scope": "implementation_only",
            "project_targets": targets,
            "implementation_targets": targets,
            "design_assessments": [{
                "gate": gate, "status": "pass", "targets": targets,
                "rationale": "Design-side semantics, focus, contrast and mapping are evidenced, not native runtime parity.",
                "evidence_refs": [self.ref],
            } for gate in ("accessibility", "platform_native")],
            "runtime_obligations": [obligation(self.ref), obligation(self.ref, kind="reference_fallback")],
            "release_policy": "blocked_until_new_reviewed_design",
        }
        self.fit["capability_stage"] = self.stage

    def errors(self) -> list[str]:
        return STAGE(self.fit, self.context, repo=self.repo, run=self.run)

    def selected_fit(self) -> None:
        candidate = {
            "id": "b", "display_name": "Approved direction B",
            "base_style_pack_id": self.taxonomy["style_packs"][0]["id"],
            "modifier_ids": [],
            "experience_template_id": self.taxonomy["experience_templates"][0]["id"],
            "catalog_entry_ids": [], "why_fit": "Fixture task fit", "why_not": "Not a runtime approval",
            "unknowns": [], "current_source_ids": ["current-source"],
            "historical_experience_ids": [], "rationale": "Fixture design rationale",
            "tradeoffs": ["Unresolved native capability is not a design pass"], "confidence": 0.8,
            "target_mappings": {t: {
                "platform_profile": t, "adaptations": [], "protected_intent": ["approved direction"],
            } for t in self.context["targets"]},
        }
        self.catalog["freshness"]["source_receipts"] = [{"id": "current-source"}]
        self.fit["candidates"] = [candidate]
        self.fit["selection"] = {
            "status": "selected", "selected_candidate_id": "b", "selected_by": "human-user:owner",
            "selected_at": "2026-01-01T00:00:00Z", "approval_note": "The owner selects the exact direction B for implementation.",
        }
        self.fit["bindings"]["catalog_sha256"] = DESIGN["sha_json"](self.catalog)

    def test_design_sufficiency_does_not_change_original_runtime_verdicts(self) -> None:
        original = copy.deepcopy(self.fit["hard_gates"])
        self.assertEqual(self.errors(), [])
        self.selected_fit()
        self.assertEqual(FIT(self.fit, self.context, self.catalog, self.taxonomy, repo=self.repo, run=self.run), [])
        self.assertEqual(self.fit["hard_gates"], original)
        summary = DESIGN["capability_summary"](self.fit)
        self.assertEqual(summary["scope"], "implementation_only")
        self.assertEqual(len(summary["release_blockers"]), 2)

    def test_legacy_selected_draft_can_author_but_not_pass_quality_gates(self) -> None:
        self.selected_fit()
        self.fit.pop("capability_stage")
        self.fit["schema_version"] = "uios.style-fit/v0.4"
        self.assertEqual(FIT(self.fit, self.context, self.catalog, self.taxonomy, quality_gates=False), [])
        errors = FIT(self.fit, self.context, self.catalog, self.taxonomy)
        self.assertTrue(any("hard gate accessibility is not resolved" in e for e in errors))
        self.assertTrue(any("cannot be selected" in e for e in errors))

    def test_forged_pass_or_unsupported_to_unknown_is_rejected(self) -> None:
        for status in ("pass", "unknown", "not_applicable"):
            with self.subTest(status=status):
                next(g for g in self.fit["hard_gates"] if g["id"] == "accessibility")["status"] = status
                self.assertTrue(self.errors())

    def test_licensing_and_safety_are_not_stageable(self) -> None:
        for gate in ("licensing", "safety_trust"):
            with self.subTest(gate=gate):
                self.fit["hard_gates"].append({"id": gate, "status": "unknown"})
                self.assertTrue(any("licensing/safety" in e for e in self.errors()))
                self.fit["hard_gates"].pop()

    def test_cannot_drop_targets_or_mark_fallback_verified(self) -> None:
        original = copy.deepcopy(self.stage)
        mutations = [
            lambda: self.stage.update(implementation_targets=["macos"]),
            lambda: self.stage.update(project_targets=["macos"]),
            lambda: self.stage["runtime_obligations"][1].update(status="supported"),
            lambda: self.stage["runtime_obligations"][1].update(target="windows"),
            lambda: self.stage.update(scope="release"),
            lambda: self.stage.update(runtime_obligations=[]),
            lambda: self.stage["design_assessments"][0].update(status="unknown"),
            lambda: self.stage["design_assessments"][0].update(targets=["macos"]),
        ]
        for mutation in mutations:
            self.stage.clear()
            self.stage.update(copy.deepcopy(original))
            mutation()
            self.assertTrue(self.errors())

    def test_evidence_must_be_real_unchanged_run_bound_bytes(self) -> None:
        self.assertTrue(STAGE(self.fit, self.context, repo=None, run=None))
        (self.run / self.ref["path"]).write_text("tampered")
        self.assertTrue(any("mismatch" in e for e in self.errors()))

    def test_missing_evidence_or_timestamp_rejected(self) -> None:
        self.stage["runtime_obligations"][0]["evidence_refs"] = []
        self.stage["runtime_obligations"][0]["observed_at"] = "2026-01-01T00:00:00"
        errors = self.errors()
        self.assertTrue(any("content-addressed evidence" in e for e in errors))
        self.assertTrue(any("timezone-qualified" in e for e in errors))

    def test_legacy_review_cannot_be_reused_for_implementation_only_design(self) -> None:
        self.selected_fit()
        receipt = {
            "schema_version": "uios.design-review/v0.4", "run_id": self.context["run_id"],
            "mode": self.context["mode"], "reviewer": {"id": "independent-agent:reviewer", "kind": "independent_ai"},
            "verdict": "pass", "issued_at": "2026-01-02T00:00:00Z",
            "bindings": {key: DESIGN["sha_json"](doc) for key, doc in (
                ("context_sha256", self.context), ("catalog_sha256", self.catalog),
                ("style_fit_sha256", self.fit), ("design_package_sha256", self.package), ("taxonomy_sha256", self.taxonomy),
            )}, "selected_candidate_id": "b", "findings": [],
        }
        def review_errors():
            return REVIEW(self.repo, self.run, receipt, self.context, self.catalog, self.fit, self.package, self.taxonomy)
        self.assertTrue(review_errors())
        receipt.update(schema_version="uios.design-review/v0.5", scope="implementation_only", capability_stage_sha256=DESIGN["sha_json"](self.stage))
        self.assertEqual(review_errors(), [])
        receipt["scope"] = "design_handoff"
        self.assertTrue(review_errors())
        receipt["scope"] = "implementation_only"
        receipt["capability_stage_sha256"] = "0" * 64
        self.assertTrue(review_errors())

    def test_review_cli_requires_explicit_stage_hash_acknowledgement(self) -> None:
        self.selected_fit()
        self.package["status"] = "candidate"
        docs = (self.run, {}, self.taxonomy, self.context, self.catalog, self.fit, self.package)
        command = DESIGN["cmd_review_receipt"]
        args = SimpleNamespace(repo=str(self.repo), run="run-1", reviewer_kind="independent_ai",
                               reviewer="independent-agent:reviewer", verdict="pass", finding=[],
                               scope="design_handoff", capability_stage_sha256=None)
        with patch.dict(command.__globals__, {"validate_run": lambda *_a, **_k: ([], {}, docs)}):
            with self.assertRaisesRegex(DESIGN["DeliveryError"], "scope"):
                command(args)
            args.scope = "implementation_only"
            with self.assertRaisesRegex(DESIGN["DeliveryError"], "stage-sha256"):
                command(args)
            args.capability_stage_sha256 = DESIGN["sha_json"](self.stage)
            self.assertEqual(command(args), 0)

    def test_clone_draft_preserves_original_unknown_observations(self) -> None:
        before = DESIGN["tree_sha256"](self.run)
        result = fixtures.run("clone-draft", str(self.repo), "--from-run", "run-1", "--new-run", "new-draft")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(DESIGN["tree_sha256"](self.run), before)
        cloned = json.loads((self.run.parent / "new-draft/style-fit.json").read_text())
        original = json.loads((self.run / "style-fit.json").read_text())
        self.assertEqual(cloned["hard_gates"], original["hard_gates"])
        self.assertFalse(json.loads(result.stdout)["implementation_authorized"])

    def test_clone_preserves_authoring_links_without_dereferencing_evidence(self) -> None:
        external = self.repo / "external-tool"
        external.write_text("external dependency; not a design artifact")
        link = self.run / "authoring/deps/tool"
        link.parent.mkdir(parents=True)
        link.symlink_to(external)
        before = DESIGN["tree_sha256"](self.run, allow_authoring_links=True)
        result = fixtures.run("clone-draft", str(self.repo), "--from-run", "run-1", "--new-run", "linked-draft")
        self.assertEqual(result.returncode, 0, result.stderr)
        cloned_link = self.run.parent / "linked-draft/authoring/deps/tool"
        self.assertTrue(cloned_link.is_symlink())
        self.assertEqual(cloned_link.readlink(), link.readlink())
        self.assertEqual(DESIGN["tree_sha256"](self.run, allow_authoring_links=True), before)
        with self.assertRaises(DESIGN["DeliveryError"]):
            DESIGN["tree_sha256"](self.run)
        (self.run / "objects/invalid-link").symlink_to(external)
        rejected = fixtures.run("clone-draft", str(self.repo), "--from-run", "run-1", "--new-run", "unsafe-draft")
        self.assertNotEqual(rejected.returncode, 0)
        self.assertFalse((self.run.parent / "unsafe-draft").exists())

    def test_all_pass_observations_cannot_launder_native_or_font_gaps(self) -> None:
        lanes = DESIGN["FIDELITY_LANES"]
        cells = [{"id": t, "target": t, "pass": True, "lanes": {
            lane: {"pass": True, "status": "pass", "details": {}} for lane in lanes
        }} for t in ("macos", "android")]
        errors = FIDELITY["apply_capability_blocks"](cells, self.stage["runtime_obligations"])
        self.assertEqual(len(errors), 2)
        self.assertTrue(cells[0]["pass"])
        self.assertFalse(cells[1]["pass"])
        self.assertEqual(cells[1]["lanes"]["accessibility"]["status"], "unsupported")
        for lane in ("visual", "geometry", "tokens", "assets"):
            self.assertEqual(cells[1]["lanes"][lane]["status"], "unverified")

    def test_staged_plan_projection_preserves_cells_lanes_and_evidence_roots(self) -> None:
        # Projection unit test only. Design authorization is exercised separately;
        # injecting the stage here does not create a reviewed runtime/design pass.
        fixture = fidelity_fixtures.FidelityCLITest()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        stage = copy.deepcopy(self.stage)
        stage["project_targets"] = stage["implementation_targets"] = ["macos"]
        raw_ref = fixture._design_cas(b"test-only capability source evidence\n")
        ref = {**raw_ref, "source_tool": "test-fixture", "media_type": "text/plain"}
        for item in stage["design_assessments"]:
            item["targets"] = ["macos"]
            item["evidence_refs"] = [ref]
        for item in stage["runtime_obligations"]:
            item["target"] = "macos"
            item["evidence_refs"] = [ref]
        build = FIDELITY["build_implementation_plan"]
        with patch.dict(build.__globals__, {"design_capability_stage": lambda *_a: stage}):
            plan, _raw = build(fixture.repo.resolve(), "staged-plan")
        self.assertEqual(plan["schema_version"], "uios.implementation-plan/v0.7")
        self.assertEqual(plan["capability_stage"], stage)
        self.assertEqual(len(plan["work_orders"]), len(fixture.contract["cells"]))
        order = plan["work_orders"][0]
        self.assertEqual(set(order["required_lanes"]), DESIGN["FIDELITY_LANES"])
        self.assertEqual(order["assertions"], fixture.contract["cells"][0]["assertions"])
        self.assertEqual(order["reference_status"], "provisional")
        self.assertEqual(order["capability_obligation_ids"], ["native-screen-reader", "native-fonts"])
        self.assertIn(ref["sha256"], [item["sha256"] for item in plan["protected_files"]])
        self.assertFalse(plan["release_eligible"])
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            return
        schema = json.loads((fixtures.ROOT / "schemas/implementation-plan.schema.json").read_text())
        Draft202012Validator(schema).validate(plan)

    def test_release_trust_rejects_staged_scope_even_without_cell_loopholes(self) -> None:
        command = FIDELITY["enforce_release_trust"]
        stage = self.stage
        with patch.dict(command.__globals__, {
            "load_active_design": lambda *_a: ({}, self.run, {}, {}),
            "design_capability_stage": lambda *_a: stage,
            "identity_enrollment": lambda *_a: ({"trust_level": "root_attested"}, None),
        }):
            candidate = {"implementer": "implementation-agent:one", "implementer_principal": {
                "trust_level": "root_attested", "key_id": "key-one",
            }}
            review = {"reviewer": "independent-agent:two", "attestation": {"key_id": "key-two"}}
            with self.assertRaisesRegex(FIDELITY["FidelityError"], "implementation-only capability stage"):
                command(self.repo, self.run, {"release_policy": {"attestation_trust_root_sha256": "0" * 64}},
                        candidate, {"expected_cell_ids": []}, review, None)

    def test_project_release_has_an_independent_negative_capability_gate(self) -> None:
        policy = runpy.run_path(str(fixtures.ROOT / "scripts/ui_os.py"))["capability_stage_allows_release"]
        self.assertFalse(policy({"implementation_scope": "implementation_only", "capability_release_blockers": []}))
        self.assertFalse(policy({"implementation_scope": "design_handoff", "capability_release_blockers": ["unresolved"]}))
        self.assertTrue(policy({"implementation_scope": "design_handoff", "capability_release_blockers": []}))


if __name__ == "__main__":
    unittest.main()
