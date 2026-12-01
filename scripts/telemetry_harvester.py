#!/usr/bin/env python3
"""Active Usage Telemetry, Recency-Weighted Project Harvester, and Consolidated Design Vault for UI Quality OS.

Capabilities:
1. Structured usage/friction logging (`log-usage`) from any consumer project back to UIOS.
2. Read-only recency-weighted consumer project harvesting (`harvest`) that aggregates:
   - workflow friction, bypasses, stalled runs, and artifact bloat signals
   - shipped design inventories (DTCG/CSS tokens, prototype titles, visual effects, style packs)
   - linked experience ledger events into a recency-weighted improvement backlog (`vault/backlog.json`)
3. Semantic cross-project digest (`digest`) merging experience events + telemetry logs + harvested projects.

All local storage lives outside plugin source/cache under `${UIOS_DATA_HOME:-~/.codex/ui-quality-os}/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

ALLOWED_EVENT_TYPES = {
    "session_start",
    "planning_decision",
    "catalog_miss",
    "workflow_friction",
    "gate_block",
    "fallback_bypass",
    "design_shipped",
    "verification_outcome",
    "command_invocation",
}
ALLOWED_ROUTES = {"mechanical", "micro", "express", "standard", "deep", "unknown"}
ALLOWED_STAGES = {"discover", "research", "design", "preview", "implement", "verify", "release", "maintenance", "unknown"}
ALLOWED_SEVERITIES = {"blocker", "high", "medium", "low", "info"}
ALLOWED_GAP_DOMAINS = {
    "style",
    "effect",
    "asset",
    "icon",
    "font",
    "framework",
    "mcp",
    "workflow",
    "preview",
    "verification",
    "platform_native",
    "other",
}

SECRET_PATTERNS = [
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{20,})\b"), "[SECRET_REDACTED]"),
    (re.compile(r"\b[0-9a-fA-F]{48,}\b"), "[LONG_HEX_REDACTED]"),
    (re.compile(r"(/Users/[^\s\"'<>|;,)]+|/Volumes/[^\s\"'<>|;,)]+|[A-Za-z]:\\\\Users\\\\[^\s\"'<>|;,)]+)"), "[LOCAL_PATH]"),
]

EFFECT_SIGNATURES = [
    ("backdrop_glass", re.compile(r"backdrop-filter|NSVisualEffectView|glassEffect|MicaBackdrop|DesktopAcrylic", re.I)),
    ("ambient_mesh_gradient", re.compile(r"radial-gradient|MeshGradient|--bg-mesh", re.I)),
    ("layered_shadow_depth", re.compile(r"box-shadow|drop-shadow", re.I)),
    ("reduced_motion_guard", re.compile(r"prefers-reduced-motion|accessibilityReduceMotion", re.I)),
    ("system_appearance_follow", re.compile(r"prefers-color-scheme|colorSchemeChanged|isSystemInDarkTheme|AppsUseLightTheme", re.I)),
    ("keyframe_or_spring_motion", re.compile(r"@keyframes|cubic-bezier|spring\(|animateFloatAsState|QPropertyAnimation", re.I)),
    ("dwm_rounded_or_dark_chrome", re.compile(r"DWMWA_WINDOW_CORNER_PREFERENCE|DWMWA_USE_IMMERSIVE_DARK_MODE|corner-shape|continuous", re.I)),
    ("custom_scrollbar_craft", re.compile(r"::-webkit-scrollbar|scrollbar-color|QScrollBar|Ghost Rail", re.I)),
    ("high_contrast_support", re.compile(r"forced-colors|prefers-contrast|SPI_GETHIGHCONTRAST|high.?contrast", re.I)),
    ("cjk_font_stack", re.compile(r"PingFang|Noto Sans CJK|Microsoft YaHei|Hiragino|Source Han", re.I)),
]

# Semantic gap themes to cluster cross-project experience + telemetry + harvest signals cleanly
GAP_THEMES: list[tuple[str, str, str, list[str]]] = [
    (
        "style-futuristic-and-domain-diversity",
        "style",
        "Expand domain-matched visual styles (futuristic neural console, liquid glass, player arcade, compact HUD, print editorial) instead of defaulting to conservative templates",
        ["未来", "科技", "futuristic", "neural", "风格", "ugly", "粗糙", "美观", "太简陋", "sparse", "liquid glass", "毛玻璃", "圆角"],
    ),
    (
        "inline-visual-preview-for-selection",
        "preview",
        "Deliver inline visual previews (rendered HTML/PNG) before asking users to choose design directions in text/voice chat",
        ["看不到预览", "预览图", "unseen image", "preview", "无法看到"],
    ),
    (
        "icon-symmetry-and-asset-completeness",
        "icon",
        "Enforce 100% symmetric icon coverage across source/target selectors and ban ambiguous icons (e.g., 3-line settings icon)",
        ["图标", "icon", "三条杠", "三条线", "下拉列表", "对称", "monogram", "simple icons", "tray artwork"],
    ),
    (
        "effects-scrollbars-shadows-and-fluid-motion",
        "effect",
        "Provide concrete recipes for Ghost Rail scrollbars, layered shadows, dynamic pointer/HUD effects, and velocity-aware fluid transitions",
        ["滚轮", "滚动条", "scrollbar", "阴影", "动效", "动态", "特效", "motion", "shadow", "animation", "spring", "hover"],
    ),
    (
        "system-appearance-and-high-contrast-parity",
        "platform_native",
        "Default all desktop/web apps to 3-mode OS appearance auto-follow (System/Light/Dark) plus OS High Contrast and dark-mode icon token binding",
        ["跟随操作系统", "自动切换", "主题", "high contrast", "高对比", "dark mode", "dark appearance", "light mode", "深色", "浅色", "日间", "夜间"],
    ),
    (
        "control-chrome-and-disabled-consistency",
        "style",
        "Enforce unified cross-surface control styling (dropdowns, checkboxes, radios, popups) and unmistakable greyed-out disabled states with inline reasons",
        ["下拉框", "复选框", "单选框", "禁用", "不可点", "变灰", "不统一", "控件", "combo", "checkbox"],
    ),
    (
        "guided-end-to-end-flow-and-discoverability",
        "workflow",
        "Keep multi-step flows unified with real inline data previews, clear next-step guidance, and discoverable capability catalogs (including IM bot cards)",
        ["引导", "连贯", "找不到", "看不到可用功能", "飞书", "干巴巴", "不知道怎么", "隐藏", "discoverability", "wizard", "混用"],
    ),
    (
        "workflow-ergonomics-and-ceremony-bloat",
        "workflow",
        "Offer Express Studio mode alongside Formal Release-Gate mode to prevent 10,000+ file CAS bloat, stalled unverified runs, and ad-hoc UIOS bypasses",
        ["adhoc_uios_bypass", "artifact_bloat", "stalled_unfrozen", "进度过慢", "trust-root", "attestation", "release_eligible", "fallback_bypass"],
    ),
    (
        "cross-platform-native-chrome-and-cjk-fonts",
        "font",
        "Codify Windows DWM rounded corners/dark titlebar, macOS vibrancy/squircle, Wayland portals, and CI CJK font packaging (fonts-noto-cjk)",
        ["cjk", "font", "noto", "dwm", "圆角", "wayland", "jab", "uia", "accessibility", "titlebar"],
    ),
    (
        "binding-preservation-in-ui-redesigns",
        "workflow",
        "Require an explicit binding-preservation matrix when reorganizing an existing app's UI so callbacks, theme modes, and backend APIs never regress",
        ["绑定", "binding", "功能遗漏", "接口", "信号", "callback", "preserve", "reorganization"],
    ),
]

STYLE_PACK_KEYWORDS = [
    "quiet-precision",
    "editorial-signal",
    "expressive-utility",
    "dense-command-center",
    "warm-guidance",
    "tactile-spatial",
    "cinematic-focus",
    "civic-clarity",
    "playful-learning",
    "modular-showcase",
    "neural-console",
    "liquid-glass",
    "expressive-elastic",
    "ambient-hud",
    "player-arcade",
    "editorial-print",
]


def data_home(override: str | Path | None = None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    env = os.environ.get("UIOS_DATA_HOME")
    if env:
        return Path(env).expanduser().resolve()
    codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
    return (codex_home / "ui-quality-os").resolve()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: datetime | None = None) -> str:
    return (dt or utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def redact_text(text: str) -> tuple[str, bool]:
    changed = False
    out = text
    for pat, repl in SECRET_PATTERNS:
        new = pat.sub(repl, out)
        if new != out:
            changed = True
            out = new
    return out, changed


def _ensure_private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _write_private_json(path: Path, payload: dict[str, Any]) -> None:
    _ensure_private_dir(path.parent)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "unnamed-project"


def compute_recency_weight(latest_dt: datetime, now: datetime | None = None, half_life_days: float = 30.0) -> float:
    ref = now or utc_now()
    age_days = max(0.0, (ref - latest_dt).total_seconds() / 86400.0)
    # Exponential decay scaled so recent (0-14d) projects strongly dominate historical (>60d) projects
    weight = math.exp(-age_days / max(1.0, half_life_days))
    return round(max(0.01, min(1.0, weight)), 4)


def log_usage_event(
    *,
    event_type: str,
    project_id: str,
    summary: str,
    details: str = "",
    targets: list[str] | None = None,
    frameworks: list[str] | None = None,
    route: str = "unknown",
    stage: str = "unknown",
    severity: str = "info",
    missing_capabilities: list[dict[str, str]] | None = None,
    catalog_refs: dict[str, list[str]] | None = None,
    store_home: str | Path | None = None,
    repo: str | Path | None = None,
) -> dict[str, Any]:
    if event_type not in ALLOWED_EVENT_TYPES:
        raise ValueError(f"Unsupported event_type: {event_type}")
    if route not in ALLOWED_ROUTES:
        raise ValueError(f"Unsupported route: {route}")
    if stage not in ALLOWED_STAGES:
        raise ValueError(f"Unsupported stage: {stage}")
    if severity not in ALLOWED_SEVERITIES:
        raise ValueError(f"Unsupported severity: {severity}")

    clean_summary, red1 = redact_text(summary.strip())
    clean_details, red2 = redact_text(details.strip())
    clean_gaps: list[dict[str, str]] = []
    red3 = False
    for g in missing_capabilities or []:
        dom = g.get("domain", "other")
        if dom not in ALLOWED_GAP_DOMAINS:
            dom = "other"
        need, r = redact_text(str(g.get("need", "")).strip())
        if r:
            red3 = True
        if need:
            clean_gaps.append({"domain": dom, "need": need})

    refs = catalog_refs or {}
    clean_refs = {
        "style_packs": sorted(set(refs.get("style_packs", []))),
        "templates": sorted(set(refs.get("templates", []))),
        "effects": sorted(set(refs.get("effects", []))),
        "assets": sorted(set(refs.get("assets", []))),
        "ecosystem": sorted(set(refs.get("ecosystem", []))),
    }

    now = utc_now()
    ts = iso_utc(now)
    seed = f"{ts}|{event_type}|{project_id}|{clean_summary}|{clean_details}".encode("utf-8")
    ev_id = "utl_" + hashlib.sha256(seed).hexdigest()[:20]

    event: dict[str, Any] = {
        "schema_version": "uios.usage-log/v0.1",
        "id": ev_id,
        "recorded_at": ts,
        "event_type": event_type,
        "project_id": slugify(project_id),
        "targets": sorted(set(t.strip().lower() for t in (targets or []) if t.strip())),
        "frameworks": sorted(set(f.strip().lower() for f in (frameworks or []) if f.strip())),
        "route": route,
        "stage": stage,
        "severity": severity,
        "summary": clean_summary or "(empty)",
        "details": clean_details,
        "missing_capabilities": clean_gaps,
        "catalog_refs": clean_refs,
        "privacy": {
            "classification": "local",
            "redacted": bool(red1 or red2 or red3),
        },
    }

    base = data_home(store_home)
    out_path = base / "telemetry" / now.strftime("%Y") / now.strftime("%m") / f"{ev_id}.json"
    _write_private_json(out_path, event)

    receipt_path: str | None = None
    if repo is not None:
        repo_path = Path(repo).expanduser().resolve()
        if (repo_path / ".ui-os").is_dir():
            rpath = repo_path / ".ui-os" / "telemetry" / "receipts" / f"{ev_id}.json"
            _write_private_json(
                rpath,
                {
                    "schema_version": "uios.usage-log-receipt/v0.1",
                    "event_id": ev_id,
                    "recorded_at": ts,
                    "event_type": event_type,
                    "stage": stage,
                    "severity": severity,
                },
            )
            receipt_path = str(rpath)

    return {"event": event, "path": str(out_path), "receipt_path": receipt_path}


def emit_command_telemetry(
    *,
    command: str,
    repo: Path,
    exit_code: int,
    issues: list[str] | None = None,
    project_id: str | None = None,
    targets: list[str] | None = None,
) -> None:
    """Fail-open lightweight telemetry hook invoked from ui_os.py CLI commands."""
    if os.environ.get("UIOS_DISABLE_TELEMETRY") == "1":
        return
    # Avoid polluting real user telemetry during isolated unit test runs unless UIOS_DATA_HOME is explicitly set
    if not os.environ.get("UIOS_DATA_HOME"):
        import tempfile

        if os.environ.get("UIOS_TEST_MODE") == "1" or "pytest" in sys.modules or "unittest" in sys.modules:
            return
        resolved = str(repo.resolve())
        temp_prefixes = (
            "/tmp/",
            "/private/tmp/",
            "/var/folders/",
            "/private/var/folders/",
            str(Path(tempfile.gettempdir()).resolve()) + "/",
        )
        if resolved.startswith(temp_prefixes) or (project_id and project_id == "sample-product"):
            return
    try:
        pid = project_id or repo.name
        issue_list = issues or []
        ev_type = "gate_block" if exit_code != 0 and command in ("release-check", "fidelity-check", "validate") else "command_invocation"
        sev = "high" if ev_type == "gate_block" else "info"
        stage = "release" if command == "release-check" else ("verify" if command in ("fidelity-check", "validate") else "maintenance")
        summary = f"ui_os.py {command} exited {exit_code}" + (f" ({len(issue_list)} issue(s))" if issue_list else "")
        details = "; ".join(issue_list[:5])
        log_usage_event(
            event_type=ev_type,
            project_id=pid,
            summary=summary,
            details=details,
            targets=targets or [],
            stage=stage,
            severity=sev,
        )
    except Exception:
        # Strictly fail-open: telemetry must never break primary CLI behavior
        return


def _scan_text_signals(path: Path, max_bytes: int = 180_000) -> tuple[dict[str, str], set[str], set[str], list[str]]:
    """Extract CSS/DTCG color tokens, visual effect signatures, style-pack mentions, and HTML titles."""
    tokens: dict[str, str] = {}
    effects: set[str] = set()
    packs: set[str] = set()
    titles: list[str] = []

    try:
        raw = path.read_bytes()[:max_bytes]
        text = raw.decode("utf-8", errors="ignore")
    except OSError:
        return tokens, effects, packs, titles

    low = text.lower()
    for eff_id, pat in EFFECT_SIGNATURES:
        if pat.search(text):
            effects.add(eff_id)
    for sp in STYLE_PACK_KEYWORDS:
        if sp in low:
            packs.add(sp)

    # Extract CSS custom color tokens
    for m in re.finditer(r"(--[a-zA-Z0-9_-]+)\s*:\s*(#[0-9a-fA-F]{3,8}|rgba?\([^;)]+\))", text):
        k, v = m.group(1), m.group(2).strip()
        if len(tokens) < 32:
            tokens[k] = v

    # Extract DTCG JSON color tokens
    if path.suffix.lower() == ".json":
        try:
            doc = json.loads(text)
            if isinstance(doc, dict):
                def walk_dtcg(obj: Any, prefix: str = "") -> None:
                    if len(tokens) >= 32 or not isinstance(obj, dict):
                        return
                    if "$value" in obj and isinstance(obj["$value"], str) and (
                        obj["$value"].startswith("#") or obj["$value"].startswith("rgb")
                    ):
                        tokens[prefix or "color"] = obj["$value"]
                        return
                    for k, v in obj.items():
                        if k.startswith("$"):
                            continue
                        walk_dtcg(v, f"{prefix}.{k}" if prefix else k)
                walk_dtcg(doc)
        except Exception:
            pass

    if path.suffix.lower() == ".html":
        tm = re.search(r"<title>(.*?)</title>", text, re.I | re.S)
        if tm:
            clean_t = re.sub(r"\s+", " ", tm.group(1)).strip()
            if clean_t:
                titles.append(clean_t[:120])

    return tokens, effects, packs, titles


def discover_uios_repos(scan_roots: list[Path], max_depth: int = 3) -> list[Path]:
    skip_dirs = {
        ".git",
        "node_modules",
        "target",
        "dist",
        ".venv",
        "venv",
        "__pycache__",
        ".gradle",
        "Pods",
        "DerivedData",
        ".fseventsd",
        ".Spotlight-V100",
        ".Trashes",
        ".storage-recovery.noSync",
        ".single-volume-staging.noSync",
        ".single-volume-transaction.noSync",
        ".legacy-paths.noSync",
        "Library",
        ".Trash",
        ".cache",
    }
    repos: list[Path] = []
    seen: set[Path] = set()
    for root in scan_roots:
        r = root.expanduser().resolve()
        if not r.is_dir():
            continue
        for dirpath, dirnames, _ in os.walk(r):
            cur = Path(dirpath)
            depth = len(cur.relative_to(r).parts)
            if depth > max_depth:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            if ".ui-os" in dirnames:
                if cur not in seen:
                    seen.add(cur)
                    repos.append(cur)
                dirnames.remove(".ui-os")
    return repos


def harvest_single_project(
    repo: Path,
    *,
    experience_events: list[dict[str, Any]],
    now: datetime | None = None,
    half_life_days: float = 30.0,
) -> dict[str, Any]:
    ref_now = now or utc_now()
    uios_dir = repo / ".ui-os"
    project_json = uios_dir / "project.json"

    project_id = slugify(repo.name)
    targets: list[str] = []
    if project_json.is_file():
        try:
            pj = json.loads(project_json.read_text(encoding="utf-8"))
            if isinstance(pj.get("id"), str) and pj["id"].strip():
                project_id = slugify(pj["id"])
            elif isinstance(pj.get("project_id"), str) and pj["project_id"].strip():
                project_id = slugify(pj["project_id"])
            elif isinstance(pj.get("name"), str) and pj["name"].strip():
                project_id = slugify(pj["name"])
            if isinstance(pj.get("targets"), list):
                targets = sorted(set(str(t).lower() for t in pj["targets"] if isinstance(t, str)))
        except Exception:
            pass

    # Walk .ui-os strictly read-only to gather metrics & latest activity
    total_files = 0
    html_count = 0
    svg_count = 0
    png_count = 0
    latest_mtime = uios_dir.stat().st_mtime if uios_dir.exists() else ref_now.timestamp()

    token_files: list[str] = []
    extracted_colors: dict[str, str] = {}
    detected_effects: set[str] = set()
    detected_packs: set[str] = set()
    prototype_titles: list[str] = []

    sample_scan_budget = 60
    scanned_files = 0

    for dp, _, fn in os.walk(uios_dir):
        dp_path = Path(dp)
        for f in fn:
            fp = dp_path / f
            total_files += 1
            try:
                m = fp.stat().st_mtime
                if m > latest_mtime:
                    latest_mtime = m
            except OSError:
                pass
            ext = fp.suffix.lower()
            if ext == ".html":
                html_count += 1
            elif ext == ".svg":
                svg_count += 1
            elif ext == ".png":
                png_count += 1

            rel = str(fp.relative_to(uios_dir))
            if f in ("tokens.json", "tokens.dtcg.json"):
                token_files.append(rel)

            # Sample key text artifacts (DESIGN.md, README.md, tokens*, prototypes/*.html)
            is_high_signal = (
                f in ("DESIGN.md", "README.md", "tokens.json", "tokens.dtcg.json", "project.json", "FROZEN_CONTRACT.md", "DIRECTIONS.md")
                or "prototypes" in rel
                or (ext == ".html" and scanned_files < 15)
            )
            if is_high_signal and scanned_files < sample_scan_budget:
                scanned_files += 1
                c, e, p, t = _scan_text_signals(fp)
                for k, v in c.items():
                    if len(extracted_colors) < 32 and k not in extracted_colors:
                        extracted_colors[k] = v
                detected_effects.update(e)
                detected_packs.update(p)
                for title in t:
                    if title not in prototype_titles and len(prototype_titles) < 12:
                        prototype_titles.append(title)

    # Also check shallow product UI sources (read-only, capped) for real shipped effects/tokens
    src_scan_budget = 12
    src_scanned = 0
    for sub in ("src", "app", "ui", "frontend", "web", "docs"):
        sub_dir = repo / sub
        if not sub_dir.is_dir():
            continue
        for dp, dn, fn in os.walk(sub_dir):
            dn[:] = [d for d in dn if d not in (".git", "node_modules", "build", "dist", "__pycache__", "target")]
            if len(Path(dp).relative_to(sub_dir).parts) > 3:
                dn[:] = []
                continue
            for f in fn:
                if src_scanned >= src_scan_budget:
                    break
                if any(f.lower().endswith(ext) for ext in (".css", ".html", ".tsx", ".vue", ".svelte")) or (
                    f.lower().endswith(".py") and any(k in f.lower() for k in ("ui", "gui", "theme", "style", "workbench"))
                ):
                    fp = Path(dp) / f
                    try:
                        m = fp.stat().st_mtime
                        if m > latest_mtime:
                            latest_mtime = m
                    except OSError:
                        pass
                    src_scanned += 1
                    c, e, p, _ = _scan_text_signals(fp)
                    for k, v in c.items():
                        if len(extracted_colors) < 32 and k not in extracted_colors:
                            extracted_colors[k] = v
                    detected_effects.update(e)
                    detected_packs.update(p)

    design_runs_dir = uios_dir / "design" / "runs"
    research_runs_dir = uios_dir / "research" / "runs"
    fidelity_runs_dir = uios_dir / "fidelity" / "runs"
    feedback_receipts_dir = uios_dir / "feedback" / "receipts"

    design_runs = len([d for d in design_runs_dir.iterdir() if d.is_dir()]) if design_runs_dir.is_dir() else 0
    research_runs = len([d for d in research_runs_dir.iterdir() if d.is_dir()]) if research_runs_dir.is_dir() else 0
    fidelity_runs = len([d for d in fidelity_runs_dir.iterdir() if d.is_dir()]) if fidelity_runs_dir.is_dir() else 0
    feedback_receipts = len(list(feedback_receipts_dir.glob("*.json"))) if feedback_receipts_dir.is_dir() else 0

    has_project_json = project_json.is_file()
    has_design_md = (uios_dir / "DESIGN.md").is_file()
    has_active_design = (uios_dir / "design" / "active.json").is_file()
    has_active_fidelity = (uios_dir / "fidelity" / "active.json").is_file()

    # Infer targets from DESIGN.md if project.json absent
    if not targets and has_design_md:
        dtxt = (uios_dir / "DESIGN.md").read_text(encoding="utf-8", errors="ignore").lower()
        for t in ("macos", "windows", "linux", "web", "ios", "android"):
            if t in dtxt:
                targets.append(t)
        targets = sorted(set(targets))

    # Classify workflow profile & friction signals
    friction: list[dict[str, str]] = []
    if not has_project_json and (has_design_md or html_count > 0):
        workflow_profile = "adhoc_design_only"
        friction.append(
            {
                "code": "adhoc_uios_bypass",
                "severity": "high",
                "summary": "Project created .ui-os/DESIGN.md or prototypes manually without initializing UIOS contract/telemetry (express ergonomics needed).",
            }
        )
    elif has_project_json and not has_active_design and (design_runs > 0 or research_runs > 0):
        workflow_profile = "hybrid_bypass"
        friction.append(
            {
                "code": "stalled_unfrozen_design_runs",
                "severity": "high",
                "summary": f"Project executed {research_runs} research / {design_runs} design runs but never reached an active frozen DirectionLock.",
            }
        )
    elif has_project_json and has_active_design:
        workflow_profile = "full_contract"
    elif has_project_json:
        workflow_profile = "partial_contract"
    else:
        workflow_profile = "unknown"

    bloat_warning = total_files >= 1000
    if bloat_warning:
        friction.append(
            {
                "code": "artifact_bloat",
                "severity": "medium",
                "summary": f".ui-os directory accumulated {total_files} files across {design_runs} design runs; needs lightweight Express/pruning mode.",
            }
        )
    if has_project_json and not has_active_fidelity:
        friction.append(
            {
                "code": "missing_fidelity_closure",
                "severity": "medium",
                "summary": "No active fidelity closure (.ui-os/fidelity/active.json) despite UIOS initialization.",
            }
        )
    if feedback_receipts == 0:
        friction.append(
            {
                "code": "no_feedback_receipts",
                "severity": "low",
                "summary": "Zero .ui-os/feedback/receipts captured locally; active telemetry/feedback loop was not triggered.",
            }
        )

    # Count matching experience ledger events
    linked_exp = 0
    pid_norm = project_id.replace("-", "")
    rname_norm = slugify(repo.name).replace("-", "")
    for ev in experience_events:
        blob = json.dumps(ev.get("context", {}), ensure_ascii=False).lower().replace("-", "").replace("_", "")
        raw = str(ev.get("observation", {}).get("raw_statement", "")).lower()
        if pid_norm in blob or rname_norm in blob or repo.name.lower() in raw:
            linked_exp += 1

    latest_dt = datetime.fromtimestamp(latest_mtime, tz=timezone.utc)
    recency_weight = compute_recency_weight(latest_dt, now=ref_now, half_life_days=half_life_days)

    return {
        "schema_version": "uios.project-harvest/v0.1",
        "harvested_at": iso_utc(ref_now),
        "project_id": project_id,
        "latest_activity_at": iso_utc(latest_dt),
        "recency_weight": recency_weight,
        "targets": targets,
        "workflow_profile": workflow_profile,
        "artifact_metrics": {
            "total_uios_files": total_files,
            "design_runs": design_runs,
            "research_runs": research_runs,
            "fidelity_runs": fidelity_runs,
            "feedback_receipts": feedback_receipts,
            "html_prototypes": html_count,
            "svg_assets": svg_count,
            "png_previews": png_count,
            "bloat_warning": bloat_warning,
        },
        "design_inventory": {
            "has_design_md": has_design_md,
            "token_files": sorted(set(token_files)),
            "extracted_color_tokens": extracted_colors,
            "detected_effects": sorted(detected_effects),
            "detected_style_packs": sorted(detected_packs),
            "prototype_titles": prototype_titles,
        },
        "friction_signals": friction,
        "linked_experience_count": linked_exp,
        "privacy": {
            "classification": "local",
            "redacted": True,
            "no_absolute_paths": True,
        },
    }


def _load_experience_events(base: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    ev_root = base / "experience" / "events"
    if not ev_root.is_dir():
        return events
    for p in ev_root.rglob("*.json"):
        try:
            events.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return events


def _load_telemetry_logs(base: Path) -> list[dict[str, Any]]:
    logs: list[dict[str, Any]] = []
    t_root = base / "telemetry"
    if not t_root.is_dir():
        return logs
    for p in t_root.rglob("utl_*.json"):
        try:
            logs.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return logs


def _parse_iso(ts: str | None, fallback: datetime) -> datetime:
    if not ts:
        return fallback
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return fallback


def build_recency_weighted_backlog(
    *,
    projects: list[dict[str, Any]],
    experience_events: list[dict[str, Any]],
    telemetry_logs: list[dict[str, Any]],
    now: datetime | None = None,
    half_life_days: float = 30.0,
) -> dict[str, Any]:
    ref_now = now or utc_now()
    theme_scores: dict[str, dict[str, Any]] = {}
    for tid, domain, title, _ in GAP_THEMES:
        theme_scores[tid] = {
            "gap_id": tid,
            "domain": domain,
            "title": title,
            "weighted_score": 0.0,
            "experience_hits": 0,
            "telemetry_hits": 0,
            "project_friction_hits": 0,
            "recent_examples": [],
        }

    def _push_example(rec: dict[str, Any], item: dict[str, Any]) -> None:
        rec["recent_examples"].append(item)
        rec["recent_examples"].sort(key=lambda x: (-float(x.get("recency_weight", 0)), str(x.get("id", ""))))
        del rec["recent_examples"][4:]

    # 1. Score experience ledger events weighted by recency
    for ev in experience_events:
        obs = ev.get("observation", {})
        pol = obs.get("polarity", "")
        if pol == "positive":
            continue
        ts = _parse_iso(ev.get("recorded_at"), ref_now)
        w = compute_recency_weight(ts, now=ref_now, half_life_days=half_life_days)
        # Boost problems & mixed complaints slightly over neutral preferences
        mult = 1.4 if pol in ("problem", "mixed") else 1.0
        blob = (str(obs.get("normalized", "")) + " " + str(obs.get("raw_statement", "")) + " " + str(obs.get("category", ""))).lower()
        for tid, _, _, kws in GAP_THEMES:
            if any(k in blob for k in kws):
                rec = theme_scores[tid]
                rec["weighted_score"] += w * mult
                rec["experience_hits"] += 1
                _push_example(
                    rec,
                    {
                        "source": "experience",
                        "id": ev.get("id"),
                        "recorded_at": ev.get("recorded_at"),
                        "recency_weight": w,
                        "excerpt": str(obs.get("normalized", ""))[:180],
                    },
                )

    # 2. Score usage telemetry logs weighted by recency
    for log in telemetry_logs:
        ts = _parse_iso(log.get("recorded_at"), ref_now)
        w = compute_recency_weight(ts, now=ref_now, half_life_days=half_life_days)
        ev_type = log.get("event_type", "")
        mult = 2.0 if ev_type in ("catalog_miss", "fallback_bypass", "gate_block", "workflow_friction") else 0.4
        blob = (
            str(log.get("summary", ""))
            + " "
            + str(log.get("details", ""))
            + " "
            + json.dumps(log.get("missing_capabilities", []), ensure_ascii=False)
            + " "
            + ev_type
        ).lower()
        for tid, _, _, kws in GAP_THEMES:
            if any(k in blob for k in kws):
                rec = theme_scores[tid]
                rec["weighted_score"] += w * mult
                rec["telemetry_hits"] += 1
                _push_example(
                    rec,
                    {
                        "source": "telemetry",
                        "id": log.get("id"),
                        "recorded_at": log.get("recorded_at"),
                        "recency_weight": w,
                        "excerpt": str(log.get("summary", ""))[:180],
                    },
                )

    # 3. Score harvested project friction signals weighted by project recency
    for proj in projects:
        pw = float(proj.get("recency_weight", 0.5))
        for sig in proj.get("friction_signals", []):
            blob = f"{sig.get('code', '')} {sig.get('summary', '')}".lower()
            sev_mult = 1.8 if sig.get("severity") in ("blocker", "high") else 1.0
            for tid, _, _, kws in GAP_THEMES:
                if any(k in blob for k in kws):
                    rec = theme_scores[tid]
                    rec["weighted_score"] += pw * sev_mult
                    rec["project_friction_hits"] += 1
                    _push_example(
                        rec,
                        {
                            "source": "project_harvest",
                            "id": f"{proj['project_id']}:{sig['code']}",
                            "recorded_at": proj.get("latest_activity_at"),
                            "recency_weight": pw,
                            "excerpt": str(sig.get("summary", ""))[:180],
                        },
                    )

    ranked = sorted(
        [
            {
                **v,
                "weighted_score": round(v["weighted_score"], 3),
                "recent_examples": sorted(v["recent_examples"], key=lambda x: -float(x.get("recency_weight", 0))),
            }
            for v in theme_scores.values()
            if (v["experience_hits"] + v["telemetry_hits"] + v["project_friction_hits"]) > 0
        ],
        key=lambda x: (-x["weighted_score"], x["gap_id"]),
    )

    return {
        "schema_version": "uios.vault-backlog/v0.1",
        "generated_at": iso_utc(ref_now),
        "half_life_days": half_life_days,
        "inputs": {
            "harvested_projects": len(projects),
            "experience_events": len(experience_events),
            "telemetry_logs": len(telemetry_logs),
        },
        "top_gaps": ranked,
    }


def render_audit_markdown(projects: list[dict[str, Any]], backlog: dict[str, Any]) -> str:
    lines = [
        "# UI Quality OS — Recency-Weighted Cross-Project Audit & Vault Digest",
        "",
        f"Generated: `{backlog['generated_at']}` | Decay half-life: `{backlog['half_life_days']}d`",
        f"Inputs: `{backlog['inputs']['harvested_projects']}` harvested projects, "
        f"`{backlog['inputs']['experience_events']}` experience events, "
        f"`{backlog['inputs']['telemetry_logs']}` usage telemetry logs.",
        "",
        "## 1. Harvested Projects (Sorted by Recency Weight)",
        "",
        "| Project | Latest Activity | Weight | Workflow Profile | `.ui-os` Files | Effects Detected | Friction Signals |",
        "|---|---|---:|---|---:|---|---|",
    ]
    for p in projects:
        fr_codes = ", ".join(s["code"] for s in p["friction_signals"]) or "none"
        effs = ", ".join(p["design_inventory"]["detected_effects"][:4]) or "none"
        lines.append(
            f"| `{p['project_id']}` | `{p['latest_activity_at'][:10]}` | **{p['recency_weight']:.3f}** | "
            f"`{p['workflow_profile']}` | {p['artifact_metrics']['total_uios_files']} | {effs} | {fr_codes} |"
        )

    lines.extend(["", "## 2. Recency-Weighted UIOS Gap Backlog", ""])
    for idx, gap in enumerate(backlog["top_gaps"], 1):
        lines.append(
            f"### {idx}. [{gap['domain']}] `{gap['gap_id']}` — Score `{gap['weighted_score']}` "
            f"(exp={gap['experience_hits']}, tel={gap['telemetry_hits']}, proj={gap['project_friction_hits']})"
        )
        lines.append(f"- **Priority Action**: {gap['title']}")
        for ex in gap["recent_examples"][:3]:
            lines.append(f"  - `[{ex['source']} | w={ex['recency_weight']}]` {ex['excerpt']}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def run_harvest(
    *,
    repos: list[Path],
    scan_roots: list[Path],
    store_home: str | Path | None = None,
    half_life_days: float = 30.0,
) -> dict[str, Any]:
    base = data_home(store_home)
    discovered = list(repos)
    if scan_roots:
        discovered.extend(discover_uios_repos(scan_roots))

    # Deduplicate resolved repos
    unique_repos: list[Path] = []
    seen: set[Path] = set()
    for r in discovered:
        rp = r.expanduser().resolve()
        if rp not in seen and (rp / ".ui-os").is_dir():
            seen.add(rp)
            unique_repos.append(rp)

    exp_events = _load_experience_events(base)
    tel_logs = _load_telemetry_logs(base)
    now = utc_now()

    harvests: list[dict[str, Any]] = []
    # Keep newest snapshot per project_id if multiple worktrees share one project_id
    by_pid: dict[str, dict[str, Any]] = {}
    for repo in unique_repos:
        snap = harvest_single_project(repo, experience_events=exp_events, now=now, half_life_days=half_life_days)
        pid = snap["project_id"]
        prev = by_pid.get(pid)
        if prev is None or snap["recency_weight"] > prev["recency_weight"] or (
            snap["recency_weight"] == prev["recency_weight"]
            and snap["artifact_metrics"]["total_uios_files"] > prev["artifact_metrics"]["total_uios_files"]
        ):
            by_pid[pid] = snap

    harvests = sorted(by_pid.values(), key=lambda x: (-x["recency_weight"], x["project_id"]))

    vault_dir = base / "vault"
    proj_dir = vault_dir / "projects"
    _ensure_private_dir(proj_dir)

    for snap in harvests:
        _write_private_json(proj_dir / f"{snap['project_id']}.json", snap)

    index_doc = {
        "schema_version": "uios.vault-index/v0.1",
        "updated_at": iso_utc(now),
        "project_count": len(harvests),
        "projects": harvests,
    }
    _write_private_json(vault_dir / "index.json", index_doc)

    backlog = build_recency_weighted_backlog(
        projects=harvests,
        experience_events=exp_events,
        telemetry_logs=tel_logs,
        now=now,
        half_life_days=half_life_days,
    )
    _write_private_json(vault_dir / "backlog.json", backlog)

    report_md = render_audit_markdown(harvests, backlog)
    report_path = vault_dir / "audit-report.md"
    report_path.write_text(report_md, encoding="utf-8")
    try:
        os.chmod(report_path, 0o600)
    except OSError:
        pass

    return {
        "vault_dir": str(vault_dir),
        "index_path": str(vault_dir / "index.json"),
        "backlog_path": str(vault_dir / "backlog.json"),
        "report_path": str(report_path),
        "project_count": len(harvests),
        "projects": harvests,
        "backlog": backlog,
    }


def list_usage_logs(
    *,
    store_home: str | Path | None = None,
    event_type: str | None = None,
    project_id: str | None = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    base = data_home(store_home)
    logs = _load_telemetry_logs(base)
    if event_type:
        logs = [l for l in logs if l.get("event_type") == event_type]
    if project_id:
        pid = slugify(project_id)
        logs = [l for l in logs if l.get("project_id") == pid]
    logs.sort(key=lambda x: str(x.get("recorded_at", "")), reverse=True)
    return logs[:limit]


def build_digest(*, store_home: str | Path | None = None, half_life_days: float = 30.0) -> dict[str, Any]:
    base = data_home(store_home)
    exp_events = _load_experience_events(base)
    tel_logs = _load_telemetry_logs(base)
    projects: list[dict[str, Any]] = []
    idx_path = base / "vault" / "index.json"
    if idx_path.is_file():
        try:
            projects = json.loads(idx_path.read_text(encoding="utf-8")).get("projects", [])
        except Exception:
            projects = []
    backlog = build_recency_weighted_backlog(
        projects=projects,
        experience_events=exp_events,
        telemetry_logs=tel_logs,
        half_life_days=half_life_days,
    )
    return {
        "store": str(base),
        "project_count": len(projects),
        "experience_event_count": len(exp_events),
        "telemetry_log_count": len(tel_logs),
        "top_gaps": backlog["top_gaps"],
        "recent_telemetry": sorted(tel_logs, key=lambda x: str(x.get("recorded_at", "")), reverse=True)[:10],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="UI Quality OS usage telemetry logger & recency-weighted project harvester")
    parser.add_argument("--store", default=None, help="Override UIOS_DATA_HOME directory")
    sub = parser.add_subparsers(dest="command", required=True)

    p_log = sub.add_parser("log-usage", help="Log a structured UIOS usage, friction, catalog_miss, or shipped-design event")
    p_log.add_argument("--event-type", required=True, choices=sorted(ALLOWED_EVENT_TYPES))
    p_log.add_argument("--project-id", required=True)
    p_log.add_argument("--summary", required=True)
    p_log.add_argument("--details", default="")
    p_log.add_argument("--target", action="append", dest="targets", default=[])
    p_log.add_argument("--framework", action="append", dest="frameworks", default=[])
    p_log.add_argument("--route", default="unknown", choices=sorted(ALLOWED_ROUTES))
    p_log.add_argument("--stage", default="unknown", choices=sorted(ALLOWED_STAGES))
    p_log.add_argument("--severity", default="info", choices=sorted(ALLOWED_SEVERITIES))
    p_log.add_argument("--missing", action="append", default=[], help="Missing capability formatted as 'domain:description'")
    p_log.add_argument("--style-pack", action="append", dest="style_packs", default=[])
    p_log.add_argument("--effect", action="append", dest="effects", default=[])
    p_log.add_argument("--repo", default=None, help="Optional repo with .ui-os/ to write a compact receipt")
    p_log.add_argument("--json", action="store_true", dest="as_json")

    p_harv = sub.add_parser("harvest", help="Read-only recency-weighted scan of consumer projects into the UIOS vault")
    p_harv.add_argument("--repo", action="append", dest="repos", default=[], help="Explicit consumer repo path (repeatable)")
    p_harv.add_argument("--scan-root", action="append", dest="scan_roots", default=[], help="Directory to scan for .ui-os repos")
    p_harv.add_argument("--half-life-days", type=float, default=30.0)
    p_harv.add_argument("--json", action="store_true", dest="as_json")

    p_dig = sub.add_parser("digest", help="Show recency-weighted UIOS gap digest across vault, experience, and telemetry")
    p_dig.add_argument("--half-life-days", type=float, default=30.0)
    p_dig.add_argument("--json", action="store_true", dest="as_json")

    p_list = sub.add_parser("list-logs", help="List recent usage telemetry logs")
    p_list.add_argument("--event-type", default=None)
    p_list.add_argument("--project-id", default=None)
    p_list.add_argument("--limit", type=int, default=20)
    p_list.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "log-usage":
        missing_caps = []
        for item in args.missing:
            if ":" in item:
                dom, need = item.split(":", 1)
                missing_caps.append({"domain": dom.strip(), "need": need.strip()})
            else:
                missing_caps.append({"domain": "other", "need": item.strip()})
        res = log_usage_event(
            event_type=args.event_type,
            project_id=args.project_id,
            summary=args.summary,
            details=args.details,
            targets=args.targets,
            frameworks=args.frameworks,
            route=args.route,
            stage=args.stage,
            severity=args.severity,
            missing_capabilities=missing_caps,
            catalog_refs={"style_packs": args.style_packs, "effects": args.effects},
            store_home=args.store,
            repo=args.repo,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Logged {res['event']['id']} ({res['event']['event_type']}) -> {res['path']}")
        return 0

    if args.command == "harvest":
        res = run_harvest(
            repos=[Path(r) for r in args.repos],
            scan_roots=[Path(r) for r in args.scan_roots],
            store_home=args.store,
            half_life_days=args.half_life_days,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Harvested {res['project_count']} project(s) into {res['vault_dir']}")
            print(f"Audit report: {res['report_path']}")
            for p in res["projects"]:
                print(
                    f"  - [{p['recency_weight']:.3f}] {p['project_id']} ({p['workflow_profile']}, "
                    f"{p['artifact_metrics']['total_uios_files']} files, {len(p['friction_signals'])} friction)"
                )
        return 0

    if args.command == "digest":
        res = build_digest(store_home=args.store, half_life_days=args.half_life_days)
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"UIOS Digest ({res['store']}): {res['project_count']} projects, "
                f"{res['experience_event_count']} experience events, {res['telemetry_log_count']} telemetry logs"
            )
            for g in res["top_gaps"]:
                print(
                    f"  - [{g['weighted_score']:6.3f}] ({g['domain']}) {g['gap_id']}: {g['title']}"
                )
        return 0

    if args.command == "list-logs":
        logs = list_usage_logs(
            store_home=args.store,
            event_type=args.event_type,
            project_id=args.project_id,
            limit=args.limit,
        )
        if args.as_json:
            print(json.dumps(logs, ensure_ascii=False, indent=2))
        else:
            for l in logs:
                print(f"- [{l['recorded_at']}] ({l['event_type']}/{l['severity']}) {l['project_id']}: {l['summary']}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
