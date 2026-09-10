import copy
from types import SimpleNamespace
import unittest
from unittest import mock

import test_windows_evidence as wx

J = wx.W.module("windows_jab_trace")
B = wx.W.module("windows_broker")
Q = wx.W.module("windows_qualification")


class JabTraceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = wx.ObservationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root, self.request, self.observed = (
            self.fixture.root,
            self.fixture.request,
            self.fixture.observation,
        )
        self.request.update(
            schema_version="uios.windows-probe-request/v0.14",
            provider="jab",
            hwnd=44,
            samples=1,
            font_files=[],
            jab_trace={"duration_ms": 1000},
        )
        self.rows = []
        self.clock = 1000000
        self.calls = 0
        self.queries = 0
        self.add(
            "header",
            dict(
                request_sha256=wx.F.sha_json(self.request),
                pid=self.request["pid"],
                hwnd=44,
                duration_ms=1000,
                qpc_frequency=1000,
                max_events=64,
                max_queries=512,
                poll_ms=250,
                max_poll_gap_ms=500,
                physical_font_file_binding_verified=False,
                glyph_identity_verified=False,
                rendered_resource_binding_verified=False,
                at_speech_observed=False,
                input_injected=False,
            ),
        )
        self.add("load_begin", {})
        self.add("load_end", {})
        self.call("getAccessibleContextFromHWND", 1)
        self.call("getTopLevelObject", 20)
        self.call("getHWNDFromAccessibleContext", 44)
        self.add(
            "target",
            dict(
                vm_id=7,
                hwnd=44,
                owner_thread_id=1,
                root_jobject64_hex="0" * 15 + "a",
                top_jobject64_hex="0" * 14 + "14",
            ),
        )
        for name in J.SETTERS.values():
            self.call(name, None)
        self.add(
            "callbacks_registered",
            dict(
                setters_returned=list(J.SETTERS.values()), provider_acknowledged=False
            ),
        )
        self.add("window_start", {})
        for poll in range(4):
            focus_call = self.calls
            self.call("getAccessibleContextWithFocus", 1)
            self.add(
                "focus_sample",
                dict(
                    poll_sequence=poll,
                    focus_call_id=focus_call,
                    api_return=1,
                    status="no_focus",
                    vm_id=7,
                    context_jobject64_hex="0" * 16,
                    is_same_previous_api_return=None,
                ),
            )
            self.add("heartbeat", {})
            self.clock += 250
        self.add("window_end", {})
        self.add("pre_unsubscribe_drain_begin", {})
        self.add(
            "pre_unsubscribe_drain_end", dict(upstream_queue_drained_verified=False)
        )
        for name in reversed(J.SETTERS.values()):
            self.call(name, None, True)
        self.call("releaseJavaObject", None, True)
        self.call("releaseJavaObject", None, True)
        self.add(
            "terminal",
            dict(
                completed=True,
                window_completed=True,
                primary_error=None,
                cleanup_errors=[],
                events=0,
                foreign_vm_events=0,
                focus_samples=4,
                query_calls=self.queries,
                unregistration_calls_returned=True,
                all_callback_delivery_verified=False,
                upstream_queue_drained_verified=False,
                global_reference_cleanup_verified=False,
                at_task_passed=False,
                product_paint_verified=False,
            ),
        )

    def add(self, kind, data):
        self.rows.append(
            dict(
                schema_version="uios.jab-trace-record/v0.14",
                sequence=len(self.rows),
                qpc=self.clock,
                kind=kind,
                data=data,
                release_authoritative=False,
                machine_parity_passed=False,
                release_eligible=False,
            )
        )

    def call(self, api, value, cleanup=False):
        self.add("call_begin", dict(call_id=self.calls, api=api, cleanup=cleanup))
        self.add("call_end", dict(call_id=self.calls, api=api, return_value=value))
        self.calls += 1
        self.queries += not cleanup

    def write(self, observed=True, suffix=b""):
        path = self.root / "jab-trace.jsonl"
        path.write_bytes(b"".join(wx.F.canonical_bytes(r) for r in self.rows) + suffix)
        self.observed.update(
            schema_version="uios.windows-probe-observation/v0.14",
            capture_kind="jab_trace_no_pixels",
            frames=[],
            font_inventory=[],
            request=copy.deepcopy(self.request),
            request_sha256=wx.F.sha_json(self.request),
            jab_trace={"path": "jab-trace.jsonl", "sha256": wx.F.sha_file(path)},
        )
        return J.inspect(
            self.request, self.observed if observed else None, self.root, wx.F
        )

    def test_idle_collection_is_not_callback_at_font_or_visual_acceptance(self):
        result = self.write()
        self.assertTrue(result["collection_completed"])
        self.assertEqual(result["callback_count"], 0)
        self.assertEqual(result["focus_unavailable_samples"], 4)
        for key in (
            "physical_font_file_binding_verified",
            "glyph_identity_verified",
            "global_reference_cleanup_verified",
            "at_task_passed",
            *J.FLAGS,
        ):
            self.assertIs(result[key], False)
        projection = B.lane_measurements(self.request, self.observed, result, "a" * 64)
        self.assertEqual(
            projection["schema_version"], "uios.windows-lane-measurements/v0.14"
        )
        self.assertEqual(projection["lanes"]["visual"]["status"], "unavailable")
        self.assertTrue(
            all(not lane["lane_acceptance"] for lane in projection["lanes"].values())
        )

    def test_rejects_version_profile_mix_and_bool_aliases(self):
        for change in (
            {"samples": True},
            {"pid": True},
            {"hwnd": True},
            {"provider": "tray"},
            {"font_files": ["os-fonts/a.ttf"]},
            {"presentation_capture": {}},
            {"event_duration_ms": None},
            {"schema_version": "uios.windows-probe-request/v0.13"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                wx.W.observation_schema({**self.request, **change})

    def test_rejects_missing_registration_unregistration_end_and_heartbeat(self):
        original = copy.deepcopy(self.rows)
        for kind in ("callbacks_registered", "window_start", "window_end", "heartbeat"):
            self.rows = [r for r in copy.deepcopy(original) if r["kind"] != kind]
            for i, r in enumerate(self.rows):
                r["sequence"] = i
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.write()

    def test_rejects_raw_claim_promotion_and_timestamp_shortening(self):
        original = copy.deepcopy(self.rows)
        for mutate in (
            lambda: self.rows[-1]["data"].update(
                global_reference_cleanup_verified=True
            ),
            lambda: self.rows[-1].update(release_eligible=True),
            lambda: self.rows[0]["data"].update(pid=True),
            lambda: self.rows[-1]["data"].update(focus_samples=True),
            lambda: [r.update(qpc=1000001) for r in self.rows if r["qpc"] > 1000000],
        ):
            self.rows = copy.deepcopy(original)
            mutate()
            with self.assertRaises(ValueError):
                self.write()

    def test_actual_focus_call_and_window_coverage_are_required(self):
        original = copy.deepcopy(self.rows)
        first_call = next(r for r in original if r["kind"] == "focus_sample")["data"][
            "focus_call_id"
        ]
        for case in (
            "wrong-call",
            "late-pump",
            "late-first",
            "long-gap",
            "missing-tail",
            "late-snapshot",
        ):
            self.rows = copy.deepcopy(original)
            if case == "wrong-call":
                next(r for r in self.rows if r["kind"] == "focus_sample")["data"][
                    "focus_call_id"
                ] = first_call - 1
            else:
                for r in self.rows:
                    if (
                        case == "late-pump"
                        and r["qpc"] >= 1000000
                        and r["sequence"]
                        > next(
                            x["sequence"]
                            for x in self.rows
                            if x["kind"] == "window_start"
                        )
                    ):
                        r["qpc"] += 1100
                    elif (
                        case == "late-first"
                        and 1000000 <= r["qpc"] < 1001000
                        and r["sequence"]
                        > next(
                            x["sequence"]
                            for x in self.rows
                            if x["kind"] == "window_start"
                        )
                    ):
                        r["qpc"] = 1000600 + (r["qpc"] - 1000000) // 4
                    elif case == "long-gap" and 1000250 <= r["qpc"] < 1001000:
                        r["qpc"] = {
                            1000250: 1000600,
                            1000500: 1000750,
                            1000750: 1000900,
                        }[r["qpc"]]
                    elif case == "missing-tail" and 1000000 <= r["qpc"] < 1001000:
                        r["qpc"] = 1000000 + (r["qpc"] - 1000000) // 4
                    elif (
                        case == "late-snapshot"
                        and r["qpc"] >= 1000750
                        and not (
                            r["kind"] == "call_begin"
                            and r["data"].get("api") == "getAccessibleContextWithFocus"
                        )
                    ):
                        r["qpc"] = max(r["qpc"], 1001100)
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.write()

    def test_pending_native_call_and_partial_write_remain_failure_evidence(self):
        self.rows = self.rows[
            : next(i for i, r in enumerate(self.rows) if r["kind"] == "focus_sample")
            - 1
        ]
        result = self.write(False, b'{"partial":')
        self.assertFalse(result["collection_completed"])
        self.assertEqual(
            result["last_pending_call"]["api"], "getAccessibleContextWithFocus"
        )
        self.assertGreater(result["unterminated_tail_bytes"], 0)
        with self.assertRaises(ValueError):
            self.write(True, b'{"partial":')

    def test_no_pixels_or_unbound_attachment_permitted(self):
        self.write()
        for field, value in (
            ("frames", [{}]),
            ("font_inventory", [{}]),
            ("motion_capture", {}),
            ("jab_trace", {"path": "other.jsonl", "sha256": "a" * 64}),
        ):
            observed = {**self.observed, field: value}
            with self.subTest(field=field), self.assertRaises(ValueError):
                J.inspect(self.request, observed, self.root, wx.F)

    def test_text_units_not_glyphs_and_failed_api_cannot_reuse_attributes(self):
        facts = dict(
            char_count=4,
            caret_index=2,
            positions=[
                dict(utf16_index=0, attributes_api_return=0, rect_api_return=0),
                dict(utf16_index=2, attributes_api_return=0, rect_api_return=0),
            ],
        )
        J.raw_bounds(facts)
        facts["positions"][0]["attributes"] = {"font_family": "old cached font"}
        with self.assertRaisesRegex(ValueError, "reused"):
            J.raw_bounds(facts)

    def test_bound_snapshot_cannot_swap_window_or_source(self):
        b = dict(
            vm_id=7,
            context_jobject64_hex="0" * 14 + "1e",
            status="bound",
            hwnd=44,
            same_top_api_return=1,
        )
        value = dict(binding=b, atomic_snapshot=False, context_api_return=0)
        J.snapshot(value, 7, 44, "0" * 14 + "1e")
        for key, replacement in (
            ("hwnd", 45),
            ("vm_id", True),
            ("context_jobject64_hex", "0" * 16),
            ("same_top_api_return", 0),
        ):
            altered = copy.deepcopy(value)
            altered["binding"][key] = replacement
            with self.subTest(key=key), self.assertRaises(ValueError):
                J.snapshot(altered, 7, 44, "0" * 14 + "1e")

    def test_text_summary_cannot_override_raw_api_failures(self):
        valid = dict(
            text_info_api_return=1,
            char_count=1,
            caret_index=0,
            index_at_point=0,
            post_text_info_api_return=1,
            post_char_count=1,
            post_caret_index=0,
            positions=[
                dict(
                    utf16_index=0,
                    attributes_api_return=1,
                    rect_api_return=1,
                    attributes={},
                    character_rect=dict(
                        x=0, y=0, width=7, height=16, availability="reported"
                    ),
                )
            ],
            status="reported_sample_only",
        )
        self.assertEqual(J.text_probe_status(valid), "reported_sample_only")
        for case in (
            "attrs-false",
            "rect-false",
            "negative-rect",
            "post-false",
            "post-changed",
            "first-false",
            "invalid-info",
        ):
            value = copy.deepcopy(valid)
            if case in {"attrs-false", "rect-false"}:
                prefix, field = (
                    ("attributes", "attributes")
                    if case == "attrs-false"
                    else ("rect", "character_rect")
                )
                value["positions"][0][prefix + "_api_return"] = 0
                value["positions"][0].pop(field)
                status = "partial"
            elif case == "negative-rect":
                value["positions"][0]["character_rect"].update(
                    width=-1, availability="unavailable_or_invalid_reported"
                )
                status = "partial"
            elif case == "post-false":
                value.update(
                    post_text_info_api_return=0,
                    post_char_count=None,
                    post_caret_index=None,
                )
                status = "changed_or_unavailable"
            elif case == "post-changed":
                value["post_char_count"] = 2
                status = "changed_or_unavailable"
            elif case == "first-false":
                value = {"text_info_api_return": 0}
                status = "failed"
            else:
                value = dict(
                    text_info_api_return=1,
                    char_count=-1,
                    caret_index=0,
                    index_at_point=0,
                )
                status = "invalid_text_info"
            value["status"] = status
            with self.subTest(case=case):
                self.assertEqual(J.text_probe_status(value), status)
                value["status"] = "reported_sample_only"
                with self.assertRaisesRegex(ValueError, "contradicts raw API"):
                    J.text_probe_status(value)
        bound = dict(
            binding=dict(
                vm_id=7,
                context_jobject64_hex="0" * 14 + "1e",
                status="bound",
                hwnd=44,
                same_top_api_return=1,
            ),
            atomic_snapshot=False,
            context_api_return=1,
            context=dict(accessible_text=True),
        )
        with self.assertRaisesRegex(ValueError, "lacks its actual probe"):
            J.snapshot(bound, 7, 44, "0" * 14 + "1e", probe_text=True)

    def test_derived_win32_events_are_explicitly_separate(self):
        derived = Q.derive(self.request, "passive-events", "f" * 64)
        self.assertNotIn("jab_trace", derived)
        self.assertEqual(
            wx.W.observation_schema(derived), "uios.windows-probe-observation/v0.11"
        )

    def test_full_inspector_marks_selector_coverage_unchecked(self):
        self.write()
        request = self.root / "request.json"
        observation = self.root / "observation.json"
        request.write_bytes(wx.F.canonical_bytes(self.request))
        observation.write_bytes(wx.F.canonical_bytes(self.observed))
        result = wx.W.inspect(SimpleNamespace(request=request, observation=observation))
        self.assertTrue(result["raw_binding_checks_passed"])
        self.assertIs(result["selector_coverage_checked"], False)
        self.assertIs(result["release_eligible"], False)

    def test_no_pixel_profile_cannot_pass_raw_visual_comparison(self):
        self.write()
        request = self.root / "request.json"
        observation = self.root / "observation.json"
        request.write_bytes(wx.F.canonical_bytes(self.request))
        observation.write_bytes(wx.F.canonical_bytes(self.observed))
        args = SimpleNamespace(request=request, observation=observation)
        # Real inspect and journal binding run before compare rejects this profile.
        with self.assertRaisesRegex(ValueError, "requires nonempty pixel frames"):
            wx.W.compare(args)
        # Also fail closed for future/legacy producers with an empty frame list,
        # independently of their inspector's verdict.
        self.request["schema_version"] = "uios.windows-probe-request/v0.10"
        self.observed["capture_kind"] = "native_pixels"
        request.write_bytes(wx.F.canonical_bytes(self.request))
        observation.write_bytes(wx.F.canonical_bytes(self.observed))
        with mock.patch.object(
            wx.W, "inspect", return_value={"raw_binding_checks_passed": True}
        ):
            with self.assertRaisesRegex(ValueError, "requires nonempty pixel frames"):
                wx.W.compare(args)

    def test_diagnose_preserves_original_failure_and_pending_call(self):
        self.rows = self.rows[
            : next(i for i, r in enumerate(self.rows) if r["kind"] == "focus_sample")
            - 1
        ]
        self.write(False)
        request = self.root / "request.json"
        request.write_bytes(wx.F.canonical_bytes(self.request))
        records = [
            dict(
                schema_version="uios.probe-diagnostic/v0.10.1",
                sequence=i,
                elapsed_ms=i,
                stage=stage,
                details=details,
                release_authoritative=False,
                machine_parity_passed=False,
                release_eligible=False,
            )
            for i, (stage, details) in enumerate(
                [
                    ("request.bound", {"request_sha256": wx.F.sha_json(self.request)}),
                    ("probe.failed", {"message": "original native JAB call failed"}),
                ]
            )
        ]
        diagnostics = self.root / "diagnostics.jsonl"
        diagnostics.write_bytes(b"".join(wx.F.canonical_bytes(r) for r in records))
        args = SimpleNamespace(request=request, diagnostics=diagnostics)
        result = wx.W.diagnose(args)
        self.assertTrue(result["producer_failure_reported"])
        self.assertEqual(
            result["jab_trace"]["last_pending_call"]["api"],
            "getAccessibleContextWithFocus",
        )
        self.assertEqual(
            result["errors"][0]["message"], "original native JAB call failed"
        )
        (self.root / "jab-trace.jsonl").write_bytes(b'{"malformed":true}\n')
        result = wx.W.diagnose(args)
        self.assertIn("validation_error", result["jab_trace"])
        self.assertEqual(
            result["errors"][0]["message"], "original native JAB call failed"
        )
