// On-demand OS acquisition for local development. Never signs release verdicts.
import AppKit
import ApplicationServices
import CryptoKit
import Darwin
import ImageIO
import ScreenCaptureKit
import Security
import UniformTypeIdentifiers

struct CaptureFailure: Error, CustomStringConvertible {
    let description: String
    init(_ text: String) { description = text }
}

func hex(_ data: Data) -> String { data.map { String(format: "%02x", $0) }.joined() }
func digest(_ data: Data) -> String { hex(Data(SHA256.hash(data: data))) }
func canonicalURL(_ path: String) throws -> URL {
    guard let pointer = realpath(path, nil) else { throw CaptureFailure("path does not resolve: \(path)") }
    defer { free(pointer) }
    return URL(fileURLWithPath: String(cString: pointer))
}
func fileHash(_ url: URL) throws -> String {
    let handle = try FileHandle(forReadingFrom: url)
    defer { try? handle.close() }
    var hash = SHA256()
    while let bytes = try handle.read(upToCount: 1024 * 1024), !bytes.isEmpty { hash.update(data: bytes) }
    return hex(Data(hash.finalize()))
}
func json(_ value: Any) throws -> Data {
    try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .prettyPrinted, .withoutEscapingSlashes])
}
func run(_ executable: String, _ args: [String]) throws -> (Int32, String) {
    let process = Process(), pipe = Pipe()
    process.executableURL = URL(fileURLWithPath: executable); process.arguments = args
    process.standardOutput = pipe; process.standardError = pipe
    try process.run()
    let output = pipe.fileHandleForReading.readDataToEndOfFile()
    process.waitUntilExit()
    return (process.terminationStatus, String(decoding: output, as: UTF8.self))
}
func appInfo(_ path: String) throws -> [String: Any] {
    let supplied = URL(fileURLWithPath: path).standardizedFileURL
    guard try supplied.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink != true else { throw CaptureFailure("app must not be a symlink") }
    let app = try canonicalURL(supplied.path)
    guard app.pathExtension == "app",
          let bundle = Bundle(url: app), let executable = bundle.executableURL,
          let identifier = bundle.bundleIdentifier else { throw CaptureFailure("expected a regular .app with an executable and bundle identifier") }
    var entries: [[String: Any]] = []
    guard let files = FileManager.default.enumerator(at: app, includingPropertiesForKeys: [.isSymbolicLinkKey, .isRegularFileKey]) else { throw CaptureFailure("cannot enumerate app bundle") }
    for case let url as URL in files {
        let values = try url.resourceValues(forKeys: [.isSymbolicLinkKey, .isRegularFileKey])
        let relative = String(url.path.dropFirst(app.path.count + 1))
        if values.isSymbolicLink == true {
            files.skipDescendants()
            let link = try FileManager.default.destinationOfSymbolicLink(atPath: url.path)
            let resolved = try canonicalURL(url.path).path
            guard resolved.hasPrefix(app.path + "/") else { throw CaptureFailure("bundle link escapes the app: \(relative)") }
            entries.append(["path": relative, "kind": "symlink", "sha256": digest(Data(link.utf8))])
        } else if values.isRegularFile == true {
            entries.append(["path": relative, "kind": "file", "sha256": try fileHash(url)])
        }
    }
    entries.sort { ($0["path"] as! String) < ($1["path"] as! String) }
    let verification = try run("/usr/bin/codesign", ["--verify", "--deep", "--strict", app.path])
    let signature = try run("/usr/bin/codesign", ["-d", "--verbose=4", app.path])
    let cdhash = signature.1.split(separator: "\n").first(where: { $0.hasPrefix("CDHash=") }).map { String($0.dropFirst(7)) } ?? ""
    return ["path": app.path, "bundle_id": identifier, "executable": try canonicalURL(executable.path).path,
            "executable_sha256": try fileHash(executable), "bundle_sha256": digest(try json(entries)),
            "file_count": entries.count, "codesign_valid": verification.0 == 0,
            "codesign_details": signature.1, "cdhash": cdhash, "measurement_scope": "bundle files and links plus executable; not all loaded dependencies"]
}
func bindLiveCode(_ pid: pid_t, _ cdhash: String) throws {
    guard cdhash.count == 40, cdhash.allSatisfy({ $0.isHexDigit }) else { throw CaptureFailure("app has no usable code-directory hash") }
    var live: SecCode?, requirement: SecRequirement?
    let flags = SecCSFlags(rawValue: 0)
    guard SecCodeCopyGuestWithAttributes(nil, [kSecGuestAttributePid as String: pid] as CFDictionary, flags, &live) == errSecSuccess,
          let live = live,
          SecRequirementCreateWithString("cdhash H\"\(cdhash)\"" as CFString, flags, &requirement) == errSecSuccess,
          let requirement = requirement,
          SecCodeCheckValidity(live, flags, requirement) == errSecSuccess else {
        throw CaptureFailure("live process code does not satisfy the measured app CDHash; restart the exact installed build")
    }
}
func processInfo(_ pid: pid_t) throws -> [String: Any] {
    // proc_info.h defines PROC_PIDPATHINFO_MAXSIZE as 4 * MAXPATHLEN;
    // the expression macro is not imported by Swift.
    var buffer = [CChar](repeating: 0, count: 4 * Int(MAXPATHLEN))
    guard proc_pidpath(pid, &buffer, UInt32(buffer.count)) > 0 else { throw CaptureFailure("PID is not live or its executable is inaccessible") }
    var info = proc_bsdinfo()
    let size = Int32(MemoryLayout<proc_bsdinfo>.size)
    guard proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, &info, size) == size, info.pbi_uid == getuid() else { throw CaptureFailure("PID identity unavailable or belongs to a different user") }
    let path = try canonicalURL(String(cString: buffer))
    return ["pid": Int(pid), "uid": Int(info.pbi_uid), "start_seconds": info.pbi_start_tvsec,
            "start_microseconds": info.pbi_start_tvusec, "executable": path.path,
            "executable_sha256": try fileHash(path)]
}
func axAttribute(_ node: AXUIElement, _ name: String) -> CFTypeRef? {
    var result: CFTypeRef?
    return AXUIElementCopyAttributeValue(node, name as CFString, &result) == .success ? result : nil
}
func axBounds(_ node: AXUIElement) -> CGRect? {
    guard let p = axAttribute(node, kAXPositionAttribute), let s = axAttribute(node, kAXSizeAttribute),
          CFGetTypeID(p) == AXValueGetTypeID(), CFGetTypeID(s) == AXValueGetTypeID() else { return nil }
    var point = CGPoint.zero, size = CGSize.zero
    guard AXValueGetValue(p as! AXValue, .cgPoint, &point), AXValueGetValue(s as! AXValue, .cgSize, &size) else { return nil }
    return CGRect(origin: point, size: size)
}
func bounds(_ rect: CGRect) -> [String: Double] { ["x": rect.minX, "y": rect.minY, "width": rect.width, "height": rect.height] }
func axSnapshot(_ pid: pid_t, _ window: SCWindow) -> [String: Any] {
    guard AXIsProcessTrusted() else { return ["status": "permission_missing", "source": "AXUIElement", "nodes": []] }
    let root = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(root, 1.0)
    let windows = axAttribute(root, kAXWindowsAttribute) as? [AXUIElement] ?? []
    let matching = windows.filter { candidate in
        guard let frame = axBounds(candidate) else { return false }
        return abs(frame.minX - window.frame.minX) < 1 && abs(frame.minY - window.frame.minY) < 1 &&
            abs(frame.width - window.frame.width) < 1 && abs(frame.height - window.frame.height) < 1
    }
    guard matching.count == 1 else { return ["status": "window_mapping_unverified", "source": "AXUIElement", "matching_windows": matching.count, "nodes": []] }
    var nodes: [[String: Any]] = [], truncated = false
    let deadline = ProcessInfo.processInfo.systemUptime + 8
    func visit(_ element: AXUIElement, _ parent: Int?, _ depth: Int) {
        guard nodes.count < 1500, depth < 30, ProcessInfo.processInfo.systemUptime < deadline else { truncated = true; return }
        let index = nodes.count
        var node: [String: Any] = ["index": index, "parent": parent.map { $0 as Any } ?? NSNull()]
        for (key, attribute) in [("role", kAXRoleAttribute), ("title", kAXTitleAttribute), ("description", kAXDescriptionAttribute), ("identifier", kAXIdentifierAttribute), ("value", kAXValueAttribute), ("enabled", kAXEnabledAttribute), ("focused", kAXFocusedAttribute)] {
            if let value = axAttribute(element, attribute) {
                if let text = value as? String { node[key] = String(text.prefix(2048)) }
                else if let number = value as? NSNumber { node[key] = number }
            }
        }
        if let frame = axBounds(element) { node["bounds"] = bounds(frame) }
        var actions: CFArray?
        if AXUIElementCopyActionNames(element, &actions) == .success { node["actions"] = actions as? [String] ?? [] }
        nodes.append(node)
        for child in axAttribute(element, kAXChildrenAttribute) as? [AXUIElement] ?? [] { visit(child, index, depth + 1) }
    }
    visit(matching[0], nil, 0)
    return ["status": truncated ? "partial" : "observed", "source": "AXUIElement", "nodes": nodes, "truncated": truncated,
            "claim": "raw OS accessibility observations; not an accessibility audit or pass verdict"]
}
func options(_ args: [String]) throws -> [String: String] {
    var result: [String: String] = [:], i = 0
    while i < args.count {
        guard args[i].hasPrefix("--"), i + 1 < args.count, result[args[i]] == nil else { throw CaptureFailure("options must be unique --name value pairs") }
        result[args[i]] = args[i + 1]; i += 2
    }
    return result
}
func needed(_ args: [String: String], _ key: String) throws -> String {
    guard let value = args[key], !value.isEmpty else { throw CaptureFailure("missing \(key)") }; return value
}

