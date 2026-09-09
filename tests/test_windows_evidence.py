from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

import test_fidelity as fx

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "win_evidence_test", ROOT / "scripts/windows_evidence.py"
)
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)
F = W.module("fidelity")


def compiled_class(method="probe", literal="ApplicationScope.TrayView"):
    def u2(v):
        return struct.pack(">H", v)

    def utf(s):
        b = s.encode("utf-8")
        return b"\x01" + u2(len(b)) + b

    pool = [
        utf("fixture/Example"),
        b"\x07" + u2(1),
        utf("java/lang/Object"),
        b"\x07" + u2(3),
        utf(method),
        utf("()V"),
        utf(literal),
    ]
    return (
        b"\xca\xfe\xba\xbe"
        + u2(0)
        + u2(65)
        + u2(8)
        + b"".join(pool)
        + b"".join(u2(v) for v in [0x0421, 2, 4, 0, 0, 1, 0x0401, 5, 6, 0, 0])
    )


class SymbolsTests(unittest.TestCase):
    def test_indexes_actual_declaration_not_literal_text(self):
        rows = W.class_symbols(compiled_class())
        self.assertEqual([v["symbol"] for v in rows], ["fixture.Example#probe()V"])
        self.assertEqual(rows[0]["class_major"], 65)
        self.assertNotIn("TrayView", json.dumps(rows))

    def test_rejects_source_bad_constant_tag_truncation_and_trailing_bytes(self):
        raw = compiled_class()
        for data in [
            b"class Example { void probe(); }",
            raw[:18],
            raw + b"fake",
            raw[:10] + b"\x7f" + raw[11:],
        ]:
            with self.subTest(data=data[:12]), self.assertRaises(ValueError):
                W.class_symbols(data)

    def test_non_ascii_declaration_decodes_correctly(self):
        self.assertEqual(
            W.class_symbols(compiled_class(method="读取"))[0]["method"], "读取"
        )

    def test_jar_hash_exact_match_and_multi_release_ambiguity(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "fixture.jar"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("fixture/Example.class", compiled_class())
            args = SimpleNamespace(
                jar=p,
                sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                query=None,
                match="fixture.Example#probe()V",
            )
            result = W.jar_symbols(args)
            self.assertTrue(result["unique_exact_declaration"])
            self.assertFalse(result["runtime_component_binding_verified"])
            args.sha256 = "a" * 64
            with self.assertRaisesRegex(ValueError, "SHA256"):
                W.jar_symbols(args)
            with zipfile.ZipFile(p, "a") as z:
                z.writestr(
                    "META-INF/versions/21/fixture/Example.class", compiled_class()
                )
            args.sha256 = hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertFalse(W.jar_symbols(args)["unique_exact_declaration"])


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.selectors = {
            "components": [
                {
                    "component_id": "search",
                    "runtime_locator": "frozen-locator",
                    "provider": "jab",
                    "match": {"name": "search", "focused": True},
                }
            ],
            "environment_predicates": {"dpi": 144},
        }
        self.request = {
            "schema_version": "uios.windows-probe-request/v0.10",
            "run_id": "fixture",
            "cell_id": "fixture-cell",
            "nonce": "a" * 64,
            "pid": 123,
            "samples": 1,
            "expected_files": [
                {"path": "app.exe", "size_bytes": 3, "sha256": "a" * 64}
            ],
            "selectors": self.selectors,
        }
        self.request["expected_file_set_sha256"] = F.sha_json(
            self.request["expected_files"]
        )
        self.request["selector_binding_sha256"] = F.sha_json(self.selectors)
        (self.root / "frame-000.png").write_bytes(fx.png(1, 1, [(2, 3, 4, 255)]))
        self.frame = {
            "sample": 0,
            "elapsed_ms": 20,
            "frame_path": "frame-000.png",
            "frame_sha256": F.sha_file(self.root / "frame-000.png"),
            "bounds": {"width": 1, "height": 1},
            "semantics": {
                "provider": "jab",
                "status": "observed",
                "nodes": [{"path": "0.1", "name": "search", "focused": True}],
            },
            "environment": {"dpi": 144},
        }
        self.observation = {
            "schema_version": "uios.windows-probe-observation/v0.10",
            "request": self.request,
            "request_sha256": F.sha_json(self.request),
            "process": {"pid": 123},
            "measured_file_set_sha256": self.request["expected_file_set_sha256"],
            "frames": [self.frame],
            "release_authoritative": False,
            "machine_parity_passed": False,
            "release_eligible": False,
        }
        self.args = SimpleNamespace(
            request=self.root / "request.json",
            observation=self.root / "observation.json",
        )

    def inspect(self):
        self.args.request.write_bytes(F.canonical_bytes(self.request))
        self.args.observation.write_bytes(F.canonical_bytes(self.observation))
        return W.inspect(self.args)

    def test_bound_unique_raw_selector_does_not_promote_any_release_lane(self):
        result = self.inspect()
        self.assertTrue(result["raw_binding_checks_passed"])
        self.assertEqual(set(result["required_lane_gaps"]), F.KNOWN_LANES)
        self.assertFalse(result["signature_verified"])
        self.assertFalse(result["physical_font_binding_verified"])
        self.assertFalse(result["release_eligible"])

    def test_uia_pane_cannot_substitute_for_jab_or_explorer_provider(self):
        self.frame["semantics"]["provider"] = "uia"
        self.assertFalse(self.inspect()["raw_binding_checks_passed"])

    def test_ambiguous_missing_unfocused_partial_selectors_reject(self):
        original = copy.deepcopy(self.frame)
        mutations = [
            lambda: self.frame["semantics"]["nodes"].append(
                dict(self.frame["semantics"]["nodes"][0])
            ),
            lambda: self.frame["semantics"].update(nodes=[]),
            lambda: self.frame["semantics"]["nodes"][0].update(focused=False),
            lambda: self.frame["semantics"].update(status="partial"),
        ]
        for mutation in mutations:
            self.frame.clear()
            self.frame.update(copy.deepcopy(original))
            mutation()
            self.assertFalse(self.inspect()["raw_binding_checks_passed"])

    def test_unknown_environment_or_bool_integer_alias_does_not_match(self):
        for value in [None, 96, True, "144"]:
            with self.subTest(value=value):
                self.frame["environment"]["dpi"] = value
                self.assertFalse(self.inspect()["raw_binding_checks_passed"])

    def test_changed_frame_nonce_pid_bounds_and_pass_flag_reject(self):
        self.inspect()
        (self.root / "frame-000.png").write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "bytes"):
            self.inspect()
        (self.root / "frame-000.png").write_bytes(fx.png(1, 1, [(2, 3, 4, 255)]))
        self.observation["request_sha256"] = "e" * 64
        with self.assertRaisesRegex(ValueError, "nonce"):
            self.inspect()
        self.observation["request_sha256"] = F.sha_json(self.request)
        self.observation["process"]["pid"] = 321
        with self.assertRaisesRegex(ValueError, "PID"):
            self.inspect()
        self.observation["process"]["pid"] = 123
        self.frame["bounds"]["width"] = 2
        with self.assertRaisesRegex(ValueError, "dimensions"):
            self.inspect()
        self.frame["bounds"]["width"] = 1
        self.observation["release_authoritative"] = True
        with self.assertRaisesRegex(ValueError, "formal"):
            self.inspect()

    def test_selector_map_preserves_frozen_component_set_and_locator(self):
        W.validate_selectors(
            self.selectors,
            [{"semantic_id": "search", "runtime_locator": "frozen-locator"}],
        )
        with self.assertRaisesRegex(ValueError, "preserve exactly"):
            W.validate_selectors(
                self.selectors,
                [{"semantic_id": "search", "runtime_locator": "other-locator"}],
            )
        for change in [
            {"exec": "fake"},
            {"focused": True},
            {"name": "search", "focused": None},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                W.validate_selectors(
                    {
                        "components": [
                            dict(self.selectors["components"][0], match=change)
                        ],
                        "environment_predicates": {},
                    }
                )

    def test_duplicate_json_keys_cannot_hide_changed_scope(self):
        self.args.request.write_text('{"pid":1,"pid":2}')
        with self.assertRaisesRegex(ValueError, "duplicate"):
            W.load(self.args.request)

    def test_visual_compare_uses_frozen_zero_threshold_and_never_resizes(self):
        reference = self.root / "reference.png"
        reference.write_bytes((self.root / "frame-000.png").read_bytes())
        snapshot = self.root / ".ui-os/fidelity/runs/fixture/contract.json"
        snapshot.parent.mkdir(parents=True)
        cell = {
            "target": "windows",
            "surface": "main",
            "state": "ready",
            "environment_id": "env",
            "assertions": {"semantic_nodes": [{"id": "search"}]},
        }
        snapshot.write_bytes(
            F.canonical_bytes(
                {
                    "cells": [cell],
                    "components": [
                        {
                            "target": "windows",
                            "semantic_id": "search",
                            "runtime_locator": "frozen-locator",
                        }
                    ],
                }
            )
        )
        self.request.update(
            implementation_plan_sha256="a" * 64,
            contract_sha256=F.sha_file(snapshot),
            cell_id=F.contract_cell_id(cell),
        )
        self.observation["request_sha256"] = F.sha_json(self.request)
        order = {
            "cell_id": self.request["cell_id"],
            "reference": {"path": "reference.png", "sha256": F.sha_file(reference)},
            "environment": {"viewport": {"width": 1, "height": 1}, "scale": 1},
            "comparison_policy": {
                "mode": "exact",
                "masks": [],
                "thresholds": {"max_channel_delta": 0, "changed_pixel_ratio": 0},
            },
        }
        args = SimpleNamespace(**vars(self.args), repo=str(self.root), run="fixture")
        native = W.module
        with (
            patch.object(
                F,
                "ensure_implementation_plan",
                return_value=({"work_orders": [order]}, "a" * 64),
            ),
            patch.object(
                W,
                "module",
                side_effect=lambda name: F if name == "fidelity" else native(name),
            ),
        ):
            self.inspect()
            result = W.compare(args)
            self.assertTrue(result["raw_visual_comparison_passed"])
            self.assertFalse(result["machine_parity_passed"])
            self.selectors["components"][0]["runtime_locator"] = "invented-locator"
            self.request["selector_binding_sha256"] = F.sha_json(self.selectors)
            self.observation["request_sha256"] = F.sha_json(self.request)
            self.inspect()
            with self.assertRaisesRegex(ValueError, "preserve exactly"):
                W.compare(args)
            self.selectors["components"][0]["runtime_locator"] = "frozen-locator"
            self.request["selector_binding_sha256"] = F.sha_json(self.selectors)
            candidate = snapshot.parent / "candidate.json"
            candidate.write_bytes(b"{}")
            self.request["candidate_sha256"] = F.sha_file(candidate)
            self.observation["request_sha256"] = F.sha_json(self.request)
            self.inspect()
            self.assertTrue(W.compare(args)["raw_visual_comparison_passed"])
            candidate.write_bytes(b'{"changed":true}')
            with self.assertRaisesRegex(ValueError, "candidate changed"):
                W.compare(args)
            candidate.write_bytes(b"{}")
            (self.root / "frame-000.png").write_bytes(fx.png(1, 1, [(3, 3, 4, 255)]))
            self.frame["frame_sha256"] = F.sha_file(self.root / "frame-000.png")
            self.inspect()
            self.assertFalse(W.compare(args)["raw_visual_comparison_passed"])
            (self.root / "frame-000.png").write_bytes(
                fx.png(2, 1, [(2, 3, 4, 255)] * 2)
            )
            self.frame["frame_sha256"] = F.sha_file(self.root / "frame-000.png")
            self.frame["bounds"]["width"] = 2
            self.inspect()
            mismatch = W.compare(args)
            self.assertFalse(mismatch["raw_visual_comparison_passed"])
            self.assertEqual(
                mismatch["samples"][0]["metrics"]["reason"], "dimension_mismatch"
            )
            snapshot.write_bytes(b'{"changed":true}')
            with self.assertRaisesRegex(ValueError, "snapshot"):
                W.compare(args)


class PrepareTests(unittest.TestCase):
    def test_prepare_uses_immutable_work_order_and_preserves_legacy_payload(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            contract_dir = root / ".ui-os/fidelity/runs/run"
            contract_dir.mkdir(parents=True)
            cell = {
                "target": "windows",
                "surface": "main",
                "state": "ready",
                "environment_id": "env",
                "assertions": {"semantic_nodes": [{"id": "search"}]},
            }
            comp = {
                "target": "windows",
                "semantic_id": "search",
                "runtime_locator": "frozen-locator",
            }
            (contract_dir / "contract.json").write_text(
                json.dumps({"cells": [cell], "components": [comp]})
            )
            bindings = {
                "components": [
                    {
                        "component_id": "search",
                        "runtime_locator": "frozen-locator",
                        "provider": "jab",
                        "match": {"name": "search"},
                    }
                ],
                "environment_predicates": {},
            }
            bp = root / "bindings.json"
            bp.write_text(json.dumps(bindings))
            args = SimpleNamespace(
                repo=str(root),
                run="run",
                cell=F.contract_cell_id(cell),
                build=str(root),
                executable="app.exe",
                guest_build_path="C:\\qa",
                output=root / "request.json",
                bindings=bp,
                pid=123,
                hwnd=456,
                samples=1,
                interval_ms=200,
                bridge="bridge.dll",
                provider="jab",
                tray_identifier=None,
                tray_name=None,
                font_file=["os-fonts/segoeui.ttf"],
            )
            authority = W.module("authority")
            payload = {
                "schema_version": "uios.windows-native-request/v0.9",
                "expected_files": [{"path": "app.exe"}, {"path": "bridge.dll"}],
            }
            native = W.module
            with (
                patch.object(
                    authority,
                    "native_request_payload",
                    return_value=copy.deepcopy(payload),
                ),
                patch.object(
                    F,
                    "ensure_implementation_plan",
                    return_value=(
                        {
                            "work_orders": [
                                {"cell_id": args.cell, "work_order_sha256": "a" * 64}
                            ]
                        },
                        "a" * 64,
                    ),
                ),
                patch.object(
                    W,
                    "module",
                    side_effect=lambda name: (
                        F
                        if name == "fidelity"
                        else authority
                        if name == "authority"
                        else native(name)
                    ),
                ),
            ):
                result = W.prepare(args)
                self.assertFalse(result["release_eligible"])
                self.assertEqual(W.load(args.output)["provider"], "jab")
                self.assertEqual(
                    payload["schema_version"], "uios.windows-native-request/v0.9"
                )
                with self.assertRaises(FileExistsError):
                    W.prepare(args)
                tray_path = root / "tray.json"
                tray_path.write_text(
                    json.dumps(
                        {
                            "owner_hwnd": 456,
                            "uid": 1,
                            "guid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                            "name": "fixture",
                        }
                    )
                )
                args.provider = "tray"
                args.tray_identifier = tray_path
                with self.assertRaisesRegex(ValueError, "GUID ignores HWND"):
                    W.prepare(args)


if __name__ == "__main__":
    unittest.main()
