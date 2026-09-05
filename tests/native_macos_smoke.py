"""Opt-in live GUI smoke: python3 tests/native_macos_smoke.py.

Creates and closes only its own fixture window. Requires installed collector,
macOS/Xcode and system-granted Screen Recording/Accessibility permissions.
"""
from __future__ import annotations

import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile
import time


def main():
    root = Path(tempfile.mkdtemp(prefix="uios-live-capture-smoke-")).resolve()
    app = root / "UIOS Fixture.app"
    binary = app / "Contents/MacOS/UIOSFixture"
    binary.parent.mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "local.uiqualityos.capture-fixture", "CFBundleName": "UIOS Capture Fixture", "CFBundleExecutable": "UIOSFixture", "CFBundlePackageType": "APPL"}))
    source = root / "fixture.swift"
    source.write_text('''import AppKit
let app = NSApplication.shared
app.setActivationPolicy(.regular)
let window = NSWindow(contentRect:NSRect(x:200,y:250,width:520,height:300),styleMask:[.titled,.closable],backing:.buffered,defer:false)
window.title="UIOS Capture Fixture"
window.backgroundColor=NSColor(calibratedRed:0.08,green:0.22,blue:0.39,alpha:1)
let text=NSTextField(labelWithString:"LIVE NATIVE WINDOW")
text.textColor = .white; text.font = .systemFont(ofSize:28,weight:.semibold)
text.frame=NSRect(x:45,y:140,width:440,height:50)
text.setAccessibilityIdentifier("fixture.live-label")
window.contentView?.addSubview(text)
window.makeKeyAndOrderFront(nil);app.activate(ignoringOtherApps:true)
app.run()
''')
    subprocess.run(["xcrun", "swiftc", str(source), "-o", str(binary)], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True, capture_output=True)
    collector = Path.home() / "Applications/UIOS Capture.app/Contents/MacOS/UIOSCapture"
    process = subprocess.Popen([str(binary)])
    def call(*args):
        return subprocess.run([str(collector), *args], capture_output=True, text=True, timeout=90)
    try:
        for _ in range(30):
            listing = call("windows", "--pid", str(process.pid))
            windows = json.loads(listing.stdout).get("windows", [])
            if windows:
                break
            time.sleep(.2)
        assert windows, listing.stdout
        window = str(windows[0]["window_id"])
        arguments = ["capture", "--pid", str(process.pid), "--window", window, "--app", str(app)]
        output = root / "capture"
        result = call(*arguments, "--output", str(output), "--frames", "2", "--interval-ms", "100", "--label", "fixture-ready")
        assert result.returncode == 0, result.stderr + result.stdout
        observation = json.loads(result.stdout)
        assert observation["process"]["pid"] == process.pid
        assert observation["accessibility"]["status"] == "observed"
        assert len(observation["frames"]) == 2
        assert all(frame["width"] > 0 and frame["height"] > 0 for frame in observation["frames"])
        assert observation["release_authoritative"] is False
        assert observation["live_code_binding"].startswith("SecCodeCheckValidity")
        for flag, value in [("--expected-app-sha256", "0" * 64), ("--screenshot", "design.png")]:
            rejected = root / flag[2:]
            failure = call(*arguments, "--output", str(rejected), flag, value)
            assert failure.returncode != 0 and not rejected.exists(), failure.stdout
        original = (output / "capture.json").read_bytes()
        assert call(*arguments, "--output", str(output)).returncode != 0
        assert (output / "capture.json").read_bytes() == original
        # Replace the on-disk executable with a differently signed binary while
        # the old fixture PID exists. File-path equality alone must not pass.
        saved = root / "Captured Fixture.app"
        shutil.copytree(app, saved)
        source.write_text(source.read_text().replace("LIVE NATIVE WINDOW", "DIFFERENT ON DISK"))
        changed = root / "changed-binary"
        subprocess.run(["xcrun", "swiftc", str(source), "-o", str(changed)], check=True)
        changed.replace(binary)
        subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True, capture_output=True)
        failure = call(*arguments, "--output", str(root / "wrong-live-code"))
        assert failure.returncode != 0 and not (root / "wrong-live-code").exists(), failure.stdout
        process.terminate()
        process.wait(timeout=5)
        failure = call(*arguments, "--output", str(root / "dead-process"))
        assert failure.returncode != 0
        report = {"scope": "self-owned-fixture-only", "native_capture": str(output / "capture.json"),
                  "passed": ["real-os-frames", "raw-ax-tree", "wrong-build-rejected", "caller-png-rejected", "overwrite-rejected", "live-code-replacement-rejected", "dead-pid-rejected"],
                  "release_authoritative": False, "release_eligible": False}
        (root / "smoke.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({**report, "report": str(root / "smoke.json")}, indent=2))
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)


if __name__ == "__main__":
    main()
