#!/usr/bin/env python3
"""Bounded normal-user probe qualification workbench, NOT a release broker.

Prepare derived requests without touching frozen inputs, run one explicit case,
and inspect original output using built-in oracles. No product launch, input,
key/root operation, signer, reference rewrite, or caller-selected executable.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import copy
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import time
from types import SimpleNamespace
import uuid

ROOT = Path(__file__).resolve().parents[1]
FLAGS = {"release_authoritative": False, "machine_parity_passed": False, "release_eligible": False}
CASES = {"baseline", "stale-file", "wrong-name", "passive-events"}


def evidence_module():
    spec = importlib.util.spec_from_file_location("uios_qualification_evidence", ROOT / "scripts/windows_evidence.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def safe_path(path):
    p = Path(os.path.abspath(path))
    for part in [*reversed(p.parents), p]:
        if part.exists() or part.is_symlink():
            s = part.lstat()
            if part.is_symlink() or getattr(s, "st_file_attributes", 0) & 0x400:
                raise ValueError("symlink/reparse paths are not permitted")
    return p


def read(path, limit=16 * 1024 * 1024):
    p = safe_path(path)
    if not p.is_file() or p.stat().st_size > limit:
        raise ValueError("bounded regular input required")
    return p.read_bytes()


def load(path):
    def pairs(items):
        obj = {}
        for k, v in items:
            if k in obj:
                raise ValueError("duplicate JSON key")
            obj[k] = v
        return obj
    def constant(value):
        raise ValueError("non-finite JSON number: " + value)
    return json.loads(read(path), object_pairs_hook=pairs, parse_constant=constant)


def save(path, value):
    p = safe_path(path)
    with p.open("xb") as f:
        f.write(canonical(value))


def package_check(folder, expected_sha):
    folder = safe_path(folder)
    if not re.fullmatch(r"[a-f0-9]{64}", expected_sha):
        raise ValueError("exact independently supplied package manifest SHA256 required")
    if digest(read(folder / "manifest.json")) != expected_sha:
        raise ValueError("probe package manifest differs")
    manifest = load(folder / "manifest.json")
    if manifest.get("schema_version") != "uios.probe-package/v0.10" or manifest.get("runtime") not in {"win-x64", "win-arm64"}:
        raise ValueError("not a supported Windows probe package")
    entries = manifest.get("files")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 16:
        raise ValueError("probe package file budget differs")
    names = set()
    for e in entries:
        if not isinstance(e, dict) or set(e) != {"path", "sha256", "size_bytes"}:
            raise ValueError("malformed package file")
        name = e["path"]
        if not isinstance(name, str) or not re.fullmatch(r"UIOSProbe\.[A-Za-z0-9.]+", name) or name.casefold() in names:
            raise ValueError("unsafe or duplicate probe file path")
        names.add(name.casefold())
        raw = read(folder / name, 32 * 1024 * 1024)
        if type(e["size_bytes"]) is not int or len(raw) != e["size_bytes"] or digest(raw) != e["sha256"]:
            raise ValueError("probe package file bytes differ")
    if not {"uiosprobe.exe", "uiosprobe.dll", "uiosprobe.deps.json", "uiosprobe.runtimeconfig.json"} <= names:
        raise ValueError("incomplete probe package")
    actual = {p.name.casefold() for p in folder.iterdir()}
    if actual != names | {"manifest.json"} or len(list(folder.iterdir())) != len(actual):
        raise ValueError("extra or case-aliased package entries")
    return manifest


def derive(source, case, nonce):
    if case not in CASES or not re.fullmatch(r"[a-f0-9]{64}", nonce):
        raise ValueError("unknown case or invalid nonce")
    value = copy.deepcopy(source)
    value["nonce"] = nonce
    if case == "stale-file":
        original = value["expected_files"][0]["sha256"]
        value["expected_files"][0]["sha256"] = ("0" if original[0] != "0" else "1") + original[1:]
        value["expected_file_set_sha256"] = digest(canonical(value["expected_files"]))
    elif case == "wrong-name":
        if source["provider"] != "tray":
            raise ValueError("wrong-name case is specific to Explorer notification identity")
        value["tray_identifier"]["name"] += " [UIOS negative identity]"
    elif case == "passive-events":
        value.pop("motion_capture", None)
        value.pop("presentation_capture", None)
        value.pop("jab_trace", None)
        value.update(schema_version="uios.windows-probe-request/v0.11", event_duration_ms=5000, samples=1)
    return value


def validate_source(source):
    w = evidence_module()
    w.observation_schema(source)
    w.validate_selectors(source["selectors"])
    if source.get("target") != "windows" or source.get("provider") not in {"uia", "jab", "tray"} or type(source.get("pid")) is not int or source["pid"] <= 0:
        raise ValueError("fresh target-bound Windows request required")
    for k in ("nonce", "contract_sha256", "implementation_plan_sha256", "expected_file_set_sha256", "selector_binding_sha256"):
        if not isinstance(source.get(k), str) or not re.fullmatch(r"[a-f0-9]{64}", source[k]):
            raise ValueError("missing request binding hash")
    if not source.get("expected_files") or digest(canonical(source["expected_files"])) != source["expected_file_set_sha256"] or digest(canonical(source["selectors"])) != source["selector_binding_sha256"]:
        raise ValueError("request file-set/selector binding differs")


def prepare(args):
    package = package_check(args.package, args.manifest_sha256)
    source = load(args.request)
    validate_source(source)
    output = safe_path(args.output)
    # Never generate inside the tool package; source and product bytes are inputs.
    if output == safe_path(args.package) or safe_path(args.package) in output.parents:
        raise ValueError("qualification output must be outside probe package")
    if source.get("build_path") and (output == safe_path(source["build_path"]) or safe_path(source["build_path"]) in output.parents):
        raise ValueError("qualification output must be outside product build")
    output.mkdir(parents=True, exist_ok=False)
    save(output / "source-request.json", source)
    cases = []
    for name in sorted(CASES - ({"wrong-name"} if source["provider"] != "tray" else set())):
        value = derive(source, name, uuid.uuid4().hex + uuid.uuid4().hex)
        path = name + ".request.json"
        save(output / path, value)
        cases.append({"id": name, "request": path, "request_sha256": digest(canonical(value))})
    suite = {"schema_version": "uios.windows-qualification-suite/v0.11",
             "source_request_sha256": digest(canonical(source)), "probe_manifest_sha256": args.manifest_sha256,
             "runtime": package["runtime"], "provider": source["provider"], "cases": cases,
             "scope": "Derived qualification inputs only; not a design approval or product release campaign.", **FLAGS}
    save(output / "suite.json", suite)
    return {"suite": str(output), "suite_sha256": digest(canonical(suite)), "cases": [c["id"] for c in cases], **FLAGS}


def suite_case(suite_dir, case, package, manifest_sha):
    folder = safe_path(suite_dir)
    manifest = package_check(package, manifest_sha)
    suite, source = load(folder / "suite.json"), load(folder / "source-request.json")
    validate_source(source)
    if (suite.get("schema_version") != "uios.windows-qualification-suite/v0.11"
        or suite.get("probe_manifest_sha256") != manifest_sha or suite.get("runtime") != manifest["runtime"]
        or suite.get("source_request_sha256") != digest(canonical(source))
        or any(suite.get(k) is not False for k in FLAGS)):
        raise ValueError("suite/source/package binding differs")
    allowed = CASES - ({"wrong-name"} if source["provider"] != "tray" else set())
    cases = suite.get("cases")
    if not isinstance(cases, list) or len(cases) != len(allowed) or {c.get("id") for c in cases} != allowed:
        raise ValueError("qualification case set omitted/duplicated")
    for c in cases:
        if set(c) != {"id", "request", "request_sha256"} or c["request"] != c["id"] + ".request.json":
            raise ValueError("noncanonical case request")
        req = load(folder / c["request"])
        if req != derive(source, c["id"], req.get("nonce", "")) or digest(canonical(req)) != c["request_sha256"]:
            raise ValueError("derived case differs from fixed qualification mutation")
    selected = next((c for c in cases if c["id"] == case), None)
    if selected is None:
        raise ValueError("case is unavailable for this provider")
    return suite, source, selected, manifest


@contextmanager
def package_locks(folder, manifest):
    """Windows read locks for the actual EXE, DLL, runtime metadata and manifest."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handles = []
    try:
        for name in ["manifest.json"] + [e["path"] for e in manifest["files"]]:
            handle = kernel.CreateFileW(str(safe_path(Path(folder) / name)), 0x80000000, 1, None, 3, 0, None)
            if handle in (None, ctypes.c_void_p(-1).value):
                raise ValueError("cannot read-lock exact probe package")
            handles.append(handle)
        yield
    finally:
        for h in handles:
            kernel.CloseHandle(h)


