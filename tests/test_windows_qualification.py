import copy
import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import test_windows_evidence as wx

spec = importlib.util.spec_from_file_location("win_qualification_test", wx.ROOT / "scripts/windows_qualification.py")
Q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(Q)


class PassiveEventTests(unittest.TestCase):
    def setUp(self):
        self.fixture = wx.ObservationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.request = self.fixture.request
        self.request.update(schema_version="uios.windows-probe-request/v0.11", event_duration_ms=1000)
        self.observed = self.fixture.observation
        self.observed.update(schema_version="uios.windows-probe-observation/v0.11", request_sha256=wx.F.sha_json(self.request))
        self.trace = {"schema_version": "uios.windows-passive-events/v0.11", "request_sha256": wx.F.sha_json(self.request),
                      "product_pid": 123, "requested_duration_ms": 1000, "measured_duration_ms": 1002,
                      "started_at_qpc": 1000, "qpc_frequency": 10000000, "foreground_before": {"hwnd": 42, "pid": 123},
                      "foreground_after": {"hwnd": 42, "pid": 123}, "events": [], "overflow": False,
                      "hooks_removed": True, "status": "observed", "error": None, "input_injected": False, **Q.FLAGS}

    def inspect(self):
        raw = Q.canonical(self.trace)
        (self.root / "events.json").write_bytes(raw)
        self.observed["passive_events"] = {"path": "events.json", "sha256": Q.digest(raw)}
        return self.fixture.inspect()

    def test_empty_idle_trace_is_not_focus_or_at_task_acceptance(self):
        result = self.inspect()
        self.assertTrue(result["raw_binding_checks_passed"])
        self.assertTrue(result["passive_event_trace"]["raw_event_binding_checks_passed"])
        self.assertFalse(result["passive_event_trace"]["task_acceptance"])
        self.assertFalse(result["passive_event_trace"]["semantic_focus_mapping_verified"])
        self.assertEqual(set(result["required_lane_gaps"]), wx.F.KNOWN_LANES)

    def test_missing_stale_partial_or_promoted_event_bytes_are_rejected(self):
        self.inspect()
        (self.root / "events.json").write_text("changed")
        with self.assertRaisesRegex(ValueError, "bytes changed"):
            wx.W.inspect_events(self.request, self.observed, self.root)
        original = copy.deepcopy(self.trace)
        for changed in [{"request_sha256": "b" * 64}, {"product_pid": 1}, {"hooks_removed": False},
                        {"overflow": True}, {"status": "failed"}, {"error": "provider failure"},
                        {"input_injected": True}, {"release_authoritative": True}, {"qpc_frequency": 0},
                        {"measured_duration_ms": 999}, {"requested_duration_ms": True}]:
            self.trace = dict(original, **changed)
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.inspect()

    def test_foreground_metadata_is_not_mapped_to_product_virtual_focus(self):
        event = {"sequence": 0, "event_id": 3, "kind": "foreground", "hwnd": 42, "owner_pid": 456,
                 "object_id": -4, "child_id": 0, "event_thread_id": 17,
                 "native_event_time_ms_uint32": 2**32 - 1, "callback_elapsed_ms": 500}
        self.trace["events"] = [event]
        self.assertEqual(self.inspect()["passive_event_trace"]["product_focus_events"], 0)
        for change in [{"sequence": 1}, {"callback_elapsed_ms": 1003}, {"event_id": 42},
                       {"event_id": 0x8005, "kind": "product_focus"}, {"native_event_time_ms_uint32": 2**32},
                       {"owner_pid": True}, {"extra_expected_action": "pass"}]:
            self.trace["events"] = [dict(event, **change)]
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.inspect()

    def test_versions_and_duration_cannot_silently_downgrade(self):
        for value in [True, 0, 999, 10001, None]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                wx.W.observation_schema(dict(self.request, event_duration_ms=value))
        with self.assertRaisesRegex(ValueError, "legacy"):
            wx.W.observation_schema(dict(self.request, schema_version="uios.windows-probe-request/v0.10"))


