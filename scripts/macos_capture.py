#!/usr/bin/env python3
"""Install/invoke the on-demand native macOS local diagnostic collector.

No keys, daemon, product modifications, TCC edits or release attestation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
APP = Path.home() / "Applications/UIOS Capture.app"


def executable(app: Path = APP) -> Path:
    return app / "Contents/MacOS/UIOSCapture"


def invoke(arguments: list[str], *, app: Path = APP, timeout: int = 180) -> dict:
    binary = executable(app)
    if not binary.is_file():
        raise ValueError(f"native collector is not installed: {app}; run macos_capture.py install")
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)], check=True, capture_output=True)
    result = subprocess.run([str(binary), *arguments], capture_output=True, text=True, timeout=timeout)
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(result.stderr or result.stdout or "native collector returned no JSON") from exc
    if result.returncode:
        raise ValueError(value.get("error", str(value)))
    return value


def install(destination: Path) -> dict:
    if sys.platform != "darwin":
        raise ValueError("the native collector requires macOS 14 or later")
    destination = destination.expanduser().absolute()
    if destination.is_symlink() or destination.name != "UIOS Capture.app":
        raise ValueError("collector destination must be a regular UIOS Capture.app, never a product app")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".uios-capture-build-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "UIOS Capture.app"
        executable(stage).parent.mkdir(parents=True)
        info = {"CFBundleIdentifier": "local.uiqualityos.capture", "CFBundleName": "UIOS Capture",
                "CFBundleExecutable": "UIOSCapture", "CFBundlePackageType": "APPL",
                "CFBundleVersion": "0.8.0", "CFBundleShortVersionString": "0.8.0",
                "LSMinimumSystemVersion": "14.0", "LSUIElement": True,
                "NSHighResolutionCapable": True}
        (stage / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        build = subprocess.run(["/usr/bin/xcrun", "swiftc", "-O", "-parse-as-library",
                                "-target", f"{os.uname().machine}-apple-macos14.0",
                                str(ROOT / "native/macos/Capture.swift"), "-o", str(executable(stage))],
                               capture_output=True, text=True, timeout=240)
        if build.returncode:
            raise ValueError(build.stderr)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", "--identifier", "local.uiqualityos.capture", str(stage)], check=True, capture_output=True)
        doctor = invoke(["doctor"], app=stage)
        backup = None
        if destination.exists():
            backup = destination.with_name(f"UIOS Capture.previous-{uuid.uuid4().hex[:10]}.app")
            destination.rename(backup)
        try:
            stage.rename(destination)
            invoke(["doctor"], app=destination)
        except Exception:
            if destination.exists():
                shutil.rmtree(destination)
            if backup:
                backup.rename(destination)
            raise
    return {"installed": True, "app": str(destination), "executable": str(executable(destination)),
            "binary_sha256": hashlib.sha256(executable(destination).read_bytes()).hexdigest(),
            "previous_collector_backup": str(backup) if backup else None, "doctor": doctor,
            "signing": "ad-hoc; no signing key created", "release_authoritative": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["install", "doctor", "request-permissions", "inspect-app", "windows", "capture"])
    parser.add_argument("--collector-app", type=Path, default=APP)
    args, remaining = parser.parse_known_args()
    try:
        if args.command == "install" and remaining:
            raise ValueError("unknown install argument")
        result = install(args.collector_app) if args.command == "install" else invoke([args.command, *remaining], app=args.collector_app)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"valid": False, "error": str(exc), "release_eligible": False}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
