from __future__ import annotations

import copy
import base64
import hashlib
import json
import os
import runpy
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "design_delivery.py"
DELIVERY = runpy.run_path(str(CLI))
VALIDATE_TAXONOMY = DELIVERY["validate_taxonomy"]
VALIDATE_PACKAGE = DELIVERY["validate_package"]
VALIDATE_FIDELITY = DELIVERY["validate_fidelity_contract"]
DESIGN_ARTIFACT_SET_SHA256 = DELIVERY["design_artifact_set_sha256"]
SHA_JSON = DELIVERY["sha_json"]
VALIDATE_CONTEXT = DELIVERY["validate_context"]
VALIDATE_EXTENSION = DELIVERY["validate_direction_extension"]
EFFECTIVE_BUDGET = DELIVERY["effective_exploration_budget"]
DIRECTION_SIGNATURE = DELIVERY["direction_signature"]
CMD_MIGRATE_EXTENSION = DELIVERY["cmd_migrate_extension"]
TREE_SHA256 = DELIVERY["tree_sha256"]


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["python3", str(CLI), *args], capture_output=True, text=True)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class DesignDeliveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name) / "product"
        (self.repo / ".ui-os" / "evidence").mkdir(parents=True)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def bootstrap(self, mode: str = "mechanical") -> None:
        uios = self.repo / ".ui-os"
        project = {
            "schema_version": "uios.project/v0.2",
            "product": {
                "id": "test-product",
                "name": "Test Product",
                "primary_users": ["operator"],
                "critical_jobs": ["finish-primary-task"],
            },
            "targets": ["macos", "android"],
            "status": {"agent_proposed_status": "draft", "verifier_status": "pending"},
            "gates": {
                "required_lanes": ["machine", "independent_ai", "human"],
                "human_task_evidence": "required_for_release",
            },
            "design": {"requirement": mode, "active": None},
        }
        (uios / "project.json").write_text(json.dumps(project, indent=2) + "\n")
        (uios / "flows.json").write_text(
            '{"schema_version":"uios.flows/v0.1","flows":[],"states":[]}\n'
        )
        (uios / "tokens.json").write_text(
            '{"schema_version":"uios.tokens/v0.1","semantic":{"primary":"#00f"}}\n'
        )
        evidence = {
            "schema_version": "uios.evidence/v0.1",
            "project": {"id": "test-product", "revision": None, "dirty": None},
            "inputs": {
                "contract_sha256": sha(uios / "project.json"),
                "flows_sha256": sha(uios / "flows.json"),
                "tokens_sha256": sha(uios / "tokens.json"),
            },
            "cells": [],
            "verdicts": {
                "machine": "pending",
                "independent_ai": "pending",
                "human": "pending",
                "release": "blocked",
            },
        }
        (uios / "evidence" / "manifest.json").write_text(
            json.dumps(evidence, indent=2) + "\n"
        )

    def init(self, mode: str = "mechanical", run_id: str = "run-1") -> Path:
        self.bootstrap(mode)
        result = run("init", str(self.repo), "--run-id", run_id, "--mode", mode)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return self.repo / ".ui-os" / "design" / "runs" / run_id

    def store_artifact(
        self,
        design_run: Path,
        *,
        artifact_id: str,
        group: str,
        kind: str,
        payload: bytes,
        media_type: str,
        targets: list[str],
        surfaces: list[str] | None = None,
        states: list[str] | None = None,
    ) -> dict:
        digest = hashlib.sha256(payload).hexdigest()
        relative = f"objects/{digest[:2]}/{digest}"
        destination = design_run / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        return {
            "id": artifact_id,
            "group": group,
            "kind": kind,
            "path": relative,
            "sha256": digest,
            "size_bytes": len(payload),
            "media_type": media_type,
            "source_name": f"{artifact_id}.bin",
            "editable": False,
            "executable": False,
            "targets": targets,
            "surfaces": surfaces or [],
            "states": states or [],
            "flows": [],
            "prototype_manifest": None,
        }

    def standard_fidelity_fixture(
        self,
    ) -> tuple[Path, dict, dict, dict, dict, dict, dict]:
        design_run = self.init("standard")
        context = json.loads((design_run / "context.json").read_text())
        catalog = json.loads((design_run / "catalog.json").read_text())
        style_fit = json.loads((design_run / "style-fit.json").read_text())
        taxonomy = json.loads((design_run / "taxonomy.json").read_text())
        package = json.loads((design_run / "package.json").read_text())
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        previews = []
        for target in context["targets"]:
            previews.append(
                self.store_artifact(
                    design_run,
                    artifact_id=f"preview-{target}-home-default",
                    group="visual",
                    kind="rendered_preview",
                    payload=png + target.encode(),
                    media_type="image/png",
                    targets=[target],
                    surfaces=["home"],
                    states=["default"],
                )
            )
        package["artifacts"] = previews
        package["coverage"]["target_state_matrix"] = [
            {"target": target, "surface": "home", "states": ["default"]}
            for target in context["targets"]
        ]
        components = [
            {
                "target": target,
                "design_node_id": f"design:{target}:primary-action",
                "semantic_id": "primary-action",
                "expected_code_symbol": f"{target}.Home.PrimaryAction",
                "runtime_locator": f"accessibility-id=home.primary-action.{target}",
            }
            for target in context["targets"]
        ]
        environments = [
            {
                "id": f"env-{target}",
                "target": target,
                "viewport": {"width": 1, "height": 1},
                "scale": 1,
                "theme": "light",
                "locale": "en-US",
                "text_scale": 1,
                "input": "pointer-keyboard" if target == "macos" else "touch",
                "renderer": {
                    "name": "reference-renderer",
                    "version": "1.0.0",
                    "backend": "software",
                },
                "font_hash": "a" * 64,
                "capture_fps": 60,
            }
            for target in context["targets"]
        ]
        policy = {
            "id": "antialias-default",
            "mode": "antialias",
            "thresholds": {
                "changed_pixel_ratio": 0.001,
                "max_channel_delta": 8,
                "geometry_delta_logical_units": 0.25,
                "motion_duration_delta_ms": 8,
                "motion_frame_delta": 1,
            },
            "masks": [],
        }
        cells = []
        all_lanes = [
            "visual",
            "geometry",
            "semantic",
            "tokens",
            "content",
            "assets",
            "interaction",
            "motion",
            "accessibility",
            "focus",
        ]
        for preview in previews:
            target = preview["targets"][0]
            cells.append(
                {
                    "target": target,
                    "surface": "home",
                    "state": "default",
                    "environment_id": f"env-{target}",
                    "criticality": "critical",
                    "reference_artifact_id": preview["id"],
                    "required_lanes": all_lanes,
                    "comparison_policy_id": policy["id"],
                    "assertions": {
                        "semantic_nodes": [
                            {
                                "id": "primary-action",
                                "role": "button",
                                "parent": None,
                                "order": 0,
                                "bounds": {"x": 0, "y": 0, "width": 1, "height": 1},
                                "name": "Continue",
                                "enabled": True,
                                "visible": True,
                                "focusable": True,
                                "actions": ["continue"],
                                "component_id": "primary-action",
                            }
                        ],
                        "tokens": [
                            {"id": "action.primary.background", "value": "#0057d9"}
                        ],
                        "content": [
                            {
                                "node_id": "primary-action",
                                "text": "Continue",
                                "locale": "en-US",
                            }
                        ],
                        "assets": [
                            {
                                "node_id": "primary-action",
                                "asset_id": preview["id"],
                                "sha256": preview["sha256"],
                            }
                        ],
                        "focus_order": ["primary-action"],
                        "interactions": [
                            {
                                "action_id": "continue",
                                "node_id": "primary-action",
                                "trigger": "activate",
                                "result_state": "default",
                            }
                        ],
                        "motion": [
                            {
                                "id": "press-feedback",
                                "node_id": "primary-action",
                                "property": "scale",
                                "duration_ms": 120,
                                "frame_count": 8,
                                "easing": "ease-out",
                                "reduced_motion": "opacity-only",
                            }
                        ],
                        "accessibility": [
                            {
                                "node_id": "primary-action",
                                "standard": "WCAG 2.2",
                                "criterion": "4.1.2",
                                "expected": "button name and state exposed",
                            }
                        ],
                    },
                }
            )
        contract = {
            "schema_version": "uios.fidelity-contract/v0.5",
            "design_run_id": context["run_id"],
            "environments": environments,
            "comparison_policies": [policy],
            "components": components,
            "cells": cells,
            "release_policy": {
                "scope": "full",
                "context_sha256": SHA_JSON(context),
                "design_artifacts_sha256": DESIGN_ARTIFACT_SET_SHA256(
                    package["artifacts"]
                ),
                "attestation_trust_root_sha256": "c" * 64,
                "require_all_cells": True,
                "allow_unsupported": False,
                "require_independent_review": True,
                "require_human_acceptance": True,
            },
        }
        contract_artifact = self.store_artifact(
            design_run,
            artifact_id="fidelity-contract",
            group="handoff",
            kind="fidelity_contract",
            payload=(json.dumps(contract, sort_keys=True) + "\n").encode(),
            media_type="application/json",
            targets=list(context["targets"]),
        )
        package["artifacts"].append(contract_artifact)
        return design_run, context, catalog, style_fit, taxonomy, package, contract

    def fidelity_errors(
        self,
        fixture: tuple,
        contract: dict | None = None,
        package: dict | None = None,
        mode: str = "standard",
    ) -> list[str]:
        (
            design_run,
            context,
            _catalog,
            _style_fit,
            _taxonomy,
            original_package,
            original_contract,
        ) = fixture
        package = package or original_package
        contract = contract or original_contract
        contract_artifact = next(
            item for item in package["artifacts"] if item["kind"] == "fidelity_contract"
        )
        return VALIDATE_FIDELITY(
            contract,
            context,
            package,
            contract_artifact,
            self.repo,
            design_run,
            mode=mode,
        )

    def extension_fixture(self) -> tuple[Path, dict, dict, tuple, dict]:
        source_run = self.init("standard", "draft-run")
        context = json.loads((source_run / "context.json").read_text())
        style_fit = json.loads((source_run / "style-fit.json").read_text())
        taxonomy = json.loads((source_run / "taxonomy.json").read_text())
        parent_run = source_run.parent / "parent-run"
        parent_run.mkdir()
        candidate = {
            "id": "direction-b",
            "base_style_pack_id": taxonomy["style_packs"][0]["id"],
            "modifier_ids": [],
            "experience_template_id": taxonomy["experience_templates"][0]["id"],
            "target_mappings": {
                target: {
                    "platform_profile": f"native-{target}",
                    "adaptations": [],
                    "protected_intent": ["preserve the selected product direction"],
                }
                for target in context["targets"]
            },
        }
        parent_context = copy.deepcopy(context)
        parent_context["run_id"] = "parent-run"
        parent_catalog = {"parent": "catalog"}
        parent_style_fit = {
            "selection": {
                "status": "selected",
                "selected_candidate_id": "direction-b",
                "selected_by": "human-user:owner",
                "selected_at": "2026-01-01T00:00:00Z",
                "approval_note": "The owner explicitly selected direction B for the product.",
            },
            "candidates": [candidate],
        }
        parent_package = {
            "coverage": {"key_flows": [], "prototype_flows": [],
                         "target_state_matrix": [{"target": "macos", "surface": "settings", "states": ["ready"]}]},
            "artifacts": [self.store_artifact(
                parent_run, artifact_id="parent-settings-ready", group="visual", kind="high_fidelity_source",
                payload=b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200"><rect width="200" height="200" fill="white"/><text x="10" y="20">Settings</text></svg>',
                media_type="image/svg+xml", targets=["macos"], surfaces=["settings"], states=["ready"],
            )],
        }
        (parent_run / "package.json").write_text(json.dumps(parent_package))
        lock = {
            "frozen_at": "2026-01-01T00:00:00Z",
            "bindings": {"design_review_sha256": "b" * 64},
        }
        (parent_run / "direction-lock.json").write_text(
            json.dumps(lock, indent=2) + "\n"
        )
        parent_docs = (
            parent_run,
            json.loads((self.repo / ".ui-os" / "project.json").read_text()),
            taxonomy,
            parent_context,
            parent_catalog,
            parent_style_fit,
            parent_package,
        )
        approval_note = "The owner approves extending direction B for the new Devices states."
        approval_payload = (approval_note + "\n").encode()
        approval_sha = hashlib.sha256(approval_payload).hexdigest()
        approval_rel = f"objects/{approval_sha[:2]}/{approval_sha}"
        approval_path = source_run / approval_rel
        approval_path.parent.mkdir(parents=True, exist_ok=True)
        approval_path.write_bytes(approval_payload)
        scope = {
            "kind": "incremental",
            "delivery_targets": ["macos"],
            "deferred_targets": [
                {
                    "target": "android",
                    "reason": "Android delivery is intentionally deferred and is not verified by this run.",
                }
            ],
            "affected_flows": ["manage-devices"],
            "affected_matrix": [
                {"target": "macos", "surface": "devices", "states": ["ready"]}
            ],
            "cross_target_impact": "target_isolated",
            "release_claim": "scoped_only",
        }
        context["schema_version"] = "uios.design-context/v0.5"
        context["delivery_scope"] = scope
        context["direction_extension"] = {
            "schema_version": "uios.approved-direction-extension/v0.1",
            "strategy": "approved_direction_extension",
            "parent": {
                "run_id": "parent-run",
                "direction_lock_sha256": sha(parent_run / "direction-lock.json"),
                "context_sha256": SHA_JSON(parent_context),
                "catalog_sha256": SHA_JSON(parent_catalog),
                "style_fit_sha256": SHA_JSON(parent_style_fit),
                "design_package_sha256": SHA_JSON(parent_package),
                "taxonomy_sha256": SHA_JSON(taxonomy),
                "design_review_sha256": "b" * 64,
                "selected_candidate_id": "direction-b",
                "selection_sha256": SHA_JSON(parent_style_fit["selection"]),
                "direction_signature_sha256": SHA_JSON(
                    DIRECTION_SIGNATURE(candidate)
                ),
            },
            "delta": {
                "id": "devices-extension",
                "summary": "Extend the approved direction to the Devices management workflow.",
                "rationale": "The product direction is unchanged while new management states need design.",
                "classifications": ["flow_extension", "state_extension"],
                "visual_language_change": False,
                "layout_archetype_change": False,
                "affected_flows": scope["affected_flows"],
                "affected_matrix": scope["affected_matrix"],
            },
            "approval": {
                "selected_by": "human-user:owner",
                "approved_at": "2026-01-02T00:00:00Z",
                "approval_note": approval_note,
                "evidence_ref": {
                    "path": approval_rel,
                    "sha256": approval_sha,
                    "size_bytes": len(approval_payload),
                    "media_type": "text/plain",
                    "source_tool": "human-conversation-evidence",
                },
            },
            "reuse": [
                {
                    "artifact_id": "parent-settings-ready",
                    "sha256": parent_package["artifacts"][0]["sha256"],
                    "targets": ["macos"],
                    "surfaces": ["settings"],
                    "states": ["ready"],
                    "flows": [],
                }
            ],
        }
        return source_run, context, style_fit, parent_docs, candidate

    def test_all_new_schemas_are_valid_json(self) -> None:
        for name in (
            "style-taxonomy",
            "design-context",
            "style-catalog",
            "style-fit",
            "design-package",
            "extension-scope",
        ):
            with (ROOT / "schemas" / f"{name}.schema.json").open() as handle:
                self.assertIsInstance(json.load(handle), dict)

    def test_legacy_deep_design_keeps_full_exploration_budget(self) -> None:
        self.init("deep")
        result = run("validate", str(self.repo), "--run", "run-1", "--json")
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report["design_strategy"], "mode_default")
        self.assertEqual(
            report["effective_exploration_budget"],
            {
                "catalog_entries": 10,
                "style_clusters": 5,
                "layout_archetypes": 3,
                "direction_candidates": 3,
            },
        )
        self.assertIn(
            "deep mode requires at least 3 rendered direction candidates",
            report["errors"],
        )

    def test_verified_extension_uses_fixed_budget_and_new_direction_does_not(self) -> None:
        _run, context, _style_fit, _parent_docs, _candidate = self.extension_fixture()
        self.assertEqual(VALIDATE_CONTEXT(context, None), [])
        self.assertEqual(
            EFFECTIVE_BUDGET(context, extension_valid=True),
            ((1, 1, 1, 1), "approved_direction_extension"),
        )
        self.assertEqual(
            EFFECTIVE_BUDGET(context, extension_valid=False)[0], (6, 3, 2, 2)
        )
        context["direction_extension"]["delta"]["layout_archetype_change"] = True
        self.assertEqual(
            EFFECTIVE_BUDGET(context, extension_valid=True),
            ((6, 3, 2, 2), "full_reexploration"),
        )

    def test_shared_change_cannot_defer_project_targets(self) -> None:
        _run, context, _style_fit, _parent_docs, _candidate = self.extension_fixture()
        context["delivery_scope"]["cross_target_impact"] = "shared"
        errors = VALIDATE_CONTEXT(context, None)
        self.assertTrue(
            any("shared cross-target impact requires every project target" in item for item in errors),
            errors,
        )

    def test_extension_approval_timestamp_requires_explicit_timezone(self) -> None:
        _run, context, _style_fit, _parent_docs, _candidate = self.extension_fixture()
        context["direction_extension"]["approval"]["approved_at"] = (
            "2026-01-02T00:00:00"
        )
        errors = VALIDATE_CONTEXT(context, None)
        self.assertTrue(
            any("explicit timezone" in item for item in errors),
            errors,
        )

    def test_extension_parent_hash_and_direction_signature_fail_closed(self) -> None:
        source_run, context, style_fit, parent_docs, candidate = self.extension_fixture()
        original = VALIDATE_EXTENSION.__globals__["validate_run"]

        def fake_validate(_repo, run_id, **_kwargs):
            if run_id == "parent-run":
                resolved_docs = list(parent_docs)
                resolved_docs[0] = (
                    Path(_repo) / ".ui-os" / "design" / "runs" / "parent-run"
                )
                return [], {"frozen": True}, tuple(resolved_docs)
            return original(_repo, run_id, **_kwargs)

        VALIDATE_EXTENSION.__globals__["validate_run"] = fake_validate
        try:
            errors, summary = VALIDATE_EXTENSION(
                self.repo, source_run, context, style_fit
            )
            self.assertEqual(errors, [])
            self.assertTrue(summary["extension_valid"])

            stale = copy.deepcopy(context)
            stale["direction_extension"]["parent"]["direction_lock_sha256"] = (
                "f" * 64
            )
            errors, summary = VALIDATE_EXTENSION(
                self.repo, source_run, stale, style_fit
            )
            self.assertTrue(any("direction_lock_sha256" in item for item in errors))
            self.assertFalse(summary["extension_valid"])

            drifted_fit = copy.deepcopy(style_fit)
            drifted = copy.deepcopy(candidate)
            drifted["base_style_pack_id"] = "not-the-frozen-direction"
            drifted_fit["candidates"] = [drifted]
            errors, summary = VALIDATE_EXTENSION(
                self.repo, source_run, context, drifted_fit
            )
            self.assertTrue(any("full mode exploration" in item for item in errors))
            self.assertFalse(summary["extension_valid"])
        finally:
            VALIDATE_EXTENSION.__globals__["validate_run"] = original

    def test_one_direction_extension_satisfies_only_the_repeated_exploration_budget(
        self,
    ) -> None:
        source_run, context, style_fit, _parent_docs, candidate = (
            self.extension_fixture()
        )
        catalog = {
            "entries": [
                {
                    "id": "current-layout",
                    "cluster_id": "approved-b",
                    "kind": "layout_archetype",
                }
            ],
            "freshness": {"status": "current", "source_receipts": []},
        }
        style_fit["candidates"] = [candidate]
        package = {
            "schema_version": "uios.design-package/v0.4",
            "run_id": context["run_id"],
            "mode": context["mode"],
            "bindings": {
                "context_sha256": SHA_JSON(context),
                "catalog_sha256": SHA_JSON(catalog),
                "style_fit_sha256": SHA_JSON(style_fit),
                "taxonomy_sha256": SHA_JSON(
                    json.loads((source_run / "taxonomy.json").read_text())
                ),
            },
            "status": "draft",
            "coverage": {
                "key_flows": ["manage-devices"],
                "prototype_flows": [],
                "target_state_matrix": [
                    {"target": "macos", "surface": "devices", "states": ["ready"]}
                ],
            },
            "artifacts": [],
        }
        taxonomy = json.loads((source_run / "taxonomy.json").read_text())
        errors = VALIDATE_PACKAGE(
            package,
            context,
            catalog,
            style_fit,
            taxonomy,
            self.repo,
            source_run,
            quality_gates=True,
            extension_valid=True,
        )
        self.assertFalse(any("requires at least" in item for item in errors), errors)
        self.assertTrue(any("missing visual artifacts" in item for item in errors))
        self.assertTrue(any("fidelity_contract" in item for item in errors))

    def test_scoped_fidelity_requires_only_audited_delivery_targets(self) -> None:
        fixture = self.standard_fidelity_fixture()
        design_run, context, _catalog, _fit, _taxonomy, package, contract = fixture
        package = copy.deepcopy(package)
        contract = copy.deepcopy(contract)
        package["coverage"]["target_state_matrix"] = [
            item
            for item in package["coverage"]["target_state_matrix"]
            if item["target"] == "macos"
        ]
        package["artifacts"] = [
            item
            for item in package["artifacts"]
            if item["kind"] == "fidelity_contract" or item["targets"] == ["macos"]
        ]
        contract["environments"] = [
            item for item in contract["environments"] if item["target"] == "macos"
        ]
        contract["components"] = [
            item for item in contract["components"] if item["target"] == "macos"
        ]
        contract["cells"] = [
            item for item in contract["cells"] if item["target"] == "macos"
        ]
        contract["release_policy"]["scope"] = "focused"
        contract["release_policy"]["design_artifacts_sha256"] = (
            DESIGN_ARTIFACT_SET_SHA256(package["artifacts"])
        )
        contract_artifact = next(
            item for item in package["artifacts"] if item["kind"] == "fidelity_contract"
        )
        errors = VALIDATE_FIDELITY(
            contract,
            context,
            package,
            contract_artifact,
            self.repo,
            design_run,
            mode="standard",
            delivery_target_scope=["macos"],
            scoped_delivery=True,
        )
        self.assertEqual(errors, [])

    def test_migration_clones_draft_and_preserves_source(self) -> None:
        source_run, _context, _style_fit, parent_docs, _candidate = (
            self.extension_fixture()
        )
        # extension_fixture authored an extension in memory only; disk remains
        # the ordinary source draft required by migration.
        approval_note = "The owner approves extending direction B for the new Devices states."
        approval = Path(self.temp.name) / "approval.txt"
        approval.write_text(approval_note + "\n")
        scope_file = Path(self.temp.name) / "scope.json"
        scope_file.write_text(
            json.dumps(
                {
                    "schema_version": "uios.extension-scope/v0.1",
                    "delta_id": "devices-extension",
                    "summary": "Extend the approved direction to the Devices management workflow.",
                    "rationale": "The product direction is unchanged while new management states need design.",
                    "classifications": ["flow_extension", "state_extension"],
                    "visual_language_change": False,
                    "layout_archetype_change": False,
                    "delivery_targets": ["macos"],
                    "deferred_targets": [
                        {
                            "target": "android",
                            "reason": "Android delivery is intentionally deferred and is not verified by this run.",
                        }
                    ],
                    "affected_flows": ["manage-devices"],
                    "affected_matrix": [
                        {
                            "target": "macos",
                            "surface": "devices",
                            "states": ["ready"],
                        }
                    ],
                    "cross_target_impact": "target_isolated",
                    "release_claim": "scoped_only",
                },
                indent=2,
            )
            + "\n"
        )
        before = TREE_SHA256(source_run)
        original = VALIDATE_EXTENSION.__globals__["validate_run"]

        def fake_validate(_repo, run_id, **_kwargs):
            if run_id == "parent-run":
                resolved_docs = list(parent_docs)
                resolved_docs[0] = (
                    Path(_repo) / ".ui-os" / "design" / "runs" / "parent-run"
                )
                return [], {"frozen": True}, tuple(resolved_docs)
            return original(_repo, run_id, **_kwargs)

        VALIDATE_EXTENSION.__globals__["validate_run"] = fake_validate
        try:
            result = CMD_MIGRATE_EXTENSION(
                SimpleNamespace(
                    repo=str(self.repo),
                    from_run="draft-run",
                    new_run="extension-run",
                    parent_run="parent-run",
                    scope_file=str(scope_file),
                    approval_evidence=str(approval),
                    selected_by="human-user:owner",
                    approved_at="2026-01-02T00:00:00Z",
                    approval_note=approval_note,
                )
            )
        finally:
            VALIDATE_EXTENSION.__globals__["validate_run"] = original
        self.assertEqual(result, 0)
        self.assertEqual(TREE_SHA256(source_run), before)
        migrated = source_run.parent / "extension-run"
        context = json.loads((migrated / "context.json").read_text())
        package = json.loads((migrated / "package.json").read_text())
        self.assertEqual(context["delivery_scope"]["delivery_targets"], ["macos"])
        self.assertEqual(
            package["coverage"]["target_state_matrix"],
            parent_docs[-1]["coverage"]["target_state_matrix"] + context["delivery_scope"]["affected_matrix"],
        )
        self.assertEqual(context["direction_extension"]["schema_version"], "uios.approved-direction-extension/v0.2")
        self.assertIn(parent_docs[-1]["artifacts"][0], package["artifacts"])
        self.assertFalse((migrated / "direction-lock.json").exists())

    def test_builtin_taxonomy_has_executable_grammars_and_templates(self) -> None:
        taxonomy = json.loads((ROOT / "assets" / "style-taxonomy.json").read_text())
        self.assertEqual(VALIDATE_TAXONOMY(taxonomy), [])
        self.assertEqual(len(taxonomy["style_packs"]), 16)
        self.assertEqual(len(taxonomy["experience_templates"]), 14)
        baseline_pack_ids = {
            "quiet-precision",
            "editorial-signal",
            "expressive-utility",
            "dense-command-center",
            "warm-guidance",
            "tactile-spatial",
            "cinematic-focus",
            "civic-clarity",
            "playful-learning",
            "modular-showcase",
        }
        self.assertTrue(baseline_pack_ids.issubset({p["id"] for p in taxonomy["style_packs"]}))
        for pack in taxonomy["style_packs"]:
            self.assertEqual(
                set(pack["visual_grammar"]),
                {
                    "typography",
                    "color",
                    "geometry",
                    "surface",
                    "iconography",
                    "imagery",
                    "layout_rhythm",
                },
            )
            self.assertEqual(
                set(pack["interaction_grammar"]),
                {"feedback", "disclosure", "emphasis", "control_treatment"},
            )
            self.assertEqual(
                set(pack["motion_grammar"]),
                {"state", "navigation", "asynchronous", "reduced_motion", "avoid"},
            )
        for template in taxonomy["experience_templates"]:
            self.assertTrue(template["navigation_model"])
            self.assertTrue(template["flow_topology"])
            self.assertTrue(template["first_run_strategy"])
            self.assertTrue(template["expert_path"])
            self.assertTrue(template["recovery_pattern"])
            self.assertTrue(template["adaptive_rules"])

    def test_taxonomy_rejects_missing_or_empty_execution_guidance(self) -> None:
        taxonomy = json.loads((ROOT / "assets" / "style-taxonomy.json").read_text())
        missing = copy.deepcopy(taxonomy)
        del missing["style_packs"][0]["visual_grammar"]["typography"]
        self.assertTrue(
            any(
                "visual_grammar missing keys: typography" in error
                for error in VALIDATE_TAXONOMY(missing)
            )
        )

        empty = copy.deepcopy(taxonomy)
        empty["style_packs"][0]["motion_grammar"]["avoid"] = []
        empty["experience_templates"][0]["adaptive_rules"] = []
        errors = VALIDATE_TAXONOMY(empty)
        self.assertTrue(
            any("motion_grammar.avoid must not be empty" in error for error in errors)
        )
        self.assertTrue(
            any("adaptive_rules must be a non-empty array" in error for error in errors)
        )

    def test_mechanical_fast_path_freezes_and_activates_with_real_paths(self) -> None:
        design_run = self.init()
        first = run("validate", str(self.repo), "--run", "run-1", "--json")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        frozen = run("freeze", str(self.repo), "--run", "run-1")
        self.assertEqual(frozen.returncode, 0, frozen.stdout + frozen.stderr)
        release = run("validate", str(self.repo), "--run", "run-1", "--release")
        self.assertEqual(release.returncode, 0, release.stdout + release.stderr)
        activated = run("activate", str(self.repo), "--run", "run-1")
        self.assertEqual(activated.returncode, 0, activated.stdout + activated.stderr)
        active = json.loads(
            (self.repo / ".ui-os" / "design" / "active.json").read_text()
        )
        self.assertEqual(
            active["paths"]["direction_lock"], "runs/run-1/direction-lock.json"
        )
        self.assertTrue((design_run / "direction-lock.json").is_file())
        project = json.loads((self.repo / ".ui-os" / "project.json").read_text())
        self.assertEqual(
            project["design"]["active"]["direction_lock_sha256"],
            sha(design_run / "direction-lock.json"),
        )
        evidence = json.loads(
            (self.repo / ".ui-os" / "evidence" / "manifest.json").read_text()
        )
        self.assertEqual(evidence["schema_version"], "uios.evidence/v0.2")
        self.assertEqual(
            evidence["inputs"]["design_package_sha256"],
            project["design"]["active"]["design_package_sha256"],
        )

    def test_cas_import_and_tampering_are_detected(self) -> None:
        design_run = self.init()
        source = Path(self.temp.name) / "artifact.txt"
        source.write_text("real artifact")
        imported = run(
            "cas-import",
            str(self.repo),
            "--run",
            "run-1",
            "--file",
            str(source),
            "--source-tool",
            "test-renderer",
        )
        self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)
        ref = json.loads(imported.stdout)
        cas = design_run / ref["path"]
        self.assertEqual(sha(cas), ref["sha256"])
        attached = run(
            "attach",
            str(self.repo),
            "--run",
            "run-1",
            "--group",
            "visual",
            "--kind",
            "rendered_preview",
            "--file",
            str(source),
            "--surface",
            "home",
            "--state",
            "default",
        )
        self.assertEqual(attached.returncode, 0, attached.stdout + attached.stderr)
        cas.write_text("tampered")
        checked = run("validate", str(self.repo), "--run", "run-1")
        self.assertEqual(checked.returncode, 1)
        self.assertIn("artifact hash mismatch", checked.stdout)

    def test_symlink_cas_is_rejected(self) -> None:
        design_run = self.init()
        source = Path(self.temp.name) / "artifact.txt"
        source.write_text("real artifact")
        attached = run(
            "attach",
            str(self.repo),
            "--run",
            "run-1",
            "--group",
            "visual",
            "--kind",
            "rendered_preview",
            "--file",
            str(source),
        )
        artifact = json.loads(attached.stdout)
        cas = design_run / artifact["path"]
        external = Path(self.temp.name) / "external.txt"
        external.write_text("external")
        cas.unlink()
        os.symlink(external, cas)
        checked = run("validate", str(self.repo), "--run", "run-1")
        self.assertEqual(checked.returncode, 1)
        self.assertIn("symlink", checked.stdout.lower())

    def test_static_html_cannot_be_declared_executable(self) -> None:
        self.init("standard")
        source = Path(self.temp.name) / "prototype.html"
        source.write_text("<html><div>styled static screen</div></html>")
        result = run(
            "attach",
            str(self.repo),
            "--run",
            "run-1",
            "--group",
            "interaction",
            "--kind",
            "interactive_prototype",
            "--file",
            str(source),
            "--executable",
            "--flow",
            "primary",
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--prototype-manifest", result.stderr)

    def test_prototype_manifest_requires_real_actions(self) -> None:
        self.init("standard")
        source = Path(self.temp.name) / "prototype.html"
        source.write_text("<html><button>Continue</button></html>")
        manifest = Path(self.temp.name) / "prototype.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema_version": "uios.prototype-manifest/v0.4",
                    "flows": [
                        {"id": "primary", "states": ["start", "done"], "actions": []}
                    ],
                }
            )
            + "\n"
        )
        attached = run(
            "attach",
            str(self.repo),
            "--run",
            "run-1",
            "--group",
            "interaction",
            "--kind",
            "interactive_prototype",
            "--file",
            str(source),
            "--executable",
            "--flow",
            "primary",
            "--prototype-manifest",
            str(manifest),
            "--prototype-tool",
            "html",
        )
        self.assertEqual(attached.returncode, 0, attached.stdout + attached.stderr)
        checked = run("validate", str(self.repo), "--run", "run-1")
        self.assertEqual(checked.returncode, 1)
        self.assertIn("real transition", checked.stdout)

    def test_detached_action_manifest_cannot_make_static_html_executable(self) -> None:
        self.init("standard")
        source = Path(self.temp.name) / "prototype.html"
        source.write_text("<html><div>Static visual only</div></html>")
        manifest = Path(self.temp.name) / "prototype.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema_version": "uios.prototype-manifest/v0.4",
                    "flows": [
                        {
                            "id": "primary",
                            "states": ["start", "done"],
                            "actions": [
                                {
                                    "id": "continue",
                                    "from_state": "start",
                                    "to_state": "done",
                                    "input": "claimed button",
                                }
                            ],
                        }
                    ],
                }
            )
            + "\n"
        )
        attached = run(
            "attach",
            str(self.repo),
            "--run",
            "run-1",
            "--group",
            "interaction",
            "--kind",
            "interactive_prototype",
            "--file",
            str(source),
            "--executable",
            "--flow",
            "primary",
            "--prototype-manifest",
            str(manifest),
            "--prototype-tool",
            "html",
        )
        self.assertEqual(attached.returncode, 0, attached.stdout + attached.stderr)
        checked = run("validate", str(self.repo), "--run", "run-1")
        self.assertEqual(checked.returncode, 1)
        self.assertIn("lacks a real interactive control or behavior", checked.stdout)

    def test_plain_text_cannot_claim_high_fidelity_or_rendered_preview(self) -> None:
        self.init("standard")
        source = Path(self.temp.name) / "not-design.txt"
        source.write_text(
            "This is not an editable visual design or a rendered preview."
        )
        for kind, flag in (
            ("high_fidelity_source", "--editable"),
            ("rendered_preview", None),
        ):
            args = [
                "attach",
                str(self.repo),
                "--run",
                "run-1",
                "--group",
                "visual",
                "--kind",
                kind,
                "--file",
                str(source),
            ]
            if flag:
                args.append(flag)
            attached = run(*args)
            self.assertEqual(attached.returncode, 0, attached.stdout + attached.stderr)
        checked = run("validate", str(self.repo), "--run", "run-1")
        self.assertEqual(checked.returncode, 1)
        self.assertIn(
            "editable high_fidelity_source must be SVG, HTML, Figma, or Penpot",
            checked.stdout,
        )
        self.assertIn("rendered_preview must be a rendered image", checked.stdout)

    def test_self_asserted_retrieval_proof_without_source_manifest_and_review_is_rejected(
        self,
    ) -> None:
        design_run = self.init("standard")
        fake_ref = {
            "path": "objects/ff/" + "f" * 64,
            "sha256": "f" * 64,
            "size_bytes": 100,
            "media_type": "application/json",
            "source_tool": "self-assertion",
        }
        envelope = Path(self.temp.name) / "fake-research-receipt.json"
        envelope.write_text(
            json.dumps(
                {
                    "schema_version": "uios.research-receipt/v0.4",
                    "publisher_id": "example.com",
                    "locator": "https://example.com/current-style",
                    "content_sha256": "e" * 64,
                    "source_id": "source-a",
                    "source_artifact_ref": fake_ref,
                    "grounded_manifest_ref": fake_ref,
                    "research_review_ref": fake_ref,
                }
            )
            + "\n"
        )
        imported = run(
            "cas-import",
            str(self.repo),
            "--run",
            "run-1",
            "--file",
            str(envelope),
            "--source-tool",
            "test",
        )
        self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)
        envelope_ref = json.loads(imported.stdout)
        catalog_path = design_run / "catalog.json"
        catalog = json.loads(catalog_path.read_text())
        catalog["freshness"].update(
            {
                "status": "current",
                "researched_at": "2026-08-13T00:00:00Z",
                "triggers": ["on_use"],
                "source_receipts": [
                    {
                        "id": "source-a",
                        "publisher_id": "example.com",
                        "locator": "https://example.com/current-style",
                        "retrieved_at": "2026-08-13T00:00:00Z",
                        "content_sha256": "e" * 64,
                        "license": "linked-reference-only",
                        "research_manifest_ref": envelope_ref,
                    }
                ],
            }
        )
        catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")
        synced = run("sync", str(self.repo), "--run", "run-1")
        self.assertEqual(synced.returncode, 2)
        self.assertIn("missing required file", synced.stderr)
        self.assertIn("grounded_manifest_ref", synced.stderr)

    def test_design_token_kind_requires_dtcg_content(self) -> None:
        self.init()
        source = Path(self.temp.name) / "tokens.json"
        source.write_text('{"colors":{"primary":"blue"}}\n')
        attached = run(
            "attach",
            str(self.repo),
            "--run",
            "run-1",
            "--group",
            "handoff",
            "--kind",
            "design_tokens",
            "--file",
            str(source),
        )
        self.assertEqual(attached.returncode, 0, attached.stdout + attached.stderr)
        checked = run("validate", str(self.repo), "--run", "run-1")
        self.assertEqual(checked.returncode, 1)
        self.assertIn("DTCG", checked.stdout)

    def test_standard_fidelity_contract_is_a_valid_executable_design_fixture(
        self,
    ) -> None:
        fixture = self.standard_fidelity_fixture()
        design_run, context, catalog, style_fit, taxonomy, package, _contract = fixture
        errors = VALIDATE_PACKAGE(
            package,
            context,
            catalog,
            style_fit,
            taxonomy,
            self.repo,
            design_run,
            quality_gates=False,
        )
        self.assertEqual(errors, [])
        schema = json.loads(
            (ROOT / "schemas" / "design-package.schema.json").read_text()
        )
        self.assertEqual(
            schema["$defs"]["fidelity_contract"]["properties"]["schema_version"][
                "const"
            ],
            "uios.fidelity-contract/v0.5",
        )

    def test_fidelity_contract_reference_png_must_match_viewport_times_scale(
        self,
    ) -> None:
        fixture = self.standard_fidelity_fixture()
        contract = copy.deepcopy(fixture[-1])
        contract["environments"][0]["viewport"] = {"width": 3, "height": 3}
        errors = self.fidelity_errors(fixture, contract=contract)
        self.assertTrue(
            any("reference PNG dimensions" in error for error in errors), errors
        )

    def test_fidelity_contract_rejects_generic_preview_across_targets(self) -> None:
        fixture = self.standard_fidelity_fixture()
        contract = copy.deepcopy(fixture[-1])
        contract["cells"][1]["reference_artifact_id"] = contract["cells"][0][
            "reference_artifact_id"
        ]
        errors = self.fidelity_errors(fixture, contract=contract)
        self.assertTrue(
            any("cannot reuse a generic preview" in error for error in errors)
        )
        self.assertTrue(
            any("exactly the same target/surface/state" in error for error in errors)
        )

    def test_fidelity_contract_rejects_missing_state_cell(self) -> None:
        fixture = self.standard_fidelity_fixture()
        contract = copy.deepcopy(fixture[-1])
        contract["cells"].pop()
        errors = self.fidelity_errors(fixture, contract=contract)
        self.assertTrue(
            any("miss package target-state coverage" in error for error in errors)
        )
        self.assertTrue(any("cover every context target" in error for error in errors))

    def test_fidelity_contract_rejects_non_png_reference(self) -> None:
        fixture = self.standard_fidelity_fixture()
        package = copy.deepcopy(fixture[-2])
        package["artifacts"][0]["media_type"] = "image/jpeg"
        errors = self.fidelity_errors(fixture, package=package)
        self.assertTrue(
            any("reference preview must be image/png" in error for error in errors)
        )

    def test_fidelity_contract_rejects_loose_thresholds_and_full_canvas_mask(
        self,
    ) -> None:
        fixture = self.standard_fidelity_fixture()
        contract = copy.deepcopy(fixture[-1])
        policy = contract["comparison_policies"][0]
        policy["thresholds"]["changed_pixel_ratio"] = 0.006
        policy["thresholds"]["max_channel_delta"] = 25
        policy["thresholds"]["geometry_delta_logical_units"] = 0.51
        policy["thresholds"]["motion_duration_delta_ms"] = 18
        policy["thresholds"]["motion_frame_delta"] = 2
        policy["masks"] = [
            {
                "id": "everything",
                "reason": "hide the entire rendered canvas",
                "bounds": {"x": 0, "y": 0, "width": 1, "height": 1},
            }
        ]
        errors = self.fidelity_errors(fixture, contract=contract)
        for limit in ("0.005", "24", "0.5", "17", "1"):
            self.assertTrue(
                any(f"hard limit {limit}" in error for error in errors), errors
            )
        self.assertTrue(
            any("must not mask the full canvas" in error for error in errors)
        )

    def test_fidelity_contract_rejects_missing_lane_and_empty_assertion(self) -> None:
        fixture = self.standard_fidelity_fixture()
        contract = copy.deepcopy(fixture[-1])
        contract["cells"][0]["required_lanes"].remove("geometry")
        contract["cells"][0]["assertions"]["tokens"] = []
        errors = self.fidelity_errors(fixture, contract=contract)
        self.assertTrue(
            any(
                "complete fidelity lane set; missing: geometry" in error
                for error in errors
            )
        )
        self.assertTrue(
            any("tokens must be a non-empty array" in error for error in errors)
        )

    def test_fidelity_contract_rejects_unknown_reference(self) -> None:
        fixture = self.standard_fidelity_fixture()
        contract = copy.deepcopy(fixture[-1])
        contract["cells"][0]["reference_artifact_id"] = "unknown-preview"
        errors = self.fidelity_errors(fixture, contract=contract)
        self.assertTrue(
            any("references an unknown package artifact" in error for error in errors)
        )

    def test_fidelity_contract_becomes_stale_when_design_artifact_changes(self) -> None:
        fixture = self.standard_fidelity_fixture()
        package = copy.deepcopy(fixture[-2])
        preview = package["artifacts"][0]
        preview["sha256"] = "b" * 64
        preview["path"] = f"objects/bb/{'b' * 64}"
        errors = self.fidelity_errors(fixture, package=package)
        self.assertTrue(
            any("design_artifacts_sha256 is stale" in error for error in errors)
        )

    def test_fidelity_contract_rejects_missing_runtime_component_mapping(self) -> None:
        fixture = self.standard_fidelity_fixture()
        contract = copy.deepcopy(fixture[-1])
        contract["components"] = [
            item for item in contract["components"] if item["target"] != "android"
        ]
        errors = self.fidelity_errors(fixture, contract=contract)
        self.assertTrue(
            any("map design to runtime for target android" in error for error in errors)
        )
        self.assertTrue(any("component_id must map" in error for error in errors))

    def test_micro_mode_accepts_a_focused_fidelity_policy(self) -> None:
        fixture = self.standard_fidelity_fixture()
        contract = copy.deepcopy(fixture[-1])
        contract["release_policy"]["scope"] = "focused"
        for cell in contract["cells"]:
            cell["required_lanes"] = [
                "visual",
                "geometry",
                "semantic",
                "interaction",
                "focus",
            ]
        self.assertEqual(
            self.fidelity_errors(fixture, contract=contract, mode="micro"), []
        )

    def test_fidelity_contract_requires_capture_fps_and_motion_frame_count(
        self,
    ) -> None:
        fixture = self.standard_fidelity_fixture()

        missing_fps = copy.deepcopy(fixture[-1])
        del missing_fps["environments"][0]["capture_fps"]
        self.assertTrue(
            any(
                "environments[0] missing keys: capture_fps" in error
                for error in self.fidelity_errors(fixture, contract=missing_fps)
            )
        )

        missing_frame = copy.deepcopy(fixture[-1])
        del missing_frame["cells"][0]["assertions"]["motion"][0]["frame_count"]
        self.assertTrue(
            any(
                "motion[0] missing keys: frame_count" in error
                for error in self.fidelity_errors(fixture, contract=missing_frame)
            )
        )

        for invalid_fps in (0, -1, 360.1):
            with self.subTest(capture_fps=invalid_fps):
                contract = copy.deepcopy(fixture[-1])
                contract["environments"][0]["capture_fps"] = invalid_fps
                self.assertTrue(
                    any(
                        "capture_fps" in error
                        for error in self.fidelity_errors(fixture, contract=contract)
                    )
                )

        for invalid_frame_count in (-1, 1.5, True):
            with self.subTest(frame_count=invalid_frame_count):
                contract = copy.deepcopy(fixture[-1])
                contract["cells"][0]["assertions"]["motion"][0]["frame_count"] = (
                    invalid_frame_count
                )
                self.assertTrue(
                    any(
                        "frame_count must be a non-negative integer" in error
                        for error in self.fidelity_errors(fixture, contract=contract)
                    )
                )

    def test_fidelity_contract_requires_canonical_attestation_trust_root_hash(
        self,
    ) -> None:
        fixture = self.standard_fidelity_fixture()
        missing = copy.deepcopy(fixture[-1])
        del missing["release_policy"]["attestation_trust_root_sha256"]
        self.assertTrue(
            any(
                "release_policy missing keys: attestation_trust_root_sha256" in error
                for error in self.fidelity_errors(fixture, contract=missing)
            )
        )

        for invalid in ("c" * 63, "C" * 64, "z" * 64):
            with self.subTest(attestation_trust_root_sha256=invalid):
                contract = copy.deepcopy(fixture[-1])
                contract["release_policy"]["attestation_trust_root_sha256"] = invalid
                self.assertTrue(
                    any(
                        "attestation_trust_root_sha256 must be a lowercase sha256"
                        in error
                        for error in self.fidelity_errors(fixture, contract=contract)
                    )
                )

    def test_micro_package_cannot_authorize_without_fidelity_contract(self) -> None:
        fixture = self.standard_fidelity_fixture()
        design_run, context, catalog, style_fit, taxonomy, package, _contract = fixture
        context = copy.deepcopy(context)
        package = copy.deepcopy(package)
        context["mode"] = "micro"
        package["mode"] = "micro"
        package["artifacts"] = [
            artifact
            for artifact in package["artifacts"]
            if artifact["kind"] != "fidelity_contract"
        ]
        errors = VALIDATE_PACKAGE(
            package,
            context,
            catalog,
            style_fit,
            taxonomy,
            self.repo,
            design_run,
            quality_gates=True,
        )
        self.assertTrue(
            any(
                "micro/standard/deep handoff package requires exactly one valid fidelity_contract"
                in error
                for error in errors
            )
        )

    def test_review_command_is_read_only_for_package(self) -> None:
        design_run = self.init("standard")
        before = sha(design_run / "package.json")
        result = run(
            "review-receipt",
            str(self.repo),
            "--run",
            "run-1",
            "--reviewer",
            "independent-reviewer",
            "--reviewer-kind",
            "independent_ai",
            "--verdict",
            "changes_required",
            "--finding",
            "missing real package",
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("submit", result.stderr)
        self.assertEqual(sha(design_run / "package.json"), before)

    def test_standard_mode_does_not_pass_on_placeholders(self) -> None:
        self.init("standard")
        result = run("validate", str(self.repo), "--run", "run-1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("human style selection", result.stdout)
        self.assertIn("editable high_fidelity_source", result.stdout)
        self.assertIn("interactive_prototype", result.stdout)
        self.assertIn("fidelity_contract", result.stdout)


if __name__ == "__main__":
    unittest.main()
