import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_design_delivery as fx
from test_capability_stage import obligation

D = fx.DELIVERY


class StagedExtensionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fx.DesignDeliveryTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.repo = self.fixture.repo.resolve()
        self.run, self.context, self.fit, self.docs, self.candidate = self.fixture.extension_fixture()
        self.run = self.run.resolve()
        docs = list(self.docs)
        docs[0] = docs[0].resolve()
        self.docs = tuple(docs)
        self.parent, _, _, self.pc, _, self.pf, _ = self.docs
        targets = self.pc["targets"]
        ref = D["cas_ref"](self.repo, self.parent, self.parent / "direction-lock.json", source_tool="fixture", media_type="application/json")
        self.pf["schema_version"] = "uios.style-fit/v0.5"
        self.pf["hard_gates"] = [{"id": g, "status": "fail" if g == "accessibility" else "pass",
                                  "evidence": ["original-observation"], "rationale": "Original observed facts remain unchanged."}
                                 for g in D["HARD_GATE_IDS"]]
        self.pf["capability_stage"] = {
            "schema_version": "uios.capability-stage/v0.1", "scope": "implementation_only",
            "project_targets": targets, "implementation_targets": targets,
            "design_assessments": [{"gate": "accessibility", "status": "pass", "targets": targets,
                                    "rationale": "Design-only sufficiency is not a native screen-reader pass.", "evidence_refs": [ref]}],
            "runtime_obligations": [obligation(ref)], "release_policy": "blocked_until_new_reviewed_design"}
        self.fit.update(schema_version="uios.style-fit/v0.5", capability_stage=copy.deepcopy(self.pf["capability_stage"]), hard_gates=copy.deepcopy(self.pf["hard_gates"]))
        self.context["delivery_scope"]["delivery_targets"] = targets
        self.context["delivery_scope"]["deferred_targets"] = []
        self.context["delivery_scope"]["release_claim"] = "product_wide"
        self.context["delivery_scope"]["affected_matrix"] += [{"target": "android", "surface": "devices", "states": ["ready"]}]
        parent_ref = self.context["direction_extension"]["parent"]
        parent_ref["style_fit_sha256"] = D["sha_json"](self.pf)
        # Copy inherited immutable evidence as the migration command must do.
        D["cas_copy"](self.repo, self.run, self.parent / ref["path"])
        source_fit = json.loads((self.run / "style-fit.json").read_text())
        source_fit["hard_gates"] = [dict(g, status="pass") for g in self.pf["hard_gates"]]
        (self.run / "style-fit.json").write_text(json.dumps(source_fit))

    def test_staged_parent_may_reuse_direction_but_not_close_or_edit_debt(self):
        check = D["staged_inheritance_errors"]
        self.assertEqual(check(self.pc, self.pf, self.context, self.fit), [])
        for change in [
            lambda f: f.pop("capability_stage"),
            lambda f: f.update(schema_version="uios.style-fit/v0.4"),
            lambda f: f["capability_stage"].update(runtime_obligations=[]),
            lambda f: f["capability_stage"]["runtime_obligations"][0].update(status="unverified"),
            lambda f: f["capability_stage"]["runtime_obligations"][0].update(evidence_refs=[]),
            lambda f: f["capability_stage"].update(release_policy="pass"),
            lambda f: next(g for g in f["hard_gates"] if g["id"] == "accessibility").update(status="pass"),
        ]:
            fit = copy.deepcopy(self.fit)
            change(fit)
            with self.subTest(fit=fit):
                self.assertTrue(check(self.pc, self.pf, self.context, fit))
        context = copy.deepcopy(self.context)
        context["delivery_scope"]["delivery_targets"] = ["macos"]
        context["delivery_scope"]["deferred_targets"] = [{"target": "android", "reason": "New deferral cannot hide inherited runtime debt."}]
        self.assertTrue(check(self.pc, self.pf, context, self.fit))

    def test_deferred_scope_preserved_exactly_for_already_scoped_parent(self):
        parent = copy.deepcopy(self.context)
        parent["delivery_scope"]["delivery_targets"] = ["macos"]
        parent["delivery_scope"]["deferred_targets"] = [{"target": "android", "reason": "Explicit prior deferral remains unverified."}]
        child = copy.deepcopy(parent)
        self.assertEqual(D["staged_inheritance_errors"](parent, self.pf, child, self.fit), [])
        child["delivery_scope"]["deferred_targets"][0]["reason"] = "silently changed"
        self.assertTrue(D["staged_inheritance_errors"](parent, self.pf, child, self.fit))

    def test_direction_validator_and_selection_agree_with_staged_migration(self):
        original = D["validate_run"]
        def parent_only(repo, run, **kw):
            return ([], {"frozen": True, "implementation_scope": "implementation_only"}, self.docs) if run == "parent-run" else original(repo, run, **kw)
        before_parent = D["tree_sha256"](self.parent)
        before_source = D["tree_sha256"](self.run)
        scope = copy.deepcopy(self.context["delivery_scope"])
        scope.pop("kind")
        scope.update(schema_version="uios.extension-scope/v0.1", delta_id="native-colors", summary="Use system color pairs in the approved layout for contrast themes.",
                     rationale="Keep the approved direction while fixing native contrast accessibility.", classifications=["state_extension"], visual_language_change=False, layout_archetype_change=False)
        scope_path = Path(self.fixture.temp.name) / "scope.json"
        scope_path.write_text(json.dumps(scope))
        approval = self.context["direction_extension"]["approval"]
        note_path = self.run / approval["evidence_ref"]["path"]
        with patch.dict(D["validate_direction_extension"].__globals__, {"validate_run": parent_only}):
            errors, summary = D["validate_direction_extension"](self.repo, self.run, self.context, self.fit)
            self.assertEqual(errors, [])
            self.assertTrue(summary["extension_valid"])
            result = D["cmd_migrate_extension"](SimpleNamespace(repo=str(self.repo), from_run="draft-run", new_run="staged-child", parent_run="parent-run", scope_file=str(scope_path), approval_evidence=str(note_path), selected_by=approval["selected_by"], approved_at=approval["approved_at"], approval_note=approval["approval_note"]))
            self.assertEqual(result, 0)
            child = self.run.parent / "staged-child"
            fit = json.loads((child / "style-fit.json").read_text())
            self.assertEqual(fit["capability_stage"], self.pf["capability_stage"])
            self.assertEqual(D["validate_capability_stage"](fit, json.loads((child / "context.json").read_text()), repo=self.repo, run=child), [])
            fit["candidates"] = [self.candidate]
            (child / "style-fit.json").write_text(json.dumps(fit))
            self.assertEqual(D["cmd_select"](SimpleNamespace(repo=str(self.repo), run="staged-child", candidate="direction-b", selected_by=approval["selected_by"], approval_note=approval["approval_note"])), 0)
            # Selection is authoring, not independent design or release approval.
            self.assertFalse((child / "direction-lock.json").exists())
            self.assertFalse(list((child / "receipts").iterdir()))
            self.assertEqual(D["capability_summary"](fit)["scope"], "implementation_only")
        self.assertEqual(D["tree_sha256"](self.parent), before_parent)
        self.assertEqual(D["tree_sha256"](self.run), before_source)

    def test_root_cell_lane_and_threshold_inheritance_remains_noncompensating(self):
        old = {"release_policy": {"attestation_trust_root_sha256": "a" * 64, "require_human_acceptance": True},
               "comparison_policies": [{"id": "exact", "mode": "exact", "masks": []}],
               "cells": [{"target": "windows", "surface": "tray", "state": "idle", "environment_id": "native", "required_lanes": ["visual", "geometry", "semantic", "tokens", "content", "assets", "interaction", "motion", "accessibility", "focus"], "comparison_policy_id": "exact"}]}
        self.assertEqual(D["staged_contract_delta"](old, copy.deepcopy(old)), [])
        for change in [
            lambda n: n["release_policy"].update(attestation_trust_root_sha256="b" * 64),
            lambda n: n["release_policy"].update(require_human_acceptance=False),
            lambda n: n.update(cells=[]),
            lambda n: n["cells"][0].update(required_lanes=["visual"]),
            lambda n: n["cells"][0].update(comparison_policy_id="looser"),
            lambda n: n["comparison_policies"][0].update(mode="perceptual"),
        ]:
            new = copy.deepcopy(old)
            change(new)
            self.assertTrue(D["staged_contract_delta"](old, new))
        new = copy.deepcopy(old)
        new["cells"].append(dict(new["cells"][0], state="high-contrast"))
        self.assertEqual(D["staged_contract_delta"](old, new), [])
        def artifact(root, contract):
            raw = root / "authored-contract.json"
            raw.write_text(json.dumps(contract))
            rel, digest, _ = D["cas_copy"](self.repo, root, raw)
            return {"artifacts": [{"kind": "fidelity_contract", "path": rel, "sha256": digest}]}
        (self.parent / "style-fit.json").write_text(json.dumps(self.pf))
        (self.parent / "package.json").write_text(json.dumps(artifact(self.parent, old)))
        package = artifact(self.run, new)
        self.assertEqual(D["validate_staged_extension_contract"](self.repo, self.run, self.context, package), [])
        new["release_policy"]["attestation_trust_root_sha256"] = "b" * 64
        package = artifact(self.run, new)
        self.assertTrue(D["validate_staged_extension_contract"](self.repo, self.run, self.context, package))


if __name__ == "__main__":
    unittest.main()
