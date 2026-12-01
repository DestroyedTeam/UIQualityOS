#!/usr/bin/env python3
"""Unified catalog validation, search, and starter-kit recommendation engine for UI Quality OS.

Queries across:
- assets/style-taxonomy.json (16 StylePacks + 14 ExperienceTemplates)
- assets/ecosystem-catalog.json (2026 open-source UI libraries, frameworks, registries, AI MCPs/skills)
- assets/asset-catalog.json (open-source icon families, semantic icon rules, CJK font stacks, media/brand kits)
- assets/effects-catalog.json (materials, window chrome, Ghost Rail scrollbars, springs, lighting, transitions)
- Local Consolidated Design Vault (${UIOS_DATA_HOME:-~/.codex/ui-quality-os}/vault/index.json) when present
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
SCHEMAS_DIR = ROOT / "schemas"

STYLE_TAXONOMY_PATH = ASSETS_DIR / "style-taxonomy.json"
ECOSYSTEM_CATALOG_PATH = ASSETS_DIR / "ecosystem-catalog.json"
ASSET_CATALOG_PATH = ASSETS_DIR / "asset-catalog.json"
EFFECTS_CATALOG_PATH = ASSETS_DIR / "effects-catalog.json"

ALLOWED_ECOSYSTEM_CATEGORIES = {
    "headless_primitives",
    "component_registry",
    "styled_component_system",
    "styling_engine",
    "motion_animation",
    "graphics_3d_shaders",
    "desktop_framework",
    "mobile_universal_framework",
    "ai_design_mcp",
    "ai_craft_skill",
}

ALLOWED_EFFECT_CATEGORIES = {
    "material_translucency",
    "window_chrome",
    "lighting_elevation",
    "control_micro_craft",
    "spring_physics",
    "layout_transition",
    "ambient_presence",
    "feedback_state",
    "shader_canvas",
}

ALLOWED_ICON_KINDS = {"ui_glyphs", "brand_logos", "aggregator", "native_system"}
ALLOWED_FONT_ROLES = {"ui_sans", "display_editorial", "monospace_tabular", "print_serif", "native_system"}
ALLOWED_MEDIA_KINDS = {
    "svg_illustrations",
    "interactive_vector",
    "3d_scenes",
    "shader_textures",
    "procedural_monogram",
    "audio_haptics",
}

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def data_home() -> Path:
    override = os.environ.get("UIOS_DATA_HOME")
    if override:
        return Path(override).expanduser().resolve()
    codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
    return (codex_home / "ui-quality-os").resolve()


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _non_empty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _str_list(val: Any, *, min_items: int = 1) -> bool:
    return (
        isinstance(val, list)
        and len(val) >= min_items
        and all(_non_empty_str(item) for item in val)
        and len(set(val)) == len(val)
    )


def validate_ecosystem_catalog(doc: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if doc.get("schema_version") != "uios.ecosystem-catalog/v0.1":
        errors.append("ecosystem-catalog: invalid schema_version")
    if not _non_empty_str(doc.get("catalog_id")):
        errors.append("ecosystem-catalog: missing catalog_id")
    cats = doc.get("categories")
    if not isinstance(cats, list) or not cats or not set(cats).issubset(ALLOWED_ECOSYSTEM_CATEGORIES):
        errors.append("ecosystem-catalog: invalid categories")
    entries = doc.get("entries")
    if not isinstance(entries, list) or not entries:
        errors.append("ecosystem-catalog: entries must be a non-empty array")
        return errors
    seen: set[str] = set()
    for idx, entry in enumerate(entries):
        label = f"ecosystem.entries[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{label}: must be object")
            continue
        eid = entry.get("id")
        if not isinstance(eid, str) or not ID_RE.match(eid):
            errors.append(f"{label}: invalid id")
        elif eid in seen:
            errors.append(f"{label}: duplicate id {eid}")
        else:
            seen.add(eid)
        if not _non_empty_str(entry.get("name")):
            errors.append(f"{label}: missing name")
        if entry.get("category") not in ALLOWED_ECOSYSTEM_CATEGORIES:
            errors.append(f"{label}: invalid category")
        for field in ("targets", "ecosystems", "strengths", "best_for", "contraindications"):
            if not _str_list(entry.get(field), min_items=1):
                errors.append(f"{label}.{field}: must be non-empty unique string array")
        if not _str_list(entry.get("pair_with"), min_items=0):
            errors.append(f"{label}.pair_with: must be unique string array")
        for field in ("license", "paradigm", "accessibility_baseline"):
            if not _non_empty_str(entry.get(field)):
                errors.append(f"{label}.{field}: required non-empty string")
        url = entry.get("official_url")
        if not isinstance(url, str) or not url.startswith("https://"):
            errors.append(f"{label}.official_url: must start with https://")
        lv = entry.get("last_verified")
        if not isinstance(lv, str) or not DATE_RE.match(lv):
            errors.append(f"{label}.last_verified: must be YYYY-MM-DD")
    return errors


def validate_asset_catalog(doc: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if doc.get("schema_version") != "uios.asset-catalog/v0.1":
        errors.append("asset-catalog: invalid schema_version")
    if not _non_empty_str(doc.get("catalog_id")):
        errors.append("asset-catalog: missing catalog_id")
    icons = doc.get("icon_families")
    if not isinstance(icons, list) or not icons:
        errors.append("asset-catalog: icon_families must be non-empty")
    else:
        seen: set[str] = set()
        for idx, item in enumerate(icons):
            label = f"asset.icon_families[{idx}]"
            if not isinstance(item, dict):
                errors.append(f"{label}: must be object")
                continue
            iid = item.get("id")
            if not isinstance(iid, str) or not ID_RE.match(iid) or iid in seen:
                errors.append(f"{label}: invalid or duplicate id")
            else:
                seen.add(iid)
            if item.get("kind") not in ALLOWED_ICON_KINDS:
                errors.append(f"{label}.kind: invalid")
            if not isinstance(item.get("grid_px"), int) or not (12 <= item["grid_px"] <= 64):
                errors.append(f"{label}.grid_px: must be int in 12..64")
            for field in ("targets", "variants", "best_for", "avoid_for"):
                if not _str_list(item.get(field), min_items=1):
                    errors.append(f"{label}.{field}: must be non-empty unique string list")
            if not isinstance(item.get("official_url"), str) or not item["official_url"].startswith("https://"):
                errors.append(f"{label}.official_url: must start with https://")
    rules = doc.get("semantic_icon_rules")
    if not isinstance(rules, list) or not rules:
        errors.append("asset-catalog: semantic_icon_rules must be non-empty")
    else:
        for idx, rule in enumerate(rules):
            label = f"asset.semantic_icon_rules[{idx}]"
            if not isinstance(rule, dict):
                errors.append(f"{label}: must be object")
                continue
            for f in ("slot", "accessibility_note", "consistency_rule"):
                if not _non_empty_str(rule.get(f)):
                    errors.append(f"{label}.{f}: required")
            for f in ("preferred_metaphors", "banned_metaphors"):
                if not _str_list(rule.get(f), min_items=1):
                    errors.append(f"{label}.{f}: must be non-empty unique list")
    fonts = doc.get("font_stacks")
    if not isinstance(fonts, list) or not fonts:
        errors.append("asset-catalog: font_stacks must be non-empty")
    else:
        for idx, font in enumerate(fonts):
            label = f"asset.font_stacks[{idx}]"
            if not isinstance(font, dict):
                errors.append(f"{label}: must be object")
                continue
            if font.get("role") not in ALLOWED_FONT_ROLES:
                errors.append(f"{label}.role: invalid")
            for f in ("targets", "latin_stack", "cjk_fallback"):
                val = font.get(f)
                if not isinstance(val, list) or not val or not all(_non_empty_str(x) for x in val):
                    errors.append(f"{label}.{f}: must be non-empty string list")
            if not _non_empty_str(font.get("ci_packaging_note")):
                errors.append(f"{label}.ci_packaging_note: required")
    media = doc.get("illustration_and_media_sources")
    if not isinstance(media, list) or not media:
        errors.append("asset-catalog: illustration_and_media_sources must be non-empty")
    else:
        for idx, item in enumerate(media):
            label = f"asset.illustration_and_media_sources[{idx}]"
            if not isinstance(item, dict) or item.get("kind") not in ALLOWED_MEDIA_KINDS:
                errors.append(f"{label}: invalid kind")
            elif not _str_list(item.get("usage_rules"), min_items=1):
                errors.append(f"{label}.usage_rules: required")
    if not _str_list(doc.get("brand_surface_checklist"), min_items=1):
        errors.append("asset-catalog.brand_surface_checklist: required")
    return errors


def validate_effects_catalog(doc: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if doc.get("schema_version") != "uios.effects-catalog/v0.1":
        errors.append("effects-catalog: invalid schema_version")
    if not _non_empty_str(doc.get("catalog_id")):
        errors.append("effects-catalog: missing catalog_id")
    effects = doc.get("effects")
    if not isinstance(effects, list) or not effects:
        errors.append("effects-catalog: effects must be non-empty")
        return errors
    seen: set[str] = set()
    for idx, eff in enumerate(effects):
        label = f"effects.effects[{idx}]"
        if not isinstance(eff, dict):
            errors.append(f"{label}: must be object")
            continue
        eid = eff.get("id")
        if not isinstance(eid, str) or not ID_RE.match(eid) or eid in seen:
            errors.append(f"{label}: invalid or duplicate id")
        else:
            seen.add(eid)
        if eff.get("category") not in ALLOWED_EFFECT_CATEGORIES:
            errors.append(f"{label}.category: invalid")
        for f in ("name", "purpose", "reduced_motion_fallback", "high_contrast_fallback", "performance_budget"):
            if not _non_empty_str(eff.get(f)):
                errors.append(f"{label}.{f}: required")
        for f in ("targets", "compatible_style_packs", "avoid_when"):
            if not _str_list(eff.get(f), min_items=1):
                errors.append(f"{label}.{f}: must be non-empty unique list")
        recipes = eff.get("implementation_recipes")
        if not isinstance(recipes, dict) or not recipes or not all(_non_empty_str(v) for v in recipes.values()):
            errors.append(f"{label}.implementation_recipes: must be non-empty dict of strings")
        params = eff.get("parameters")
        if not isinstance(params, dict) or not params:
            errors.append(f"{label}.parameters: must be non-empty object")
    return errors


def validate_all_catalogs() -> dict[str, Any]:
    # Import style taxonomy validator lazily from design_delivery
    sys.path.insert(0, str(ROOT / "scripts"))
    import design_delivery  # type: ignore

    results: dict[str, list[str]] = {}
    style_doc = _load_json(STYLE_TAXONOMY_PATH)
    eco_doc = _load_json(ECOSYSTEM_CATALOG_PATH)
    asset_doc = _load_json(ASSET_CATALOG_PATH)
    eff_doc = _load_json(EFFECTS_CATALOG_PATH)

    results["style_taxonomy"] = design_delivery.validate_taxonomy(style_doc)
    results["ecosystem_catalog"] = validate_ecosystem_catalog(eco_doc)
    results["asset_catalog"] = validate_asset_catalog(asset_doc)
    results["effects_catalog"] = validate_effects_catalog(eff_doc)

    # Cross-catalog referential check: effect compatible_style_packs must exist in style taxonomy
    pack_ids = {p["id"] for p in style_doc.get("style_packs", []) if isinstance(p, dict) and "id" in p}
    for eff in eff_doc.get("effects", []):
        for sp in eff.get("compatible_style_packs", []):
            if sp not in pack_ids:
                results["effects_catalog"].append(
                    f"effects[{eff.get('id')}]: unknown compatible_style_pack '{sp}'"
                )

    total_errors = sum(len(v) for v in results.values())
    return {
        "valid": total_errors == 0,
        "error_count": total_errors,
        "counts": {
            "style_packs": len(style_doc.get("style_packs", [])),
            "experience_templates": len(style_doc.get("experience_templates", [])),
            "ecosystem_entries": len(eco_doc.get("entries", [])),
            "icon_families": len(asset_doc.get("icon_families", [])),
            "semantic_icon_rules": len(asset_doc.get("semantic_icon_rules", [])),
            "font_stacks": len(asset_doc.get("font_stacks", [])),
            "media_sources": len(asset_doc.get("illustration_and_media_sources", [])),
            "effect_recipes": len(eff_doc.get("effects", [])),
        },
        "errors": results,
    }


def _tokenize(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9\u4e00-\u9fff]+", text.lower()) if len(t) >= 2}


# Bilingual keyword aliases to boost Chinese & English UI/UX queries seamlessly
ALIAS_MAP: dict[str, list[str]] = {
    "未来": ["futuristic", "neural", "console", "obsidian", "ai", "tech"],
    "科技": ["futuristic", "neural", "console", "tech", "ai", "developer"],
    "毛玻璃": ["glass", "liquid", "translucency", "vibrancy", "mica", "acrylic"],
    "液态玻璃": ["liquid", "glass", "tahoe", "swiftui", "specular"],
    "圆角": ["rounded", "squircle", "dwm", "chrome", "corner"],
    "滚动条": ["scrollbar", "ghost", "rail", "scroll"],
    "滚轮": ["scrollbar", "ghost", "rail", "scroll"],
    "阴影": ["shadow", "elevation", "depth", "ambient", "halo"],
    "动效": ["motion", "spring", "animation", "physics", "transition"],
    "特效": ["effect", "shader", "glow", "spotlight", "mesh", "glass", "rive", "three"],
    "图标": ["icon", "lucide", "phosphor", "simple", "symbols", "monogram"],
    "字体": ["font", "cjk", "noto", "typography", "print"],
    "暗色": ["dark", "obsidian", "theme", "appearance", "system"],
    "主题": ["theme", "appearance", "system", "light", "dark", "contrast"],
    "浮层": ["hud", "floating", "overlay", "pill", "pointer", "compact"],
    "指针": ["pointer", "cursor", "beacon", "halo", "hud"],
    "剪贴板": ["clipboard", "shelf", "recall", "hotkey", "mixed"],
    "迁移": ["migration", "wizard", "harness", "neural", "backup", "rollback"],
    "模拟器": ["emulator", "player", "arcade", "game", "cover", "controller"],
    "游戏": ["game", "player", "arcade", "emulator", "cover"],
    "飞书": ["bot", "card", "feishu", "control", "plane", "chat"],
    "简历": ["resume", "print", "editorial", "pdf", "document"],
    "弹窗": ["popover", "dialog", "modal", "anchor", "prompt"],
}


def _expand_query_tokens(query: str) -> set[str]:
    base = _tokenize(query)
    expanded = set(base)
    low = query.lower()
    for zh, aliases in ALIAS_MAP.items():
        if zh in low:
            expanded.update(aliases)
    return expanded


def _score_blob(blob: str, tokens: set[str], target: str | None, item_targets: list[str] | None) -> float:
    score = 0.0
    low = blob.lower()
    for tok in tokens:
        if tok in low:
            score += 2.0 if len(tok) >= 4 else 1.2
    if target and item_targets:
        t = target.lower()
        tlist = [x.lower() for x in item_targets]
        if t in tlist:
            score += 3.0
        elif t in ("macos", "windows", "linux") and "desktop-webview" in tlist:
            score += 1.5
    return score


def search_catalogs(
    *,
    query: str = "",
    domain: str = "all",
    target: str | None = None,
    category: str | None = None,
    include_vault: bool = True,
    limit: int = 10,
) -> dict[str, Any]:
    tokens = _expand_query_tokens(query)
    out: dict[str, Any] = {"query": query, "domain": domain, "target": target, "results": {}}

    if domain in ("all", "styles"):
        tax = _load_json(STYLE_TAXONOMY_PATH)
        scored_packs = []
        for p in tax["style_packs"]:
            blob = json.dumps(p, ensure_ascii=False)
            s = _score_blob(blob, tokens, None, None) if tokens else 1.0
            if s > 0:
                scored_packs.append((s, p))
        scored_packs.sort(key=lambda x: (-x[0], x[1]["id"]))
        out["results"]["style_packs"] = [
            {
                "id": p["id"],
                "display_name": p["display_name"],
                "status": p["status"],
                "description": p["description"],
                "suitable_contexts": p["suitable_contexts"],
                "score": round(s, 2),
            }
            for s, p in scored_packs[:limit]
        ]

        scored_tpls = []
        for t in tax["experience_templates"]:
            blob = json.dumps(t, ensure_ascii=False)
            s = _score_blob(blob, tokens, None, None) if tokens else 1.0
            if s > 0:
                scored_tpls.append((s, t))
        scored_tpls.sort(key=lambda x: (-x[0], x[1]["id"]))
        out["results"]["experience_templates"] = [
            {
                "id": t["id"],
                "display_name": t["display_name"],
                "jobs": t["jobs"],
                "surfaces": t["surfaces"],
                "score": round(s, 2),
            }
            for s, t in scored_tpls[:limit]
        ]

    if domain in ("all", "ecosystem"):
        eco = _load_json(ECOSYSTEM_CATALOG_PATH)
        scored = []
        for e in eco["entries"]:
            if category and e["category"] != category:
                continue
            blob = json.dumps(e, ensure_ascii=False)
            s = _score_blob(blob, tokens, target, e.get("targets")) if (tokens or target) else 1.0
            if s > 0:
                scored.append((s, e))
        scored.sort(key=lambda x: (-x[0], x[1]["id"]))
        out["results"]["ecosystem"] = [
            {
                "id": e["id"],
                "name": e["name"],
                "category": e["category"],
                "targets": e["targets"],
                "ecosystems": e["ecosystems"],
                "license": e["license"],
                "paradigm": e["paradigm"],
                "mcp_or_cli": e["mcp_or_cli"],
                "official_url": e["official_url"],
                "score": round(s, 2),
            }
            for s, e in scored[:limit]
        ]

    if domain in ("all", "assets"):
        assets = _load_json(ASSET_CATALOG_PATH)
        scored_icons = []
        for ic in assets["icon_families"]:
            blob = json.dumps(ic, ensure_ascii=False)
            s = _score_blob(blob, tokens, target, ic.get("targets")) if (tokens or target) else 1.0
            if s > 0:
                scored_icons.append((s, ic))
        scored_icons.sort(key=lambda x: (-x[0], x[1]["id"]))
        out["results"]["icon_families"] = [
            {
                "id": ic["id"],
                "name": ic["name"],
                "kind": ic["kind"],
                "license": ic["license"],
                "targets": ic["targets"],
                "variants": ic["variants"],
                "official_url": ic["official_url"],
                "score": round(s, 2),
            }
            for s, ic in scored_icons[:limit]
        ]
        out["results"]["font_stacks"] = assets["font_stacks"][:limit]
        out["results"]["semantic_icon_rules"] = assets["semantic_icon_rules"]

    if domain in ("all", "effects"):
        effs = _load_json(EFFECTS_CATALOG_PATH)
        scored_effs = []
        for ef in effs["effects"]:
            if category and ef["category"] != category:
                continue
            blob = json.dumps(ef, ensure_ascii=False)
            s = _score_blob(blob, tokens, target, ef.get("targets")) if (tokens or target) else 1.0
            if s > 0:
                scored_effs.append((s, ef))
        scored_effs.sort(key=lambda x: (-x[0], x[1]["id"]))
        out["results"]["effects"] = [
            {
                "id": ef["id"],
                "name": ef["name"],
                "category": ef["category"],
                "purpose": ef["purpose"],
                "targets": ef["targets"],
                "compatible_style_packs": ef["compatible_style_packs"],
                "implementation_recipes": ef["implementation_recipes"],
                "reduced_motion_fallback": ef["reduced_motion_fallback"],
                "high_contrast_fallback": ef["high_contrast_fallback"],
                "score": round(s, 2),
            }
            for s, ef in scored_effs[:limit]
        ]

    if include_vault and domain in ("all", "vault"):
        vault_index = data_home() / "vault" / "index.json"
        if vault_index.is_file():
            try:
                vdoc = _load_json(vault_index)
                projs = vdoc.get("projects", [])
                scored_v = []
                for p in projs:
                    blob = json.dumps(p, ensure_ascii=False)
                    s = (_score_blob(blob, tokens, target, p.get("targets")) if (tokens or target) else 1.0)
                    # Weight vault results by recency!
                    s *= 0.5 + float(p.get("recency_weight", 0.5))
                    if s > 0:
                        scored_v.append((s, p))
                scored_v.sort(key=lambda x: (-x[0], -float(x[1].get("recency_weight", 0))))
                out["results"]["vault_projects"] = [p for _, p in scored_v[:limit]]
            except Exception:
                out["results"]["vault_projects"] = []
        else:
            out["results"]["vault_projects"] = []

    return out


def recommend_starter_kit(
    *,
    product_summary: str,
    targets: list[str],
    framework: str | None = None,
    mood: str = "",
    limit: int = 4,
) -> dict[str, Any]:
    combined = f"{product_summary} {mood} {framework or ''} {' '.join(targets)}".strip()
    tokens = _expand_query_tokens(combined)

    tax = _load_json(STYLE_TAXONOMY_PATH)
    eco = _load_json(ECOSYSTEM_CATALOG_PATH)
    assets = _load_json(ASSET_CATALOG_PATH)
    effs = _load_json(EFFECTS_CATALOG_PATH)

    # 1. Top StylePacks
    packs_scored = []
    for p in tax["style_packs"]:
        blob = json.dumps(p, ensure_ascii=False)
        s = _score_blob(blob, tokens, None, None)
        packs_scored.append((s, p))
    packs_scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    top_packs = [p for _, p in packs_scored[: max(2, min(limit, 3))]]
    top_pack_ids = {p["id"] for p in top_packs}

    # 2. Top ExperienceTemplates
    tpls_scored = []
    for t in tax["experience_templates"]:
        blob = json.dumps(t, ensure_ascii=False)
        s = _score_blob(blob, tokens, None, None)
        tpls_scored.append((s, t))
    tpls_scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    top_tpls = [t for _, t in tpls_scored[: max(2, min(limit, 3))]]

    # 3. Matching Ecosystem libraries / frameworks / MCPs
    eco_scored = []
    target_set = {t.lower() for t in targets}
    for e in eco["entries"]:
        blob = json.dumps(e, ensure_ascii=False)
        e_targets = {x.lower() for x in e.get("targets", [])}
        s = _score_blob(blob, tokens, None, None)
        matched_targets = len(target_set & e_targets)
        if matched_targets:
            s += 2.2 * matched_targets
        elif target_set & {"macos", "windows", "linux"} and "desktop-webview" in e_targets:
            s += 2.0
        if framework and framework.lower() in " ".join(e.get("ecosystems", []) + [e["id"], e["name"]]).lower():
            s += 4.5
        eco_scored.append((s, e))
    eco_scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    top_eco = [e for s, e in eco_scored if s > 0][: max(limit * 2, 8)]

    # 4. Matching Effects (always include baseline appearance + control parity + platform chrome!)
    eff_scored = []
    for ef in effs["effects"]:
        blob = json.dumps(ef, ensure_ascii=False)
        ef_targets = {x.lower() for x in ef.get("targets", [])}
        s = _score_blob(blob, tokens, None, None)
        s += 1.5 * len(target_set & ef_targets)
        if top_pack_ids.intersection(ef.get("compatible_style_packs", [])):
            s += 2.5
        if ef["id"] in ("three-mode-system-appearance-engine", "unified-control-chrome-parity"):
            s += 3.5
        if "windows" in target_set and ef["id"] == "windows-dwm-mica-rounded-chrome":
            s += 5.0
        if "macos" in target_set and ef["id"] == "apple-liquid-glass-surface":
            s += 2.5
        eff_scored.append((s, ef))
    eff_scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    top_effects = [ef for _, ef in eff_scored[: max(limit + 3, 7)]]

    # 5. Icons + Fonts
    icon_scored = []
    for ic in assets["icon_families"]:
        blob = json.dumps(ic, ensure_ascii=False)
        ic_targets = {x.lower() for x in ic.get("targets", [])}
        s = _score_blob(blob, tokens, None, None)
        s += 1.5 * len(target_set & ic_targets)
        icon_scored.append((s, ic))
    icon_scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    top_icons = [ic for _, ic in icon_scored[:5]]

    # Always recommend native-system-cjk + best role match
    font_recs = [f for f in assets["font_stacks"] if f["id"] == "native-system-cjk"]
    for f in assets["font_stacks"]:
        if f["id"] != "native-system-cjk" and _score_blob(json.dumps(f), tokens, None, None) > 0:
            font_recs.append(f)

    # 6. Mandatory Studio Quality Guardrails (distilled from cross-project post-mortems)
    guardrails = [
        "Inline Visual Preview: Render interactive HTML previews or screenshots before asking the user to pick a direction — never rely on unseen file paths in text/voice chat.",
        "100% Symmetric Visual Grammar: Paired source/target selectors and entity grids must share identical icon-card geometry; pair Simple Icons/Lucide with deterministic monogram fallbacks so zero items lack icons.",
        "3-Mode System Appearance + High Contrast: Default to System auto-follow OS appearance plus explicit Light/Dark switches and OS High Contrast token overrides; bind every icon to semantic foreground tokens.",
        "Control Micro-Craft: Style scrollbars (Ghost Rail auto-hide), dropdowns, checkboxes, radios, focus rings, and greyed-out disabled states (with inline unavailability reasons) uniformly across all screens.",
        "CJK & Cross-Platform Font Integrity: Declare explicit CJK fallback stacks and install CJK fonts in Linux/CI runners so scaled layout tests measure real glyphs rather than tofu fallback.",
        "Telemetry Feedback Loop: Log planning decisions, missing styles/effects/libraries (catalog_miss), workflow friction, and shipped UI tokens back to UIOS via telemetry_harvester.py or uios_log_usage MCP.",
    ]

    # 7. Include relevant recency-weighted backlog/vault warnings if available
    vault_warnings: list[dict[str, Any]] = []
    backlog_path = data_home() / "vault" / "backlog.json"
    if backlog_path.is_file():
        try:
            bdoc = _load_json(backlog_path)
            vault_warnings = bdoc.get("top_gaps", [])[:5]
        except Exception:
            vault_warnings = []

    return {
        "input": {
            "product_summary": product_summary,
            "targets": targets,
            "framework": framework,
            "mood": mood,
        },
        "recommended_style_packs": [
            {
                "id": p["id"],
                "display_name": p["display_name"],
                "status": p["status"],
                "description": p["description"],
                "suitable_contexts": p["suitable_contexts"],
                "visual_grammar": p["visual_grammar"],
                "motion_grammar": p["motion_grammar"],
            }
            for p in top_packs
        ],
        "recommended_experience_templates": [
            {
                "id": t["id"],
                "display_name": t["display_name"],
                "jobs": t["jobs"],
                "surfaces": t["surfaces"],
                "states": t["states"],
                "navigation_model": t["navigation_model"],
            }
            for t in top_tpls
        ],
        "recommended_ecosystem": [
            {
                "id": e["id"],
                "name": e["name"],
                "category": e["category"],
                "license": e["license"],
                "paradigm": e["paradigm"],
                "mcp_or_cli": e["mcp_or_cli"],
                "official_url": e["official_url"],
            }
            for e in top_eco
        ],
        "recommended_effects": [
            {
                "id": ef["id"],
                "name": ef["name"],
                "category": ef["category"],
                "purpose": ef["purpose"],
                "implementation_recipes": ef["implementation_recipes"],
                "reduced_motion_fallback": ef["reduced_motion_fallback"],
                "high_contrast_fallback": ef["high_contrast_fallback"],
            }
            for ef in top_effects
        ],
        "recommended_assets": {
            "icon_families": [
                {"id": ic["id"], "name": ic["name"], "kind": ic["kind"], "license": ic["license"], "official_url": ic["official_url"]}
                for ic in top_icons
            ],
            "font_stacks": font_recs[:3],
            "semantic_icon_rules": assets["semantic_icon_rules"],
            "brand_surface_checklist": assets["brand_surface_checklist"],
        },
        "studio_guardrails": guardrails,
        "historical_vault_gaps_notice": "Historical Local Vault — NOT current research",
        "historical_vault_top_gaps": vault_warnings,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="UI Quality OS unified catalog query and recommendation engine")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate-catalogs", help="Validate style, ecosystem, asset, and effects catalogs")
    p_val.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    p_search = sub.add_parser("search", help="Search across UIOS style, ecosystem, asset, effect, and vault catalogs")
    p_search.add_argument("--query", default="", help="Keywords (English or Chinese)")
    p_search.add_argument(
        "--domain",
        default="all",
        choices=["all", "styles", "ecosystem", "assets", "effects", "vault"],
        help="Catalog domain to search",
    )
    p_search.add_argument("--target", default=None, help="Target platform filter (web, macos, windows, linux, ios, android)")
    p_search.add_argument("--category", default=None, help="Optional category filter")
    p_search.add_argument("--no-vault", action="store_true", help="Exclude local harvested project vault")
    p_search.add_argument("--limit", type=int, default=8, help="Max results per section")
    p_search.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    p_rec = sub.add_parser("recommend", help="Generate a full Design + Tech + Asset + Effect starter kit")
    p_rec.add_argument("--product", required=True, help="Short description of product, task, and audience")
    p_rec.add_argument("--target", action="append", dest="targets", required=True, help="Target platform (repeatable)")
    p_rec.add_argument("--framework", default=None, help="Optional framework (react, tauri, swiftui, compose, qt, winui, flutter, etc.)")
    p_rec.add_argument("--mood", default="", help="Optional desired visual tone/mood (e.g. futuristic, liquid glass, player, editorial)")
    p_rec.add_argument("--limit", type=int, default=4, help="Max recommendations per category")
    p_rec.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "validate-catalogs":
        res = validate_all_catalogs()
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            status = "PASS" if res["valid"] else "FAIL"
            print(f"UIOS Catalog Validation: {status} ({res['error_count']} error(s))")
            print("Counts:", json.dumps(res["counts"]))
            for k, errs in res["errors"].items():
                for e in errs:
                    print(f"  - [{k}] {e}")
        return 0 if res["valid"] else 1

    if args.command == "search":
        res = search_catalogs(
            query=args.query,
            domain=args.domain,
            target=args.target,
            category=args.category,
            include_vault=not args.no_vault,
            limit=args.limit,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"UIOS Catalog Search: query={args.query!r} domain={args.domain} target={args.target}")
            for section, items in res["results"].items():
                print(f"\n[{section}] ({len(items)})")
                for it in items:
                    title = it.get("display_name") or it.get("name") or it.get("project_id") or it.get("slot") or it.get("id")
                    print(f"  - {it.get('id', '')} {title}")
        return 0

    if args.command == "recommend":
        res = recommend_starter_kit(
            product_summary=args.product,
            targets=args.targets,
            framework=args.framework,
            mood=args.mood,
            limit=args.limit,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"UIOS Starter Kit for: {args.product} ({', '.join(args.targets)})")
            print("\nStylePacks:")
            for p in res["recommended_style_packs"]:
                print(f"  - {p['id']} ({p['display_name']}): {p['description']}")
            print("\nExperienceTemplates:")
            for t in res["recommended_experience_templates"]:
                print(f"  - {t['id']} ({t['display_name']}): {', '.join(t['jobs'])}")
            print("\nOpen-Source Ecosystem:")
            for e in res["recommended_ecosystem"]:
                print(f"  - {e['name']} [{e['category']}] ({e['license']}): {e['official_url']}")
            print("\nEffects & Micro-Craft:")
            for ef in res["recommended_effects"]:
                print(f"  - {ef['id']} ({ef['name']}): {ef['purpose']}")
            print("\nIcons & Fonts:")
            for ic in res["recommended_assets"]["icon_families"]:
                print(f"  - {ic['name']} ({ic['kind']}, {ic['license']})")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