def foreground():
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = ctypes.c_void_p
    return user.GetForegroundWindow() or 0


def runtime_preflight(args):
    manifest = package_check(args.package, args.manifest_sha256)
    runtime = evidence_module().module("windows_runtime")
    io = SimpleNamespace(safe_path=safe_path, read=read, load=load, digest=digest)
    return runtime.preflight(args.package, manifest["runtime"], io, getattr(args, "dotnet_root", None))


def collect_manifest(output):
    files = [{"path": p.relative_to(output).as_posix(), "sha256": digest(read(p)), "size_bytes": p.stat().st_size}
             for p in sorted(output.rglob("*")) if p.is_file()]
    save(output / "collection.json", {"schema_version": "uios.qualification-collection/v0.11", "files": files, **FLAGS})


def run_case(args):
    if os.name != "nt":
        raise ValueError("native execution requires Windows; host inspection is separate")
    if ctypes.windll.shell32.IsUserAnAdmin():
        raise ValueError("qualification must run as normal user, not elevated owner")
    delay = args.start_delay_ms
    if not 0 <= delay <= 10000:
        raise ValueError("operator preparation delay must be 0-10000 ms")
    suite, _, case, manifest = suite_case(args.suite, args.case, args.package, args.manifest_sha256)
    output = safe_path(args.output)
    if safe_path(args.package) == output or safe_path(args.package) in output.parents:
        raise ValueError("output must be outside probe package")
    request = load(safe_path(args.suite) / case["request"])
    if request.get("build_path") and (output == safe_path(request["build_path"]) or safe_path(request["build_path"]) in output.parents):
        raise ValueError("qualification output must be outside product build")
    output.mkdir(parents=True, exist_ok=False)
    # Copy exact derived input to each independent run; never modify suite source.
    save(output / "request.json", request)
    observation = output / "observed"
    with package_locks(args.package, manifest):
        package_check(args.package, args.manifest_sha256)
        prerequisites = runtime_preflight(args)
        save(output / "runtime-preflight.json", prerequisites)
        time.sleep(delay / 1000)
        before = foreground()
        started = time.monotonic()
        timed_out = False
        launch_error = None
        with (output / "stdout.bin").open("xb") as stdout, (output / "stderr.bin").open("xb") as stderr:
            if not prerequisites["available"]:
                code = 78  # prerequisite blocked, never a successful negative oracle
            else:
                environment = evidence_module().module("windows_runtime").child_environment(prerequisites["selected"]["root"], manifest["runtime"])
                try:
                    result = subprocess.run([str(safe_path(args.package) / "UIOSProbe.exe"), "--request", str(output / "request.json"), "--output", str(observation)],
                                            stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, cwd=str(safe_path(args.package)),
                                            env=environment, timeout=35, creationflags=subprocess.CREATE_NO_WINDOW, check=False)
                    code = result.returncode
                except subprocess.TimeoutExpired:
                    # subprocess kills only its own probe child, never the product.
                    code = 124
                    timed_out = True
                except OSError as error:
                    # Process creation failed (e.g. unsupported OS architecture).
                    # Keep this distinct from a native producer's exit code 1.
                    code = 125
                    launch_error = {"type": type(error).__name__, "message": str(error),
                                    "errno": error.errno, "winerror": getattr(error, "winerror", None)}
                    save(output / "launch-error.json", launch_error)
        after = foreground()
        package_check(args.package, args.manifest_sha256)
    receipt = {"schema_version": "uios.windows-qualification-run/v0.12", "case_id": args.case,
               "suite_sha256": digest(canonical(suite)), "request_sha256": digest(canonical(request)),
               "probe_manifest_sha256": args.manifest_sha256, "exit_code": code,
               "start_delay_ms": delay,
               "elapsed_ms": int((time.monotonic() - started) * 1000), "runner_timeout": timed_out,
               "runtime_preflight_sha256": digest(canonical(prerequisites)), "probe_launch_attempted": prerequisites["available"],
               "launch_error_sha256": None if launch_error is None else digest(canonical(launch_error)),
               "child_gui_errors_disabled": True,
               "foreground_before": before, "foreground_after": after, **FLAGS}
    save(output / "run.json", receipt)
    collect_manifest(output)
    return {"output": str(output), "native_exit_code": code, "oracle_pending": True, **FLAGS}


