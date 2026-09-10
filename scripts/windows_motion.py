"""Inspect dense original Windows frames; never infer motion/task acceptance."""
from __future__ import annotations

import math
import zlib


def validate_png(raw, width, height):
    """Validate the complete bounded raster stream without Python pixel tuples.

    No pixel values are compared here. Every legal filter byte reconstructs a
    row; parity/easing analysis is deliberately not inferred from PNG validity.
    """
    if (type(width) is not int or type(height) is not int or min(width, height) <= 0
        or width * height > 16_777_216 or len(raw) > 16 * 1024 * 1024):
        raise ValueError("motion PNG input/raster budget exceeded")
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("motion PNG signature differs")
    pos, channels, image_data = 8, None, bytearray()
    saw_data, data_closed, ended = False, False, False
    while pos + 12 <= len(raw):
        length = int.from_bytes(raw[pos:pos + 4], "big")
        kind = raw[pos + 4:pos + 8]
        if any(not (65 <= b <= 90 or 97 <= b <= 122) for b in kind) or kind[2] & 0x20:
            raise ValueError("motion PNG invalid chunk type")
        limit = pos + 12 + length
        if limit > len(raw):
            raise ValueError("motion PNG truncated chunk")
        payload = raw[pos + 8:limit - 4]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != int.from_bytes(raw[limit - 4:limit], "big"):
            raise ValueError("motion PNG chunk CRC differs")
        if channels is None and kind != b"IHDR":
            raise ValueError("motion PNG must begin with IHDR")
        if kind == b"IHDR":
            if channels is not None or length != 13 or int.from_bytes(payload[:4], "big") != width or int.from_bytes(payload[4:8], "big") != height:
                raise ValueError("motion PNG resized/cropped or duplicate IHDR")
            depth, color, compression, filtering, interlace = payload[8:]
            if depth != 8 or color not in {0, 2, 6} or any((compression, filtering, interlace)):
                raise ValueError("unsupported original motion PNG encoding")
            channels = {0: 1, 2: 3, 6: 4}[color]
        elif kind == b"IDAT":
            if data_closed:
                raise ValueError("noncontiguous motion PNG image data")
            saw_data = True
            image_data.extend(payload)
        elif kind == b"IEND":
            if length or limit != len(raw):
                raise ValueError("motion PNG terminal/trailing bytes differ")
            ended = True
            break
        else:
            if not kind or not kind[0] & 0x20:
                raise ValueError("unknown critical motion PNG chunk")
            data_closed = saw_data
        pos = limit
    if not ended or not saw_data or channels is None:
        raise ValueError("motion PNG incomplete image")
    expected = height * (width * channels + 1)
    decoder = zlib.decompressobj()
    try:
        pixels = decoder.decompress(image_data, expected + 1)
    except zlib.error as error:
        raise ValueError("motion PNG invalid deflate stream") from error
    if len(pixels) != expected or not decoder.eof or decoder.unconsumed_tail or decoder.unused_data:
        raise ValueError("motion PNG decoded size/stream exceeds exact raster")
    if any(v > 4 for v in pixels[::width * channels + 1]):
        raise ValueError("motion PNG unknown row filter")


def validate_spec(request):
    spec = request.get("motion_capture")
    if (not isinstance(spec, dict) or set(spec) != {"target_fps", "duration_ms"}
        or type(spec["target_fps"]) is not int or spec["target_fps"] not in {30, 60}
        or type(spec["duration_ms"]) is not int or not 1000 <= spec["duration_ms"] <= 5000
        or type(request.get("samples")) is not int or request["samples"] != 1):
        raise ValueError("dense motion requires one semantic snapshot, 30/60 fps and 1000-5000 ms")
    return (spec["duration_ms"] * spec["target_fps"] + 999) // 1000 + 1


