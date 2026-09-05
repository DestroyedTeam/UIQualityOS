#!/usr/bin/env python3
"""Evidence-bound, reversible macOS local trial records, never formal release.

This tool does NOT install, launch, stop, sign or roll back a product. Its owner
uses the existing product installer and supplies actual backup/install files.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import plistlib
import uuid
import zipfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STORE = Path.home() / ".codex/ui-quality-os/local-trials"


def module(name: str):
    spec = importlib.util.spec_from_file_location("uios_local_" + name, ROOT / "scripts" / (name + ".py"))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def sha(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def reference(path: Path) -> dict:
    if path.is_symlink():
        raise ValueError("evidence must not be a symlink")
    path = path.expanduser().resolve(strict=True)
    if path.is_file():
        if path.stat().st_size == 0:
            raise ValueError(f"empty evidence: {path}")
        return {"path": str(path), "sha256": sha(path), "size_bytes": path.stat().st_size, "kind": "file"}
    entries, total = [], 0
    for child in sorted(path.rglob("*")):
        if child.is_symlink():
            raise ValueError("backup evidence may not contain symlinks")
        if child.is_file():
            size = child.stat().st_size
            total += size
            if len(entries) >= 100000 or total > 20 * 1024**3:
                raise ValueError("backup evidence exceeds bounded manifest size")
            entries.append({"path": child.relative_to(path).as_posix(), "sha256": sha(child), "size_bytes": size})
    if not entries or total == 0:
        raise ValueError("backup directory contains no data")
    return {"path": str(path), "sha256": hashlib.sha256(canonical(entries)).hexdigest(), "size_bytes": total, "kind": "directory"}


def check_archive(path: Path, app_id: str) -> None:
    with zipfile.ZipFile(path) as archive:
        items = archive.infolist()
        if not items or len(items) > 100000 or sum(i.file_size for i in items) > 20 * 1024**3:
            raise ValueError("rollback archive is empty or exceeds bounds")
        for item in items:
            relative = Path(item.filename)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("unsafe rollback archive path")
        infos = [i for i in items if i.filename.endswith(".app/Contents/Info.plist") and i.file_size <= 1024 * 1024]
        if not any(plistlib.loads(archive.read(i)).get("CFBundleIdentifier") == app_id for i in infos):
            raise ValueError("rollback archive must contain the same product bundle identifier")
        if archive.testzip() is not None:
            raise ValueError("rollback archive CRC verification failed")


def plan_check(repo: Path, run: str) -> dict:
    fidelity = module("fidelity")
    plan, digest = fidelity.ensure_implementation_plan(repo.resolve(), run, check_only=True)
    targets = sorted({order["target"] for order in plan["work_orders"]})
    if "macos" not in targets:
        raise ValueError("the approved implementation scope does not include macOS")
    return {"run_id": run, "sha256": digest, "design_run_id": plan["design_run_id"],
            "scope": "implementation_only" if "capability_stage" in plan else "design_handoff",
            "project_targets": json.loads((repo / ".ui-os/project.json").read_text())["targets"], "delivery_targets": targets,
            "planned_cells": len(plan["work_orders"]),
            "capability_release_blockers": plan.get("capability_stage", {}).get("runtime_obligations", [])}


def native(arguments: list[str]) -> dict:
    return module("macos_capture").invoke(arguments)


def safe_installed_artifact(app: Path, relative: str) -> Path:
    part = Path(relative)
    if part.is_absolute() or ".." in part.parts or part == Path("."):
        raise ValueError("installed artifact must be an explicit app-relative file")
    result = (app / part).resolve(strict=True)
    if not result.is_relative_to(app.resolve()) or not result.is_file():
        raise ValueError("installed artifact escapes the measured app bundle")
    return result


def record(args) -> dict:
    repo, app = args.repo.resolve(), args.app.resolve()
    plan = plan_check(repo, args.run)
    measured = native(["inspect-app", "--app", str(app)])
    if measured["codesign_valid"] is not True:
        raise ValueError("installed app signature verification failed")
    build = reference(args.build_artifact)
    installed = reference(safe_installed_artifact(app, args.installed_artifact))
    if build["sha256"] != installed["sha256"]:
        raise ValueError("installed build artifact does not exactly match the packaged artifact")
    refs = {"build_artifact": build, "installed_artifact": installed,
            "rollback_archive": reference(args.rollback_archive), "data_backup": reference(args.data_backup),
            "install_log": reference(args.install_log), "user_authorization_record": reference(args.authorization_file)}
    if refs["user_authorization_record"]["kind"] != "file" or refs["user_authorization_record"]["size_bytes"] < 20:
        raise ValueError("a substantive record of the user's local installation instruction is required")
    check_archive(Path(refs["rollback_archive"]["path"]), measured["bundle_id"])
    if args.tasks_report:
        refs["tasks_report"] = reference(args.tasks_report)
    store = args.store.expanduser().resolve()
    if store.is_relative_to(repo) or store.is_relative_to(ROOT) or store.is_relative_to(app) or app.is_relative_to(store):
        raise ValueError("local trial records must stay outside product/plugin/app trees")
    store.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder = store / uuid.uuid4().hex
    folder.mkdir(mode=0o700)
    revision = module("fidelity").git_state(repo)
    value = {"schema_version": "uios.local-trial-record/v0.1", "scope": "local_development_only",
             "recorded_at": datetime.now(timezone.utc).isoformat(), "repo": str(repo), "app": measured,
             "plan": plan, "references": refs, "source_revision_observed": revision[0], "source_dirty_observed": revision[1],
             "build_binding_scope": "specified packaged artifact equals installed artifact; installed whole bundle measured separately; source revision is not compiler provenance",
             "authorization_kind": "user_instruction_record_not_cryptographic_signature",
             "rollback_check": "archive CRC and backup content hashes checked; restore remains the product installer's responsibility",
             "trust": "same-user local evidence, not externally attested release evidence",
             "release_authoritative": False, "machine_parity_passed": False, "release_eligible": False}
    path = folder / "record.json"
    with path.open("xb") as handle:
        handle.write(canonical(value))
    path.chmod(0o600)
    (folder / "record.sha256").write_text(sha(path) + "\n")
    return {"recorded": True, "record": str(path), "installed_build_recorded": True,
            "native_ui_observed": False, "functional_acceptance": "not_established_by_installation",
            "scope": "local_development_only", "release_eligible": False}


def load_record(path: Path) -> dict:
    if path.is_symlink() or sha(path) != path.with_name("record.sha256").read_text().strip():
        raise ValueError("local record bytes changed")
    value = json.loads(path.read_text())
    if value.get("schema_version") != "uios.local-trial-record/v0.1" or value.get("scope") != "local_development_only":
        raise ValueError("not a local-development record")
    if any(value.get(field) is not False for field in ("release_authoritative", "machine_parity_passed", "release_eligible")):
        raise ValueError("a local record cannot assert formal parity or release")
    return value


def verify(path: Path) -> dict:
    value = load_record(path)
    current = plan_check(Path(value["repo"]), value["plan"]["run_id"])
    if current != value["plan"]:
        raise ValueError("approved implementation plan is stale")
    app = native(["inspect-app", "--app", value["app"]["path"]])
    if app["bundle_sha256"] != value["app"]["bundle_sha256"] or not app["codesign_valid"]:
        raise ValueError("installed app changed or its signature is invalid")
    for name, ref in value["references"].items():
        if reference(Path(ref["path"])) != ref:
            raise ValueError(f"local trial evidence changed: {name}")
    observations = []
    for capture_path in sorted((path.parent / "captures").glob("*/capture.json")):
        observation = json.loads(capture_path.read_text())
        if observation.get("schema_version") != "uios.macos-native-capture/v0.1" or observation.get("release_authoritative") is not False:
            raise ValueError("not a native local-development capture")
        if observation["app"]["bundle_sha256"] != value["app"]["bundle_sha256"] or observation["app"]["path"] != value["app"]["path"]:
            raise ValueError("capture is not bound to the installed app")
        for ref in observation["frames"] + [observation["accessibility"]]:
            rel = Path(ref["path"])
            if rel.is_absolute() or ".." in rel.parts or len(rel.parts) != 1:
                raise ValueError("unsafe capture artifact path")
            artifact = capture_path.parent / rel
            if artifact.is_symlink() or sha(artifact) != ref["sha256"]:
                raise ValueError("native capture artifact changed")
        observations.append({"capture": str(capture_path), "label": observation["label"], "pid": observation["process"]["pid"]})
    return {"local_record_valid": True, "scope": "local_development_only", "installed_build_recorded": True,
            "native_ui_observed": bool(observations), "observations": observations,
            "functional_task_report_present": "tasks_report" in value["references"],
            "functional_acceptance": "requires real task review; neither installation nor a screenshot is usability acceptance",
            "formal_release_blockers": current["capability_release_blockers"],
            "release_authoritative": False, "machine_parity_passed": False, "release_eligible": False}


def capture(args) -> dict:
    verify(args.record)
    value = load_record(args.record)
    parent = args.record.resolve().parent / "captures"
    parent.mkdir(exist_ok=True, mode=0o700)
    output = parent / uuid.uuid4().hex
    observed = native(["capture", "--pid", str(args.pid), "--window", str(args.window),
                       "--app", value["app"]["path"], "--expected-app-sha256", value["app"]["bundle_sha256"],
                       "--output", str(output), "--label", args.label])
    return {"capture": str(output / "capture.json"), "label": observed["label"], "release_eligible": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("record-installed", help="bind actual existing install/build/backup files; never install a product")
    for arg in ("repo", "app", "build-artifact", "rollback-archive", "data-backup", "install-log", "authorization-file"):
        add.add_argument("--" + arg, type=Path, required=True)
    add.add_argument("--installed-artifact", required=True)
    add.add_argument("--run", required=True)
    add.add_argument("--tasks-report", type=Path)
    add.add_argument("--store", type=Path, default=DEFAULT_STORE)
    check = sub.add_parser("verify")
    check.add_argument("--record", type=Path, required=True)
    snap = sub.add_parser("capture")
    snap.add_argument("--record", type=Path, required=True)
    snap.add_argument("--pid", type=int, required=True)
    snap.add_argument("--window", type=int, required=True)
    snap.add_argument("--label", required=True)
    args = parser.parse_args()
    try:
        result = record(args) if args.command == "record-installed" else verify(args.record) if args.command == "verify" else capture(args)
    except Exception as exc:
        print(json.dumps({"local_record_valid": False, "error": str(exc), "release_eligible": False}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
