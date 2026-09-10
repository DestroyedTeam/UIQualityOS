#!/usr/bin/env python3
"""Pinned normal-user acquisition coordinator with a ten-lane measurement API.

This is a working raw broker interface, NOT the protected release broker. It
launches only the pinned UIOSProbe via the qualification runner. No caller
command, renderer assertions, reference image, signer, or root is accepted.
Missing lane producers remain missing, never satisfied by a checklist.
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("uios_broker_qualification", ROOT / "scripts/windows_qualification.py")
Q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(Q)
LANES = ("visual", "geometry", "semantic", "tokens", "content", "assets", "interaction", "motion", "accessibility", "focus")
PRODUCER = "uios.windows-readonly-probe"


def outside(path, *inputs):
    p = Q.safe_path(path)
    if any(p == Q.safe_path(value) or Q.safe_path(value) in p.parents for value in inputs if value):
        raise ValueError("broker output must be outside every immutable input")
    return p


def prepare(args):
    request = Q.load(args.request)
    Q.validate_source(request)
    Q.package_check(args.package, args.manifest_sha256)
    output = outside(args.output, args.package, request.get("build_path"), args.request)
    output.mkdir(parents=True, exist_ok=False)
    Q.prepare(SimpleNamespace(package=args.package, manifest_sha256=args.manifest_sha256, request=args.request, output=output / "suite"))
    suite, _, case, package = Q.suite_case(output / "suite", "baseline", args.package, args.manifest_sha256)
    job = {"schema_version": job_version(request), "producer": PRODUCER, "lanes": list(LANES),
           "probe_manifest_sha256": args.manifest_sha256, "runtime": package["runtime"],
           "source_request_sha256": Q.digest(Q.canonical(request)), "suite_sha256": Q.digest(Q.canonical(suite)),
           "capture_request_sha256": case["request_sha256"], "case_id": "baseline", **Q.FLAGS}
    Q.save(output / "job.json", job)
    return {"job": str(output), "job_sha256": Q.digest(Q.canonical(job)), "producer": PRODUCER, **Q.FLAGS}


def job_check(args):
    folder = Q.safe_path(args.job)
    raw = Q.read(folder / "job.json")
    if Q.digest(raw) != args.job_sha256:
        raise ValueError("broker job pin differs")
    job = Q.load(folder / "job.json")
    suite, source, case, manifest = Q.suite_case(folder / "suite", "baseline", args.package, args.manifest_sha256)
    expected = {"schema_version": job_version(source), "producer": PRODUCER, "lanes": list(LANES),
                "probe_manifest_sha256": args.manifest_sha256, "runtime": manifest["runtime"],
                "source_request_sha256": Q.digest(Q.canonical(source)), "suite_sha256": Q.digest(Q.canonical(suite)),
                "capture_request_sha256": case["request_sha256"], "case_id": "baseline", **Q.FLAGS}
    if Q.canonical(job) != Q.canonical(expected):
        raise ValueError("broker registry, scope, lane or source binding differs")
    return folder, job, source


def job_version(request):
    version = request["schema_version"].rsplit("/", 1)[1]
    return "uios.windows-broker-job/" + (version if version in {"v0.13", "v0.14"} else "v0.12")


def lane_measurements(request, observed, raw_checks, observation_sha):
    """Project measured raw fields with explicit provenance; never fill an assertion."""
    lanes = {name: {"status": "unavailable", "measurements": [], "context_only": [],
                    "comparison_performed": False, "lane_acceptance": False, "missing_engineering": []} for name in LANES}

    def add(lane, pointer, value, context=False):
        lanes[lane]["context_only" if context else "measurements"].append(
            {"source": "native/observed/observation.json", "source_sha256": observation_sha,
             "json_pointer": pointer, "value": copy.deepcopy(value)})

    for i, frame in enumerate(observed["frames"]):
        base = f"/frames/{i}"
        add("visual", base, {k: frame[k] for k in ("sample", "elapsed_ms", "bounds", "frame_path", "frame_sha256")})
        add("geometry", base + "/bounds", {"native_physical_capture_bounds": frame["bounds"], "design_coordinate_mapping_verified": False})
        tree = frame["semantics"]
        add("semantic", base + "/semantics", tree)
        add("accessibility", base + "/semantics", {"provider": tree["provider"], "status": tree["status"],
                                                    "node_count": len(tree.get("nodes", []))}, context=True)  # A tree is not an AT task.
        add("tokens", base + "/environment", frame["environment"], context=True)  # OS colors != painted product tokens.
        if "virtual_focus" in tree:
            add("focus", base + "/semantics/virtual_focus", tree["virtual_focus"])
        for j, node in enumerate(tree.get("nodes", [])):
            pointer = base + f"/semantics/nodes/{j}"
            if "bounds" in node:
                add("geometry", pointer, {"provider": tree["provider"], "native_path": node.get("path"),
                                           "bounds": node["bounds"], "bounds_raw_screen_coordinates": node.get("bounds_raw_screen_coordinates"),
                                           "coordinate_space": "UIA physical screen" if tree["provider"] in {"uia", "explorer-uia"} else "JAB reported; DPI mapping not qualified"})
            for field in ("text_content", "text_selection"):
                if field in node:
                    add("content", pointer + "/" + field, node[field])
            for field in ("name", "description"):
                if field in node:
                    add("content", pointer + "/" + field, node[field], context=True)  # Never substitute a name for text.
            if "text_attributes" in node:
                add("tokens", pointer + "/text_attributes", node["text_attributes"], context=True)
            if "focused" in node:
                add("focus", pointer + "/focused", {"native_path": node.get("path"), "focused": node["focused"], "sample_only": True})
            for field in ("actions", "patterns"):
                if field in node:
                    add("interaction", pointer + "/" + field, node[field], context=True)  # Advertised != invoked.
    for field, lane in (("passive_events", "interaction"), ("passive_events", "focus"), ("motion_capture", "motion"),
                        ("presentation_capture", "visual"), ("presentation_capture", "motion")):
        if field in observed:
            add(lane, "/" + field, observed[field])
    add("assets", "/measured_file_set_sha256", observed["measured_file_set_sha256"], context=True)
    if "jab_trace" in observed:
        for lane in ("focus", "interaction"):
            add(lane, "/jab_trace", observed["jab_trace"])
        for lane in ("semantic", "geometry", "tokens", "content", "accessibility"):
            add(lane, "/jab_trace", observed["jab_trace"], context=True)
    gaps = {
        "visual": ["product paint/freshness binding and independently enrolled capture-to-reference comparison for every frozen cell"],
        "geometry": ["reviewed native/design coordinate mapping including JAB HiDPI, clipping and typography bounds"],
        "semantic": ["reviewed role/action mapping, complete selector coverage and native provider qualification"],
        "tokens": ["actual rendered token and resolved physical font/glyph provenance producer"],
        "content": ["rendered full-text and locale binding; UIA TextPattern producer; JAB content qualification"],
        "assets": ["loaded-and-rendered asset/resource provenance producer, not an on-disk inventory"],
        "interaction": ["actual action-to-product-outcome trace producer with task and origin binding"],
        "motion": ["compositor presentation timestamps plus animation duration/easing/interruption/reduced-motion measurements"],
        "accessibility": ["real NVDA/AT speech, task and contrast producer bound to the actual build and scenario"],
        "focus": ["continuous semantic focus traversal and origin restoration correlated with the actual task"],
    }
    for name, lane in lanes.items():
        lane["status"] = "partial" if lane["measurements"] else "unavailable"
        lane["missing_engineering"] = gaps[name]
    lanes["visual"]["status"] = "observed_raw_frames" if observed["frames"] else "unavailable"
    if "presentation_capture" in observed:
        lanes["motion"]["missing_engineering"] = ["native qualification of output-present acquisition; product animation duration/easing/interruption/reduced-motion producer and correlation"]
    return {"schema_version": job_version(request).replace("-broker-job/", "-lane-measurements/"), "lanes": lanes,
            "request_sha256": Q.digest(Q.canonical(request)), "observation_sha256": observation_sha,
            "binding": {k: request.get(k) for k in ("run_id", "cell_id", "candidate_sha256", "contract_sha256", "implementation_plan_sha256", "nonce", "expected_file_set_sha256", "selector_binding_sha256", "pid")},
            "raw_binding_checks": raw_checks, "all_lane_broker_qualified": False,
            "protected_broker_missing": ["isolated measured IPC coordinator", "independent enrollment and native negatives", "v0.5 attested adapter integration"],
            **Q.FLAGS}


def inspect(args):
    folder, job, source = job_check(args)
    output = outside(args.output, args.package, source.get("build_path"), folder)
    run_args = SimpleNamespace(package=args.package, manifest_sha256=args.manifest_sha256, suite=folder / "suite", case="baseline", output=output / "native")
    raw = Q.inspect_case(run_args)
    observation = output / "native/observed/observation.json"
    if not observation.is_file():
        result = {"schema_version": job["schema_version"].replace("-job/", "-failure/"), "job_sha256": args.job_sha256,
                  "raw_result": raw, "lanes_emitted": False, "all_lane_broker_qualified": False, **Q.FLAGS}
    else:
        request, observed = Q.load(output / "native/request.json"), Q.load(observation)
        result = lane_measurements(request, observed, raw, Q.digest(Q.read(observation)))
        result.update(job_sha256=args.job_sha256, probe_manifest_sha256=job["probe_manifest_sha256"],
                      collection_sha256=Q.digest(Q.read(output / "native/collection.json")), producer=PRODUCER)
    stored = output / "broker-measurements.json"
    if stored.exists() and Q.canonical(Q.load(stored)) != Q.canonical(result):
        raise ValueError("broker projection differs from original native evidence")
    return result


def collect(args):
    if Q.os.name != "nt":
        raise ValueError("native broker collection requires Windows; inspect remains host-readable")
    folder, _, source = job_check(args)
    output = outside(args.output, args.package, source.get("build_path"), folder)
    output.mkdir(parents=True, exist_ok=False)
    Q.run_case(SimpleNamespace(package=args.package, manifest_sha256=args.manifest_sha256,
                              suite=folder / "suite", case="baseline", output=output / "native",
                              start_delay_ms=args.start_delay_ms, dotnet_root=args.dotnet_root))
    result = inspect(args)
    Q.save(output / "broker-measurements.json", result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("prepare", "collect", "inspect"):
        c = sub.add_parser(name)
        c.add_argument("--package", required=True)
        c.add_argument("--manifest-sha256", required=True)
        c.add_argument("--output", required=True)
        if name == "prepare":
            c.add_argument("--request", required=True)
        else:
            c.add_argument("--job", required=True)
            c.add_argument("--job-sha256", required=True)
        if name == "collect":
            c.add_argument("--dotnet-root")
            c.add_argument("--start-delay-ms", type=int, default=3000)
    args = p.parse_args()
    try:
        result = {"prepare": prepare, "collect": collect, "inspect": inspect}[args.command](args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(result.get("lanes_emitted") is False or result.get("raw_binding_checks", {}).get("raw_case_behavior_matched") is False)
    except Exception as error:
        print(json.dumps({"error": str(error), **Q.FLAGS}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
