#!/usr/bin/env python3
"""Validate standalone raw JAB event/focus/text-query journals, not AT or paint."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import re

FLAGS = ("release_authoritative", "machine_parity_passed", "release_eligible")
SETTERS = {
    "focus_gained": "setFocusGainedFP",
    "focus_lost": "setFocusLostFP",
    "active_descendent": "setPropertyActiveDescendentChangeFP",
    "caret": "setPropertyCaretChangeFP",
    "text": "setPropertyTextChangeFP",
    "selection": "setPropertySelectionChangeFP",
}
APIS = set(SETTERS.values()) | {
    "getAccessibleContextFromHWND",
    "getAccessibleContextWithFocus",
    "getTopLevelObject",
    "getHWNDFromAccessibleContext",
    "isSameObject",
    "getAccessibleContextInfo",
    "getAccessibleTextInfo",
    "getAccessibleTextAttributes",
    "getAccessibleTextRect",
    "releaseJavaObject",
}
VOID = set(SETTERS.values()) | {"releaseJavaObject"}


def integer(value, low=0, high=2**63 - 1):
    return type(value) is int and low <= value <= high


def validate_spec(request):
    spec = request.get("jab_trace")
    if (
        request.get("schema_version") != "uios.windows-probe-request/v0.14"
        or request.get("provider") != "jab"
        or type(request.get("samples")) is not int
        or request["samples"] != 1
        or not integer(request.get("pid"), 1, 2**31 - 1)
        or not integer(request.get("hwnd"), 1)
        or request.get("font_files", []) != []
        or any(
            k in request
            for k in ("event_duration_ms", "motion_capture", "presentation_capture")
        )
        or not isinstance(spec, dict)
        or set(spec) != {"duration_ms"}
        or not integer(spec["duration_ms"], 1000, 5000)
    ):
        raise ValueError(
            "standalone v0.14 JAB trace required; no pixel/motion/WinEvent mixing"
        )
    return spec["duration_ms"]


def pairs(items):
    out = {}
    for k, v in items:
        if k in out:
            raise ValueError("duplicate JAB journal key")
        out[k] = v
    return out


def require(condition, message):
    if not condition:
        raise ValueError(message)


def raw_bounds(value):
    """Reject claim promotion anywhere, including nested provider snapshots."""
    if isinstance(value, dict):
        for key, v in value.items():
            if (
                key in FLAGS
                or key.endswith("_verified")
                or key
                in {
                    "at_task_passed",
                    "at_speech_observed",
                    "input_injected",
                    "atomic_snapshot",
                    "provider_acknowledged",
                }
            ):
                require(
                    v is False,
                    "JAB raw data cannot promote authority, atomicity, font, glyph or AT claims",
                )
            raw_bounds(v)
        if "font_family_utf16le_base64" in value:
            try:
                raw = base64.b64decode(
                    value["font_family_utf16le_base64"], validate=True
                )
            except (ValueError, TypeError) as exc:
                raise ValueError("invalid font UTF-16 bytes") from exc
            require(len(raw) % 2 == 0 and len(raw) <= 510, "font UTF-16 bound differs")
            # JSON may replace unpaired surrogates; raw units remain authoritative.
            text = raw.decode("utf-16-le", errors="surrogatepass")
            if not any(0xD800 <= ord(c) <= 0xDFFF for c in text):
                require(
                    text == value.get("font_family"),
                    "font family differs from original UTF-16",
                )
        if "positions" in value:
            require(
                isinstance(value["positions"], list) and len(value["positions"]) <= 2,
                "unbounded text position probes",
            )
            count, caret = value.get("char_count"), value.get("caret_index")
            require(
                integer(count) and integer(caret, -1) and caret <= count,
                "invalid text count/caret",
            )
            expected = ([0] if count > 0 else []) + (
                [caret] if 0 < caret < count else []
            )
            require(
                [p.get("utf16_index") for p in value["positions"]] == expected,
                "text probe indices differ",
            )
            for p in value["positions"]:
                require(
                    integer(p.get("utf16_index"))
                    and integer(p.get("attributes_api_return"), -(2**31), 2**31 - 1)
                    and integer(p.get("rect_api_return"), -(2**31), 2**31 - 1),
                    "invalid text API results",
                )
                require(
                    ("attributes" in p) == (p["attributes_api_return"] != 0)
                    and ("character_rect" in p) == (p["rect_api_return"] != 0),
                    "text API failure reused a prior result",
                )
                if "character_rect" in p:
                    require(
                        all(
                            integer(p["character_rect"].get(k), -(2**31), 2**31 - 1)
                            for k in ("x", "y", "width", "height")
                        ),
                        "invalid provider character rectangle",
                    )
    elif isinstance(value, list):
        for v in value:
            raw_bounds(v)


def text_probe_status(value):
    """Derive the outcome from raw BOOL/shape/post-query facts, never its label."""
    require(isinstance(value, dict), "missing JAB text probe")
    got = value.get("text_info_api_return")
    require(integer(got, -(2**31), 2**31 - 1), "invalid text info API return")
    later = {
        "positions",
        "post_text_info_api_return",
        "post_char_count",
        "post_caret_index",
    }
    if got == 0:
        require(
            not ({"char_count", "caret_index", "index_at_point"} | later) & set(value),
            "failed TextInfo reused data",
        )
        status = "failed"
    else:
        count, caret, point = (
            value.get(k) for k in ("char_count", "caret_index", "index_at_point")
        )
        require(
            all(integer(v, -(2**31), 2**31 - 1) for v in (count, caret, point)),
            "invalid text info scalar ABI",
        )
        valid = (
            count >= 0 and -1 <= caret <= count and (point == -1 or 0 <= point < count)
        )
        if not valid:
            require(not later & set(value), "invalid TextInfo reused position data")
            status = "invalid_text_info"
        else:
            require(later <= set(value), "missing text position/post-query evidence")
            raw_bounds(value)
            post = value["post_text_info_api_return"]
            require(
                integer(post, -(2**31), 2**31 - 1), "invalid post TextInfo API return"
            )
            if post == 0:
                require(
                    value["post_char_count"] is None
                    and value["post_caret_index"] is None,
                    "failed post TextInfo reused data",
                )
            else:
                require(
                    all(
                        integer(value[k], -(2**31), 2**31 - 1)
                        for k in ("post_char_count", "post_caret_index")
                    ),
                    "invalid post TextInfo scalars",
                )
            same = (
                post != 0
                and value["post_char_count"] == count
                and value["post_caret_index"] == caret
            )
            complete = True
            for p in value["positions"]:
                rect = p.get("character_rect")
                valid_rect = (
                    rect is not None and rect["width"] >= 0 and rect["height"] >= 0
                )
                if rect is not None:
                    require(
                        rect.get("availability")
                        == (
                            "reported"
                            if valid_rect
                            else "unavailable_or_invalid_reported"
                        ),
                        "character rectangle availability contradicts dimensions",
                    )
                complete &= (
                    p["attributes_api_return"] != 0
                    and p["rect_api_return"] != 0
                    and valid_rect
                )
            status = (
                "changed_or_unavailable"
                if not same
                else "reported_sample_only"
                if complete
                else "partial"
            )
    require(
        value.get("status") == status, "text probe status contradicts raw API evidence"
    )
    return status


def snapshot(value, vm, hwnd, context, probe_text=False):
    require(
        isinstance(value, dict)
        and isinstance(value.get("binding"), dict)
        and value.get("atomic_snapshot") is False,
        "missing JAB snapshot binding",
    )
    b = value["binding"]
    require(
        set(b)
        == {"vm_id", "context_jobject64_hex", "status", "hwnd", "same_top_api_return"}
        and type(b["vm_id"]) is int
        and b["vm_id"] == vm
        and b["context_jobject64_hex"] == context,
        "JAB snapshot references a different source/VM",
    )
    if b["status"] == "bound":
        require(
            type(b["hwnd"]) is int
            and b["hwnd"] == hwnd
            and integer(b["same_top_api_return"], -(2**31), 2**31 - 1)
            and b["same_top_api_return"] != 0
            and context != "0" * 16,
            "JAB snapshot target HWND/top differs",
        )
        require(
            integer(value.get("context_api_return"), -(2**31), 2**31 - 1)
            and ("context" in value) == (value["context_api_return"] != 0),
            "failed JAB context reused content",
        )
        if value["context_api_return"] != 0:
            require(
                isinstance(value["context"], dict)
                and type(value["context"].get("accessible_text")) is bool,
                "invalid context text capability",
            )
            require(
                ("text_probe" in value)
                == (probe_text and value["context"]["accessible_text"]),
                "focus text capability lacks its actual probe",
            )
            if "text_probe" in value:
                text_probe_status(value["text_probe"])
        else:
            require("text_probe" not in value, "failed context reused text probe")
    else:
        require(
            b["status"]
            in {
                "foreign_vm",
                "null_context",
                "top_unavailable",
                "different_window_or_unavailable",
            }
            and set(value) == {"binding", "atomic_snapshot"},
            "unbound JAB object acquired product semantics",
        )


def inspect(request, observed, folder, f):
    if request.get("schema_version") != "uios.windows-probe-request/v0.14":
        require(
            observed is None or "jab_trace" not in observed, "unsolicited JAB trace"
        )
        return None
    duration = validate_spec(request)
    path = Path(folder) / "jab-trace.jsonl"
    if not path.exists():
        require(observed is None, "missing requested JAB trace")
        return {
            "journal_present": False,
            "collection_completed": False,
            "last_pending_call": None,
            **dict.fromkeys(FLAGS, False),
        }
    f.assert_regular(path, anchor=Path(folder), label="JAB journal")
    require(path.stat().st_size <= 4 * 1024 * 1024, "JAB journal byte budget exceeded")
    raw = path.read_bytes()
    chunks = raw.splitlines(keepends=True)
    tail_bytes = len(chunks.pop()) if chunks and not chunks[-1].endswith(b"\n") else 0

    def constant(value):
        raise ValueError("non-finite JAB JSON value: " + value)

    records = [
        json.loads(line, object_pairs_hook=pairs, parse_constant=constant)
        for line in chunks
    ]
    require(1 <= len(records) <= 2048, "JAB journal record budget differs")
    last = 0
    calls = {}
    call_qpcs = {}
    returned_calls = {}
    focus_calls = []
    poll_times = []
    active = []
    callbacks = {}
    processed = set()
    polls = 0
    query_count = 0
    start = end = target = terminal = None
    registration = None
    focus_failures = 0
    text_probes = 0
    ended_calls = []
    heartbeats = []
    load_started = load_ended = False
    allowed = {
        "header",
        "load_begin",
        "load_end",
        "call_begin",
        "call_end",
        "target",
        "callbacks_registered",
        "window_start",
        "window_end",
        "callback",
        "event_observation",
        "focus_sample",
        "heartbeat",
        "terminal",
        "pre_unsubscribe_drain_begin",
        "pre_unsubscribe_drain_end",
    }
    for i, r in enumerate(records):
        require(
            isinstance(r, dict)
            and set(r) == {"schema_version", "sequence", "qpc", "kind", "data", *FLAGS}
            and r["schema_version"] == "uios.jab-trace-record/v0.14"
            and type(r["sequence"]) is int
            and r["sequence"] == i
            and integer(r["qpc"], max(1, last))
            and r["kind"] in allowed
            and isinstance(r["data"], dict),
            "invalid/reordered JAB journal",
        )
        require(terminal is None, "JAB journal has records after terminal")
        raw_bounds(r)
        last = r["qpc"]
        k, d = r["kind"], r["data"]
        if i == 0:
            require(
                k == "header"
                and set(d)
                == {
                    "request_sha256",
                    "pid",
                    "hwnd",
                    "duration_ms",
                    "qpc_frequency",
                    "max_events",
                    "max_queries",
                    "poll_ms",
                    "max_poll_gap_ms",
                    "physical_font_file_binding_verified",
                    "glyph_identity_verified",
                    "rendered_resource_binding_verified",
                    "at_speech_observed",
                    "input_injected",
                }
                and d.get("request_sha256") == f.sha_json(request)
                and type(d.get("pid")) is int
                and d["pid"] == request["pid"]
                and type(d.get("hwnd")) is int
                and d["hwnd"] == request["hwnd"]
                and type(d.get("duration_ms")) is int
                and d["duration_ms"] == duration
                and integer(d.get("qpc_frequency"), 1)
                and d.get("max_events") == 64
                and d.get("max_queries") == 512
                and d.get("poll_ms") == 250,
                # Header values are fixed producer budgets, not caller waivers.
                "JAB header binding differs",
            )
            require(
                type(d.get("max_poll_gap_ms")) is int and d["max_poll_gap_ms"] == 500,
                "JAB focus gap budget differs",
            )
            frequency = d["qpc_frequency"]
        elif k == "header":
            raise ValueError("duplicate JAB header")
        if k == "call_begin":
            require(
                set(d) == {"call_id", "api", "cleanup"}
                and type(d["call_id"]) is int
                and d["call_id"] == len(calls)
                and d["api"] in APIS
                and type(d["cleanup"]) is bool,
                "invalid JAB call start",
            )
            calls[d["call_id"]] = d
            call_qpcs[d["call_id"]] = r["qpc"]
            if d["api"] == "getAccessibleContextWithFocus":
                focus_calls.append(d["call_id"])
            active.append(d["call_id"])
            query_count += not d["cleanup"]
            require(
                query_count <= 513, "JAB query budget differs"
            )  # Attempt 513 may fail before a call begins.
        elif k == "call_end":
            require(
                set(d) == {"call_id", "api", "return_value"}
                and type(d["call_id"]) is int
                and active
                and active[-1] == d["call_id"]
                and calls[d["call_id"]]["api"] == d["api"],
                "JAB call end lacks original start",
            )
            require(
                d["return_value"] is None
                if d["api"] in VOID
                else integer(d["return_value"], -(2**63)),
                "invalid native JAB return value",
            )
            active.pop()
            returned_calls[d["call_id"]] = d["return_value"]
            ended_calls.append(
                (d["api"], calls[d["call_id"]]["cleanup"], d["return_value"])
            )
        elif k == "load_begin":
            require(not load_started, "duplicate JAB load start")
            load_started = True
        elif k == "load_end":
            require(load_started and not load_ended, "JAB load end lacks start")
            load_ended = True
        elif k == "target":
            require(
                target is None
                and integer(d.get("vm_id"), -(2**31), 2**31 - 1)
                and type(d.get("hwnd")) is int
                and d["hwnd"] == request["hwnd"]
                and integer(d.get("owner_thread_id"), 1, 2**31 - 1),
                "invalid JAB target",
            )
            target = d
        elif k == "callbacks_registered":
            require(
                target is not None
                and registration is None
                and d.get("setters_returned") == list(SETTERS.values())
                and [
                    name
                    for name, cleanup, _ in ended_calls
                    if name in VOID and not cleanup
                ]
                == list(SETTERS.values()),
                "missing/reordered callback registrations",
            )
            registration = i
        elif k == "window_start":
            require(
                registration is not None and start is None,
                "JAB window started before registration",
            )
            start = r["qpc"]
        elif k == "window_end":
            require(start is not None and end is None, "JAB window ended without start")
            end = r["qpc"]
        elif k == "heartbeat":
            require(
                start is not None and end is None,
                "JAB heartbeat outside observation window",
            )
            heartbeats.append(r["qpc"])
        elif k == "callback":
            require(
                target is not None
                and len(callbacks) < 64
                and type(d.get("event_sequence")) is int
                and d["event_sequence"] == len(callbacks)
                and d.get("event_kind") in SETTERS
                and integer(d.get("vm_id"), -(2**31), 2**31 - 1)
                and all(
                    isinstance(d.get(h), str) and re.fullmatch(r"[0-9a-f]{16}", d[h])
                    for h in (
                        "event_jobject64_hex",
                        "source_jobject64_hex",
                        "old_jobject64_hex",
                        "new_jobject64_hex",
                    )
                ),
                "malformed native JAB callback",
            )
            require(
                all(
                    integer(d.get(key), -(2**31), 2**31 - 1)
                    for key in ("old_position", "new_position")
                )
                and integer(d.get("callback_thread_id"), 1, 2**31 - 1),
                "invalid callback scalar ABI fields",
            )
            callbacks[d["event_sequence"]] = d
        elif k == "event_observation":
            idx = d.get("event_sequence")
            require(
                type(idx) is int
                and idx in callbacks
                and idx not in processed
                and d.get("status")
                in {
                    "queried_after_callback",
                    "foreign_vm_not_queried",
                    "cleanup_only_not_queried",
                },
                "JAB event observation lacks callback",
            )
            foreign = callbacks[idx]["vm_id"] != target["vm_id"]
            require(
                (d["status"] == "foreign_vm_not_queried") == foreign,
                "foreign JAB VM attributed to product",
            )
            if d["status"] == "queried_after_callback":
                event = callbacks[idx]
                snapshot(
                    d.get("source"),
                    event["vm_id"],
                    request["hwnd"],
                    event["source_jobject64_hex"],
                )
                if event["event_kind"] == "active_descendent":
                    for side in ("old", "new"):
                        snapshot(
                            d.get(side + "_descendent"),
                            event["vm_id"],
                            request["hwnd"],
                            event[side + "_jobject64_hex"],
                        )
            else:
                require(
                    set(d)
                    == {"event_sequence", "callback_time_state_verified", "status"},
                    "excluded callback contains queried semantics",
                )
            processed.add(idx)
        elif k == "focus_sample":
            require(
                start is not None
                and end is None
                and type(d.get("poll_sequence")) is int
                and d["poll_sequence"] == polls
                and d.get("status") in {"observed", "failed", "foreign_vm", "no_focus"},
                "invalid sampled virtual focus",
            )
            focus_call = d.get("focus_call_id")
            require(
                type(focus_call) is int
                and polls < len(focus_calls)
                and focus_call == focus_calls[polls]
                and not calls[focus_call]["cleanup"]
                and focus_call in returned_calls
                and returned_calls[focus_call] == d.get("api_return"),
                "focus sample lacks its actual native call",
            )
            poll_times.append((call_qpcs[focus_call], r["qpc"]))
            require(
                integer(d.get("api_return"), -(2**31), 2**31 - 1)
                and integer(d.get("vm_id"), -(2**31), 2**31 - 1)
                and isinstance(d.get("context_jobject64_hex"), str)
                and re.fullmatch(r"[a-f0-9]{16}", d["context_jobject64_hex"]),
                "invalid focus API result",
            )
            status = (
                "failed"
                if d["api_return"] == 0
                else "foreign_vm"
                if d["vm_id"] != target["vm_id"]
                else "no_focus"
                if d["context_jobject64_hex"] == "0" * 16
                else "observed"
            )
            require(
                d["status"] == status, "focus status differs from actual API result"
            )
            if status == "observed":
                snapshot(
                    d.get("snapshot"),
                    d["vm_id"],
                    request["hwnd"],
                    d["context_jobject64_hex"],
                    probe_text=True,
                )
            else:
                require(
                    "snapshot" not in d
                    and d.get("is_same_previous_api_return") is None,
                    "unavailable/foreign focus reused a snapshot",
                )
            polls += 1
            focus_failures += d["status"] != "observed"
            text_probes += len(
                d.get("snapshot", {}).get("text_probe", {}).get("positions", [])
            )
        elif k == "terminal":
            terminal = d
            require(
                type(d.get("completed")) is bool
                and type(d.get("window_completed")) is bool
                and type(d.get("events")) is int
                and d["events"] == len(callbacks)
                and type(d.get("focus_samples")) is int
                and d["focus_samples"] == polls
                and integer(d.get("query_calls"), query_count, query_count + 1),
                "terminal JAB counts differ",
            )
    completed = terminal is not None and terminal["completed"]
    if completed:
        require(
            not active
            and not tail_bytes
            and len(processed) == len(callbacks)
            and polls > 0
            and heartbeats
            and all(
                e["callback_thread_id"] == target["owner_thread_id"]
                for e in callbacks.values()
            )
            and [
                name
                for name, cleanup, _ in ended_calls
                if name in SETTERS.values() and cleanup
            ]
            == list(reversed(SETTERS.values()))
            and start is not None
            and end is not None
            and duration * frequency
            <= (end - start) * 1000
            <= (duration + 1500) * frequency
            and terminal["window_completed"] is True
            and terminal.get("primary_error") is None
            and terminal.get("cleanup_errors") == []
            and terminal.get("unregistration_calls_returned") is True,
            "JAB completion has missing/failing native work",
        )
        deadline = start + (duration * frequency + 999) // 1000
        require(
            len(poll_times) == len(focus_calls)
            and all(
                start <= begin <= finish <= deadline and begin < deadline
                for begin, finish in poll_times
            )
            and all(
                (begin - previous) * 1000 <= 500 * frequency
                for previous, (begin, _) in zip(
                    [start] + [p[0] for p in poll_times[:-1]], poll_times
                )
            )
            and (deadline - poll_times[-1][0]) * 1000 <= 500 * frequency,
            "JAB sampled focus window coverage incomplete",
        )
    if observed is not None:
        require(
            observed.get("capture_kind") == "jab_trace_no_pixels"
            and observed.get("frames") == []
            and observed.get("font_inventory") == []
            and not any(
                k in observed
                for k in ("presentation_capture", "motion_capture", "passive_events")
            )
            and observed.get("jab_trace")
            == {"path": "jab-trace.jsonl", "sha256": f.sha_file(path)}
            and completed,
            "JAB observation/journal binding incomplete",
        )
    provider_failures = []
    for record in records:
        kind, data = record["kind"], record["data"]
        if kind == "focus_sample" and data["status"] in {"failed", "foreign_vm"}:
            provider_failures.append(
                {
                    "record_sequence": record["sequence"],
                    "reason": "focus_" + data["status"],
                }
            )
        for key in ("snapshot", "source", "old_descendent", "new_descendent"):
            value = data.get(key)
            if not isinstance(value, dict) or "binding" not in value:
                continue
            state = value["binding"]["status"]
            reason = None
            if state not in {"bound", "null_context"}:
                reason = state
            elif state == "bound" and value.get("context_api_return") == 0:
                reason = "context_api_failed"
            elif "text_probe" in value:
                status = text_probe_status(value["text_probe"])
                if status != "reported_sample_only":
                    reason = "text_probe_" + status
            if reason:
                provider_failures.append(
                    {
                        "record_sequence": record["sequence"],
                        "field": key,
                        "reason": reason,
                    }
                )
    return {
        "journal_present": True,
        "journal_sha256": f.sha_file(path),
        "records": len(records),
        "collection_completed": completed,
        "callback_count": len(callbacks),
        "product_vm_callbacks": sum(
            e["vm_id"] == target["vm_id"] for e in callbacks.values()
        )
        if target
        else 0,
        "focus_samples": polls,
        "focus_unavailable_samples": focus_failures,
        "reported_text_positions": text_probes,
        "provider_read_failures": provider_failures,
        "last_pending_call": calls[active[-1]] if active else None,
        "unterminated_tail_bytes": tail_bytes,
        "all_callback_delivery_verified": False,
        "global_reference_cleanup_verified": False,
        "physical_font_file_binding_verified": False,
        "glyph_identity_verified": False,
        "rendered_resource_binding_verified": False,
        "at_task_passed": False,
        "product_paint_verified": False,
        **dict.fromkeys(FLAGS, False),
    }
