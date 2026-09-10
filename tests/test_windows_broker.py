import copy
from types import SimpleNamespace
import unittest

import test_windows_evidence as wx
import test_windows_qualification as qx

B = wx.W.module("windows_broker")


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.f = qx.QualificationTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.output = self.f.root / "broker-job"
        self.args = SimpleNamespace(package=self.f.package, manifest_sha256=self.f.manifest_sha,
                                    request=self.f.request, output=self.output)

    def test_job_pins_all_lanes_exact_probe_and_source_no_arbitrary_producer(self):
        result = B.prepare(self.args)
        args = SimpleNamespace(job=self.output, job_sha256=result["job_sha256"], **vars(self.args))
        _, job, source = B.job_check(args)
        self.assertEqual(set(job["lanes"]), wx.F.KNOWN_LANES)
        self.assertEqual(source, self.f.source)
        self.assertFalse(job["release_authoritative"])
        for key, value in (("producer", "some-executable"), ("lanes", ["visual"]), ("command", ["root-install"])):
            changed = copy.deepcopy(job)
            changed[key] = value
            raw = B.Q.canonical(changed)
            (self.output / "job.json").write_bytes(raw)
            args.job_sha256 = B.Q.digest(raw)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "registry"):
                B.job_check(args)

    def test_output_cannot_write_into_product_or_immutable_tool_inputs(self):
        with self.assertRaisesRegex(ValueError, "immutable"):
            B.outside(self.f.package / "new", self.f.package)
        for p in (self.f.package, self.f.request):
            with self.assertRaises(ValueError):
                B.outside(p, p)

    def test_non_windows_collection_never_creates_output(self):
        if B.Q.os.name == "nt":
            self.skipTest("host-only guard test")
        with self.assertRaisesRegex(ValueError, "requires Windows"):
            B.collect(SimpleNamespace(output=self.f.root / "never"))
        self.assertFalse((self.f.root / "never").exists())


class LaneProjectionTests(unittest.TestCase):
    def setUp(self):
        self.f = wx.ObservationTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.frame["semantics"]["nodes"][0].update(bounds={"x": 10, "y": 20, "width": 1, "height": 1},
                                                         actions=["click"], text_attributes={"font_family": "Example"})

    def project(self):
        return B.lane_measurements(self.f.request, self.f.observation,
                                   {"raw_case_behavior_matched": False}, "a" * 64)

    def test_all_ten_lanes_no_name_to_content_or_inventory_to_rendered_tokens(self):
        result = self.project()
        self.assertEqual(set(result["lanes"]), wx.F.KNOWN_LANES)
        for name, lane in result["lanes"].items():
            self.assertFalse(lane["lane_acceptance"])
            self.assertFalse(lane["comparison_performed"])
            self.assertTrue(lane["missing_engineering"])
        for name in ("tokens", "content", "assets", "accessibility", "interaction", "motion"):
            self.assertEqual(result["lanes"][name]["measurements"], [])
            self.assertEqual(result["lanes"][name]["status"], "unavailable")
        self.assertFalse(result["all_lane_broker_qualified"])
        self.assertFalse(result["release_eligible"])

    def test_raw_jab_content_partial_status_and_focus_preserved_not_promoted(self):
        self.f.frame["semantics"].update(status="partial", virtual_focus={"before": {"status": "unavailable"}, "continuous_focus_trace": False})
        node = self.f.frame["semantics"]["nodes"][0]
        node["text_content"] = {"status": "partial", "text": "原始  文本\n", "truncated": True}
        result = self.project()
        value = result["lanes"]["content"]["measurements"][0]
        self.assertEqual(value["value"], node["text_content"])
        self.assertEqual(value["json_pointer"], "/frames/0/semantics/nodes/0/text_content")
        self.assertEqual(result["lanes"]["semantic"]["measurements"][0]["value"]["status"], "partial")
        self.assertFalse(result["lanes"]["focus"]["lane_acceptance"])
