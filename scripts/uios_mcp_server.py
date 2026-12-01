#!/usr/bin/env python3
"""UI Quality OS local stdio MCP server (zero external dependencies, JSON-RPC 2.0).

Supports both newline-delimited JSON-RPC (standard MCP stdio transport) and
Content-Length LSP-style framing for broad client compatibility across Codex,
Claude Code, Antigravity, T3 Code, Cursor, Windsurf, and OpenCode.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import catalog_query  # noqa: E402
import telemetry_harvester  # noqa: E402

SERVER_INFO = {
    "name": "ui-quality-os",
    "version": "0.15.0",
}
PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "uios_recommend_kit",
        "description": (
            "Recommend a domain-fit UI/UX starter kit: StylePacks, ExperienceTemplates, "
            "2026 open-source UI libraries/frameworks/MCPs, icon & CJK font asset stacks, "
            "visual effects/materials/micro-craft recipes, studio guardrails, and recency-weighted historical gaps."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "product": {"type": "string", "description": "Short summary of the product, user job, and audience."},
                "targets": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "description": "Target platforms (e.g. web, macos, windows, linux, ios, android).",
                },
                "framework": {"type": "string", "description": "Optional framework/stack (react, tauri, swiftui, compose, qt, winui, flutter, etc.)."},
                "mood": {"type": "string", "description": "Optional desired visual mood or style keywords (English or Chinese)."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 12, "default": 4},
            },
            "required": ["product", "targets"],
        },
    },
    {
        "name": "uios_search_catalog",
        "description": (
            "Search UI Quality OS catalogs across styles, 2026 open-source UI libraries/frameworks, "
            "icon/font/media assets, visual effects/shaders/micro-craft recipes, and the local harvested project vault."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": "", "description": "Search keywords (English or Chinese)."},
                "domain": {
                    "type": "string",
                    "enum": ["all", "styles", "ecosystem", "assets", "effects", "vault"],
                    "default": "all",
                },
                "target": {"type": "string", "description": "Optional target platform filter."},
                "category": {"type": "string", "description": "Optional sub-category filter."},
                "include_vault": {"type": "boolean", "default": True},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8},
            },
        },
    },
    {
        "name": "uios_log_usage",
        "description": (
            "Log structured UIOS usage telemetry, planning choices, missing styles/effects/libraries (catalog_miss), "
            "workflow friction, gate blockers, ad-hoc bypasses, or shipped UI milestones back to UIOS."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "event_type": {
                    "type": "string",
                    "enum": sorted(telemetry_harvester.ALLOWED_EVENT_TYPES),
                },
                "project_id": {"type": "string"},
                "summary": {"type": "string"},
                "details": {"type": "string", "default": ""},
                "targets": {"type": "array", "items": {"type": "string"}, "default": []},
                "frameworks": {"type": "array", "items": {"type": "string"}, "default": []},
                "route": {"type": "string", "enum": sorted(telemetry_harvester.ALLOWED_ROUTES), "default": "unknown"},
                "stage": {"type": "string", "enum": sorted(telemetry_harvester.ALLOWED_STAGES), "default": "unknown"},
                "severity": {"type": "string", "enum": sorted(telemetry_harvester.ALLOWED_SEVERITIES), "default": "info"},
                "missing_capabilities": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "domain": {"type": "string"},
                            "need": {"type": "string"},
                        },
                        "required": ["domain", "need"],
                    },
                    "default": [],
                },
                "style_packs": {"type": "array", "items": {"type": "string"}, "default": []},
                "effects": {"type": "array", "items": {"type": "string"}, "default": []},
                "repo": {"type": "string", "description": "Optional repo path containing .ui-os/ for writing a compact receipt."},
            },
            "required": ["event_type", "project_id", "summary"],
        },
    },
    {
        "name": "uios_harvest_projects",
        "description": (
            "Run a read-only recency-weighted scan across consumer project workspaces to consolidate shipped UI tokens, "
            "effects, prototype inventories, workflow friction signals, and update the local UIOS vault and backlog."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "repos": {"type": "array", "items": {"type": "string"}, "default": []},
                "scan_roots": {"type": "array", "items": {"type": "string"}, "default": []},
                "half_life_days": {"type": "number", "minimum": 1, "maximum": 365, "default": 30},
            },
        },
    },
    {
        "name": "uios_recall_experience",
        "description": (
            "Recall bounded historical local experience from the immutable UIOS experience ledger plus the "
            "recency-weighted telemetry/vault gap digest. Always labeled 'Historical Local Experience — NOT current research'."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "product_class": {"type": "string"},
                "target": {"type": "string"},
                "half_life_days": {"type": "number", "default": 30},
            },
        },
    },
    {
        "name": "uios_record_feedback",
        "description": (
            "Append an explicit user UI/UX comment or preference to the immutable UIOS local experience ledger."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "statement": {"type": "string", "description": "Verbatim user statement."},
                "normalized": {"type": "string", "description": "Conservative normalized summary."},
                "category": {
                    "type": "string",
                    "enum": [
                        "hierarchy", "density", "motion", "discoverability", "copy", "recovery",
                        "onboarding", "iconography", "accessibility", "performance",
                        "platform_fidelity", "visual_style", "process", "other",
                    ],
                },
                "product_id": {"type": "string"},
                "product_class": {"type": "string"},
                "target": {"type": "string"},
                "repo": {"type": "string"},
            },
            "required": ["statement", "normalized", "category"],
        },
    },
    {
        "name": "uios_validate_catalogs",
        "description": "Validate all packaged UIOS style, ecosystem, asset, and visual-effects catalogs against their schemas.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "uios_recommend_kit":
        return catalog_query.recommend_starter_kit(
            product_summary=str(args["product"]),
            targets=[str(t) for t in args.get("targets", [])],
            framework=args.get("framework"),
            mood=str(args.get("mood", "")),
            limit=int(args.get("limit", 4)),
        )

    if name == "uios_search_catalog":
        return catalog_query.search_catalogs(
            query=str(args.get("query", "")),
            domain=str(args.get("domain", "all")),
            target=args.get("target"),
            category=args.get("category"),
            include_vault=bool(args.get("include_vault", True)),
            limit=int(args.get("limit", 8)),
        )

    if name == "uios_log_usage":
        return telemetry_harvester.log_usage_event(
            event_type=str(args["event_type"]),
            project_id=str(args["project_id"]),
            summary=str(args["summary"]),
            details=str(args.get("details", "")),
            targets=[str(x) for x in args.get("targets", [])],
            frameworks=[str(x) for x in args.get("frameworks", [])],
            route=str(args.get("route", "unknown")),
            stage=str(args.get("stage", "unknown")),
            severity=str(args.get("severity", "info")),
            missing_capabilities=args.get("missing_capabilities") or [],
            catalog_refs={
                "style_packs": [str(x) for x in args.get("style_packs", [])],
                "effects": [str(x) for x in args.get("effects", [])],
            },
            repo=args.get("repo"),
        )

    if name == "uios_harvest_projects":
        return telemetry_harvester.run_harvest(
            repos=[Path(p) for p in args.get("repos", [])],
            scan_roots=[Path(p) for p in args.get("scan_roots", [])],
            half_life_days=float(args.get("half_life_days", 30.0)),
        )

    if name == "uios_recall_experience":
        cmd = [sys.executable, str(SCRIPT_DIR / "experience.py"), "query", "--json"]
        if args.get("product_class"):
            cmd += ["--product-class", str(args["product_class"])]
        if args.get("target"):
            cmd += ["--target", str(args["target"])]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        exp_payload: Any
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                exp_payload = json.loads(proc.stdout)
            except Exception:
                exp_payload = {"raw": proc.stdout.strip()}
        else:
            exp_payload = {"status": "memory_unavailable", "stderr": proc.stderr.strip()}
        digest = telemetry_harvester.build_digest(half_life_days=float(args.get("half_life_days", 30.0)))
        return {
            "heading": "Historical Local Experience — NOT current research",
            "experience_query": exp_payload,
            "recency_weighted_digest": digest,
        }

    if name == "uios_record_feedback":
        cmd = [
            sys.executable,
            str(SCRIPT_DIR / "experience.py"),
            "record-feedback",
            "--statement",
            str(args["statement"]),
            "--normalized",
            str(args["normalized"]),
            "--category",
            str(args["category"]),
        ]
        if args.get("product_id"):
            cmd += ["--product-id", str(args["product_id"])]
        if args.get("product_class"):
            cmd += ["--product-class", str(args["product_class"])]
        if args.get("target"):
            cmd += ["--target", str(args["target"])]
        if args.get("repo"):
            cmd += ["--repo", str(args["repo"])]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or f"experience.py exited {proc.returncode}")
        return {"ok": True, "output": proc.stdout.strip()}

    if name == "uios_validate_catalogs":
        return catalog_query.validate_all_catalogs()

    raise ValueError(f"Unknown tool: {name}")


def handle_request(message: dict[str, Any]) -> dict[str, Any] | None:
    req_id = message.get("id")
    method = message.get("method")
    params = message.get("params") or {}

    # Notifications have no id and expect no response
    if req_id is None and method in ("notifications/initialized", "notifications/cancelled"):
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name")
        tool_args = params.get("arguments") or {}
        try:
            payload = _call_tool(str(tool_name), tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _read_message(stream: Any) -> tuple[dict[str, Any] | None, str]:
    """Read either a Content-Length framed JSON-RPC message or a single JSON line."""
    while True:
        line = stream.readline()
        if not line:
            return None, "jsonl"
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers until empty line
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            if not body:
                return None, "lsp"
            return json.loads(body.decode("utf-8")), "lsp"
        return json.loads(stripped.decode("utf-8")), "jsonl"


def _write_message(stream: Any, payload: dict[str, Any], framing: str) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framing == "lsp":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        stream.write(header + encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


def main() -> int:
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    while True:
        try:
            msg, framing = _read_message(stdin)
        except Exception as exc:
            _write_message(
                stdout,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                "jsonl",
            )
            continue
        if msg is None:
            break
        resp = handle_request(msg)
        if resp is not None:
            _write_message(stdout, resp, framing)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
