"""Read-only .NET apphost prerequisite discovery; never install or launch a GUI.

File inventory is NOT proof that the CLR can start or a trusted-runtime receipt.
The launched apphost remains the actual resolver. Only stable same-minor patches
are supported here; the child is explicitly pinned to LatestPatch, not a major
roll-forward. A missing dependency never becomes a qualification negative pass.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import struct

MACHINES = {"win-x64": 0x8664, "win-arm64": 0xAA64}


def version(text):
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,5}", text):
        raise ValueError("stable numeric .NET version required")
    return tuple(map(int, text.split(".")))


def pe_machine(raw):
    if len(raw) < 64 or raw[:2] != b"MZ":
        raise ValueError("missing native PE header")
    offset = struct.unpack_from("<I", raw, 60)[0]
    if offset + 6 > len(raw) or raw[offset:offset + 4] != b"PE\0\0":
        raise ValueError("invalid native PE header")
    return struct.unpack_from("<H", raw, offset + 4)[0]


def requirements(package, io):
    config = io.load(Path(package) / "UIOSProbe.runtimeconfig.json")
    options = config.get("runtimeOptions", {})
    if options.get("tfm") != "net8.0" or any(k in options for k in ("framework", "includedFrameworks", "rollForward", "applyPatches")):
        raise ValueError("unsupported probe runtime policy; no guessed resolver fallback")
    frameworks = options.get("frameworks", [])
    names = {"Microsoft.NETCore.App", "Microsoft.WindowsDesktop.App"}
    if not isinstance(frameworks, list) or len(frameworks) != 2 or {x.get("name") for x in frameworks} != names:
        raise ValueError("probe requires both Core and Windows Desktop frameworks")
    for item in frameworks:
        if set(item) != {"name", "version"} or version(item["version"])[:2] != (8, 0):
            raise ValueError("unsupported probe framework version")
    return frameworks


def candidates(runtime, explicit=None, env=None):
    env = dict(os.environ if env is None else env)
    if explicit is not None:
        return [str(explicit)]  # An explicit root does not silently fall back.
    arch = runtime.removeprefix("win-")
    values = [env.get("DOTNET_ROOT_" + arch.upper()), env.get("DOTNET_ROOT")]
    if os.name == "nt":
        import winreg
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\dotnet\\Setup\\InstalledVersions\\" + arch, 0, winreg.KEY_READ | view) as key:
                    value, kind = winreg.QueryValueEx(key, "InstallLocation")
                    if kind == winreg.REG_SZ and isinstance(value, str):
                        values.append(value)
            except OSError:
                pass
    for key in ("ProgramW6432", "ProgramFiles"):
        if env.get(key):
            base = Path(env[key]) / "dotnet"
            if arch == "x64":
                values.append(str(base / "x64"))  # ARM64 Windows x64 runtime layout.
            values.append(str(base))
    seen, result = set(), []
    for value in values:
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            result.append(value)
    return result[:12]


def inventory(root, runtime, needed, io):
    if not Path(root).is_absolute():
        raise ValueError("runtime root must be absolute")
    root = io.safe_path(root)
    expected = MACHINES[runtime]
    files = []

    def native(path):
        raw = io.read(path, 64 * 1024 * 1024)
        if pe_machine(raw) != expected:
            raise ValueError("runtime PE architecture differs from probe apphost")
        files.append({"path": str(path), "sha256": io.digest(raw), "size_bytes": len(raw)})

    def versions(folder, minimum=None):
        folder = io.safe_path(folder)
        paths = list(folder.iterdir())
        if len(paths) > 256:
            raise ValueError("runtime directory budget exceeded")
        values = []
        for p in paths:
            try:
                v = version(p.name)
            except ValueError:
                continue
            if p.is_dir() and (minimum is None or (v[:2] == minimum[:2] and v >= minimum)):
                values.append((v, io.safe_path(p)))
        if not values:
            raise ValueError("required stable runtime patch is absent")
        return max(values)[1]

    native(root / "dotnet.exe")
    native(versions(root / "host/fxr") / "hostfxr.dll")
    observed = []
    for framework in needed:
        folder = versions(root / "shared" / framework["name"], version(framework["version"]))
        observed.append({"name": framework["name"], "minimum": framework["version"], "discovered_version": folder.name})
        for name in ({"Microsoft.NETCore.App": ["coreclr.dll", "hostpolicy.dll"],
                      "Microsoft.WindowsDesktop.App": ["PresentationNative_cor3.dll", "wpfgfx_cor3.dll"]}[framework["name"]]):
            native(folder / name)
    return {"root": str(root), "frameworks": observed, "files": files}


def preflight(package, runtime, io, explicit=None, env=None):
    if runtime not in MACHINES:
        raise ValueError("unsupported probe runtime architecture")
    needed = requirements(package, io)
    failures = []
    for root in candidates(runtime, explicit, env):
        try:
            found = inventory(root, runtime, needed, io)
        except (ValueError, OSError) as error:
            failures.append({"root": root, "error": str(error)})
            continue
        return {"schema_version": "uios.windows-runtime-preflight/v0.12", "available": True,
                "runtime": runtime, "selected": found, "rejected_candidates": failures,
                "policy": "LatestPatch; same major/minor; no preview", "runtime_start_verified": False,
                "runtime_integrity_attested": False, "probe_launched": False}
    return {"schema_version": "uios.windows-runtime-preflight/v0.12", "available": False,
            "runtime": runtime, "selected": None, "rejected_candidates": failures,
            "error": "no complete architecture-matched .NET 8 Core + Windows Desktop inventory",
            "runtime_start_verified": False, "runtime_integrity_attested": False, "probe_launched": False}


def child_environment(root, runtime, env=None):
    # Apply to this probe child only. Never mutate the operator/product environment.
    original = dict(os.environ if env is None else env)
    value = {k: v for k, v in original.items() if not k.upper().startswith(("DOTNET_", "COMPLUS_", "CORECLR_", "COREHOST_", "COR_"))}
    value.update(DOTNET_DISABLE_GUI_ERRORS="1", DOTNET_ROOT=str(root), DOTNET_ROLL_FORWARD="LatestPatch",
                 DOTNET_ROLL_FORWARD_TO_PRERELEASE="0", DOTNET_MULTILEVEL_LOOKUP="0", DOTNET_EnableDiagnostics="0")
    value["DOTNET_ROOT_" + runtime.removeprefix("win-").upper()] = str(root)
    return value
