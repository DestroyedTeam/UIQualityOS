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

    def test_target_isolated_delta_is_not_required_to_repeat_unchanged_targets(self):
        scope = copy.deepcopy(self.context["delivery_scope"])
        scope["affected_matrix"] = scope["affected_matrix"][:1]
        check = D["validate_delivery_scope_structure"]
        self.assertEqual(check(scope, self.pc["targets"], inherited_coverage=True), [])
        self.assertTrue(check(scope, self.pc["targets"]))  # Legacy v0.1 unchanged.
        scope["cross_target_impact"] = "shared"
        self.assertTrue(check(scope, self.pc["targets"], inherited_coverage=True))
        scope["cross_target_impact"] = "target_isolated"
        scope["affected_matrix"] = []
        self.assertTrue(check(scope, self.pc["targets"], inherited_coverage=True))

    def test_nine_inherited_plus_twenty_seven_delta_cells_through_migration_and_fidelity(self):
        # Real schemas/CAS/authoring/contract checks; only parent review authority
        # is mocked. This test is not a product or Windows runtime acceptance.
        templates = fx.DesignDeliveryTests()
        templates.setUp()
        self.addCleanup(templates.tearDown)
        template_run, _, _, _, _, template_package, contract_template = templates.standard_fidelity_fixture()
        png = (template_run / template_package["artifacts"][0]["path"]).read_bytes()
        targets = ["macos", "windows", "linux-generic"]
        project_path = self.repo / ".ui-os/project.json"
        project = json.loads(project_path.read_text())
        project["targets"] = targets
        project_path.write_text(json.dumps(project))
        source_context = json.loads((self.run / "context.json").read_text())
        for context in (self.pc, source_context):
            context["targets"] = targets
            context["project"]["contract_fingerprint"] = D["project_fingerprint"](project)
        (self.run / "context.json").write_text(json.dumps(source_context))
        self.candidate["target_mappings"] = {t: {"platform_profile": f"native-{t}", "adaptations": [], "protected_intent": ["preserve the selected product direction"]} for t in targets}
        self.candidate.update(display_name="Retained B", catalog_entry_ids=[], confidence=0.8, current_source_ids=[], historical_experience_ids=[], rationale="Native contrast extends the selected direction.", tradeoffs=["Runtime acceptance remains pending"], unknowns=[], why_fit="Preserves the approved task topology.", why_not="Not a new visual language.")
        stage = self.pf["capability_stage"]
        stage["project_targets"] = targets
        stage["implementation_targets"] = targets
        stage["design_assessments"][0]["targets"] = targets
        stage["runtime_obligations"][0]["target"] = "windows"

        old_matrix = [{"target": t, "surface": "tray-icon", "states": ["idle-light", "idle-dark", "high-contrast"]} for t in targets]
        delta = [{"target": "windows", "surface": s, "states": states} for s, states in [
            ("tray-icon", ["hc-dark-regression", "hc-light-regression", "hc-restore-regression"]),
            ("management-window", ["hc-dark-initial", "hc-light-initial", "hc-palette-change", "hc-disable-restore-light", "hc-disable-restore-dark", "hc-disable-restore-system"]),
            ("management-controls", ["hc-selected-navigation", "hc-keyboard-focus", "hc-disabled-controls", "hc-error-recovery", "hc-pairing-pin", "hc-device-status"]),
            ("history-shelf", ["hc-dark-initial", "hc-light-initial", "hc-card-selected", "hc-keyboard-focus", "hc-empty", "hc-loading", "hc-palette-change", "hc-disable-restore"]),
            ("history-context-menu", ["hc-open", "hc-keyboard-focus", "hc-disabled-action", "hc-plain-text-action"]),
        ]]
        parent_package = self.docs[-1]
        parent_package["coverage"] = {"key_flows": ["tray-recall"], "prototype_flows": [], "target_state_matrix": old_matrix}
        parent_package["artifacts"] = []
        old = copy.deepcopy(contract_template)
        old["design_run_id"] = "parent-run"
        old["environments"] = [dict(copy.deepcopy(old["environments"][0]), id=f"env-{t}", target=t) for t in targets]
        old["components"] = [dict(copy.deepcopy(old["components"][0]), target=t, design_node_id=f"design:{t}:primary-action", expected_code_symbol=f"{t}.PrimaryAction", runtime_locator=f"accessibility-id=action.{t}") for t in targets]
        old["cells"] = []

        def add_cells(root, package, contract, matrix):
            for target, surface, state in sorted(D["flattened_matrix"](matrix)):
                aid = f"preview-{target}-{surface}-{state}"
                artifact = self.fixture.store_artifact(root, artifact_id=aid, group="visual", kind="rendered_preview", payload=png + aid.encode(), media_type="image/png", targets=[target], surfaces=[surface], states=[state])
                package["artifacts"].append(artifact)
                cell = copy.deepcopy(contract_template["cells"][0])
                cell.update(target=target, surface=surface, state=state, environment_id=f"env-{target}", reference_artifact_id=aid)
                cell["assertions"]["assets"][0].update(asset_id=aid, sha256=artifact["sha256"])
                cell["assertions"]["interactions"][0]["result_state"] = state
                contract["cells"].append(cell)

        def bind_contract(root, package, context, contract):
            contract["design_run_id"] = context["run_id"]
            contract["release_policy"].update(context_sha256=D["sha_json"](context), design_artifacts_sha256=D["design_artifact_set_sha256"](package["artifacts"]))
            artifact = self.fixture.store_artifact(root, artifact_id="fidelity-contract", group="handoff", kind="fidelity_contract", payload=json.dumps(contract).encode(), media_type="application/json", targets=targets)
            package["artifacts"].append(artifact)
            return artifact

        add_cells(self.parent, parent_package, old, old_matrix)
        bind_contract(self.parent, parent_package, self.pc, old)
        (self.parent / "style-fit.json").write_text(json.dumps(self.pf))
        (self.parent / "package.json").write_text(json.dumps(parent_package))
        before_parent = D["tree_sha256"](self.parent)
        before_source = D["tree_sha256"](self.run)
        scope = {"schema_version": "uios.extension-scope/v0.1", "delta_id": "native-colors", "summary": "Add native Windows high-contrast states without changing the old designs.", "rationale": "System colors need additional target-isolated state designs and acceptance.", "classifications": ["state_extension", "platform_adaptation"], "visual_language_change": False, "layout_archetype_change": False,
                 "delivery_targets": targets, "deferred_targets": [], "cross_target_impact": "target_isolated", "release_claim": "product_wide", "affected_flows": ["windows-contrast-preference-change"], "affected_matrix": delta}
        scope_file = Path(self.fixture.temp.name) / "native-scope.json"
        scope_file.write_text(json.dumps(scope))
        approval = self.context["direction_extension"]["approval"]
        args = SimpleNamespace(repo=str(self.repo), from_run="draft-run", new_run="hc-child", parent_run="parent-run", scope_file=str(scope_file), approval_evidence=str(self.run / approval["evidence_ref"]["path"]), selected_by=approval["selected_by"], approved_at=approval["approved_at"], approval_note=approval["approval_note"])
        original = D["validate_run"]
        def parent_only(repo, run, **kw):
            return ([], {"frozen": True}, self.docs) if run == "parent-run" else original(repo, run, **kw)
        with patch.dict(D["validate_direction_extension"].__globals__, {"validate_run": parent_only}):
            self.assertEqual(D["cmd_migrate_extension"](args), 0)
            child = self.run.parent / "hc-child"
            context = json.loads((child / "context.json").read_text())
            package = json.loads((child / "package.json").read_text())
            fit = json.loads((child / "style-fit.json").read_text())
            self.assertEqual(len(D["flattened_matrix"](context["delivery_scope"]["affected_matrix"])), 27)
            self.assertEqual(len(D["flattened_matrix"](package["coverage"]["target_state_matrix"])), 36)
            self.assertEqual(len(package["artifacts"]), 9)
            self.assertEqual(fit["capability_stage"], stage)
            self.assertTrue(D["capability_summary"](fit)["release_blockers"])
            self.assertEqual(D["extension_package_inheritance"](self.repo, context, package)[0], [])
            fit["candidates"] = [self.candidate]
            (child / "style-fit.json").write_text(json.dumps(fit))
            self.assertEqual(D["cmd_select"](SimpleNamespace(repo=str(self.repo), run="hc-child", candidate="direction-b", selected_by=approval["selected_by"], approval_note=approval["approval_note"])), 0)

            new = copy.deepcopy(old)
            add_cells(child, package, new, delta)
            artifact = bind_contract(child, package, context, new)
            self.assertEqual(D["validate_fidelity_contract"](new, context, package, artifact, self.repo, child, mode="deep", delivery_target_scope=targets), [])
            self.assertEqual(D["validate_staged_extension_contract"](self.repo, child, context, package), [])
            # New hashes bind the current run; the root/policy/cells do not drift.
            self.assertNotEqual(new["release_policy"]["context_sha256"], old["release_policy"]["context_sha256"])
            self.assertNotEqual(new["release_policy"]["design_artifacts_sha256"], old["release_policy"]["design_artifacts_sha256"])
            for change in [
                lambda p: p["coverage"].update(target_state_matrix=delta),
                lambda p: p["artifacts"].pop(0),
                lambda p: p["artifacts"][0].update(source_name="silently-replaced.png"),
            ]:
                bad = copy.deepcopy(package)
                change(bad)
                self.assertTrue(D["extension_package_inheritance"](self.repo, context, bad)[0])
            for change in [
                lambda c: c["cells"].pop(0),
                lambda c: c["cells"][0]["assertions"]["semantic_nodes"][0].update(name="Rewritten to match implementation"),
                lambda c: c["environments"][0].update(font_hash="b" * 64),
                lambda c: c["release_policy"].update(attestation_trust_root_sha256="b" * 64),
            ]:
                bad = copy.deepcopy(new)
                change(bad)
                self.assertTrue(D["staged_contract_delta"](old, bad, affected_matrix=delta))
            stale = copy.deepcopy(new)
            stale["release_policy"].update(context_sha256=old["release_policy"]["context_sha256"], design_artifacts_sha256=old["release_policy"]["design_artifacts_sha256"])
            self.assertTrue(D["validate_fidelity_contract"](stale, context, package, artifact, self.repo, child, mode="deep", delivery_target_scope=targets))

            # Author the aggregate successor contract over TOTAL, but forbid a
            # newly authored visual from replacing an undeclared inherited cell.
            package["artifacts"].remove(artifact)
            (child / "package.json").write_text(json.dumps(package))
            D["cmd_sync"](SimpleNamespace(repo=str(self.repo), run="hc-child"))
            attach = SimpleNamespace(repo=str(self.repo), run="hc-child", group="handoff", kind="fidelity_contract", file=str(child / artifact["path"]), artifact_id="new-contract", target=targets, surface=[], state=[], flow=package["coverage"]["key_flows"], media_type="application/json", prototype_manifest=None, executable=False, editable=False)
            self.assertEqual(D["cmd_attach"](attach), 0)
            _, _, taxonomy, context, catalog, fit, final_package = D["load_documents"](self.repo, "hc-child")
            self.assertEqual(D["validate_package"](final_package, context, catalog, fit, taxonomy, self.repo, child, quality_gates=False, extension_valid=True), [])
            attach.group, attach.kind, attach.artifact_id = "visual", "rendered_preview", "undeclared-replacement"
            attach.target, attach.surface, attach.state = ["macos"], ["tray-icon"], ["idle-light"]
            attach.flow = []
            with self.assertRaisesRegex(D["DeliveryError"], "exceed approved delta"):
                D["cmd_attach"](attach)
            self.assertFalse((child / "direction-lock.json").exists())
            self.assertFalse(list((child / "receipts").iterdir()))
        self.assertEqual(D["tree_sha256"](self.parent), before_parent)
        self.assertEqual(D["tree_sha256"](self.run), before_source)


if __name__ == "__main__":
    unittest.main()
