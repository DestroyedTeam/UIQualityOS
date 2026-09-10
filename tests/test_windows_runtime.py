from contextlib import nullcontext
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_windows_qualification as qx

Q = qx.Q
R = Q.evidence_module().module("windows_runtime")
IO = SimpleNamespace(safe_path=Q.safe_path, read=Q.read, load=Q.load, digest=Q.digest)


def pe(machine):
    value = bytearray(128)
    value[:2] = b"MZ"
    struct.pack_into("<I", value, 60, 64)
    value[64:68] = b"PE\0\0"
    struct.pack_into("<H", value, 68, machine)
    return bytes(value)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.package = self.root / "package"
        self.package.mkdir()
        self.needed = [{"name": name, "version": "8.0.0"} for name in ("Microsoft.NETCore.App", "Microsoft.WindowsDesktop.App")]
        Q.save(self.package / "UIOSProbe.runtimeconfig.json", {"runtimeOptions": {"tfm": "net8.0", "frameworks": self.needed}})
        self.runtime = self.root / "dotnet/x64"
        for name in ("dotnet.exe", "host/fxr/8.0.31/hostfxr.dll", "shared/Microsoft.NETCore.App/8.0.31/coreclr.dll",
                     "shared/Microsoft.NETCore.App/8.0.31/hostpolicy.dll", "shared/Microsoft.WindowsDesktop.App/8.0.31/PresentationNative_cor3.dll",
                     "shared/Microsoft.WindowsDesktop.App/8.0.31/wpfgfx_cor3.dll"):
            p = self.runtime / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(pe(0x8664))

    def test_complete_x64_inventory_does_not_claim_runtime_started_or_attested(self):
        result = R.preflight(self.package, "win-x64", IO, explicit=self.runtime)
        self.assertTrue(result["available"])
        self.assertFalse(result["runtime_start_verified"])
        self.assertFalse(result["runtime_integrity_attested"])
        self.assertEqual(len(result["selected"]["files"]), 6)

    def test_missing_wrong_arch_and_incomplete_framework_reject_without_fallback(self):
        self.assertFalse(R.preflight(self.package, "win-arm64", IO, explicit=self.runtime)["available"])
        self.assertFalse(R.preflight(self.package, "win-x64", IO, explicit=self.root / "absent")["available"])
        (self.runtime / "shared/Microsoft.WindowsDesktop.App/8.0.31/wpfgfx_cor3.dll").unlink()
        self.assertFalse(R.preflight(self.package, "win-x64", IO, explicit=self.runtime)["available"])

    def test_major_or_preview_roll_forward_and_reparse_are_not_guessed(self):
        p = self.runtime / "shared/Microsoft.NETCore.App/8.0.31"
        p.rename(p.with_name("9.0.0"))
        self.assertFalse(R.preflight(self.package, "win-x64", IO, explicit=self.runtime)["available"])
        p.with_name("9.0.0").rename(p.with_name("8.0.32-preview"))
        self.assertFalse(R.preflight(self.package, "win-x64", IO, explicit=self.runtime)["available"])
        p.with_name("8.0.32-preview").rename(p)
        link = self.root / "runtime-link"
        link.symlink_to(self.runtime, target_is_directory=True)
        self.assertFalse(R.preflight(self.package, "win-x64", IO, explicit=link)["available"])

    def test_child_only_gui_suppression_and_arch_binding_strip_injection(self):
        original = {"PATH": "system", "DOTNET_ROOT_ARM64": "wrong", "dotnet_startup_hooks": "evil.dll", "CORECLR_ENABLE_PROFILING": "1", "DOTNET_DISABLE_GUI_ERRORS": "0"}
        result = R.child_environment(self.runtime, "win-x64", original)
        self.assertEqual(result["DOTNET_DISABLE_GUI_ERRORS"], "1")
        self.assertEqual(result["DOTNET_ROOT_X64"], str(self.runtime))
        self.assertNotIn("DOTNET_ROOT_ARM64", result)
        self.assertNotIn("dotnet_startup_hooks", result)
        self.assertNotIn("CORECLR_ENABLE_PROFILING", result)
        self.assertEqual(original["DOTNET_DISABLE_GUI_ERRORS"], "0")

    def test_discovery_includes_x64_subdirectory_not_path_commands(self):
        values = R.candidates("win-x64", env={"ProgramFiles": str(self.root)})
        self.assertIn(str(self.root / "dotnet/x64"), values)
        self.assertEqual(R.candidates("win-x64", explicit="chosen", env={"DOTNET_ROOT": "other"}), ["chosen"])


class RunnerPrerequisiteTests(unittest.TestCase):
    def setUp(self):
        self.fixture = qx.QualificationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        Q.prepare(self.fixture.args)

    def run_fake(self, available, launch_error=None):
        f = self.fixture
        args = SimpleNamespace(package=f.package, manifest_sha256=f.manifest_sha, suite=f.suite, case="stale-file",
                               output=f.root / "run", start_delay_ms=0)
        prerequisites = {"schema_version": "uios.windows-runtime-preflight/v0.12", "available": available, "runtime": "win-x64",
                         "selected": {"root": str(f.root / "dotnet/x64")} if available else None,
                         "runtime_start_verified": False, "runtime_integrity_attested": False, "probe_launched": False}
        with patch.object(Q, "os", SimpleNamespace(name="nt", path=os.path)), \
             patch.object(Q.ctypes, "windll", SimpleNamespace(shell32=SimpleNamespace(IsUserAnAdmin=lambda: False)), create=True), \
             patch.object(Q, "package_locks", return_value=nullcontext()), patch.object(Q, "runtime_preflight", return_value=prerequisites), \
             patch.object(Q, "foreground", return_value=42), patch.object(Q.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), \
             patch.object(Q.subprocess, "run", return_value=SimpleNamespace(returncode=2147516547), side_effect=launch_error) as launched:
            Q.run_case(args)
            if available:
                self.assertEqual(launched.call_args.kwargs["env"]["DOTNET_DISABLE_GUI_ERRORS"], "1")
                self.assertEqual(launched.call_args.args[0][0], str(f.package / "UIOSProbe.exe"))
            else:
                launched.assert_not_called()
        return Q.inspect_case(args)

    def test_missing_runtime_never_launches_and_never_passes_stale_negative(self):
        result = self.run_fake(False)
        self.assertFalse(result["raw_case_behavior_matched"])
        self.assertEqual(result["failure_classification"], "runtime_prerequisite_blocked")

    def test_apphost_start_failure_is_not_product_negative_even_after_preflight(self):
        result = self.run_fake(True)
        self.assertFalse(result["raw_case_behavior_matched"])
        self.assertEqual(result["native_exit_code"], 2147516547)

    def test_process_creation_error_is_preserved_and_never_a_native_negative(self):
        result = self.run_fake(True, OSError(8, "fixture unsupported executable"))
        self.assertFalse(result["raw_case_behavior_matched"])
        self.assertEqual(result["native_exit_code"], 125)
        self.assertEqual(Q.load(self.fixture.root / "run/launch-error.json")["errno"], 8)

    def test_cli_process_creation_sentinel_returns_nonzero(self):
        argv = ["windows_qualification.py", "run", "--package", "fixture", "--manifest-sha256", "a" * 64,
                "--suite", "fixture-suite", "--case", "baseline", "--output", "unused-fixture-output"]
        with patch.object(sys, "argv", argv), patch.object(Q, "run_case", return_value={"native_exit_code": 125, **Q.FLAGS}):
            self.assertNotEqual(Q.main(), 0)
