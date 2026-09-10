import copy
from types import SimpleNamespace
import unittest

import test_windows_evidence as wx
import test_windows_qualification as qx

P = wx.W.module("windows_presentation")
B = wx.W.module("windows_broker")


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = wx.ObservationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root, self.request, self.observed = self.fixture.root, self.fixture.request, self.fixture.observation
        self.request.update(schema_version="uios.windows-probe-request/v0.13", event_duration_ms=None,
                            presentation_capture={"duration_ms": 1000, "max_frames": 301})
        self.fixture.frame.update(bounds={"x": -10, "y": 10, "width": 1, "height": 1}, window_or_shell_host=42)
        self.observed.update(schema_version="uios.windows-probe-observation/v0.13", request_sha256=wx.F.sha_json(self.request))
        self.source = {"backend": "dxgi-desktop-duplication", "device_name": "DISPLAY1", "monitor_handle": 99,
                       "attached_to_desktop": True, "desktop_bounds": {"x": -100, "y": 0, "width": 100, "height": 100},
                       "capture_bounds": self.fixture.frame["bounds"], "rotation": 1, "format": 87,
                       "texture_width": 100, "texture_height": 100, "desktop_image_in_system_memory": False,
                       "refresh_rate_numerator": 60000, "refresh_rate_denominator": 1000,
                       "adapter_description": "Fixture only", "adapter_vendor_id": 1, "adapter_device_id": 2,
                       "adapter_luid": "0000000100000002", "feature_level": 45056, "unique_containing_output_count": 1,
                       "pixel_encoding": P.PIXELS, "metadata_coordinates": "unrotated output-local physical pixels"}
        self.record = {"schema_version": "uios.windows-presentation-observation/v0.13", "request_sha256": wx.F.sha_json(self.request),
                       "pid": 123, "host_hwnd": 42, "qpc_request_start": 900, "qpc_barrier": 1000,
                       "qpc_frequency": 1000, "qpc_loop_end": 2000, "qpc_end": 2005, "duration_ms": 1000, "max_frames": 301,
                       "source": self.source, "attempts": [], "coordinate_space": P.COORDINATES, "timing_scope": P.TIMING,
                       "gdi_frame_freshness": "unmeasured", "capture_stale_vs_app_render_lag": "undetermined",
                       "complete": True, "error": None, **{k: False for k in P.FLAGS}}
        raw = (self.root / "frame-000.png").read_bytes()
        for i in range(20):
            a = {"sequence": i, "kind": "frame" if i < 5 else "timeout", "acquire_start_qpc": 1000 + i * 50,
                 "acquire_end_qpc": 1049 + i * 50, "observation_end_qpc": 1050 + i * 50,
                 "acquire_hresult": 0 if i < 5 else P.WAIT_TIMEOUT, "frame_info": None, "dirty_rects": None,
                 "move_rects": None, "copy_end_qpc": None, "release_frame_hresult": None, "row_pitch": None,
                 "map_attempts": 0, "foreground_before": {"hwnd": 42, "pid": 123},
                 "foreground_after": {"hwnd": 42, "pid": 123}, "frame_path": None, "frame_sha256": None,
                 "size_bytes": None, "image_update_class": None, "check_error": None}
            if i < 5:
                p = self.root / f"present-{i:04d}.png"
                p.write_bytes(raw)
                present, count, group = [(950, 1, "pre_barrier_desktop_image"), (1060, 1, "post_barrier_output_update"),
                                         (0, 0, "no_desktop_image_update"), (1060, 1, "nonadvancing_output_timestamp"),
                                         (1220, 3, "post_barrier_output_update")][i]
                info = {"last_present_qpc": present, "last_mouse_update_qpc": 1120 if i == 2 else 0,
                        "accumulated_frames": count, "rects_coalesced": i == 4, "protected_content_masked_out": False,
                        "pointer_position": {"x": 90, "y": 10, "visible": True},
                        "total_metadata_buffer_size": 16 if i == 4 else 0, "pointer_shape_buffer_size": 0}
                a.update(frame_info=info, dirty_rects=[{"x": 90, "y": 10, "width": 1, "height": 1}] if i == 4 else [],
                         move_rects=[], copy_end_qpc=a["acquire_end_qpc"], release_frame_hresult=0, row_pitch=4, map_attempts=1,
                         frame_path=p.name, frame_sha256=wx.F.sha_file(p), size_bytes=len(raw), image_update_class=group)
            self.record["attempts"].append(a)

    def inspect(self):
        p = self.root / "presentation.json"
        p.write_bytes(wx.F.canonical_bytes(self.record))
        self.observed["presentation_capture"] = {"path": p.name, "sha256": wx.F.sha_file(p)}
        return self.fixture.inspect()

    def test_original_timeline_retains_old_pointer_repeated_accumulated_and_timeout(self):
        result = self.inspect()["output_presentation_trace"]
        self.assertTrue(result["raw_presentation_binding_checks_passed"])
        self.assertTrue(result["post_barrier_output_update_observed"])
        self.assertEqual(result["acquired_frames"], 5)
        self.assertEqual(result["timeouts"], 15)
        self.assertEqual(result["image_update_classes"], {"pre_barrier_desktop_image": 1, "post_barrier_output_update": 2,
                                                        "no_desktop_image_update": 1, "nonadvancing_output_timestamp": 1})
        self.assertEqual(result["accumulated_multi_update_frames"], 1)
        self.assertEqual(result["target_intersecting_metadata_frames"], 1)
        for k in ("product_paint_verified", "all_output_updates_observed", "task_acceptance", "release_eligible", "easing_duration_interruption_verified"):
            self.assertIs(result[k], False)
        self.assertEqual(result["capture_stale_vs_app_render_lag"], "undetermined")

    def test_first_frame_may_be_post_barrier_but_is_not_product_paint(self):
        a = self.record["attempts"][0]
        a["frame_info"]["last_present_qpc"] = 1001
        a["image_update_class"] = "post_barrier_output_update"
        result = self.inspect()["output_presentation_trace"]
        self.assertEqual(result["image_update_classes"]["post_barrier_output_update"], 3)
        self.assertFalse(result["product_paint_verified"])

    def test_all_idle_is_unknown_not_app_render_lag_or_current_image(self):
        idle = copy.deepcopy(self.record["attempts"][-1])
        self.record["attempts"] = []
        for i in range(20):
            a = copy.deepcopy(idle)
            a.update(sequence=i, acquire_start_qpc=1000 + i * 50, acquire_end_qpc=1049 + i * 50, observation_end_qpc=1050 + i * 50)
            self.record["attempts"].append(a)
        for p in self.root.glob("present-*.png"):
            p.unlink()
        result = self.inspect()["output_presentation_trace"]
        self.assertEqual(result["acquired_frames"], 0)
        self.assertFalse(result["post_barrier_output_update_observed"])
        self.assertEqual(result["capture_stale_vs_app_render_lag"], "undetermined")

    def test_mutated_clock_identity_raw_flags_or_incomplete_record_rejected(self):
        original = copy.deepcopy(self.record)
        changes = [("complete", False), ("pid", True), ("host_hwnd", 88), ("request_sha256", "a" * 64),
                   ("qpc_end", 1999), ("qpc_barrier", 0), ("qpc_frequency", True), ("duration_ms", 999),
                   ("max_frames", 1), ("timing_scope", "product paint"), ("coordinate_space", "fit golden"),
                   ("product_paint_verified", True), ("release_eligible", True), ("gdi_frame_freshness", "current"),
                   ("capture_stale_vs_app_render_lag", "app render lag"), ("error", {"message": "lost"})]
        for k, v in changes:
            self.record = copy.deepcopy(original)
            self.record[k] = v
            with self.subTest(field=k), self.assertRaises(ValueError):
                self.inspect()

    def test_output_format_rotation_ambiguity_topology_and_crop_fail_closed(self):
        original = copy.deepcopy(self.record)
        for k, v in [("rotation", 2), ("rotation", True), ("format", 28), ("attached_to_desktop", False),
                     ("unique_containing_output_count", 2), ("texture_width", 200), ("monitor_handle", 0),
                     ("backend", "gdi-fallback"), ("pixel_encoding", "resized"), ("adapter_luid", "unknown"),
                     ("capture_bounds", {"x": -11, "y": 10, "width": 1, "height": 1})]:
            self.record = copy.deepcopy(original)
            self.record["source"][k] = v
            with self.subTest(field=k), self.assertRaises(ValueError):
                self.inspect()

    def test_frame_time_present_protected_pointer_or_release_overclaims_reject(self):
        original = copy.deepcopy(self.record)
        edits = [("acquire_start_qpc", 999), ("acquire_end_qpc", 999), ("copy_end_qpc", 999),
                 ("release_frame_hresult", -1), ("row_pitch", 3), ("map_attempts", 0),
                 ("image_update_class", "post_barrier_output_update"), ("sequence", True), ("kind", "current")]
        for k, v in edits:
            self.record = copy.deepcopy(original)
            self.record["attempts"][0][k] = v
            with self.subTest(field=k), self.assertRaises(ValueError):
                self.inspect()
        for k, v in [("protected_content_masked_out", True), ("last_present_qpc", 999999),
                     ("last_mouse_update_qpc", -1), ("accumulated_frames", True), ("total_metadata_buffer_size", 32769),
                     ("rects_coalesced", 1), ("pointer_position", {"x": 1, "y": 2, "visible": 1})]:
            self.record = copy.deepcopy(original)
            self.record["attempts"][0]["frame_info"][k] = v
            with self.subTest(info=k), self.assertRaises(ValueError):
                self.inspect()

    def test_pointer_only_cannot_invent_image_update_or_dirty_regions(self):
        self.record["attempts"][2]["frame_info"]["accumulated_frames"] = 1
        with self.assertRaisesRegex(ValueError, "no-image"):
            self.inspect()

    def test_timeout_cannot_reuse_old_png(self):
        self.record["attempts"][5]["frame_path"] = "present-0000.png"
        with self.assertRaisesRegex(ValueError, "timeout"):
            self.inspect()

    def test_omitted_tail_is_not_repaired_by_complete_flag_and_end_timestamp(self):
        self.record["attempts"] = self.record["attempts"][:5]
        with self.assertRaisesRegex(ValueError, "unobserved tail"):
            self.inspect()

    def test_attempt_after_active_window_or_missing_middle_interval_rejects(self):
        original = copy.deepcopy(self.record)
        self.record["qpc_loop_end"] = self.record["qpc_end"] = 2200
        self.record["attempts"][0].update(acquire_start_qpc=2100, acquire_end_qpc=2149, observation_end_qpc=2150, copy_end_qpc=2149)
        with self.assertRaisesRegex(ValueError, "reordered"):
            self.inspect()
        self.record = copy.deepcopy(original)
        self.record["attempts"] = self.record["attempts"][:5] + self.record["attempts"][10:]
        for i, a in enumerate(self.record["attempts"]):
            a["sequence"] = i
        with self.assertRaisesRegex(ValueError, "reordered"):
            self.inspect()

    def test_nonzero_present_requires_a_desktop_update_count(self):
        self.record["attempts"][1]["frame_info"]["accumulated_frames"] = 0
        with self.assertRaisesRegex(ValueError, "no accumulated"):
            self.inspect()

    def test_native_rectangles_do_not_escape_output_and_touching_is_not_paint(self):
        self.record["attempts"][4]["dirty_rects"][0]["x"] = 100
        with self.assertRaisesRegex(ValueError, "outside output"):
            self.inspect()

    def test_unknown_fields_reordered_attempts_or_unlisted_png_reject(self):
        self.record["attempts"][0]["current_render"] = True
        with self.assertRaisesRegex(ValueError, "fields"):
            self.inspect()
        del self.record["attempts"][0]["current_render"]
        self.record["attempts"][0], self.record["attempts"][1] = self.record["attempts"][1], self.record["attempts"][0]
        with self.assertRaisesRegex(ValueError, "reordered"):
            self.inspect()
        self.record["attempts"][0], self.record["attempts"][1] = self.record["attempts"][1], self.record["attempts"][0]
        (self.root / "present-9999.png").write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "unlisted"):
            self.inspect()

    def test_png_bytes_rejected_even_if_outer_record_rehashed(self):
        (self.root / "present-0000.png").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "PNG bytes"):
            self.inspect()

    def test_png_raster_rejected_even_if_all_file_hashes_rebound(self):
        p = self.root / "present-0000.png"
        p.write_bytes(b"not a PNG")
        self.record["attempts"][0].update(frame_sha256=wx.F.sha_file(p), size_bytes=p.stat().st_size)
        with self.assertRaisesRegex(ValueError, "PNG"):
            self.inspect()

    def test_legacy_request_cannot_silently_add_or_downgrade_presentation(self):
        for version in ("v0.10", "v0.11", "v0.12"):
            self.request["schema_version"] = "uios.windows-probe-request/" + version
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "v0.13"):
                wx.W.observation_schema(self.request)

    def test_request_budget_and_mixed_backends_reject(self):
        original = copy.deepcopy(self.request)
        for k, v in (("max_frames", 0), ("max_frames", 302), ("max_frames", True), ("duration_ms", 999), ("duration_ms", 5001)):
            self.request = copy.deepcopy(original)
            self.request["presentation_capture"][k] = v
            with self.subTest(field=k, value=v), self.assertRaises(ValueError):
                P.validate_spec(self.request)
        self.request = copy.deepcopy(original)
        self.request["motion_capture"] = {"target_fps": 30, "duration_ms": 1000}
        with self.assertRaises(ValueError):
            P.validate_spec(self.request)

    def test_projection_preserves_both_backends_without_accepting_any_lane(self):
        raw = self.inspect()
        result = B.lane_measurements(self.request, self.observed, raw, "a" * 64)
        self.assertEqual(result["schema_version"], "uios.windows-lane-measurements/v0.13")
        for name, lane in result["lanes"].items():
            self.assertFalse(lane["lane_acceptance"])
            self.assertFalse(lane["comparison_performed"])
            self.assertTrue(lane["missing_engineering"])
        pointers = [m["json_pointer"] for m in result["lanes"]["visual"]["measurements"]]
        self.assertIn("/frames/0", pointers)
        self.assertIn("/presentation_capture", pointers)
        self.assertFalse(result["all_lane_broker_qualified"])


