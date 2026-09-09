#!/usr/bin/env python3
"""Bounded cross-publish/package for the Windows owner tool. Never starts a GUI,
VM, signer or product. Requires .NET 8 SDK; outputs framework-dependent binaries.
"""

from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runtime", choices=["win-x64", "win-arm64"], required=True)
    parser.add_argument("--tool", choices=["authority", "probe"], default="authority")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("output directory exists; use a new immutable package directory")
    subprocess.run(
        [
            "dotnet",
            "publish",
            str(
                ROOT
                / (
                    "native/windows/Authority/UIOSAuthority.csproj"
                    if args.tool == "authority"
                    else "native/windows/Probe/UIOSProbe.csproj"
                )
            ),
            "-c",
            "Release",
            "-r",
            args.runtime,
            "--self-contained",
            "false",
            "-o",
            str(output),
            "-p:DebugType=None",
            "--nologo",
            "-v",
            "quiet",
        ],
        check=True,
    )
    entries = [
        {
            "path": p.relative_to(output).as_posix(),
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            "size_bytes": p.stat().st_size,
        }
        for p in sorted(output.rglob("*"))
        if p.is_file()
    ]
    value = {
        "schema_version": "uios.authority-package/v0.9"
        if args.tool == "authority"
        else "uios.probe-package/v0.10",
        "runtime": args.runtime,
        "files": entries,
    }
    raw = (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode()
    path = output / "manifest.json"
    with path.open("xb") as handle:
        handle.write(raw)
    print(
        json.dumps(
            {
                "package": str(output),
                "runtime": args.runtime,
                "tool": args.tool,
                "manifest_sha256": hashlib.sha256(raw).hexdigest(),
                "files": len(entries),
                "windows_runtime_tested": False,
                "release_eligible": False,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
