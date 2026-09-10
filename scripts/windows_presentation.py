"""Verify original DXGI output-present evidence, never infer product paint."""
from __future__ import annotations

COORDINATES = "unscaled physical ROI from the uniquely containing output; native CopySubresourceRegion, no design-fit crop"
TIMING = "DXGI output LastPresentTime QPC; not product paint, scanout or action completion"
PIXELS = "native BGR channels, unused alpha omitted in RGB PNG; no cursor overlay"
FLAGS = ("input_injected", "release_authoritative", "machine_parity_passed", "release_eligible", "product_paint_verified")
WAIT_TIMEOUT = 0x887A0027 - 2**32


def integer(value, low=0, high=2**63 - 1):
    return type(value) is int and low <= value <= high


def shape(value, keys, label):
    if not isinstance(value, dict) or set(value) != set(keys.split()):
        raise ValueError("presentation " + label + " fields differ")


def rect(value):
    shape(value, "x y width height", "rectangle")
    if (not all(integer(value[k], -2**31, 2**31 - 1) for k in ("x", "y"))
        or not all(integer(value[k], 1, 2**31 - 1) for k in ("width", "height"))
        or any(not -2**31 <= value[k] + value[d] < 2**31 for k, d in (("x", "width"), ("y", "height")))):
        raise ValueError("invalid presentation physical rectangle")
    return value


def contains(outer, inner):
    return all(outer[p] <= inner[p] and inner[p] + inner[s] <= outer[p] + outer[s]
               for p, s in (("x", "width"), ("y", "height")))


def intersects(a, b):
    return all(a[p] < b[p] + b[s] and b[p] < a[p] + a[s] for p, s in (("x", "width"), ("y", "height")))


def validate_spec(request):
    spec = request.get("presentation_capture")
    shape(spec, "duration_ms max_frames", "request")
    if (not integer(spec["duration_ms"], 1000, 5000) or not integer(spec["max_frames"], 1, 301)
        or type(request.get("samples")) is not int or request["samples"] != 1 or "motion_capture" in request):
        raise ValueError("presentation requires one semantic snapshot, 1000-5000 ms, 1-301 frames and no GDI-motion mixing")
    return spec["max_frames"]


def freshness(info, barrier, previous, acquired):
    present, mouse = info["last_present_qpc"], info["last_mouse_update_qpc"]
    if not integer(present, 0, acquired) or not integer(mouse, 0, acquired):
        raise ValueError("invalid DXGI presentation timestamp")
    if info["protected_content_masked_out"] is not False:
        raise ValueError("protected content is not original presentation evidence")
    if present == 0:
        if info["accumulated_frames"] != 0 or info["total_metadata_buffer_size"] != 0:
            raise ValueError("inconsistent no-image-update metadata")
        return "no_desktop_image_update"
    if info["accumulated_frames"] == 0:
        raise ValueError("nonzero present has no accumulated desktop update")
    if present <= barrier:
        return "pre_barrier_desktop_image"
    return "post_barrier_output_update" if present > previous else "nonadvancing_output_timestamp"