class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.package = self.root / "probe"
        self.package.mkdir()
        self.files = []
        for name in ["UIOSProbe.exe", "UIOSProbe.dll", "UIOSProbe.deps.json", "UIOSProbe.runtimeconfig.json"]:
            raw = ("unit fixture bytes " + name).encode()
            (self.package / name).write_bytes(raw)
            self.files.append({"path": name, "sha256": Q.digest(raw), "size_bytes": len(raw)})
        Q.save(self.package / "manifest.json", {"schema_version": "uios.probe-package/v0.10", "runtime": "win-x64", "files": self.files})
        self.manifest_sha = Q.digest(Q.read(self.package / "manifest.json"))
        self.source = {"schema_version": "uios.windows-probe-request/v0.10", "target": "windows", "provider": "tray", "pid": 123,
                       "contract_sha256": "a" * 64, "implementation_plan_sha256": "b" * 64, "nonce": "c" * 64,
                       "tray_identifier": {"name": " Fixture", "owner_hwnd": 456, "uid": 1000, "guid": None},
                       "selectors": {"components": [{"component_id": "tray", "runtime_locator": "immutable-native-tray", "provider": "explorer-uia", "match": {"name": " Fixture"}}], "environment_predicates": {}},
                       "expected_files": [{"path": "product.exe", "sha256": "d" * 64, "size_bytes": 3}], "samples": 1}
        self.source["expected_file_set_sha256"] = Q.digest(Q.canonical(self.source["expected_files"]))
        self.source["selector_binding_sha256"] = Q.digest(Q.canonical(self.source["selectors"]))
        self.request = self.root / "original.json"
        Q.save(self.request, self.source)
        self.suite = self.root / "suite"
        self.args = SimpleNamespace(package=self.package, manifest_sha256=self.manifest_sha, request=self.request, output=self.suite)

    def test_derived_suite_preserves_source_and_negative_mutation_is_exact(self):
        before = self.request.read_bytes()
        result = Q.prepare(self.args)
        self.assertEqual(set(result["cases"]), Q.CASES)
        self.assertEqual(self.request.read_bytes(), before)
        for case in Q.CASES:
            _, source, c, _ = Q.suite_case(self.suite, case, self.package, self.manifest_sha)
            self.assertEqual(source, self.source)
            request = Q.load(self.suite / c["request"])
            self.assertNotEqual(request["nonce"], source["nonce"])
            self.assertEqual(request["contract_sha256"], source["contract_sha256"])
            self.assertEqual(request["selectors"], source["selectors"])
            self.assertEqual(request["implementation_plan_sha256"], source["implementation_plan_sha256"])
        with self.assertRaises(FileExistsError):
            Q.prepare(self.args)
        self.assertFalse(result["release_authoritative"])

    def test_package_or_suite_tampering_cannot_change_executable_or_oracle(self):
        Q.prepare(self.args)
        path = self.suite / "wrong-name.request.json"
        request = Q.load(path)
        request["pid"] = 999
        path.write_bytes(Q.canonical(request))
        with self.assertRaisesRegex(ValueError, "mutation"):
            Q.suite_case(self.suite, "baseline", self.package, self.manifest_sha)
        (self.package / "unexpected.dll").write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "extra"):
            Q.package_check(self.package, self.manifest_sha)
        (self.package / "unexpected.dll").unlink()
        (self.package / "UIOSProbe.dll").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "bytes differ"):
            Q.package_check(self.package, self.manifest_sha)

    def negative_fixture(self, case, primary, *, exit_code=1):
        suite, _, c, _ = Q.suite_case(self.suite, case, self.package, self.manifest_sha)
        output = self.root / (case + "-result")
        output.mkdir()
        observed = output / "observed"
        observed.mkdir()
        req = Q.load(self.suite / c["request"])
        Q.save(output / "request.json", req)
        rows = [{"schema_version": "uios.probe-diagnostic/v0.10.1", "sequence": i, "elapsed_ms": i,
                 "stage": stage, "details": detail, **Q.FLAGS}
                for i, (stage, detail) in enumerate([
                    ("request.bound", {"request_sha256": c["request_sha256"]}),
                    ("uia.search_result", {"complete": True, "exact_matches": 0}), ("probe.failed", primary)])]
        raw = b"".join(Q.canonical(r) for r in rows)
        (observed / "diagnostics.jsonl").write_bytes(raw)
        Q.save(observed / "error.json", {"schema_version": "uios.probe-failure/v0.10.2", "context": {"request_sha256": c["request_sha256"]},
                                        "diagnostics_closed": True, "diagnostics_sha256": Q.digest(raw), "primary_error": primary, "secondary_errors": [], **Q.FLAGS})
        Q.save(output / "run.json", {"schema_version": "uios.windows-qualification-run/v0.11", "case_id": case, "suite_sha256": Q.digest(Q.canonical(suite)),
                                    "request_sha256": c["request_sha256"], "probe_manifest_sha256": self.manifest_sha, "exit_code": exit_code,
                                    "elapsed_ms": 1000, "start_delay_ms": 0,
                                    "runner_timeout": False, "foreground_before": 42, "foreground_after": 42, **Q.FLAGS})
        files = [{"path": p.relative_to(output).as_posix(), "sha256": Q.digest(Q.read(p)), "size_bytes": p.stat().st_size} for p in output.rglob("*") if p.is_file()]
        Q.save(output / "collection.json", {"schema_version": "uios.qualification-collection/v0.11", "files": files, **Q.FLAGS})
        return SimpleNamespace(suite=self.suite, case=case, output=output, package=self.package, manifest_sha256=self.manifest_sha)

    def test_specific_native_negative_reason_required_not_any_exit_one(self):
        Q.prepare(self.args)
        good = self.negative_fixture("wrong-name", {"type": "TrayMatchException", "message": "no exact matches"})
        result = Q.inspect_case(good)
        self.assertTrue(result["raw_case_behavior_matched"])
        self.assertFalse(result["all_lane_broker_qualified"])
        self.assertEqual(result["independent_qualification"], "pending")
        wrong = self.negative_fixture("stale-file", {"type": "IOException", "message": "locked desktop"})
        self.assertFalse(Q.inspect_case(wrong)["raw_case_behavior_matched"])
        (good.output / "observed/diagnostics.jsonl").write_text("tampered")
        with self.assertRaisesRegex(ValueError, "bytes changed"):
            Q.inspect_case(good)

    def test_non_windows_execution_fails_before_creating_output(self):
        if Q.os.name == "nt":
            self.skipTest("host-only guard fixture")
        with self.assertRaisesRegex(ValueError, "requires Windows"):
            Q.run_case(SimpleNamespace(output=self.root / "never-created"))
        self.assertFalse((self.root / "never-created").exists())

    def test_expected_positive_native_failure_preserves_original_error_not_missing_file(self):
        Q.prepare(self.args)
        failed = self.negative_fixture("baseline", {"type": "COMException", "message": "fixture DXGI access lost", "hresult": -2005270490})
        result = Q.inspect_case(failed)
        self.assertFalse(result["raw_case_behavior_matched"])
        self.assertEqual(result["failure_classification"], "native_observation_unavailable")
        self.assertTrue(result["detail"]["producer_failure_reported"])
        self.assertIn("fixture DXGI access lost", str(result["detail"]["terminal_errors"]))
        self.assertFalse(result["release_eligible"])


if __name__ == "__main__":
    unittest.main()