def inspect(request, observed, folder, fidelity):
    f = fidelity
    if request.get("schema_version") != "uios.windows-probe-request/v0.12":
        if "motion_capture" in observed:
            raise ValueError("unsolicited dense motion observation")
        return None
    budget = validate_spec(request)
    ref = observed.get("motion_capture")
    if not isinstance(ref, dict) or set(ref) != {"path", "sha256"} or ref["path"] != "motion.json":
        raise ValueError("missing canonical motion reference")
    path = f.assert_regular(folder / "motion.json", anchor=folder, label="native motion")
    if path.stat().st_size > 1024 * 1024 or f.sha_file(path) != ref["sha256"]:
        raise ValueError("motion bytes changed/exceeded budget")
    value = f.read_json(path, anchor=folder, label="native motion")
    spec = request["motion_capture"]
    record_keys = {"schema_version", "request_sha256", "pid", "host_hwnd", "qpc_start", "qpc_frequency", "qpc_end",
                   "target_fps", "duration_ms", "frame_budget", "frames", "coordinate_space", "timing_scope", "complete",
                   "error", "input_injected", "release_authoritative", "machine_parity_passed", "release_eligible"}
    if (not isinstance(value, dict) or set(value) != record_keys
        or value.get("schema_version") != "uios.windows-motion-observation/v0.12"
        or value.get("request_sha256") != f.sha_json(request)
        or type(value.get("pid")) is not int or value["pid"] != request["pid"]
        or any(type(value.get(k)) is not int for k in ("host_hwnd", "target_fps", "duration_ms", "frame_budget"))
        or value.get("target_fps") != spec["target_fps"] or value.get("duration_ms") != spec["duration_ms"]
        or value.get("frame_budget") != budget or value.get("complete") is not True or value.get("error") is not None
        or any(value.get(k) is not False for k in ("input_injected", "release_authoritative", "machine_parity_passed", "release_eligible"))):
        raise ValueError("motion request/completion/raw-only binding differs")
    if (value["coordinate_space"] != "original native physical capture rectangle; no crop/scale/interpolation"
        or value["timing_scope"] != "GDI acquisition interval including encoding, not compositor presentation time"):
        raise ValueError("unknown motion coordinate/timing scope")
    start, frequency, end = (value.get(k) for k in ("qpc_start", "qpc_frequency", "qpc_end"))
    if any(type(v) is not int or v <= 0 for v in (start, frequency, end)) or not start < end:
        raise ValueError("invalid monotonic motion clock")
    duration = (end - start) * 1000 / frequency
    if not spec["duration_ms"] <= duration <= spec["duration_ms"] + 3000:
        raise ValueError("incomplete/over-budget motion duration")
    frames = value.get("frames")
    if not isinstance(frames, list) or len(frames) != budget:
        raise ValueError("motion frame sequence is incomplete")
    bounds = observed["frames"][0]["bounds"]
    if (not isinstance(bounds, dict) or set(bounds) != {"x", "y", "width", "height"}
        or any(type(v) is not int for v in bounds.values()) or min(bounds["width"], bounds["height"]) <= 0
        or bounds["width"] * bounds["height"] > 16_777_216):
        raise ValueError("invalid original motion bounds")
    if value.get("host_hwnd") != observed["frames"][0]["window_or_shell_host"]:
        raise ValueError("motion shell/window host changed")
    keys = {"sample", "due_qpc_offset", "capture_start_qpc", "capture_end_qpc", "frame_path", "frame_sha256", "size_bytes", "bounds"}
    times, capture_times, lateness, hashes = [], [], [], []
    last, total, checked_images = start - 1, 0, set()
    for i, frame in enumerate(frames):
        if (not isinstance(frame, dict) or set(frame) != keys or type(frame["sample"]) is not int or frame["sample"] != i
            or frame["frame_path"] != f"motion-{i:04d}.png" or frame["bounds"] != bounds
            or type(frame["due_qpc_offset"]) is not int or frame["due_qpc_offset"] != math.ceil(i * frequency / spec["target_fps"])):
            raise ValueError("motion frame path/order/bounds/deadline differs")
        a, b = frame["capture_start_qpc"], frame["capture_end_qpc"]
        if type(a) is not int or type(b) is not int or not last < a <= b <= end or a < start + frame["due_qpc_offset"]:
            raise ValueError("invalid or reordered motion capture interval")
        p = f.assert_regular(folder / frame["frame_path"], anchor=folder, label="original motion frame")
        if type(frame["size_bytes"]) is not int or not 0 < p.stat().st_size == frame["size_bytes"] <= 16 * 1024 * 1024 or f.sha_file(p) != frame["frame_sha256"]:
            raise ValueError("motion PNG bytes changed/exceeded budget")
        total += frame["size_bytes"]
        if total > 128 * 1024 * 1024:
            raise ValueError("motion collection byte budget exceeded")
        if frame["frame_sha256"] not in checked_images:
            validate_png(p.read_bytes(), bounds["width"], bounds["height"])
            checked_images.add(frame["frame_sha256"])
        times.append((a - start) * 1000 / frequency)
        capture_times.append((b - a) * 1000 / frequency)
        lateness.append((a - start - frame["due_qpc_offset"]) * 1000 / frequency)
        hashes.append(frame["frame_sha256"])
        last = b
    intervals = [b - a for a, b in zip(times, times[1:])]
    period = 1000 / spec["target_fps"]
    return {"raw_motion_binding_checks_passed": True, "frames": budget,
            "target_fps": spec["target_fps"], "measured_acquisition_fps": (budget - 1) * 1000 / (times[-1] - times[0]),
            "max_acquisition_interval_ms": max(intervals), "max_capture_and_encode_ms": max(capture_times),
            "max_start_lateness_ms": max(lateness), "late_frames": sum(v > period / 2 for v in lateness),
            "acquisition_cadence_supported": max(intervals) <= period * 1.5 and max(lateness) <= period,
            "encoded_frame_changes": sum(a != b for a, b in zip(hashes, hashes[1:])),
            "semantic_snapshot_temporally_coincident": False, "compositor_presentation_timing_verified": False,
            "easing_duration_interruption_verified": False, "task_acceptance": False,
            "release_authoritative": False, "machine_parity_passed": False, "release_eligible": False}