class PresentationJobTests(unittest.TestCase):
    def test_new_job_pins_native_candidate_and_derived_requests_keep_separate_backends(self):
        fixture = qx.QualificationTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        request = copy.deepcopy(fixture.source)
        request.update(schema_version="uios.windows-probe-request/v0.13", event_duration_ms=None,
                       presentation_capture={"duration_ms": 1000, "max_frames": 301})
        fixture.request.write_bytes(B.Q.canonical(request))
        args = SimpleNamespace(request=fixture.request, package=fixture.package, manifest_sha256=fixture.manifest_sha, output=fixture.root / "present-job")
        prepared = B.prepare(args)
        _, job, source = B.job_check(SimpleNamespace(**vars(args), job=args.output, job_sha256=prepared["job_sha256"]))
        self.assertEqual(job["schema_version"], "uios.windows-broker-job/v0.13")
        self.assertEqual(source, request)
        event = B.Q.load(args.output / "suite/passive-events.request.json")
        self.assertNotIn("presentation_capture", event)
        self.assertEqual(event["schema_version"], "uios.windows-probe-request/v0.11")
        baseline = B.Q.load(args.output / "suite/baseline.request.json")
        self.assertEqual(baseline["presentation_capture"], request["presentation_capture"])
        self.assertFalse(job["release_eligible"])

    def test_broker_returns_native_failure_as_consumable_failed_result(self):
        fixture = qx.QualificationTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        request = copy.deepcopy(fixture.source)
        request.update(schema_version="uios.windows-probe-request/v0.13", event_duration_ms=None,
                       presentation_capture={"duration_ms": 1000, "max_frames": 301})
        fixture.request.write_bytes(B.Q.canonical(request))
        job = fixture.root / "present-job"
        prepared = B.prepare(SimpleNamespace(request=fixture.request, package=fixture.package,
                                            manifest_sha256=fixture.manifest_sha, output=job))
        fixture.suite = job / "suite"
        failed = fixture.negative_fixture("baseline", {"type": "COMException", "message": "fixture DXGI unavailable"})
        output = fixture.root / "broker-result"
        output.mkdir()
        failed.output.rename(output / "native")
        result = B.inspect(SimpleNamespace(package=fixture.package, manifest_sha256=fixture.manifest_sha,
                                           job=job, job_sha256=prepared["job_sha256"], output=output))
        self.assertEqual(result["schema_version"], "uios.windows-broker-failure/v0.13")
        self.assertFalse(result["lanes_emitted"])
        self.assertFalse(result["raw_result"]["raw_case_behavior_matched"])
        self.assertIn("fixture DXGI unavailable", str(result["raw_result"]["detail"]["terminal_errors"]))
        self.assertFalse(result["release_eligible"])
