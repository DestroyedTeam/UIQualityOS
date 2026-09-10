import copy
import struct
import unittest
import zlib

import test_windows_evidence as wx

M = wx.W.module("windows_motion")


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = wx.ObservationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root, self.request, self.observed = self.fixture.root, self.fixture.request, self.fixture.observation
        self.request.update(schema_version="uios.windows-probe-request/v0.12", event_duration_ms=None,
                            motion_capture={"target_fps": 30, "duration_ms": 1000})
        self.fixture.frame.update(bounds={"x": 0, "y": 0, "width": 1, "height": 1}, window_or_shell_host=42)
        self.observed.update(schema_version="uios.windows-probe-observation/v0.12", request_sha256=wx.F.sha_json(self.request))
        self.record = {"schema_version": "uios.windows-motion-observation/v0.12", "request_sha256": wx.F.sha_json(self.request),
                       "pid": 123, "host_hwnd": 42, "qpc_start": 1000, "qpc_frequency": 30000, "qpc_end": 31002,
                       "target_fps": 30, "duration_ms": 1000, "frame_budget": 31, "frames": [],
                       "coordinate_space": "original native physical capture rectangle; no crop/scale/interpolation",
                       "timing_scope": "GDI acquisition interval including encoding, not compositor presentation time",
                       "complete": True, "error": None, "input_injected": False,
                       "release_authoritative": False, "machine_parity_passed": False, "release_eligible": False}
        raw = (self.root / "frame-000.png").read_bytes()
        for i in range(31):
            p = self.root / f"motion-{i:04d}.png"
            p.write_bytes(raw)
            self.record["frames"].append({"sample": i, "due_qpc_offset": i * 1000, "capture_start_qpc": 1001 + i * 1000,
                                          "capture_end_qpc": 1002 + i * 1000, "frame_path": p.name,
                                          "frame_sha256": wx.F.sha_file(p), "size_bytes": len(raw), "bounds": self.fixture.frame["bounds"]})

    def inspect(self):
        p = self.root / "motion.json"
        p.write_bytes(wx.F.canonical_bytes(self.record))
        self.observed["motion_capture"] = {"path": p.name, "sha256": wx.F.sha_file(p)}
        return self.fixture.inspect()

    def test_original_sequence_computes_acquisition_not_animation_acceptance(self):
        result = self.inspect()["dense_motion_trace"]
        self.assertTrue(result["acquisition_cadence_supported"])
        self.assertAlmostEqual(result["measured_acquisition_fps"], 30)
        self.assertEqual(result["encoded_frame_changes"], 0)
        for key in ("release_eligible", "task_acceptance", "compositor_presentation_timing_verified", "easing_duration_interruption_verified"):
            self.assertIs(result[key], False)

    def test_short_window_reorder_resize_false_status_and_overclaims_reject(self):
        original = copy.deepcopy(self.record)
        changes = [lambda: self.record.update(qpc_end=31000), lambda: self.record.update(complete=False),
                   lambda: self.record.update(host_hwnd=True), lambda: self.record.update(release_eligible=True),
                   lambda: self.record.update(timing_scope="compositor"), lambda: self.record["frames"].pop(),
                   lambda: self.record["frames"][1].update(capture_start_qpc=1002),
                   lambda: self.record["frames"][1].update(frame_path="../escape.png"),
                   lambda: self.record["frames"][1].update(bounds={"x": 0, "y": 0, "width": 2, "height": 1})]
        for index, change in enumerate(changes):
            self.record = copy.deepcopy(original)
            change()
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.inspect()

    def test_png_tamper_rejects_even_if_record_hash_is_rebound(self):
        (self.root / "motion-0002.png").write_bytes(b"not the original PNG")
        with self.assertRaisesRegex(ValueError, "PNG bytes"):
            self.inspect()

    def test_slow_actual_cadence_does_not_assert_target_fps(self):
        for i, row in enumerate(self.record["frames"]):
            row.update(capture_start_qpc=1001 + i * 2000, capture_end_qpc=1002 + i * 2000)
        self.record["qpc_end"] = 61002
        result = self.inspect()["dense_motion_trace"]
        self.assertFalse(result["acquisition_cadence_supported"])
        self.assertAlmostEqual(result["measured_acquisition_fps"], 15)

    def test_budget_rejects_boolean_and_covers_fractional_frame_window(self):
        self.request["samples"] = True
        with self.assertRaises(ValueError):
            M.validate_spec(self.request)
        self.request["samples"] = 1
        self.request["motion_capture"]["duration_ms"] = 1001
        self.assertEqual(M.validate_spec(self.request), 32)
        self.request["motion_capture"]["duration_ms"] = 5001
        with self.assertRaises(ValueError):
            M.validate_spec(self.request)

    def test_bounded_png_rejects_bomb_corrupt_crc_filters_and_trailing_bytes(self):
        def chunk(kind, value):
            return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value) & 0xFFFFFFFF)
        header = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        def image(data):
            return b"\x89PNG\r\n\x1a\n" + header + chunk(b"IDAT", zlib.compress(data)) + chunk(b"IEND", b"")
        good = image(b"\0\x02\x03\x04\xff")
        M.validate_png(good, 1, 1)
        for data in (image(b"\0" * 1000000), image(b"\x05\0\0\0\0"), good + b"suffix", good[:-1], good[:30] + b"bad" + good[33:]):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                M.validate_png(data, 1, 1)
        with self.assertRaisesRegex(ValueError, "budget"):
            M.validate_png(good, 10000000, 10000000)