def inspect(request, observed, folder, fidelity, png_validator):
    f = fidelity
    if request.get("schema_version") != "uios.windows-probe-request/v0.13":
        if "presentation_capture" in observed:
            raise ValueError("unsolicited presentation observation")
        return None
    max_frames = validate_spec(request)
    ref = observed.get("presentation_capture")
    shape(ref, "path sha256", "reference")
    if ref["path"] != "presentation.json":
        raise ValueError("noncanonical presentation reference")
    path = f.assert_regular(folder / ref["path"], anchor=folder, label="native presentation")
    if path.stat().st_size > 4 * 1024 * 1024 or f.sha_file(path) != ref["sha256"]:
        raise ValueError("presentation bytes changed/exceeded budget")
    value = f.read_json(path, anchor=folder, label="native presentation")
    shape(value, "schema_version request_sha256 pid host_hwnd qpc_request_start qpc_barrier qpc_frequency qpc_loop_end qpc_end duration_ms max_frames source attempts coordinate_space timing_scope gdi_frame_freshness product_paint_verified capture_stale_vs_app_render_lag complete error input_injected release_authoritative machine_parity_passed release_eligible", "record")
    if (value["schema_version"] != "uios.windows-presentation-observation/v0.13" or value["request_sha256"] != f.sha_json(request)
        or not integer(request["pid"], 1, 2**32 - 1) or not integer(value["pid"], 1, 2**32 - 1) or value["pid"] != request["pid"]
        or not integer(observed["frames"][0]["window_or_shell_host"], 1)
        or not integer(value["host_hwnd"], 1) or value["host_hwnd"] != observed["frames"][0]["window_or_shell_host"]
        or value["complete"] is not True or value["error"] is not None or any(value[k] is not False for k in FLAGS)
        or value["gdi_frame_freshness"] != "unmeasured" or value["capture_stale_vs_app_render_lag"] != "undetermined"
        or value["coordinate_space"] != COORDINATES or value["timing_scope"] != TIMING):
        raise ValueError("presentation request/completion/raw-only binding differs")
    start, barrier, frequency, end = (value[k] for k in ("qpc_request_start", "qpc_barrier", "qpc_frequency", "qpc_end"))
    if not all(integer(v, 1) for v in (start, barrier, frequency, end)) or not start <= barrier < end:
        raise ValueError("invalid presentation clock epoch")
    spec = request["presentation_capture"]
    if (not integer(value["duration_ms"]) or value["duration_ms"] != spec["duration_ms"]
        or not integer(value["max_frames"]) or value["max_frames"] != max_frames
        or not spec["duration_ms"] <= (end - barrier) * 1000 / frequency <= spec["duration_ms"] + 1500):
        raise ValueError("incomplete/over-budget presentation window")
    deadline = barrier + (spec["duration_ms"] * frequency + 999) // 1000
    loop_end = value["qpc_loop_end"]
    if not integer(loop_end, deadline, end):
        raise ValueError("presentation loop did not reach the active window boundary")
    source = value["source"]
    shape(source, "backend device_name monitor_handle attached_to_desktop desktop_bounds capture_bounds rotation format texture_width texture_height desktop_image_in_system_memory refresh_rate_numerator refresh_rate_denominator adapter_description adapter_vendor_id adapter_device_id adapter_luid feature_level unique_containing_output_count pixel_encoding metadata_coordinates", "source")
    bounds = rect(observed["frames"][0]["bounds"])
    desktop = rect(source["desktop_bounds"])
    rect(source["capture_bounds"])
    if (source["backend"] != "dxgi-desktop-duplication" or source["pixel_encoding"] != PIXELS
        or source["metadata_coordinates"] != "unrotated output-local physical pixels"
        or any(not integer(source[k]) or source[k] != v for k, v in (("rotation", 1), ("format", 87), ("unique_containing_output_count", 1)))
        or source["attached_to_desktop"] is not True or type(source["desktop_image_in_system_memory"]) is not bool
        or not integer(source["monitor_handle"], 1) or not contains(desktop, bounds) or source["capture_bounds"] != bounds
        or bounds["width"] * bounds["height"] > 16_777_216
        or not isinstance(source["device_name"], str) or not source["device_name"] or len(source["device_name"]) > 32
        or not isinstance(source["adapter_description"], str) or len(source["adapter_description"]) > 128
        or not isinstance(source["adapter_luid"], str) or len(source["adapter_luid"]) != 16
        or any(c not in "0123456789abcdef" for c in source["adapter_luid"])
        or any(not integer(source[k], 0, 2**32 - 1) for k in ("texture_width", "texture_height", "refresh_rate_numerator", "refresh_rate_denominator", "adapter_vendor_id", "adapter_device_id", "feature_level"))
        or source["texture_width"] != desktop["width"] or source["texture_height"] != desktop["height"]):
        raise ValueError("presentation source/output/ROI binding differs")
    attempts = value["attempts"]
    if not isinstance(attempts, list) or not 1 <= len(attempts) <= 512:
        raise ValueError("presentation attempt budget differs")
    last, previous, frames, timeouts, total, metadata = barrier, 0, 0, 0, 0, 0
    counts, paths, checked_images = {}, set(), set()
    accumulated, touching, foreground_changes = 0, 0, 0
    local = {**bounds, "x": bounds["x"] - desktop["x"], "y": bounds["y"] - desktop["y"]}
    surface = {"x": 0, "y": 0, "width": desktop["width"], "height": desktop["height"]}
    for i, a in enumerate(attempts):
        shape(a, "kind acquire_start_qpc acquire_end_qpc acquire_hresult frame_info dirty_rects move_rects copy_end_qpc release_frame_hresult row_pitch map_attempts sequence foreground_before frame_path frame_sha256 size_bytes image_update_class check_error foreground_after observation_end_qpc", "attempt")
        begin, acquired, done = (a[k] for k in ("acquire_start_qpc", "acquire_end_qpc", "observation_end_qpc"))
        if (not integer(a["sequence"]) or a["sequence"] != i or not all(integer(v, 1) for v in (begin, acquired, done))
            or not last <= begin <= acquired <= done <= loop_end or begin >= deadline
            or (begin - last) * 1000 / frequency > 100 or a["check_error"] is not None):
            raise ValueError("reordered/incomplete presentation attempt")
        last = done
        for fg in (a["foreground_before"], a["foreground_after"]):
            shape(fg, "hwnd pid", "foreground")
            if not integer(fg["hwnd"]) or not integer(fg["pid"], 0, 2**32 - 1):
                raise ValueError("invalid presentation foreground endpoint")
        foreground_changes += a["foreground_before"] != a["foreground_after"]
        if a["kind"] == "timeout":
            if (not integer(a["acquire_hresult"], -2**31, 2**31 - 1) or a["acquire_hresult"] != WAIT_TIMEOUT
                or type(a["map_attempts"]) is not int or a["map_attempts"] != 0
                or any(a[k] is not None for k in ("frame_info", "dirty_rects", "move_rects", "copy_end_qpc", "release_frame_hresult", "row_pitch", "frame_path", "frame_sha256", "size_bytes", "image_update_class"))):
                raise ValueError("timeout cannot carry/reuse a previous frame")
            timeouts += 1
            continue
        if (a["kind"] != "frame" or any(type(a[k]) is not int or a[k] != 0 for k in ("acquire_hresult", "release_frame_hresult"))
            or not integer(a["map_attempts"], 1, 10000) or not integer(a["copy_end_qpc"], acquired, done)
            or not integer(a["row_pitch"], bounds["width"] * 4, 128 * 1024 * 1024)
            or a["row_pitch"] * bounds["height"] > 256 * 1024 * 1024):
            raise ValueError("invalid presentation acquired/readback frame")
        info = a["frame_info"]
        shape(info, "last_present_qpc last_mouse_update_qpc accumulated_frames rects_coalesced protected_content_masked_out pointer_position total_metadata_buffer_size pointer_shape_buffer_size", "frame info")
        if (any(type(info[k]) is not bool for k in ("rects_coalesced", "protected_content_masked_out"))
            or any(not integer(info[k], 0, 2**32 - 1) for k in ("accumulated_frames", "total_metadata_buffer_size", "pointer_shape_buffer_size"))
            or info["total_metadata_buffer_size"] > 32768):
            raise ValueError("invalid/budget-exceeding DXGI frame metadata")
        pointer = info["pointer_position"]
        shape(pointer, "x y visible", "pointer position")
        if type(pointer["visible"]) is not bool or any(not integer(pointer[k], -2**31, 2**31 - 1) for k in ("x", "y")):
            raise ValueError("invalid native pointer position")
        group = freshness(info, barrier, previous, acquired)
        if a["image_update_class"] != group:
            raise ValueError("presentation classification differs from raw QPC")
        counts[group] = counts.get(group, 0) + 1
        previous = max(previous, info["last_present_qpc"])
        metadata += info["total_metadata_buffer_size"]
        if metadata > 256 * 1024:
            raise ValueError("presentation total metadata budget exceeded")
        dirty, moves = a["dirty_rects"], a["move_rects"]
        if not isinstance(dirty, list) or not isinstance(moves, list) or len(dirty) * 16 + len(moves) * 24 > info["total_metadata_buffer_size"]:
            raise ValueError("DXGI rectangle metadata size differs")
        intersections = []
        for d in dirty:
            if not contains(surface, rect(d)):
                raise ValueError("dirty rectangle outside output")
            intersections.append(intersects(local, d))
        for m in moves:
            shape(m, "source_x source_y destination", "move rectangle")
            dest = rect(m["destination"])
            src = rect({**dest, "x": m["source_x"], "y": m["source_y"]})
            if not contains(surface, dest) or not contains(surface, src):
                raise ValueError("move rectangle outside output")
            intersections.append(intersects(local, dest) or intersects(local, src))
        touching += any(intersections)
        accumulated += info["accumulated_frames"] > 1
        if a["frame_path"] != f"present-{frames:04d}.png":
            raise ValueError("missing/reordered/noncanonical presentation PNG")
        paths.add(a["frame_path"])
        p = f.assert_regular(folder / a["frame_path"], anchor=folder, label="original presentation PNG")
        if not integer(a["size_bytes"], 1, 16 * 1024 * 1024) or p.stat().st_size != a["size_bytes"] or f.sha_file(p) != a["frame_sha256"]:
            raise ValueError("presentation PNG bytes changed/exceeded budget")
        total += a["size_bytes"]
        if total > 128 * 1024 * 1024:
            raise ValueError("presentation total PNG budget exceeded")
        if a["frame_sha256"] not in checked_images:
            png_validator(p.read_bytes(), bounds["width"], bounds["height"])
            checked_images.add(a["frame_sha256"])
        frames += 1
    if (loop_end - last) * 1000 / frequency > 100:
        raise ValueError("presentation terminal boundary has an unobserved tail")
    if frames > max_frames or {p.name for p in folder.glob("present-*.png")} != paths:
        raise ValueError("unlisted/incomplete presentation frame set")
    return {"raw_presentation_binding_checks_passed": True, "acquired_frames": frames, "timeouts": timeouts,
            "image_update_classes": counts, "post_barrier_output_update_observed": counts.get("post_barrier_output_update", 0) > 0,
            "accumulated_multi_update_frames": accumulated, "target_intersecting_metadata_frames": touching,
            "foreground_endpoint_changes": foreground_changes, "all_output_updates_observed": False,
            "gdi_frame_freshness": "unmeasured", "capture_stale_vs_app_render_lag": "undetermined",
            "product_paint_verified": False, "semantic_snapshot_temporally_coincident": False,
            "easing_duration_interruption_verified": False, "task_acceptance": False,
            "release_authoritative": False, "machine_parity_passed": False, "release_eligible": False}