@main struct UIOSCapture {
    @MainActor static func main() async {
        do { try await execute() }
        catch { print(String(decoding: (try? json(["valid": false, "error": String(describing: error), "release_authoritative": false, "release_eligible": false])) ?? Data(), as: UTF8.self)); exit(1) }
    }
    @MainActor static func execute() async throws {
        // SCScreenshotManager requires a WindowServer connection even for a
        // command-line invocation of an app bundle. Do not activate or steal focus.
        NSApplication.shared.setActivationPolicy(.prohibited)
        let input = Array(CommandLine.arguments.dropFirst())
        let command = input.first ?? "doctor"
        let args = try options(Array(input.dropFirst()))
        var result: [String: Any]
        if command == "doctor" || command == "request-permissions" {
            if command == "request-permissions" {
                // System-mediated consent only. Never write the TCC database.
                _ = CGRequestScreenCaptureAccess()
                _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
            }
            result = ["schema_version": "uios.macos-capture-doctor/v0.1", "os": ProcessInfo.processInfo.operatingSystemVersionString,
                      "screen_capture_permission": CGPreflightScreenCaptureAccess(), "accessibility_permission": AXIsProcessTrusted(),
                      "capture_api": "ScreenCaptureKit.SCScreenshotManager", "key_material_created": false]
        } else if command == "inspect-app" {
            result = try appInfo(needed(args, "--app"))
        } else if command == "windows" || command == "capture" {
            guard CGPreflightScreenCaptureAccess() else { throw CaptureFailure("screen recording permission missing; run request-permissions and grant the displayed app access in System Settings") }
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            if command == "windows" {
                guard Set(args.keys).isSubset(of: ["--pid"]), args["--pid"] == nil || (Int32(args["--pid"]!) ?? 0) > 0 else { throw CaptureFailure("windows accepts only an optional positive --pid") }
                let pid = args["--pid"].flatMap(Int32.init)
                result = ["windows": content.windows.filter { $0.windowLayer == 0 && (pid == nil || $0.owningApplication?.processID == pid) }.map { window in
                    ["window_id": window.windowID, "pid": window.owningApplication?.processID ?? -1,
                     "bundle_id": window.owningApplication?.bundleIdentifier ?? "", "title": window.title ?? "", "bounds": bounds(window.frame)] as [String: Any]
                }]
            } else {
                let allowed: Set<String> = ["--pid", "--window", "--app", "--expected-app-sha256", "--output", "--frames", "--interval-ms", "--label"]
                guard Set(args.keys).isSubset(of: allowed) else { throw CaptureFailure("unknown capture option; screenshot/observation input files are never accepted") }
                guard let pid = Int32(try needed(args, "--pid")), let windowID = UInt32(try needed(args, "--window")),
                      let window = content.windows.first(where: { $0.windowID == windowID && $0.owningApplication?.processID == pid && $0.windowLayer == 0 }) else { throw CaptureFailure("no current on-screen window owned by this exact PID") }
                let before = try processInfo(pid), app = try appInfo(needed(args, "--app"))
                guard before["executable"] as? String == app["executable"] as? String,
                      window.owningApplication?.bundleIdentifier == app["bundle_id"] as? String,
                      app["codesign_valid"] as? Bool == true else { throw CaptureFailure("PID executable, window bundle identity or code signature does not match the specified app") }
                try bindLiveCode(pid, app["cdhash"] as? String ?? "")
                let collectorBefore = try processInfo(getpid())
                if let expected = args["--expected-app-sha256"], expected != app["bundle_sha256"] as? String { throw CaptureFailure("app bytes differ from the expected build") }
                let count = Int(args["--frames"] ?? "1") ?? 0, delay = Int(args["--interval-ms"] ?? "100") ?? 0
                guard (1...120).contains(count), (16...1000).contains(delay), count * delay <= 30000 else { throw CaptureFailure("capture sampling exceeds bounded frame/time budget") }
                let suppliedOutput = URL(fileURLWithPath: try needed(args, "--output")).standardizedFileURL
                // realpath, not Foundation's /private/var -> /var normalization.
                // Resolve the existing parent; mkdir exclusively rejects an
                // existing leaf (including a leaf symlink), never overwrites it.
                let output = try canonicalURL(suppliedOutput.deletingLastPathComponent().path).appendingPathComponent(suppliedOutput.lastPathComponent)
                guard mkdir(output.path, 0o700) == 0 else { throw CaptureFailure("capture output must be a new directory under an existing parent") }
                let filter = SCContentFilter(desktopIndependentWindow: window)
                let configuration = SCStreamConfiguration()
                configuration.width = Int((filter.contentRect.width * CGFloat(filter.pointPixelScale)).rounded())
                configuration.height = Int((filter.contentRect.height * CGFloat(filter.pointPixelScale)).rounded())
                configuration.showsCursor = false; configuration.ignoreShadowsSingleWindow = true
                guard configuration.width > 0, configuration.height > 0, configuration.width <= 16384, configuration.height <= 16384 else { throw CaptureFailure("invalid measured window size") }
                var frames: [[String: Any]] = []
                for i in 0..<count {
                    let start = ProcessInfo.processInfo.systemUptime
                    let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: configuration)
                    let name = String(format: "frame-%04d.png", i), path = output.appendingPathComponent(String(format: "frame-%04d.png", i))
                    guard let target = CGImageDestinationCreateWithURL(path as CFURL, UTType.png.identifier as CFString, 1, nil) else { throw CaptureFailure("cannot create OS frame PNG") }
                    CGImageDestinationAddImage(target, image, nil)
                    guard CGImageDestinationFinalize(target) else { throw CaptureFailure("cannot encode OS frame PNG") }
                    frames.append(["path": name, "sha256": try fileHash(path), "width": image.width, "height": image.height,
                                   "request_uptime_seconds": start, "completed_uptime_seconds": ProcessInfo.processInfo.systemUptime])
                    if i + 1 < count { try await Task.sleep(nanoseconds: UInt64(delay) * 1_000_000) }
                }
                let accessibility = axSnapshot(pid, window)
                let axPath = output.appendingPathComponent("accessibility.json")
                try json(accessibility).write(to: axPath, options: .withoutOverwriting)
                let after = try processInfo(pid), appAfter = try appInfo(needed(args, "--app"))
                try bindLiveCode(pid, appAfter["cdhash"] as? String ?? "")
                guard try json(before) == json(after), app["bundle_sha256"] as? String == appAfter["bundle_sha256"] as? String else { throw CaptureFailure("PID restarted or app build changed during OS capture") }
                guard try json(collectorBefore) == json(processInfo(getpid())) else { throw CaptureFailure("collector was replaced during capture; retry with the stable installed collector") }
                let current = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
                guard current.windows.contains(where: { $0.windowID == windowID && $0.owningApplication?.processID == pid && $0.frame == window.frame }) else { throw CaptureFailure("window disappeared, moved, resized or changed ownership during capture") }
                result = ["schema_version": "uios.macos-native-capture/v0.1", "capture_id": UUID().uuidString,
                          "recorded_at": ISO8601DateFormatter().string(from: Date()), "label": args["--label"] ?? "unclassified-local-state",
                          "acquisition": "OS-selected-window/ScreenCaptureKit.SCScreenshotManager", "scope": "local_development_diagnostic",
                          "process": before, "app": app, "window": ["id": windowID, "bounds_points": bounds(window.frame), "point_pixel_scale": filter.pointPixelScale],
                          "live_code_binding": "SecCodeCheckValidity with measured app CDHash before and after capture",
                          "frames": frames, "sampling": "sequential OS screenshots; measured timestamps, not a certified stream FPS or motion audit",
                          "accessibility": ["path": "accessibility.json", "sha256": try fileHash(axPath), "status": accessibility["status"] ?? "unverified"],
                          "collector_executable_sha256": collectorBefore["executable_sha256"] ?? "",
                          "os": ProcessInfo.processInfo.operatingSystemVersionString,
                          "trust": "independent of product screenshot inputs; same-user local diagnostic, not externally attested",
                          "release_authoritative": false, "machine_parity_passed": false, "release_eligible": false]
                try json(result).write(to: output.appendingPathComponent("capture.json"), options: .withoutOverwriting)
            }
        } else { throw CaptureFailure("expected doctor, request-permissions, inspect-app, windows or capture") }
        result["release_authoritative"] = false; result["release_eligible"] = false
        print(String(decoding: try json(result), as: UTF8.self))
    }
}
