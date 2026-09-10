#!/usr/bin/env python3
"""Prepare and inspect readonly Windows probe evidence, never grant release.

Native facts, semantic selector coverage and compiled symbols are separate claims.
No shell/GUI actions, source edits, root setup or signing are performed here.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SELECTOR_KEYS = {
    "path",
    "name",
    "role",
    "automation_id",
    "class_name",
    "enabled",
    "visible",
    "focusable",
    "focused",
    "selected",
    "accessible_text",
    "accessible_action",
}
ENV_KEYS = {
    "dpi",
    "system_uses_light_theme",
    "apps_use_light_theme",
    "text_scale_percent",
    "high_contrast",
    "client_area_animation",
    "os_locale",
}


def observation_schema(request):
    version = request.get("schema_version")
    if "jab_trace" in request and version != "uios.windows-probe-request/v0.14":
        raise ValueError("JAB trace requires an explicit v0.14 request")
    if version == "uios.windows-probe-request/v0.14":
        module("windows_jab_trace").validate_spec(request)
        return "uios.windows-probe-observation/v0.14"
    if "presentation_capture" in request and version != "uios.windows-probe-request/v0.13":
        raise ValueError("presentation requires an explicit v0.13 request")
    if "motion_capture" in request and version != "uios.windows-probe-request/v0.12":
        raise ValueError("dense motion requires an explicit v0.12 request")
    if version == "uios.windows-probe-request/v0.10":
        if "event_duration_ms" in request:
            raise ValueError("legacy request cannot request passive events")
        return "uios.windows-probe-observation/v0.10"
    if version == "uios.windows-probe-request/v0.11":
        duration = request.get("event_duration_ms")
        if type(duration) is not int or not 1000 <= duration <= 10000:
            raise ValueError("passive event duration must be 1000-10000 ms")
        return "uios.windows-probe-observation/v0.11"
    if version in {"uios.windows-probe-request/v0.12", "uios.windows-probe-request/v0.13"}:
        module("windows_motion" if version.endswith("/v0.12") else "windows_presentation").validate_spec(request)
        if "event_duration_ms" not in request or (request["event_duration_ms"] is not None and
            (type(request["event_duration_ms"]) is not int or not 1000 <= request["event_duration_ms"] <= 10000)):
            raise ValueError("v0.12/v0.13 passive event duration must be null or 1000-10000 ms")
        return version.replace("-request/", "-observation/")
    raise ValueError("unknown native probe request")


def inspect_events(request, observed, folder):
    """Validate captured event bytes, not task completion or semantic focus parity."""
    f = module("fidelity")
    expected = observation_schema(request)
    if expected.endswith("/v0.10") or request.get("event_duration_ms") is None:
        if "passive_events" in observed:
            raise ValueError("unsolicited passive event claim")
        return None
    ref = observed.get("passive_events")
    if not isinstance(ref, dict) or set(ref) != {"path", "sha256"} or ref["path"] != "events.json":
        raise ValueError("missing/noncanonical passive event reference")
    path = f.assert_regular(folder / "events.json", anchor=folder, label="native events")
    if path.stat().st_size > 1024 * 1024 or f.sha_file(path) != ref["sha256"]:
        raise ValueError("passive event bytes changed or exceeded budget")
    value = load(path)
    if (
        value.get("schema_version") != "uios.windows-passive-events/v0.11"
        or value.get("request_sha256") != f.sha_json(request)
        or type(value.get("product_pid")) is not int or value["product_pid"] != request["pid"]
        or value.get("requested_duration_ms") != request["event_duration_ms"]
        or type(value.get("measured_duration_ms")) is not int
        or not request["event_duration_ms"] <= value["measured_duration_ms"] <= 12000
        or type(value.get("started_at_qpc")) is not int or value["started_at_qpc"] <= 0
        or type(value.get("qpc_frequency")) is not int or value["qpc_frequency"] <= 0
        or value.get("status") != "observed" or value.get("error") is not None
        or value.get("overflow") is not False or value.get("hooks_removed") is not True
        or value.get("input_injected") is not False
        or any(value.get(k) is not False for k in ("release_authoritative", "machine_parity_passed", "release_eligible"))
    ):
        raise ValueError("passive event binding, completion or raw-only status differs")
    for key in ("foreground_before", "foreground_after"):
        if not isinstance(value.get(key), dict) or set(value[key]) != {"hwnd", "pid"} or any(type(v) is not int or v < 0 for v in value[key].values()):
            raise ValueError("invalid foreground endpoint facts")
    events = value.get("events")
    if not isinstance(events, list) or len(events) > 1024:
        raise ValueError("passive event record budget differs")
    last = -1
    integer_keys = {"sequence", "event_id", "hwnd", "owner_pid", "object_id", "child_id", "event_thread_id", "native_event_time_ms_uint32", "callback_elapsed_ms"}
    for i, e in enumerate(events):
        if not isinstance(e, dict) or set(e) != integer_keys | {"kind"} or any(type(e[k]) is not int for k in integer_keys):
            raise ValueError("malformed passive event")
        if (e["sequence"] != i or not last <= e["callback_elapsed_ms"] <= value["measured_duration_ms"]
            or e["callback_elapsed_ms"] < 0 or not 0 <= e["native_event_time_ms_uint32"] < 2**32
            or e["hwnd"] < 0 or not 0 <= e["owner_pid"] < 2**32 or not 0 <= e["event_thread_id"] < 2**32
            or (e["event_id"], e["kind"]) not in {(3, "foreground"), (0x8005, "product_focus")}
            or (e["kind"] == "product_focus" and e["owner_pid"] != request["pid"])):
            raise ValueError("reordered, out-of-scope or unknown passive event")
        last = e["callback_elapsed_ms"]
    return {"raw_event_binding_checks_passed": True, "events": len(events),
            "product_focus_events": sum(e["kind"] == "product_focus" for e in events),
            "semantic_focus_mapping_verified": False, "task_acceptance": False,
            "release_authoritative": False, "machine_parity_passed": False, "release_eligible": False}


def module(name):
    spec = importlib.util.spec_from_file_location(
        "uios_win_evidence_" + name, ROOT / "scripts" / (name + ".py")
    )
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def load(path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key: " + key)
            result[key] = value
        return result

    p = Path(path)
    if p.is_symlink() or p.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("non-symlink bounded JSON required")
    return json.loads(p.read_bytes(), object_pairs_hook=pairs)


def validate_selectors(value, components=None):
    if not isinstance(value, dict) or set(value) != {
        "components",
        "environment_predicates",
    }:
        raise ValueError("selector map requires components and environment_predicates")
    seen = set()
    for item in value["components"]:
        if (
            set(item) != {"component_id", "runtime_locator", "provider", "match"}
            or item["component_id"] in seen
        ):
            raise ValueError("duplicate/malformed component selector")
        seen.add(item["component_id"])
        if item["provider"] not in {"uia", "jab", "explorer-uia"}:
            raise ValueError("unknown native provider")
        match = item["match"]
        if (
            not isinstance(match, dict)
            or not match
            or not set(match) <= SELECTOR_KEYS
            or not set(match) & {"path", "name", "automation_id"}
        ):
            raise ValueError(
                "exact supported identity selector required, no code/regex/ordinal guessing"
            )
        if any(type(v) not in (str, bool, int) for v in match.values()):
            raise ValueError("selector values must be strings/bools/integers")
    if (
        not isinstance(value["environment_predicates"], dict)
        or not set(value["environment_predicates"]) <= ENV_KEYS
    ):
        raise ValueError("unsupported native environment predicates")
    if any(
        type(v) not in (str, bool, int)
        for v in value["environment_predicates"].values()
    ):
        raise ValueError("environment predicates cannot treat null/unknown as a match")
    if components is not None:
        expected = {c["semantic_id"]: c["runtime_locator"] for c in components}
        actual = {c["component_id"]: c["runtime_locator"] for c in value["components"]}
        if actual != expected:
            raise ValueError(
                "selector map must preserve exactly the frozen cell's semantic IDs and runtime locators"
            )


def tray_request(args):
    hints = getattr(args, "tray_uid", [])
    if args.tray_name and args.tray_identifier:
        raise ValueError("choose tray name discovery or exact identifier, not both")
    if args.provider != "tray":
        if args.tray_name or args.tray_identifier or hints:
            raise ValueError("tray options require the tray provider")
        return None
    tray = (
        load(args.tray_identifier)
        if args.tray_identifier
        else (
            {"owner_hwnd": None, "uid": None, "guid": None, "name": args.tray_name}
            if args.tray_name
            else None
        )
    )
    required = {"owner_hwnd", "uid", "guid", "name"}
    if (
        not isinstance(tray, dict)
        or not required <= set(tray)
        or not set(tray) <= required | {"discovery_uids"}
        or not isinstance(tray["name"], str)
        or not tray["name"]
    ):
        raise ValueError("tray needs an exact identifier or an explicit discovery name")
    discovery = all(tray[k] is None for k in ("owner_hwnd", "uid", "guid"))
    if hints:
        if "discovery_uids" in tray:
            raise ValueError("do not supply two discovery UID hint sources")
        tray["discovery_uids"] = hints
    if "discovery_uids" in tray:
        ids = tray["discovery_uids"]
        if (
            not discovery
            or not isinstance(ids, list)
            or not 1 <= len(ids) <= 32
            or any(type(v) is not int or not 0 <= v < 2**32 for v in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError(
                "discovery UID hints require 1-32 distinct uint32 values and no explicit HWND/UID/GUID"
            )
    if not discovery and (
        type(tray["owner_hwnd"]) is not int
        or tray["owner_hwnd"] <= 0
        or type(tray["uid"]) is not int
        or not 0 <= tray["uid"] < 2**32
    ):
        raise ValueError(
            "tray requires the product-owned HWND and actual notification UID"
        )
    if tray["guid"] is not None and uuid.UUID(tray["guid"]).int != 0:
        raise ValueError(
            "nonzero tray GUID ignores HWND/uid in the OS API; ownership needs a separately qualified registration producer"
        )
    return tray


def diagnose(args):
    """Validate bounded raw diagnostics; never interpret them as UI acceptance."""
    f = module("fidelity")
    request = load(args.request)
    path = Path(args.diagnostics)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("bounded regular diagnostic JSONL required")

    def pairs(items):
        value = {}
        for k, v in items:
            if k in value:
                raise ValueError("duplicate diagnostic JSON key")
            value[k] = v
        return value

    raw_diagnostics = path.read_bytes()
    lines = raw_diagnostics.splitlines()
    if not 1 <= len(lines) <= 769:
        raise ValueError("diagnostic record budget exceeded or empty")
    records = []
    previous = -1
    for index, line in enumerate(lines):
        record = json.loads(line, object_pairs_hook=pairs)
        if (
            record.get("schema_version") != "uios.probe-diagnostic/v0.10.1"
            or record.get("sequence") != index
            or type(record.get("elapsed_ms")) is not int
            or record["elapsed_ms"] < previous
        ):
            raise ValueError("unknown/reordered diagnostic records")
        if any(
            record.get(k) is not False
            for k in (
                "release_authoritative",
                "machine_parity_passed",
                "release_eligible",
            )
        ):
            raise ValueError("diagnostics cannot assert formal acceptance")
        previous = record["elapsed_ms"]
        records.append(record)
    if records[0].get("stage") != "request.bound" or records[0].get("details", {}).get(
        "request_sha256"
    ) != f.sha_json(request):
        raise ValueError("diagnostics do not bind this exact request")
    stages = [r["stage"] for r in records]
    reasons = {}
    for r in records:
        for reason in r["details"].get("rejection_reasons", []):
            reasons[reason] = reasons.get(reason, 0) + 1
    digest = hashlib.sha256(raw_diagnostics).hexdigest()
    terminal_errors = []
    for filename in ("error.json", "error-reporting-failed.json"):
        terminal_path = path.parent / filename
        if not terminal_path.exists():
            continue
        terminal = load(terminal_path)
        if any(
            terminal.get(k) is not False
            for k in (
                "release_authoritative",
                "machine_parity_passed",
                "release_eligible",
            )
        ):
            raise ValueError("terminal error cannot assert formal acceptance")
        if terminal.get(
            "schema_version"
        ) == "uios.probe-failure/v0.10.2" and terminal.get("context", {}).get(
            "request_sha256"
        ) != f.sha_json(request):
            raise ValueError("terminal error belongs to a different request")
        if (
            terminal.get("diagnostics_sha256") is not None
            and terminal["diagnostics_sha256"] != digest
        ):
            raise ValueError("terminal error diagnostic digest differs")
        terminal_errors.append({"path": filename, "report": terminal})
    timeout_present = (path.parent / "timeout.json").exists()
    observation_path = path.parent / "observation.json"
    observation_bound = False
    if observation_path.exists():
        observed = load(observation_path)
        if (
            observed.get("schema_version") != observation_schema(request)
            or observed.get("request_sha256") != f.sha_json(request)
            or observed.get("request") != request
        ):
            raise ValueError("observation manifest belongs to a different request")
        if observed.get("diagnostics_sha256") != digest or any(
            observed.get(k) is not False
            for k in (
                "release_authoritative",
                "machine_parity_passed",
                "release_eligible",
            )
        ):
            raise ValueError(
                "observation diagnostic binding or raw-only status differs"
            )
        observation_bound = True
        inspect_events(request, observed, path.parent)
        module("windows_motion").inspect(request, observed, path.parent, module("fidelity"))
        module("windows_presentation").inspect(request, observed, path.parent, module("fidelity"), module("windows_motion").validate_png)
    expected_name = None
    name_mismatches = []
    for r in records:
        details = r["details"]
        if r["stage"] == "uia.search_begin":
            expected_name = details.get("expected_name")
        if (
            r["stage"] == "uia.candidate"
            and details.get("rejection_reasons") == ["name_not_exact"]
            and len(name_mismatches) < 20
        ):
            actual = details.get("name", "")
            name_mismatches.append(
                {
                    "expected_name": expected_name,
                    "actual_name": actual,
                    "actual_name_length": len(actual),
                    "actual_name_codepoints_prefix": [
                        f"U+{ord(c):04X}" for c in actual[:64]
                    ],
                    "path": details.get("path"),
                    "matching_was_not_normalized": True,
                }
            )
    jab_trace = None
    if request.get("schema_version") == "uios.windows-probe-request/v0.14":
        try:
            jab_trace = module("windows_jab_trace").inspect(request, load(observation_path) if observation_path.exists() else None, path.parent, f)
        except Exception as error:
            # Keep the original native failure rather than replacing it with a
            # secondary journal error. Malformed evidence never gains a pass.
            jab_trace = {"collection_completed": False, "validation_error": type(error).__name__ + ": " + str(error)}
    producer_failed = (
        "probe.failed" in stages or bool(terminal_errors) or timeout_present
    )
    return {
        "diagnostic_records_valid": True,
        "records": len(records),
        "capture_ready_reported": "capture.ready" in stages,
        "producer_failure_reported": producer_failed,
        "terminal_errors": terminal_errors,
        "timeout_present": timeout_present,
        "jab_trace": jab_trace,
        "observation_manifest_bound": observation_bound,
        "name_only_mismatches": name_mismatches,
        "diagnostics_truncated": "diagnostics.truncated" in stages,
        "producer_completion_reported": "capture.ready" in stages
        and observation_bound
        and not producer_failed
        and "diagnostics.truncated" not in stages,
        "native_rectangles": [
            r["details"]
            for r in records
            if r["stage"] in {"tray.get_rect", "tray.discovery_get_rect"}
        ],
        "discovery": [
            r["details"]
            for r in records
            if r["stage"] in {"tray.discovery_inventory", "tray.discovery_result"}
        ],
        "uia_search_results": [
            r["details"] for r in records if r["stage"] == "uia.search_result"
        ],
        "rejection_reason_counts": reasons,
        "errors": [
            r["details"]
            for r in records
            if r["stage"] in {"probe.failed", "uia.node_error", "uia.root_error"}
        ],
        "last_stage": stages[-1],
        "signature_verified": False,
        "release_authoritative": False,
        "machine_parity_passed": False,
        "release_eligible": False,
    }


def prepare(args):
    f, a = module("fidelity"), module("authority")
    payload = a.native_request_payload(args)
    plan, _ = f.ensure_implementation_plan(
        f.repo_path(args.repo), args.run, check_only=True
    )
    order = next(o for o in plan["work_orders"] if o["cell_id"] == args.cell)
    # Read the immutable run snapshot; do not infer mappings from a title alone.
    contract = load(
        Path(args.repo) / ".ui-os/fidelity/runs" / args.run / "contract.json"
    )
    cell = next(c for c in contract["cells"] if f.contract_cell_id(c) == args.cell)
    selectors = load(args.bindings)
    validate_selectors(selectors, f.cell_components(contract, cell))
    if (
        args.pid <= 0
        or args.hwnd < 0
        or not 1 <= args.samples <= 20
        or not 100 <= args.interval_ms <= 1000
        or args.samples * args.interval_ms > 10000
    ):
        raise ValueError("invalid native process/window/sampling budget")
    names = {i["path"] for i in payload["expected_files"]}
    if args.bridge and args.bridge not in names:
        raise ValueError("bridge must be in the exact measured package")
    if args.provider == "jab" and not args.bridge:
        raise ValueError(
            "JAB needs the actual packaged bridge, not a guessed global DLL"
        )
    tray = tray_request(args)
    if len(args.font_file) > 64 or any(
        p not in names
        and (
            not p.startswith("os-fonts/")
            or ".." in p.split("/")
            or "\\" in p
            or ":" in p
        )
        for p in args.font_file
    ):
        raise ValueError(
            "font inventory paths must be measured package files or safe os-fonts/ names"
        )
    payload.update(
        schema_version="uios.windows-probe-request/v0.10",
        pid=args.pid,
        hwnd=args.hwnd,
        provider=args.provider,
        bridge_relative_path=args.bridge,
        tray_identifier=tray,
        font_files=args.font_file,
        samples=args.samples,
        interval_ms=args.interval_ms,
        selectors=selectors,
        selector_binding_sha256=f.sha_json(selectors),
    )
    if getattr(args, "event_duration_ms", None) is not None:
        payload.update(schema_version="uios.windows-probe-request/v0.11", event_duration_ms=args.event_duration_ms)
        observation_schema(payload)
    if getattr(args, "motion_fps", None) is not None or getattr(args, "motion_duration_ms", None) is not None:
        payload.update(schema_version="uios.windows-probe-request/v0.12", event_duration_ms=getattr(args, "event_duration_ms", None),
                       motion_capture={"target_fps": args.motion_fps, "duration_ms": args.motion_duration_ms})
        observation_schema(payload)
    if getattr(args, "presentation_duration_ms", None) is not None or getattr(args, "presentation_max_frames", None) is not None:
        payload.update(schema_version="uios.windows-probe-request/v0.13", event_duration_ms=getattr(args, "event_duration_ms", None),
                       presentation_capture={"duration_ms": getattr(args, "presentation_duration_ms", None),
                                             "max_frames": 301 if getattr(args, "presentation_max_frames", None) is None else args.presentation_max_frames})
        observation_schema(payload)
    if getattr(args, "jab_duration_ms", None) is not None:
        payload.update(schema_version="uios.windows-probe-request/v0.14", jab_trace={"duration_ms": args.jab_duration_ms})
        observation_schema(payload)
    return {
        "request": a.new_json(args.output, payload),
        "work_order_sha256": order["work_order_sha256"],
        "request_sha256": f.sha_json(payload),
        "selector_map_authorization": "authoring_binding_only_not_design_approval",
        "release_eligible": False,
    }


def inspect(args):
    f = module("fidelity")
    request, observed = load(args.request), load(args.observation)
    if (
        observed.get("schema_version") != observation_schema(request)
    ):
        raise ValueError("unknown native probe request/observation")
    if observed.get("request") != request or observed.get(
        "request_sha256"
    ) != f.sha_json(request):
        raise ValueError("request/cell/nonce/build binding differs")
    if any(
        observed.get(k) is not False
        for k in ("release_authoritative", "machine_parity_passed", "release_eligible")
    ):
        raise ValueError("raw observation cannot assert formal approval")
    if (
        observed.get("measured_file_set_sha256") != request["expected_file_set_sha256"]
        or f.sha_json(request["expected_files"]) != request["expected_file_set_sha256"]
    ):
        raise ValueError("measured file set differs")
    if observed.get("process", {}).get("pid") != request["pid"]:
        raise ValueError("observed PID differs")
    selectors = request["selectors"]
    validate_selectors(selectors)
    if f.sha_json(selectors) != request["selector_binding_sha256"]:
        raise ValueError("selector binding changed")
    if request["schema_version"] == "uios.windows-probe-request/v0.14":
        if type(observed.get("process", {}).get("pid")) is not int:
            raise ValueError("JAB process PID must be an integer")
        trace = module("windows_jab_trace").inspect(request, observed, Path(args.observation).resolve().parent, f)
        return {"raw_binding_checks_passed": trace["collection_completed"] and not trace["provider_read_failures"], "jab_trace": trace,
                "selector_hits": [], "selector_coverage_checked": False, "failures": [],
                "physical_font_binding_verified": False, "compiled_symbol_runtime_binding_verified": False,
                "signature_verified": False, "release_authoritative": False, "machine_parity_passed": False, "release_eligible": False}
    frames = observed.get("frames")
    if not isinstance(frames, list) or len(frames) != request["samples"]:
        raise ValueError("native sample count missing/incomplete")
    failures, results = [], []
    folder = Path(args.observation).resolve().parent
    events = inspect_events(request, observed, folder)
    motion = module("windows_motion").inspect(request, observed, folder, f)
    presentation = module("windows_presentation").inspect(request, observed, folder, f, module("windows_motion").validate_png)
    last_ms = -1
    for index, frame in enumerate(frames):
        if (
            frame.get("sample") != index
            or type(frame.get("elapsed_ms")) is not int
            or frame["elapsed_ms"] <= last_ms
        ):
            raise ValueError("duplicate/reordered native samples")
        last_ms = frame["elapsed_ms"]
        if frame.get("frame_path") != f"frame-{index:03}.png":
            raise ValueError("non-canonical sample file path")
        p = f.assert_regular(
            folder / frame["frame_path"], anchor=folder, label="native frame"
        )
        if f.sha_file(p) != frame["frame_sha256"]:
            raise ValueError("native frame bytes changed")
        image = f.decode_png(p.read_bytes())
        if (
            image[0] != frame["bounds"]["width"]
            or image[1] != frame["bounds"]["height"]
        ):
            raise ValueError("native physical bounds differ from PNG dimensions")
        tree = frame["semantics"]
        if tree.get("status") != "observed":
            failures.append(f"sample {index}: semantics {tree.get('status')}")
        for selector in selectors["components"]:
            hits = [
                n
                for n in tree.get("nodes", [])
                if tree.get("provider") == selector["provider"]
                and all(
                    type(n.get(k)) is type(v) and n[k] == v
                    for k, v in selector["match"].items()
                )
            ]
            if len(hits) != 1:
                failures.append(
                    f"sample {index}: {selector['component_id']} has {len(hits)} exact provider hits"
                )
            results.append(
                {
                    "sample": index,
                    "component_id": selector["component_id"],
                    "runtime_locator": selector["runtime_locator"],
                    "hits": len(hits),
                    "native_paths": [n.get("path") for n in hits],
                }
            )
        for key, value in selectors["environment_predicates"].items():
            actual = frame["environment"].get(key)
            if type(actual) is not type(value) or actual != value:
                failures.append(
                    f"sample {index}: OS {key} expected {value!r}, observed {actual!r}"
                )
    lanes = {
        "visual": "raw native frames; needs newly approved native reference/comparison and independent authority",
        "geometry": "OS icon rectangle and UIA/JAB hit bounds are distinct; explicit design-space mapping required",
        "semantic": "exact raw provider selectors checked; app-action and design-role normalization still requires reviewed mapping",
        "tokens": "JAB may report text attributes; arbitrary design tokens/viewBox/radius are not inferred",
        "content": "JAB text/range/selection may be captured separately from names; app locale and rendered text parity remain unverified",
        "assets": "package bytes alone do not prove rendered asset use; native render/reference mapping required",
        "interaction": "readonly observation is not an invoked action/outcome trace",
        "motion": "optional original-size dense acquisition measures actual cadence, not compositor presentation/easing/interruption/reduced-motion acceptance",
        "accessibility": "native UIA/JAB is not a completed screen-reader/task/contrast audit",
        "focus": "optional JAB virtual-focus endpoints and Win32 events are not continuous semantic traversal or origin-focus restoration",
    }
    return {
        "raw_binding_checks_passed": not failures,
        "selector_hits": results,
        "failures": failures,
        "required_lane_gaps": lanes,
        "physical_font_binding_verified": False,
        "compiled_symbol_runtime_binding_verified": False,
        "passive_event_trace": events,
        "dense_motion_trace": motion,
        "output_presentation_trace": presentation,
        "signature_verified": False,
        "release_authoritative": False,
        "machine_parity_passed": False,
        "release_eligible": False,
    }


def compare(args):
    """Same comparator as formal fidelity, but honest unsigned/raw input status."""
    f = module("fidelity")
    check = inspect(args)
    if not check["raw_binding_checks_passed"]:
        raise ValueError(
            "raw bindings failed; inspect failures before visual comparison"
        )
    request, observed = load(args.request), load(args.observation)
    if (
        request.get("schema_version") == "uios.windows-probe-request/v0.14"
        or observed.get("capture_kind") == "jab_trace_no_pixels"
        or not isinstance(observed.get("frames"), list)
        or not observed["frames"]
    ):
        raise ValueError(
            "visual comparison requires nonempty pixel frames; JAB no_pixels evidence is not visual input"
        )
    repo = f.repo_path(args.repo)
    plan, digest = f.ensure_implementation_plan(repo, args.run, check_only=True)
    if (
        request.get("run_id") != args.run
        or request.get("implementation_plan_sha256") != digest
    ):
        raise ValueError(
            "native observation is not bound to this unchanged implementation plan"
        )
    snapshot = repo / ".ui-os/fidelity/runs" / args.run / "contract.json"
    if request.get("contract_sha256") != f.sha_file(snapshot):
        raise ValueError("native request contract snapshot changed")
    candidate_sha = request.get("candidate_sha256")
    if candidate_sha is not None:
        candidate = f.assert_regular(
            snapshot.parent / "candidate.json", anchor=repo, label="bound candidate"
        )
        if f.sha_file(candidate) != candidate_sha:
            raise ValueError("native request implementation candidate changed")
    order = next(
        (v for v in plan["work_orders"] if v["cell_id"] == request["cell_id"]), None
    )
    if not order:
        raise ValueError("native cell is not in the approved work-order matrix")
    contract = load(snapshot)
    cell = next(
        c for c in contract["cells"] if f.contract_cell_id(c) == request["cell_id"]
    )
    validate_selectors(request["selectors"], f.cell_components(contract, cell))
    ref = order["reference"]
    path = f.assert_regular(repo / ref["path"], anchor=repo, label="approved frame")
    if f.sha_file(path) != ref["sha256"]:
        raise ValueError("approved reference bytes changed")
    results = []
    for frame in observed["frames"]:
        raw = (
            Path(args.observation).resolve().parent / frame["frame_path"]
        ).read_bytes()
        passed, details = f.compare_png(
            path.read_bytes(), raw, order["comparison_policy"], order["environment"]
        )
        results.append(
            {"sample": frame["sample"], "comparison_passed": passed, "metrics": details}
        )
    if not results:
        raise ValueError("visual comparison produced no sample results")
    return {
        "raw_visual_comparison_passed": all(v["comparison_passed"] for v in results),
        "samples": results,
        "reference_sha256": ref["sha256"],
        "implementation_plan_sha256": digest,
        "other_lanes_not_established": sorted(f.KNOWN_LANES - {"visual"}),
        "release_authoritative": False,
        "machine_parity_passed": False,
        "release_eligible": False,
    }


def class_symbols(raw):
    """Read class-file declarations (not source text or a string grep)."""
    offset = 0

    def take(n):
        nonlocal offset
        if n < 0 or offset + n > len(raw):
            raise ValueError("truncated class file")
        data = raw[offset : offset + n]
        offset += n
        return data

    def u2():
        return struct.unpack(">H", take(2))[0]

    def u4():
        return struct.unpack(">I", take(4))[0]

    if take(4) != b"\xca\xfe\xba\xbe":
        raise ValueError("not a compiled JVM class")
    minor, major = u2(), u2()
    cp, i, size = {}, 1, u2()
    while i < size:
        tag = take(1)[0]
        if tag == 1:
            cp[i] = take(u2())
        elif tag == 7:
            cp[i] = u2()
        elif tag in (3, 4, 9, 10, 11, 12, 17, 18):
            take(4)
        elif tag in (5, 6):
            take(8)
            i += 1
        elif tag in (8, 16, 19, 20):
            take(2)
        elif tag == 15:
            take(3)
        else:
            raise ValueError("unsupported JVM constant pool tag")
        i += 1

    def utf(index):
        value = cp.get(index)
        if not isinstance(value, bytes):
            raise ValueError("invalid JVM UTF8 reference")
        # Modified UTF-8 uses encoded NUL and UTF-16 surrogate triples.
        text = value.replace(b"\xc0\x80", b"\x00").decode("utf-8", "surrogatepass")
        return text.encode("utf-16", "surrogatepass").decode("utf-16")

    u2()
    owner = utf(cp[u2()]).replace("/", ".")
    u2()
    for _ in range(u2()):
        u2()

    def attributes():
        for _ in range(u2()):
            u2()
            take(u4())

    for _ in range(u2()):
        u2()
        u2()
        u2()
        attributes()
    symbols = []
    for _ in range(u2()):
        flags, name, descriptor = u2(), utf(u2()), utf(u2())
        symbols.append(
            {
                "symbol": owner + "#" + name + descriptor,
                "class": owner,
                "method": name,
                "descriptor": descriptor,
                "access_flags": flags,
                "class_major": major,
                "class_minor": minor,
            }
        )
        attributes()
    attributes()
    if offset != len(raw):
        raise ValueError("class file has trailing bytes")
    return symbols


def jar_symbols(args):
    path = Path(args.jar)
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 512 * 1024 * 1024
    ):
        raise ValueError("bounded regular JAR required")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != args.sha256:
        raise ValueError("JAR differs from expected compiled artifact SHA256")
    import io

    matches, names, total, count = [], set(), 0, 0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for entry in archive.infolist():
            if entry.filename in names:
                raise ValueError("duplicate ZIP entries")
            names.add(entry.filename)
            if not entry.filename.endswith(".class"):
                continue
            total += entry.file_size
            count += 1
            if (
                count > 100000
                or total > 256 * 1024 * 1024
                or entry.file_size > 4 * 1024 * 1024
            ):
                raise ValueError("compiled index budget exceeded")
            for symbol in class_symbols(archive.read(entry)):
                if (args.match and symbol["symbol"] == args.match) or (
                    not args.match and args.query in symbol["symbol"]
                ):
                    matches.append({**symbol, "entry": entry.filename})
    return {
        "schema_version": "uios.jvm-symbol-index/v0.10",
        "jar_sha256": digest,
        "compiled_classes_read": count,
        "matches": matches,
        "unique_exact_declaration": bool(args.match and len(matches) == 1),
        "runtime_component_binding_verified": False,
        "release_eligible": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("prepare")
    a.add_argument("repo")
    for field in (
        "run",
        "cell",
        "build",
        "executable",
        "guest-build-path",
        "bindings",
        "output",
    ):
        a.add_argument("--" + field, required=True)
    a.add_argument("--pid", type=int, required=True)
    a.add_argument("--hwnd", type=int, required=True)
    a.add_argument("--provider", choices=["uia", "jab", "tray"], required=True)
    a.add_argument("--bridge")
    a.add_argument("--tray-identifier")
    a.add_argument("--tray-name")
    a.add_argument(
        "--tray-uid",
        type=int,
        action="append",
        default=[],
        help="actual UID hint for name discovery; repeat at most 32 times",
    )
    a.add_argument("--font-file", action="append", default=[])
    a.add_argument("--samples", type=int, default=1)
    a.add_argument("--interval-ms", type=int, default=200)
    a.add_argument("--event-duration-ms", type=int, help="optional passive WinEvent window, 1000-10000 ms; no input/task acceptance")
    a.add_argument("--motion-fps", type=int, choices=[30, 60], help="opt-in dense original-size capture; requires --samples 1 and --motion-duration-ms")
    a.add_argument("--motion-duration-ms", type=int, help="dense capture window 1000-5000 ms; no input injection")
    a.add_argument("--presentation-duration-ms", type=int, help="opt-in distinct DXGI output-present capture, 1000-5000 ms; requires one semantic snapshot and no GDI-motion flags")
    a.add_argument("--presentation-max-frames", type=int, help="DXGI PNG budget 1-301, default 301; exhausting it before the full window is a failure")
    a.add_argument("--jab-duration-ms", type=int, help="standalone v0.14 JAB callbacks/focus/text sampling, 1000-5000 ms; --provider jab --samples 1; no pixels/WinEvent/motion mixing")
    b = sub.add_parser("inspect")
    b.add_argument("--request", required=True)
    b.add_argument("--observation", required=True)
    visual = sub.add_parser("compare")
    visual.add_argument("repo")
    visual.add_argument("--run", required=True)
    visual.add_argument("--request", required=True)
    visual.add_argument("--observation", required=True)
    diagnostic = sub.add_parser("diagnose")
    diagnostic.add_argument("--request", required=True)
    diagnostic.add_argument("--diagnostics", required=True)
    c = sub.add_parser("jar-symbols")
    c.add_argument("--jar", required=True)
    c.add_argument("--sha256", required=True)
    group = c.add_mutually_exclusive_group(required=True)
    group.add_argument("--query")
    group.add_argument("--match")
    args = p.parse_args()
    try:
        result = {
            "prepare": prepare,
            "inspect": inspect,
            "compare": compare,
            "jar-symbols": jar_symbols,
            "diagnose": diagnose,
        }[args.command](args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return (
            1
            if result.get("raw_binding_checks_passed") is False
            or result.get("raw_visual_comparison_passed") is False
            or result.get("producer_failure_reported") is True
            or result.get("producer_completion_reported") is False
            or (
                args.command == "jar-symbols"
                and args.match
                and not result["unique_exact_declaration"]
            )
            else 0
        )
    except Exception as exc:
        print(
            json.dumps({"valid": False, "error": str(exc), "release_eligible": False})
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