def inspect_case(args):
    suite, _, case, manifest = suite_case(args.suite, args.case, args.package, args.manifest_sha256)
    output = safe_path(args.output)
    collection = load(output / "collection.json")
    entries = collection.get("files", [])
    request_limit = load(safe_path(args.suite) / case["request"])
    motion_count = evidence_module().module("windows_motion").validate_spec(request_limit) if request_limit.get("schema_version") == "uios.windows-probe-request/v0.12" else 0
    present_count = evidence_module().module("windows_presentation").validate_spec(request_limit) if request_limit.get("schema_version") == "uios.windows-probe-request/v0.13" else 0
    if collection.get("schema_version") != "uios.qualification-collection/v0.11" or not 1 <= len(entries) <= 64 + motion_count + present_count or any(collection.get(k) is not False for k in FLAGS):
        raise ValueError("invalid collection manifest")
    seen = set()
    for e in entries:
        name = e.get("path")
        if not isinstance(name, str) or not re.fullmatch(r"(?:observed/)?[a-zA-Z0-9_.-]+", name) or name in seen:
            raise ValueError("unsafe/duplicate collected file")
        seen.add(name)
        raw = read(output / name)
        if digest(raw) != e.get("sha256") or len(raw) != e.get("size_bytes"):
            raise ValueError("collected bytes changed")
    actual = {p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file()}
    if actual != seen | {"collection.json"}:
        raise ValueError("unlisted/missing collected files")
    receipt, request = load(output / "run.json"), load(output / "request.json")
    if (type(receipt.get("exit_code")) is not int
        or type(receipt.get("elapsed_ms")) is not int or not 0 <= receipt["elapsed_ms"] <= 45000
        or type(receipt.get("start_delay_ms")) is not int or not 0 <= receipt["start_delay_ms"] <= 10000
        or type(receipt.get("runner_timeout")) is not bool
        or any(type(receipt.get(k)) is not int or receipt[k] < 0 for k in ("foreground_before", "foreground_after"))):
        raise ValueError("malformed native run timing/exit/foreground facts")
    if (receipt.get("schema_version") not in {"uios.windows-qualification-run/v0.11", "uios.windows-qualification-run/v0.12"} or receipt.get("case_id") != args.case
        or receipt.get("suite_sha256") != digest(canonical(suite)) or receipt.get("request_sha256") != case["request_sha256"]
        or receipt.get("probe_manifest_sha256") != args.manifest_sha256
        or digest(canonical(request)) != case["request_sha256"] or any(receipt.get(k) is not False for k in FLAGS)):
        raise ValueError("native run binding differs")
    if receipt["schema_version"].endswith("/v0.12"):
        prerequisites = load(output / "runtime-preflight.json")
        if (receipt.get("runtime_preflight_sha256") != digest(canonical(prerequisites))
            or prerequisites.get("schema_version") != "uios.windows-runtime-preflight/v0.12"
            or prerequisites.get("runtime") != manifest["runtime"]
            or type(prerequisites.get("available")) is not bool
            or type(receipt.get("probe_launch_attempted")) is not bool
            or receipt["probe_launch_attempted"] is not prerequisites["available"]
            or receipt.get("child_gui_errors_disabled") is not True
            or any(prerequisites.get(k) is not False for k in ("runtime_start_verified", "runtime_integrity_attested", "probe_launched"))):
            raise ValueError("runtime preflight/launch binding differs")
        if receipt.get("launch_error_sha256") is not None:
            if (receipt["exit_code"] != 125 or receipt["runner_timeout"] or not receipt["probe_launch_attempted"]
                or (output / "observed").exists()
                or receipt["launch_error_sha256"] != digest(canonical(load(output / "launch-error.json")))):
                raise ValueError("launch-error receipt binding differs")
        elif (output / "launch-error.json").exists():
            raise ValueError("unbound process-launch error")
        if not prerequisites["available"]:
            if receipt["exit_code"] != 78 or receipt["runner_timeout"] or (output / "observed").exists():
                raise ValueError("blocked prerequisite cannot contain a native observation")
            return {"case_id": args.case, "raw_case_behavior_matched": False, "native_exit_code": receipt["exit_code"],
                    "failure_classification": "runtime_prerequisite_blocked", "probe_launched": False,
                    "independent_qualification": "pending", "all_lane_broker_qualified": False, **FLAGS}
    if not (output / "observed/diagnostics.jsonl").exists():
        # Preserve host startup failures, including the old GUI apphost failure.
        # A missing-runtime failure is never the expected stale/wrong-name failure.
        return {"case_id": args.case, "raw_case_behavior_matched": False, "native_exit_code": receipt["exit_code"],
                "failure_classification": "native_probe_not_started_or_diagnostics_missing",
                "stderr_sha256": digest(read(output / "stderr.bin")), "runner_timeout": receipt["runner_timeout"],
                "independent_qualification": "pending", "all_lane_broker_qualified": False, **FLAGS}
    w = evidence_module()
    d = w.diagnose(SimpleNamespace(request=output / "request.json", diagnostics=output / "observed/diagnostics.jsonl"))
    passed = False
    detail = None
    if args.case in {"baseline", "passive-events"}:
        if not (output / "observed/observation.json").exists():
            # An expected-positive producer may fail, e.g. DXGI access lost or
            # an exhausted pixel budget. Keep the original failure consumable;
            # do not replace it with FileNotFoundError or a negative-case pass.
            return {"case_id": args.case, "raw_case_behavior_matched": False, "native_exit_code": receipt["exit_code"],
                    "failure_classification": "native_observation_unavailable", "detail": d,
                    "independent_qualification": "pending", "all_lane_broker_qualified": False, **FLAGS}
        observed = load(output / "observed/observation.json")
        hashes = {e["path"]: e["sha256"] for e in manifest["files"]}
        if observed.get("observer_executable_sha256") != hashes["UIOSProbe.exe"] or observed.get("observer_assembly_sha256") != hashes["UIOSProbe.dll"]:
            raise ValueError("observation producer bytes differ from exact package")
        detail = w.inspect(SimpleNamespace(request=output / "request.json", observation=output / "observed/observation.json"))
        passed = receipt["exit_code"] == 0 and d["producer_completion_reported"] and detail["raw_binding_checks_passed"]
    else:
        failure = load(output / "observed/error.json")
        primary = failure.get("primary_error", {})
        common = (receipt["exit_code"] == 1 and d["producer_failure_reported"] and not d["producer_completion_reported"]
                  and failure.get("diagnostics_closed") is True and failure.get("secondary_errors") == []
                  and not (output / "observed/observation.json").exists())
        if args.case == "wrong-name":
            passed = common and primary.get("type") == "TrayMatchException" and any(s.get("complete") is True and s.get("exact_matches") == 0 for s in d["uia_search_results"])
        elif args.case == "stale-file":
            passed = common and primary.get("type") == "IOException" and primary.get("message") == "current package file bytes differ: " + request["expected_files"][0]["path"]
        detail = {"primary_error": primary, "diagnostics_closed": failure.get("diagnostics_closed")}
    passed = bool(passed and receipt.get("runner_timeout") is False and not d["timeout_present"] and not d["diagnostics_truncated"])
    return {"case_id": args.case, "raw_case_behavior_matched": passed, "native_exit_code": receipt["exit_code"],
            "foreground_endpoints_equal": receipt.get("foreground_before") == receipt.get("foreground_after"),
            "detail": detail, "independent_qualification": "pending", "all_lane_broker_qualified": False, **FLAGS}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("prepare", "run", "inspect", "preflight"):
        c = sub.add_parser(name)
        c.add_argument("--package", required=True)
        c.add_argument("--manifest-sha256", required=True)
        if name != "preflight":
            c.add_argument("--output", required=True)
        if name == "prepare":
            c.add_argument("--request", required=True)
        elif name != "preflight":
            c.add_argument("--suite", required=True)
            c.add_argument("--case", choices=sorted(CASES), required=True)
        if name == "run":
            c.add_argument("--start-delay-ms", type=int, default=3000, help="time for operator to foreground the authorized state; no input is injected")
        if name in {"run", "preflight"}:
            c.add_argument("--dotnet-root", help="explicit existing architecture-matched runtime; no fallback or installation")
    args = p.parse_args()
    try:
        result = {"prepare": prepare, "run": run_case, "inspect": inspect_case, "preflight": runtime_preflight}[args.command](args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(result.get("raw_case_behavior_matched") is False or result.get("available") is False or result.get("native_exit_code") in {78, 124, 125})
    except Exception as e:
        print(json.dumps({"error": str(e), **FLAGS}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
