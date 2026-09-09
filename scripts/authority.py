#!/usr/bin/env python3
"""Prepare/install public authority artifacts, never create a private signing key.

Owner-only signing happens in the separately elevated Windows CNG tool. This CLI
cannot emit an approval/pass signature or convert a native observation to release.
"""

from __future__ import annotations
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(
        "uios_authority_" + name, ROOT / "scripts" / f"{name}.py"
    )
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def new_json(path, value):
    path = Path(path).expanduser().absolute()
    with path.open("xb") as f:
        f.write(module("fidelity").canonical_bytes(value))
    return str(path)


def root_info(path, expected):
    f = module("fidelity")
    t = module("trust_store")
    raw = f.assert_regular(Path(path), label="public authority root").read_bytes()
    if len(raw) > 65536:
        raise ValueError("public root exceeds 64 KiB")
    root = json.loads(raw)
    t.validate_root(root)
    digest = f.sha_bytes(raw)
    if expected != digest:
        raise ValueError(
            f"public root SHA256 {digest} does not match expected {expected}; do not replace an old frozen pin"
        )
    return raw, root, digest


def install_root(args):
    raw, _root, digest = root_info(args.public_root, args.expected_sha256)
    t = module("trust_store")
    destination = t.system_directory() / "trust-root.json"
    if sys.platform == "win32":
        raise ValueError(
            "Windows owner installation uses the installed UIOSAuthority.exe install-root in a separate elevated console"
        )
    if os.geteuid() != 0 or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError(
            "public root installation requires an owner-operated elevated terminal, not agent elevation/redirected stdin"
        )
    if os.environ.get("UIOS_TEST_MODE") or os.environ.get("UIOS_DATA_HOME"):
        raise ValueError("production install forbids test/data overrides")
    t.posix_check(destination.parent.parent)
    if destination.parent.exists():
        t.posix_check(destination.parent)
    old = None
    if destination.exists():
        t.posix_check(destination)
        old = destination.read_bytes()
        if args.replace_expected_sha256 != module("fidelity").sha_bytes(old):
            raise ValueError(
                "existing root cannot be replaced without its exact previous SHA256 and a separately reviewed new baseline"
            )
    elif args.replace_expected_sha256:
        raise ValueError("replacement expected but root missing")
    print(
        f"Install public root {digest} at {destination}. No private key or release pass is created."
    )
    if input("Type INSTALL " + digest + ": ") != "INSTALL " + digest:
        raise ValueError("owner did not authorize exact root")
    destination.parent.mkdir(mode=0o755, exist_ok=True)
    t.posix_check(destination.parent)
    backup = None
    if old is not None:
        backup = destination.with_name(
            "trust-root.previous-" + module("fidelity").sha_bytes(old) + ".json"
        )
        if backup.exists():
            if backup.read_bytes() != old:
                raise ValueError("existing rollback backup differs")
        else:
            with backup.open("xb") as h:
                h.write(old)
            backup.chmod(0o644)
    fd, tmp = tempfile.mkstemp(prefix=".trust-root-", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as h:
            h.write(raw)
            h.flush()
            os.fsync(h.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, destination)
        t.read_root(digest)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return {
        "installed_public_root": str(destination),
        "sha256": digest,
        "rollback_public_root": str(backup) if backup else None,
        "release_eligible": False,
    }


def import_enrollment(args):
    f = module("fidelity")
    root, _ = f.pinned_trust_root(args.trust_root_sha256)
    value = f.read_json(Path(args.file), label="externally enrolled public principal")
    keys = {
        "schema_version",
        "identity",
        "role",
        "trust_level",
        "verification",
        "trust_attestation",
    }
    if set(value) != keys or value["trust_level"] != "root_attested":
        raise ValueError(
            "only root-attested public identity/native enrollment supported"
        )
    identity = value["identity"]
    role = value["role"]
    subject = f.identity_subject(identity)
    patterns = {
        "implementer": f.IMPLEMENTER_RE,
        "reviewer": f.REVIEWER_RE,
        "human": f.HUMAN_RE,
        "capture": re.compile(r"^native-capture:[A-Za-z0-9._-]+$"),
    }
    if role not in patterns or not patterns[role].fullmatch(identity):
        raise ValueError("principal role/identity invalid")
    schema = (
        "uios.native-enrollment/v0.9"
        if role == "capture"
        else "uios.identity-enrollment/v0.5"
    )
    if value["schema_version"] != schema:
        raise ValueError("enrollment schema/role mismatch")
    unsigned = dict(value)
    trust = unsigned.pop("trust_attestation")
    purpose = "native-enrollment" if role == "capture" else "identity-enrollment"
    if (
        trust.get("scheme") != "rsa-pkcs1v15-sha256"
        or trust.get("key_id") != root["key_id"]
        or not f.rsa_verify_pkcs1_v15_sha256(
            f.canonical_bytes({"purpose": purpose, "payload": unsigned}),
            trust.get("signature"),
            root["modulus_hex"],
            root["exponent"],
        )
    ):
        raise ValueError("enrollment was not signed by the pinned root")
    verifier = value["verification"]
    if set(verifier) != {"scheme", "key_id", "modulus_hex", "exponent"}:
        raise ValueError("public principal key is malformed")
    module("trust_store").validate_root(
        {
            "schema_version": "uios.trust-root/v0.5",
            "algorithm": verifier["scheme"],
            **{k: v for k, v in verifier.items() if k != "scheme"},
        }
    )
    if verifier["modulus_hex"] == root["modulus_hex"]:
        raise ValueError("root key cannot alias an operational principal")
    for existing in (f.data_home() / "attestation").glob("*/*/enrollment.json"):
        current = f.read_json(existing, label="existing enrollment")
        same = (
            current.get("verification", {}).get("modulus_hex")
            == verifier["modulus_hex"]
        )
        if same and current.get("identity") != identity:
            raise ValueError("one physical key cannot be aliased across principals")
    directory = {
        "implementer": "implementers",
        "reviewer": "reviewers",
        "human": "humans",
        "capture": "native-captures",
    }[role]
    destination = (
        f.data_home() / "attestation" / directory / subject / "enrollment.json"
    )
    f.write_once(destination, f.canonical_bytes(value), anchor=f.data_home())
    return {
        "installed_public_enrollment": str(destination),
        "role": role,
        "release_eligible": False,
    }


def signing_request(args):
    f = module("fidelity")
    repo = f.repo_path(args.repo)
    if args.command == "prepare-principal":
        plan, _ = f.ensure_implementation_plan(repo, args.run, check_only=True)
        contract, raw, *_ = f.contract_artifact(repo, require_runtime_trust=False)
        if not f.IMPLEMENTER_RE.fullmatch(args.identity):
            raise ValueError("implementer identity required")
        builds = f.mapping(args.build, "build")
        apps = f.mapping(args.app_id, "app-id")
        adapters = f.mapping(args.adapter, "adapter")
        targets = sorted({c["target"] for c in contract["cells"]})
        if (
            set(builds) != set(targets)
            or set(apps) != set(targets)
            or set(adapters) != set(targets)
        ):
            raise ValueError("candidate must bind every delivery target")
        projected = []
        for target in targets:
            digest, _size, _kind = f.hash_tree(Path(builds[target]))
            projected.append(
                {
                    "target": target,
                    "build_sha256": digest,
                    "app_id": apps[target],
                    "adapter": adapters[target],
                }
            )
        payload = {
            "schema_version": "uios.implementation-principal/v0.5",
            "run_id": args.run,
            "implementer": args.identity,
            "challenge": secrets.token_hex(32),
            "contract_sha256": f.sha_bytes(raw),
            "source_tree_sha256": f.source_state(repo)["tree_sha256"],
            "targets": projected,
            "issued_at": f.now_iso(),
        }
        purpose = "implementation-principal"
    else:
        evidence, digest = f.compute_verification(repo, args.run)
        if not evidence["machine_parity_passed"]:
            raise ValueError(
                "cannot request a passing approval before all authoritative machine lanes pass"
            )
        common = {
            "run_id": args.run,
            "reviewer": args.identity,
            "verdict": "pass",
            "issued_at": f.now_iso(),
            "roots": f.receipt_roots(evidence, digest),
            "expected_cell_ids": evidence["expected_cell_ids"],
            "observed_cell_ids": evidence["observed_cell_ids"],
        }
        if args.command == "prepare-review":
            if not f.REVIEWER_RE.fullmatch(args.identity):
                raise ValueError("independent reviewer required")
            _run, contract, contract_sha, *_ = f.load_contract_snapshot(repo, args.run)
            candidate, *_ = f.load_candidate(repo, args.run, contract, contract_sha)
            if f.identity_subject(args.identity) == f.identity_subject(
                candidate["implementer"]
            ):
                raise ValueError("implementer cannot self-review")
            payload = {
                "schema_version": "uios.fidelity-review/v0.5",
                **common,
                "implementer": candidate["implementer"],
                "findings": args.finding,
            }
            purpose = "fidelity-review"
        else:
            if not f.HUMAN_RE.fullmatch(args.identity) or len(args.note.strip()) < 20:
                raise ValueError(
                    "actual human identity and substantive task note required"
                )
            payload = {
                "schema_version": "uios.fidelity-human/v0.5",
                **common,
                "note": args.note.strip(),
            }
            purpose = "fidelity-human"
    request = {
        "schema_version": "uios.signing-request/v0.9",
        "purpose": purpose,
        "payload": payload,
        "payload_sha256": f.sha_json(payload),
    }
    return {
        "request": new_json(args.output, request),
        "signed": False,
        "release_eligible": False,
    }


def native_request_payload(args):
    f = module("fidelity")
    repo = f.repo_path(args.repo)
    plan, digest = f.ensure_implementation_plan(repo, args.run, check_only=True)
    orders = {o["cell_id"]: o for o in plan["work_orders"]}
    if args.cell not in orders or orders[args.cell]["target"] != "windows":
        raise ValueError("exact planned Windows cell required")
    build = Path(args.build).resolve(strict=True)
    if not build.is_dir():
        raise ValueError("native broker requires an unpacked package directory")
    files = []
    for path in sorted(build.rglob("*"), key=lambda p: p.relative_to(build).as_posix()):
        if path.is_symlink():
            raise ValueError("package symlinks/reparse points unsupported")
        if path.is_file():
            files.append(
                {
                    "path": path.relative_to(build).as_posix(),
                    "sha256": f.sha_file(path),
                    "size_bytes": path.stat().st_size,
                }
            )
    if not files or len(files) > 100000:
        raise ValueError("invalid package file count")
    if args.executable not in {p["path"] for p in files}:
        raise ValueError("product-relative executable is not in the package")
    candidate = repo / ".ui-os/fidelity/runs" / args.run / "candidate.json"
    candidate_sha = None
    contract_raw = (candidate.parent / "contract.json").read_bytes()
    # Capability-remediation acquisition must not require the formal adapter
    # whose availability it is meant to establish. Missing candidate stays null.
    if candidate.exists():
        value = f.read_json(candidate, label="candidate")
        if value.get("implementation_plan_sha256") != digest:
            raise ValueError("candidate is not bound to the current immutable plan")
        registered = next(
            (t for t in value["targets"] if t["target"] == "windows"), None
        )
        if not registered or f.hash_tree(build)[0] != registered["build"]["sha256"]:
            raise ValueError(
                "requested package is not the exact registered Windows build"
            )
        candidate_sha = f.sha_file(candidate)
    request = {
        "schema_version": "uios.windows-native-request/v0.9",
        "run_id": args.run,
        "cell_id": args.cell,
        "target": "windows",
        "candidate_sha256": candidate_sha,
        "contract_sha256": f.sha_bytes(contract_raw),
        "implementation_plan_sha256": digest,
        "nonce": secrets.token_hex(32),
        "build_path": args.guest_build_path.replace(
            "{file_set_sha256}", f.sha_json(files)
        ),
        "executable_relative_path": args.executable,
        "expected_files": files,
        "expected_file_set_sha256": f.sha_json(files),
    }
    return request


def native_request(args):
    request = native_request_payload(args)
    return {
        "request": new_json(args.output, request),
        "expected_file_set_sha256": request["expected_file_set_sha256"],
        "guest_build_path": request["build_path"],
        "request_only": True,
        "release_eligible": False,
    }


def verify_native(args):
    f = module("fidelity")
    root, _ = f.pinned_trust_root(args.trust_root_sha256)
    enrollment = f.read_json(
        Path(args.enrollment), label="root-enrolled native observer"
    )
    if (
        enrollment.get("schema_version") != "uios.native-enrollment/v0.9"
        or enrollment.get("role") != "capture"
        or enrollment.get("trust_level") != "root_attested"
    ):
        raise ValueError("not a native observation enrollment")
    unsigned = dict(enrollment)
    signature = unsigned.pop("trust_attestation", {})
    if (
        signature.get("key_id") != root["key_id"]
        or signature.get("scheme") != "rsa-pkcs1v15-sha256"
        or not f.rsa_verify_pkcs1_v15_sha256(
            f.canonical_bytes({"purpose": "native-enrollment", "payload": unsigned}),
            signature.get("signature"),
            root["modulus_hex"],
            root["exponent"],
        )
    ):
        raise ValueError("native enrollment root signature is invalid")
    capture = f.read_json(Path(args.capture), label="native signed observation")
    request = f.read_json(Path(args.request), label="exact fresh native request")
    if (
        capture.get("schema_version") != "uios.windows-native-observation/v0.9"
        or capture.get("request") != request
        or capture.get("request_sha256") != f.sha_json(request)
    ):
        raise ValueError(
            "native observation is not bound to the expected request/cell/nonce/build"
        )
    if capture.get("measured_file_set_sha256") != request.get(
        "expected_file_set_sha256"
    ):
        raise ValueError("native measured file set differs from request")
    if any(
        capture.get(k) is not False
        for k in ("release_authoritative", "machine_parity_passed", "release_eligible")
    ):
        raise ValueError("raw native observations cannot assert formal release")
    error = f.verify_identity_attestation(
        capture, "native-capture", enrollment["verification"]
    )
    if error:
        raise ValueError(error)
    parent = Path(args.capture).resolve().parent
    for file, field in (("frame.png", "screenshot_sha256"), ("uia.json", "uia_sha256")):
        path = f.assert_regular(
            parent / file, label="native raw evidence", anchor=parent
        )
        if f.sha_file(path) != capture.get(field):
            raise ValueError("native artifact hash changed: " + file)
    return {
        "native_observation_signature_valid": True,
        "native_file_set_bound": True,
        "request_binding_only": True,
        "cell_state_semantics_verified": False,
        "uia_status": capture.get("uia_status"),
        "remaining": capture.get("unverified_lanes", []),
        "release_authoritative": False,
        "machine_parity_passed": False,
        "release_eligible": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    install = sub.add_parser("install-root")
    install.add_argument("--public-root", required=True)
    install.add_argument("--expected-sha256", required=True)
    install.add_argument("--replace-expected-sha256")
    doctor = sub.add_parser("doctor")
    doctor.add_argument("--expected-sha256", required=True)
    imp = sub.add_parser("import-enrollment")
    imp.add_argument("--file", required=True)
    imp.add_argument("--trust-root-sha256", required=True)
    for command in ("prepare-principal", "prepare-review", "prepare-human"):
        s = sub.add_parser(command)
        s.add_argument("repo")
        s.add_argument("--run", required=True)
        s.add_argument("--identity", required=True)
        s.add_argument("--output", required=True)
        if command == "prepare-principal":
            for field in ("build", "app-id", "adapter"):
                s.add_argument("--" + field, action="append", required=True)
        elif command == "prepare-review":
            s.add_argument("--finding", action="append", required=True)
        else:
            s.add_argument("--note", required=True)
    n = sub.add_parser("prepare-native")
    n.add_argument("repo")
    n.add_argument("--run", required=True)
    n.add_argument("--cell", required=True)
    n.add_argument("--build", required=True)
    n.add_argument("--executable", required=True)
    n.add_argument(
        "--guest-build-path",
        required=True,
        help="protected Windows destination, e.g. C:\\Program Files\\UI Quality OS\\builds\\{file_set_sha256}; placeholder is replaced with the measured file-set digest",
    )
    n.add_argument("--output", required=True)
    v = sub.add_parser("verify-native")
    for field in ("capture", "request", "enrollment", "trust-root-sha256"):
        v.add_argument("--" + field, required=True)
    args = p.parse_args()
    try:
        if args.command == "doctor":
            root, path = module("trust_store").read_root(args.expected_sha256)
            result = {
                "public_root_ready": True,
                "path": str(path),
                "key_id": root["key_id"],
                "enrollment_and_capture_not_implied": True,
                "release_eligible": False,
            }
        elif args.command == "install-root":
            result = install_root(args)
        elif args.command == "import-enrollment":
            result = import_enrollment(args)
        elif args.command == "verify-native":
            result = verify_native(args)
        elif args.command == "prepare-native":
            result = native_request(args)
        else:
            result = signing_request(args)
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        print(
            json.dumps({"valid": False, "error": str(exc), "release_eligible": False})
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
