#!/usr/bin/env python3
"""Create, capture, fetch, and validate task-time UI pattern research."""

from __future__ import annotations

import argparse
import hmac
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SCHEMA = PLUGIN_ROOT / "schemas" / "research.schema.json"
HASH = re.compile(r"^[a-f0-9]{64}$")
KINDS = {
    "motion", "style", "layout", "interaction-pattern", "onboarding",
    "iconography", "component", "visual-asset",
}
PLUGIN_PROTECTED = [
    ".codex-plugin/plugin.json",
    "references/evidence-contract.md",
    "references/design-delivery.md",
    "references/experience-loop.md",
    "references/kernel.md",
    "references/motion-intelligence.md",
    "references/pattern-intelligence.md",
    "references/profiles.md",
    "references/role-prompts.md",
    "references/source-registry.md",
    "references/workflow.md",
    "references/standards-sources.md",
    "references/style-intelligence.md",
    "assets/style-taxonomy.json",
    "schemas/style-taxonomy.schema.json",
    "schemas/design-context.schema.json",
    "schemas/style-catalog.schema.json",
    "schemas/style-fit.schema.json",
    "schemas/design-package.schema.json",
    "schemas/preference-profile.schema.json",
    "schemas/project.schema.json",
    "schemas/flows.schema.json",
    "schemas/tokens.schema.json",
    "schemas/evidence.schema.json",
    "schemas/experience-event.schema.json",
    "schemas/research.schema.json",
    "scripts/design_delivery.py",
    "scripts/experience.py",
    "scripts/pattern_intelligence.py",
    "scripts/ui_os.py",
    "tests/test_pattern_intelligence.py",
    "tests/test_experience.py",
    "tests/test_ui_os.py",
    "tests/test_design_delivery.py",
    "skills/uios-design-review/SKILL.md",
]
PRODUCT_PROTECTED = [
    ".ui-os/project.json",
    ".ui-os/flows.json",
    ".ui-os/tokens.json",
    ".ui-os/evidence/manifest.json",
    ".ui-os/design/active.json",
]
PLATFORM_AUTHORITIES = {
    "web": {"w3.org", "developer.mozilla.org", "developer.chrome.com", "webkit.org"},
    "ios": {"developer.apple.com"},
    "ipados": {"developer.apple.com"},
    "macos": {"developer.apple.com"},
    "android": {"developer.android.com", "m3.material.io", "design.google"},
    "windows": {"learn.microsoft.com", "fluent2.microsoft.design"},
    "linux-gnome": {"developer.gnome.org"},
    "linux-kde": {"develop.kde.org"},
    "linux-generic": {"freedesktop.org", "w3.org"},
    "qt": {"doc.qt.io"},
}
ACCESSIBILITY_AUTHORITIES = {
    "w3.org", "developer.mozilla.org", "developer.apple.com", "developer.android.com",
    "learn.microsoft.com", "developer.gnome.org", "develop.kde.org", "doc.qt.io",
}


class ResearchError(Exception):
    pass


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ResearchError(f"missing file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ResearchError(f"invalid JSON in {path}: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def attestation_key() -> bytes:
    data_home = Path(os.environ.get("UIOS_DATA_HOME", Path.home() / ".codex" / "ui-quality-os")).expanduser()
    key_path = data_home / "attestation" / "local-research-v1.key"
    key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if key_path.exists():
        if key_path.is_symlink() or not key_path.is_file():
            raise ResearchError(f"unsafe local attestation key: {key_path}")
        key = key_path.read_bytes()
    else:
        key = os.urandom(32)
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(key)
    if len(key) < 32:
        raise ResearchError("local research attestation key is invalid")
    return key


def attestation_payload(receipt: dict[str, Any]) -> bytes:
    return json.dumps({key: receipt[key] for key in receipt if key != "attestation"}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sign_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    receipt["attestation"] = {
        "key_id": "uios-local-research-v1",
        "algorithm": "hmac-sha256",
        "signature": hmac.new(attestation_key(), attestation_payload(receipt), hashlib.sha256).hexdigest(),
    }
    return receipt


def verify_attestation(receipt: dict[str, Any]) -> bool:
    attestation = receipt.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {"key_id", "algorithm", "signature"}:
        return False
    if attestation.get("key_id") != "uios-local-research-v1" or attestation.get("algorithm") != "hmac-sha256":
        return False
    signature = attestation.get("signature")
    if not isinstance(signature, str):
        return False
    expected = hmac.new(attestation_key(), attestation_payload(receipt), hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "research"


def git_output(repo: Path, *args: str) -> bytes | None:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, check=True
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def git_revision(repo: Path) -> str | None:
    output = git_output(repo, "rev-parse", "HEAD")
    return output.decode().strip() if output else None


def git_status_fingerprint(repo: Path) -> str | None:
    changed = git_output(repo, "diff", "--name-status", "HEAD")
    untracked = git_output(repo, "ls-files", "--others", "--exclude-standard")
    if changed is None or untracked is None:
        return None
    lines = []
    for raw in (changed + b"\n" + untracked).decode("utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        path = raw.split("\t")[-1].strip()
        if path == ".ui-os/research" or path.startswith(".ui-os/research/"):
            continue
        lines.append(raw)
    return sha256_bytes(("\n".join(sorted(lines)) + "\n").encode())


def validate_task_context(context: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(context, dict):
        return ["TASK_INVALID: task context must be an object"]
    if context.get("schema_version") != "uios.research-task/v0.2":
        errors.append("TASK_INVALID: schema_version must be uios.research-task/v0.2")
    for field in ("task_id", "summary", "product", "research_kinds", "targets", "states"):
        if not context.get(field):
            errors.append(f"TASK_INVALID: missing non-empty {field}")
    product = context.get("product", {})
    if not isinstance(product, dict) or not product.get("id") or not product.get("critical_job"):
        errors.append("TASK_INVALID: product requires id and critical_job")
    kinds = context.get("research_kinds", [])
    unknown = sorted(set(kinds if isinstance(kinds, list) else []) - KINDS)
    if unknown:
        errors.append(f"TASK_INVALID: unsupported research kinds: {', '.join(unknown)}")
    seen: set[str] = set()
    for target in context.get("targets", []) if isinstance(context.get("targets"), list) else []:
        if not isinstance(target, dict):
            errors.append("TASK_INVALID: each target must be an object")
            continue
        missing = [key for key in ("id", "platform", "framework", "form_factor", "input_modes") if not target.get(key)]
        if missing:
            errors.append(f"TASK_INVALID: target missing {', '.join(missing)}")
        target_id = target.get("id")
        if target_id in seen:
            errors.append(f"TASK_INVALID: duplicate target id {target_id}")
        seen.add(target_id)
    if context.get("freshness_claim") not in {"current", "historical", "none"}:
        errors.append("TASK_INVALID: freshness_claim must be current, historical, or none")
    depth = context.get("context_depth")
    if depth is not None:
        if not isinstance(depth, dict):
            errors.append("TASK_INVALID: context_depth must be an object")
        else:
            for field in ("facts", "hypotheses", "audience_segments", "unknowns"):
                if not isinstance(depth.get(field), list):
                    errors.append(f"TASK_INVALID: context_depth.{field} must be an array")
            for segment in depth.get("audience_segments", []) if isinstance(depth.get("audience_segments"), list) else []:
                if not isinstance(segment, dict) or not segment.get("id") or segment.get("priority") not in {"primary", "secondary", "non-primary"}:
                    errors.append("TASK_INVALID: each audience segment needs id and primary|secondary|non-primary priority")
                if not isinstance(segment.get("unknowns"), list) or not isinstance(segment.get("evidence_refs"), list):
                    errors.append("TASK_INVALID: audience segments must preserve evidence_refs and unknowns arrays")
    return errors


def protected_snapshot(repo: Path) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    plugin_paths = set(PLUGIN_PROTECTED)
    for folder in ("skills", "references", "schemas", "scripts", "assets"):
        root = PLUGIN_ROOT / folder
        if root.is_dir():
            plugin_paths.update(
                str(path.relative_to(PLUGIN_ROOT)) for path in root.rglob("*")
                if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
            )
    for rel in sorted(plugin_paths):
        path = PLUGIN_ROOT / rel
        if path.is_file():
            result.append({"scope": "plugin", "path": rel, "sha256": sha256_file(path)})
    product_paths = list(PRODUCT_PROTECTED)
    baseline_root = repo / ".ui-os" / "baselines"
    if baseline_root.is_dir():
        product_paths.extend(str(path.relative_to(repo)) for path in baseline_root.rglob("*") if path.is_file())
    for rel in sorted(set(product_paths)):
        path = repo / rel
        if path.is_file():
            result.append({"scope": "product", "path": rel, "sha256": sha256_file(path)})
    return result


def canonical_json_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(payload.encode())


def find_repo(manifest: Path) -> Path:
    for parent in manifest.resolve().parents:
        if parent.name == ".ui-os":
            return parent.parent
    raise ResearchError("manifest must live below <repo>/.ui-os/")


def schema_errors(manifest: Any) -> list[str]:
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return fallback_schema_errors(manifest)
    schema = read_json(SCHEMA)
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    errors = []
    for error in sorted(validator.iter_errors(manifest), key=lambda item: list(item.path)):
        location = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"SCHEMA_INVALID: {location}: {error.message}")
    return errors


def fallback_schema_errors(manifest: Any) -> list[str]:
    """Keep the CLI dependency-free while the bundled JSON Schema remains canonical."""
    if not isinstance(manifest, dict):
        return ["SCHEMA_INVALID: <root> must be an object"]
    errors: list[str] = []
    required = {
        "schema_version", "run_id", "task", "research_mode", "research_kinds",
        "started_at", "completed_at", "network_mode", "freshness_claim", "targets",
        "states", "accessibility_requirements", "queries", "sources", "candidates",
        "rejections", "contradictions", "protected_files", "brief", "verdict",
    }
    for key in sorted(required - set(manifest)):
        errors.append(f"SCHEMA_INVALID: missing required property {key}")
    if manifest.get("schema_version") != "uios.research/v0.2":
        errors.append("SCHEMA_INVALID: schema_version must be uios.research/v0.2")
    if manifest.get("research_mode") not in {"micro", "standard", "deep"}:
        errors.append("SCHEMA_INVALID: invalid research_mode")
    if manifest.get("network_mode") not in {"live", "offline"}:
        errors.append("SCHEMA_INVALID: invalid network_mode")
    if manifest.get("freshness_claim") not in {"current", "historical", "none"}:
        errors.append("SCHEMA_INVALID: invalid freshness_claim")
    if manifest.get("verdict") not in {"draft", "grounded_proposal", "insufficient", "offline"}:
        errors.append("SCHEMA_INVALID: invalid verdict")
    kinds = manifest.get("research_kinds")
    if not isinstance(kinds, list) or not kinds or len(kinds) != len(set(kinds)) or not set(kinds) <= KINDS:
        errors.append("SCHEMA_INVALID: research_kinds must be a non-empty unique list of supported kinds")
    if not isinstance(manifest.get("started_at"), str) or parse_time(manifest.get("started_at")) is None:
        errors.append("SCHEMA_INVALID: started_at must be a date-time")
    if manifest.get("completed_at") is not None and (
        not isinstance(manifest.get("completed_at"), str) or parse_time(manifest.get("completed_at")) is None
    ):
        errors.append("SCHEMA_INVALID: completed_at must be null or a date-time")
    task = manifest.get("task")
    if not isinstance(task, dict):
        errors.append("SCHEMA_INVALID: task must be an object")
    else:
        for key in ("id", "context_path", "context_sha256", "product_id", "product_revision", "git_status_sha256", "protected_snapshot_sha256"):
            if key not in task:
                errors.append(f"SCHEMA_INVALID: task missing {key}")
        if task.get("context_sha256") and not HASH.fullmatch(task["context_sha256"]):
            errors.append("SCHEMA_INVALID: task.context_sha256 is not sha256")
        if task.get("protected_snapshot_sha256") and not HASH.fullmatch(task["protected_snapshot_sha256"]):
            errors.append("SCHEMA_INVALID: task.protected_snapshot_sha256 is not sha256")
    list_fields = (
        "research_kinds", "targets", "states", "accessibility_requirements", "queries",
        "sources", "candidates", "rejections", "contradictions", "protected_files",
    )
    for key in list_fields:
        if key in manifest and not isinstance(manifest[key], list):
            errors.append(f"SCHEMA_INVALID: {key} must be an array")
    if not isinstance(manifest.get("targets"), list) or not manifest.get("targets"):
        errors.append("SCHEMA_INVALID: targets must be non-empty")
    for key in ("states", "accessibility_requirements"):
        value = manifest.get(key)
        if isinstance(value, list) and (any(not isinstance(item, str) for item in value) or len(value) != len(set(value))):
            errors.append(f"SCHEMA_INVALID: {key} must contain unique strings")
    limitations = manifest.get("limitations", [])
    if not isinstance(limitations, list) or any(not isinstance(item, str) for item in limitations):
        errors.append("SCHEMA_INVALID: limitations must contain strings")
    target_required = {"id", "platform", "framework", "form_factor", "input_modes"}
    for index, target in enumerate(manifest.get("targets", [])):
        if not isinstance(target, dict) or not target_required <= set(target):
            errors.append(f"SCHEMA_INVALID: targets.{index} is incomplete")
            continue
        if target.get("platform") not in PLATFORM_AUTHORITIES:
            errors.append(f"SCHEMA_INVALID: targets.{index}.platform is invalid")
        if any(not isinstance(target.get(key), str) or not target[key] for key in ("id", "framework", "form_factor")):
            errors.append(f"SCHEMA_INVALID: targets.{index} string fields must be non-empty")
        inputs = target.get("input_modes")
        if not isinstance(inputs, list) or not inputs or any(not isinstance(item, str) for item in inputs) or len(inputs) != len(set(inputs)):
            errors.append(f"SCHEMA_INVALID: targets.{index}.input_modes must be non-empty unique strings")
    query_required = {"id", "text", "research_kind", "target_ids", "executed_at"}
    for index, query in enumerate(manifest.get("queries", [])):
        if not isinstance(query, dict) or not query_required <= set(query):
            errors.append(f"SCHEMA_INVALID: queries.{index} is incomplete")
            continue
        if query.get("research_kind") not in KINDS:
            errors.append(f"SCHEMA_INVALID: queries.{index}.research_kind is invalid")
        if not isinstance(query.get("target_ids"), list) or not query.get("target_ids"):
            errors.append(f"SCHEMA_INVALID: queries.{index}.target_ids must be non-empty")
        elif any(not isinstance(item, str) for item in query["target_ids"]) or len(query["target_ids"]) != len(set(query["target_ids"])):
            errors.append(f"SCHEMA_INVALID: queries.{index}.target_ids must be unique strings")
        if any(not isinstance(query.get(key), str) or not query[key] for key in ("id", "text")):
            errors.append(f"SCHEMA_INVALID: queries.{index} text fields must be non-empty")
        if not isinstance(query.get("executed_at"), str) or parse_time(query.get("executed_at")) is None:
            errors.append(f"SCHEMA_INVALID: queries.{index}.executed_at must be a date-time")
    source_required = {
        "id", "query_id", "title", "canonical_url", "publisher_id", "tier",
        "classification", "retrieval_mode", "retrieved_at", "opened_full_page",
        "content_sha256", "artifact_path", "artifact_sha256", "artifact_bytes", "retriever",
        "live_receipt", "source_revision_date", "license_status",
        "affected_targets", "claims",
    }
    for index, source in enumerate(manifest.get("sources", [])):
        if not isinstance(source, dict) or not source_required <= set(source):
            errors.append(f"SCHEMA_INVALID: sources.{index} is incomplete")
            continue
        if not isinstance(source.get("content_sha256"), str) or not HASH.fullmatch(source["content_sha256"]):
            errors.append(f"SCHEMA_INVALID: sources.{index}.content_sha256 is not sha256")
        if not isinstance(source.get("artifact_sha256"), str) or not HASH.fullmatch(source["artifact_sha256"]):
            errors.append(f"SCHEMA_INVALID: sources.{index}.artifact_sha256 is not sha256")
        if not isinstance(source.get("artifact_path"), str) or not source["artifact_path"].startswith("objects/"):
            errors.append(f"SCHEMA_INVALID: sources.{index}.artifact_path is invalid")
        if type(source.get("artifact_bytes")) is not int or source["artifact_bytes"] < 1:
            errors.append(f"SCHEMA_INVALID: sources.{index}.artifact_bytes must be a positive integer")
        if type(source.get("opened_full_page")) is not bool:
            errors.append(f"SCHEMA_INVALID: sources.{index}.opened_full_page must be boolean")
        if source.get("tier") not in {"primary-authority", "accessibility-authority", "shipped-product", "implementation", "craft", "community-inspiration"}:
            errors.append(f"SCHEMA_INVALID: sources.{index}.tier is invalid")
        if source.get("classification") not in {"normative", "platform-convention", "recommendation", "experiment", "inspiration"}:
            errors.append(f"SCHEMA_INVALID: sources.{index}.classification is invalid")
        if source.get("retrieval_mode") not in {"live", "tool-export", "cache-only", "search-snippet", "offline"}:
            errors.append(f"SCHEMA_INVALID: sources.{index}.retrieval_mode is invalid")
        if source.get("license_status") not in {"linked-reference-only", "permitted-with-attribution", "unknown-no-copy", "first-party"}:
            errors.append(f"SCHEMA_INVALID: sources.{index}.license_status is invalid")
        receipt = source.get("live_receipt")
        if receipt is not None:
            valid_receipt = (
                isinstance(receipt, dict)
                and type(receipt.get("status")) is int
                and receipt.get("status") == 200
                and isinstance(receipt.get("checked_at"), str)
                and parse_time(receipt.get("checked_at")) is not None
            )
            if not valid_receipt:
                errors.append(f"SCHEMA_INVALID: sources.{index}.live_receipt is invalid")
        retriever = source.get("retriever")
        if not isinstance(retriever, dict) or retriever.get("mode") not in {"bundled-http", "tool-export", "cache-import"} or not isinstance(retriever.get("tool"), str) or not retriever.get("tool"):
            errors.append(f"SCHEMA_INVALID: sources.{index}.retriever is invalid")
        elif retriever.get("final_url") is not None:
            final_url = retriever.get("final_url")
            parsed_final = urlparse(final_url) if isinstance(final_url, str) else None
            if not parsed_final or parsed_final.scheme not in {"http", "https"} or not parsed_final.hostname:
                errors.append(f"SCHEMA_INVALID: sources.{index}.retriever.final_url is invalid")
        for key in ("id", "query_id", "title", "publisher_id"):
            if not isinstance(source.get(key), str) or not source[key].strip():
                errors.append(f"SCHEMA_INVALID: sources.{index}.{key} must be non-empty")
        canonical = source.get("canonical_url")
        parsed = urlparse(canonical) if isinstance(canonical, str) else None
        if not parsed or parsed.scheme not in {"http", "https"} or not parsed.hostname:
            errors.append(f"SCHEMA_INVALID: sources.{index}.canonical_url must be HTTP(S)")
        if not isinstance(source.get("retrieved_at"), str) or parse_time(source.get("retrieved_at")) is None:
            errors.append(f"SCHEMA_INVALID: sources.{index}.retrieved_at must be a date-time")
        revision = source.get("source_revision_date")
        if revision is not None and (not isinstance(revision, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", revision)):
            errors.append(f"SCHEMA_INVALID: sources.{index}.source_revision_date must be a date")
        for key in ("affected_targets", "claims"):
            value = source.get(key)
            if not isinstance(value, list) or not value or any(not isinstance(item, str) or not item for item in value) or len(value) != len(set(value)):
                errors.append(f"SCHEMA_INVALID: sources.{index}.{key} must be non-empty unique strings")
    candidate_required = {
        "id", "title", "user_problem", "reusable_principle", "source_ids", "decision",
        "source_expression", "product_expression", "target_adaptations", "accessibility",
        "motion", "contraindications", "copied_assets", "confidence",
    }
    a11y_required = {
        "reduced_motion", "non_motion_equivalence", "contrast", "non_color",
        "text_scaling", "focus_input", "assistive_tech",
    }
    for index, candidate in enumerate(manifest.get("candidates", [])):
        if not isinstance(candidate, dict) or not candidate_required <= set(candidate):
            errors.append(f"SCHEMA_INVALID: candidates.{index} is incomplete")
            continue
        if candidate.get("decision") != "adapt":
            errors.append(f"SCHEMA_INVALID: candidates.{index}.decision must be adapt")
        for key in ("id", "title", "user_problem", "reusable_principle", "source_expression", "product_expression"):
            if not isinstance(candidate.get(key), str) or not candidate[key].strip():
                errors.append(f"SCHEMA_INVALID: candidates.{index}.{key} must be non-empty")
        source_ids = candidate.get("source_ids")
        if not isinstance(source_ids, list) or len(source_ids) < 2 or len(source_ids) != len(set(source_ids)) or any(not isinstance(item, str) for item in source_ids):
            errors.append(f"SCHEMA_INVALID: candidates.{index}.source_ids needs two unique strings")
        adaptations = candidate.get("target_adaptations")
        adaptation_fields = {"target_id", "native_components", "navigation", "density", "icons", "motion", "input_behavior"}
        if not isinstance(adaptations, list) or not adaptations:
            errors.append(f"SCHEMA_INVALID: candidates.{index}.target_adaptations must be non-empty")
        else:
            for adaptation_index, adaptation in enumerate(adaptations):
                if not isinstance(adaptation, dict) or not adaptation_fields <= set(adaptation):
                    errors.append(f"SCHEMA_INVALID: candidates.{index}.target_adaptations.{adaptation_index} is incomplete")
                elif any(not isinstance(adaptation.get(key), str) or not adaptation[key].strip() for key in adaptation_fields):
                    errors.append(f"SCHEMA_INVALID: candidates.{index}.target_adaptations.{adaptation_index} values must be non-empty strings")
        a11y = candidate.get("accessibility")
        if not isinstance(a11y, dict) or not a11y_required <= set(a11y):
            errors.append(f"SCHEMA_INVALID: candidates.{index}.accessibility is incomplete")
        elif any(not isinstance(a11y.get(key), str) or not a11y[key].strip() for key in a11y_required):
            errors.append(f"SCHEMA_INVALID: candidates.{index}.accessibility values must be non-empty strings")
        if not isinstance(candidate.get("copied_assets"), list) or candidate.get("copied_assets"):
            errors.append(f"SCHEMA_INVALID: candidates.{index}.copied_assets must be empty")
        confidence = candidate.get("confidence")
        if type(confidence) not in {int, float} or isinstance(confidence, bool) or not 0 <= confidence <= 1:
            errors.append(f"SCHEMA_INVALID: candidates.{index}.confidence must be between 0 and 1")
        motion = candidate.get("motion")
        motion_fields = {"purpose", "frequency", "trigger", "timing_intent", "interruptible", "looping", "stop_condition", "reduced_motion_variant", "performance_risk"}
        if motion is not None:
            if not isinstance(motion, dict) or not motion_fields <= set(motion):
                errors.append(f"SCHEMA_INVALID: candidates.{index}.motion is incomplete")
            else:
                if motion.get("purpose") not in {"feedback", "state", "spatial-continuity", "focus", "direct-manipulation", "progress", "delight"}:
                    errors.append(f"SCHEMA_INVALID: candidates.{index}.motion.purpose is invalid")
                if motion.get("frequency") not in {"frequent", "occasional", "rare"} or motion.get("looping") not in {"none", "bounded", "continuous"}:
                    errors.append(f"SCHEMA_INVALID: candidates.{index}.motion frequency/looping is invalid")
                if type(motion.get("interruptible")) is not bool:
                    errors.append(f"SCHEMA_INVALID: candidates.{index}.motion.interruptible must be boolean")
                for key in ("trigger", "timing_intent", "reduced_motion_variant", "performance_risk"):
                    if not isinstance(motion.get(key), str) or not motion[key].strip():
                        errors.append(f"SCHEMA_INVALID: candidates.{index}.motion.{key} must be non-empty")
                if not isinstance(motion.get("stop_condition"), str):
                    errors.append(f"SCHEMA_INVALID: candidates.{index}.motion.stop_condition must be a string")
        contraindications = candidate.get("contraindications")
        if not isinstance(contraindications, list) or any(not isinstance(item, str) for item in contraindications):
            errors.append(f"SCHEMA_INVALID: candidates.{index}.contraindications must contain strings")
    if isinstance(manifest.get("candidates"), list) and len(manifest["candidates"]) > 5:
        errors.append("SCHEMA_INVALID: candidates may contain at most five items")
    for index, item in enumerate(manifest.get("protected_files", [])):
        if not isinstance(item, dict) or not {"scope", "path", "sha256"} <= set(item):
            errors.append(f"SCHEMA_INVALID: protected_files.{index} is incomplete")
        else:
            if item.get("scope") not in {"plugin", "product"}:
                errors.append(f"SCHEMA_INVALID: protected_files.{index}.scope is invalid")
            if not isinstance(item.get("path"), str) or not item["path"]:
                errors.append(f"SCHEMA_INVALID: protected_files.{index}.path is invalid")
            if not isinstance(item.get("sha256"), str) or not HASH.fullmatch(item["sha256"]):
                errors.append(f"SCHEMA_INVALID: protected_files.{index}.sha256 is not sha256")
    rejection_required = {"id", "idea", "reason", "source_ids"}
    for index, rejection in enumerate(manifest.get("rejections", [])):
        if not isinstance(rejection, dict) or not rejection_required <= set(rejection):
            errors.append(f"SCHEMA_INVALID: rejections.{index} is incomplete")
            continue
        if any(not isinstance(rejection.get(key), str) or not rejection[key].strip() for key in ("id", "idea", "reason")):
            errors.append(f"SCHEMA_INVALID: rejections.{index} text fields must be non-empty")
        ids = rejection.get("source_ids")
        if not isinstance(ids, list) or len(ids) != len(set(ids)) or any(not isinstance(item, str) for item in ids):
            errors.append(f"SCHEMA_INVALID: rejections.{index}.source_ids must be unique strings")
    contradiction_required = {"source_ids", "conflict", "resolution"}
    for index, conflict in enumerate(manifest.get("contradictions", [])):
        if not isinstance(conflict, dict) or not contradiction_required <= set(conflict):
            errors.append(f"SCHEMA_INVALID: contradictions.{index} is incomplete")
            continue
        if any(not isinstance(conflict.get(key), str) or not conflict[key].strip() for key in ("conflict", "resolution")):
            errors.append(f"SCHEMA_INVALID: contradictions.{index} text fields must be non-empty")
        ids = conflict.get("source_ids")
        if not isinstance(ids, list) or len(ids) < 2 or len(ids) != len(set(ids)) or any(not isinstance(item, str) for item in ids):
            errors.append(f"SCHEMA_INVALID: contradictions.{index}.source_ids needs two unique strings")
    brief = manifest.get("brief")
    if not isinstance(brief, dict) or not {"path", "sha256", "bytes"} <= set(brief):
        errors.append("SCHEMA_INVALID: brief is incomplete")
    elif (
        brief.get("path") != "pattern-intelligence-brief.md"
        or type(brief.get("bytes")) is not int
        or brief["bytes"] < 0
        or (brief.get("sha256") is not None and (not isinstance(brief["sha256"], str) or not HASH.fullmatch(brief["sha256"])))
    ):
        errors.append("SCHEMA_INVALID: brief fields are invalid")
    return errors


def word_tokens(value: str) -> list[str]:
    return re.findall(r"[a-z0-9\u4e00-\u9fff]+", value.lower())


def suspicious_copy(source: str, product: str) -> bool:
    left, right = word_tokens(source), word_tokens(product)
    if left == right:
        return True
    if min(len(left), len(right)) >= 5:
        if difflib.SequenceMatcher(a=left, b=right, autojunk=False).ratio() >= 0.86:
            return True
    if min(len(left), len(right)) < 8:
        return False
    n = 6
    left_ngrams = {tuple(left[i:i + n]) for i in range(len(left) - n + 1)}
    right_ngrams = {tuple(right[i:i + n]) for i in range(len(right) - n + 1)}
    return bool(left_ngrams & right_ngrams)


def host_matches(host: str, allowed: set[str]) -> bool:
    return any(host == domain or host.endswith("." + domain) for domain in allowed)


def publisher_owner(host: str) -> str:
    groups = {
        "apple": {"apple.com"},
        "google": {"google.com", "google.dev", "android.com", "material.io", "design.google", "chromium.org", "chrome.com"},
        "microsoft": {"microsoft.com", "microsoft.design"},
        "mozilla": {"mozilla.org"},
        "w3c": {"w3.org"},
        "figma": {"figma.com"},
        "mobbin": {"mobbin.com"},
        "pageflows": {"pageflows.com"},
        "storybook": {"storybook.js.org"},
    }
    for owner, domains in groups.items():
        if host_matches(host, domains):
            return owner
    parts = [part for part in host.split(".") if part]
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def semantic_errors(manifest: dict[str, Any], repo: Path, manifest_path: Path) -> list[str]:
    errors: list[str] = []
    run_dir = manifest_path.parent
    task_path = run_dir / manifest.get("task", {}).get("context_path", "")
    context: dict[str, Any] | None = None
    if not task_path.is_file() or task_path.parent.resolve() != run_dir.resolve():
        errors.append("TASK_STALE: task context is missing or escapes the run directory")
    elif sha256_file(task_path) != manifest["task"]["context_sha256"]:
        errors.append("TASK_STALE: task context hash does not match")
    else:
        loaded = read_json(task_path)
        if isinstance(loaded, dict):
            context = loaded
        else:
            errors.append("TASK_STALE: task context is not an object")
    if context is not None:
        bindings = {
            "task id": (manifest["task"].get("id"), context.get("task_id")),
            "product id": (manifest["task"].get("product_id"), context.get("product", {}).get("id")),
            "research kinds": (manifest.get("research_kinds"), context.get("research_kinds")),
            "targets": (manifest.get("targets"), context.get("targets")),
            "states": (manifest.get("states"), context.get("states")),
            "accessibility requirements": (manifest.get("accessibility_requirements"), context.get("accessibility_requirements")),
            "freshness claim": (manifest.get("freshness_claim"), context.get("freshness_claim")),
        }
        for label, (actual, expected) in bindings.items():
            if canonical_json_sha256(actual) != canonical_json_sha256(expected):
                errors.append(f"TASK_STALE: manifest {label} differs from task context")
    if git_revision(repo) != manifest["task"].get("product_revision"):
        errors.append("TASK_STALE: product revision changed after research started")
    if git_status_fingerprint(repo) != manifest["task"].get("git_status_sha256"):
        errors.append("TASK_STALE: product working state changed after research started")

    protected = manifest.get("protected_files", [])
    if canonical_json_sha256(protected) != manifest["task"].get("protected_snapshot_sha256"):
        errors.append("PROTECTED_MUTATION: protected snapshot list was edited")
    current_paths = {f"{item['scope']}:{item['path']}" for item in protected_snapshot(repo)}
    recorded_paths = {f"{item.get('scope')}:{item.get('path')}" for item in protected}
    if recorded_paths != current_paths:
        errors.append("PROTECTED_MUTATION: protected snapshot path set is incomplete")
    for item in protected:
        rel = item.get("path", "")
        pure = PurePosixPath(rel)
        if pure.is_absolute() or ".." in pure.parts:
            errors.append(f"PROTECTED_MUTATION: unsafe protected path {rel!r}")
            continue
        root = PLUGIN_ROOT if item.get("scope") == "plugin" else repo
        path = root / rel
        if not path.is_file() or sha256_file(path) != item.get("sha256"):
            errors.append(f"PROTECTED_MUTATION: protected file changed or vanished: {item.get('scope')}:{rel}")

    query_ids = [item.get("id") for item in manifest.get("queries", [])]
    source_ids = [item.get("id") for item in manifest.get("sources", [])]
    if len(query_ids) != len(set(query_ids)):
        errors.append("SOURCE_INVALID: duplicate query ids")
    if len(source_ids) != len(set(source_ids)):
        errors.append("SOURCE_INVALID: duplicate source ids")
    queries = set(query_ids)
    sources = {item.get("id"): item for item in manifest.get("sources", [])}
    target_ids = {item.get("id") for item in manifest.get("targets", [])}
    targets_by_id = {item.get("id"): item for item in manifest.get("targets", [])}
    for query in manifest.get("queries", []):
        if query.get("research_kind") not in set(manifest.get("research_kinds", [])):
            errors.append(f"QUERY_COVERAGE: query {query.get('id')} uses a kind outside the task")
        if not set(query.get("target_ids", [])) <= target_ids:
            errors.append(f"QUERY_COVERAGE: query {query.get('id')} names an unknown target")

    started = parse_time(manifest.get("started_at"))
    completed = parse_time(manifest.get("completed_at"))
    if manifest.get("verdict") == "grounded_proposal" and not completed:
        errors.append("LIVE_PROVENANCE_MISSING: grounded proposal requires completed_at")
    brief = manifest.get("brief", {})
    brief_path = run_dir / brief.get("path", "")
    if manifest.get("verdict") == "grounded_proposal":
        if not brief_path.is_file() or brief_path.is_symlink() or brief_path.stat().st_size < 80:
            errors.append("BRIEF_MISSING: grounded proposal requires a non-empty Pattern Intelligence Brief")
        elif sha256_file(brief_path) != brief.get("sha256") or brief_path.stat().st_size != brief.get("bytes"):
            errors.append("BRIEF_MISSING: Pattern Intelligence Brief hash/size does not match")

    for source in sources.values():
        if source.get("query_id") not in queries:
            errors.append(f"SOURCE_INVALID: source {source.get('id')} references unknown query")
        if not source.get("opened_full_page") or source.get("retrieval_mode") == "search-snippet":
            errors.append(f"SNIPPET_ONLY: source {source.get('id')} was not opened as a page or artifact")
        if source.get("classification") == "normative" and source.get("tier") not in {"primary-authority", "accessibility-authority"}:
            errors.append(f"TREND_AS_RULE: non-authority source {source.get('id')} is marked normative")
        if not set(source.get("affected_targets", [])) <= target_ids:
            errors.append(f"TARGET_INVALID: source {source.get('id')} names an unknown target")
        rel = source.get("artifact_path", "")
        pure = PurePosixPath(rel)
        if pure.is_absolute() or ".." in pure.parts:
            errors.append(f"SOURCE_PROOF_MISSING: source {source.get('id')} has an unsafe artifact path")
        else:
            artifact = (run_dir / rel).resolve()
            try:
                artifact.relative_to(run_dir.resolve())
            except ValueError:
                errors.append(f"SOURCE_PROOF_MISSING: source {source.get('id')} artifact escapes the run")
            else:
                if not artifact.is_file() or artifact.is_symlink():
                    errors.append(f"SOURCE_PROOF_MISSING: source {source.get('id')} artifact is missing or unsafe")
                elif sha256_file(artifact) != source.get("artifact_sha256") or artifact.stat().st_size != source.get("artifact_bytes"):
                    errors.append(f"SOURCE_PROOF_MISSING: source {source.get('id')} artifact hash/size does not match")
        host = (urlparse(source.get("canonical_url", "")).hostname or "").lower()
        if source.get("publisher_id") != publisher_owner(host):
            errors.append(f"SOURCE_INVALID: source {source.get('id')} publisher_id does not match its canonical URL")
        if source.get("content_sha256") != source.get("artifact_sha256"):
            errors.append(f"SOURCE_PROOF_MISSING: source {source.get('id')} content hash differs from its artifact hash")
        retriever = source.get("retriever", {})
        if source.get("retrieval_mode") == "live":
            if retriever.get("mode") != "bundled-http" or retriever.get("tool") != "pattern-intelligence-http" or not retriever.get("final_url"):
                errors.append(f"LIVE_PROVENANCE_MISSING: source {source.get('id')} was not retrieved by the bundled HTTP retriever")
        if retriever.get("mode") == "tool-export" and source.get("retrieval_mode") != "tool-export":
            errors.append(f"LIVE_PROVENANCE_MISSING: source {source.get('id')} tool export cannot claim live/cache retrieval")
        if retriever.get("mode") == "cache-import" and source.get("retrieval_mode") not in {"cache-only", "offline"}:
            errors.append(f"LIVE_PROVENANCE_MISSING: source {source.get('id')} cache import has an invalid retrieval mode")
        if retriever.get("mode") == "bundled-http":
            final_host = (urlparse(retriever.get("final_url") or "").hostname or "").lower()
            if publisher_owner(final_host) != publisher_owner(host):
                errors.append(f"LIVE_PROVENANCE_MISSING: source {source.get('id')} redirected to a different publisher")
        if source.get("tier") == "primary-authority":
            for target_id in source.get("affected_targets", []):
                platform = targets_by_id.get(target_id, {}).get("platform")
                if platform and not host_matches(host, PLATFORM_AUTHORITIES.get(platform, set())):
                    errors.append(f"AUTHORITY_INVALID: {source.get('id')} is not an official authority for {platform}")
        if source.get("tier") == "accessibility-authority" and not host_matches(host, ACCESSIBILITY_AUTHORITIES):
            errors.append(f"AUTHORITY_INVALID: {source.get('id')} is not a recognized accessibility authority")

    referenced: set[str] = set()
    for candidate in manifest.get("candidates", []):
        candidate_sources = candidate.get("source_ids", [])
        referenced.update(candidate_sources)
        unknown = set(candidate_sources) - set(sources)
        if unknown:
            errors.append(f"SOURCE_INVALID: candidate {candidate.get('id')} references unknown sources {sorted(unknown)}")
            continue
        publishers = {
            publisher_owner((urlparse(sources[item]["canonical_url"]).hostname or "").lower())
            for item in candidate_sources
        }
        if len(publishers) < 2:
            errors.append(f"SOURCE_DIVERSITY: candidate {candidate.get('id')} needs two independent publishers")
        tiers = {sources[item]["tier"] for item in candidate_sources}
        classifications = {sources[item]["classification"] for item in candidate_sources}
        if not tiers & {"primary-authority", "accessibility-authority"}:
            errors.append(f"SOURCE_DIVERSITY: candidate {candidate.get('id')} lacks authority evidence")
        if not tiers & {"shipped-product", "implementation", "craft", "community-inspiration"}:
            errors.append(f"SOURCE_DIVERSITY: candidate {candidate.get('id')} lacks observed implementation or product evidence")
        if classifications <= {"experiment", "inspiration"}:
            errors.append(f"TREND_AS_RULE: candidate {candidate.get('id')} is supported only by experiment/inspiration sources")
        adapted_targets = [item.get("target_id") for item in candidate.get("target_adaptations", [])]
        if set(adapted_targets) != target_ids or len(adapted_targets) != len(set(adapted_targets)):
            errors.append(f"TARGET_ADAPTATION_MISSING: candidate {candidate.get('id')} must map every target exactly once")
        if candidate.get("copied_assets"):
            errors.append(f"DIRECT_COPY: candidate {candidate.get('id')} includes copied assets")
        if suspicious_copy(candidate.get("source_expression", ""), candidate.get("product_expression", "")):
            errors.append(f"DIRECT_COPY: candidate {candidate.get('id')} does not transform the source expression")
        if "motion" in manifest.get("research_kinds", []) and candidate.get("motion") is None:
            errors.append(f"A11Y_ADAPTATION_MISSING: motion candidate {candidate.get('id')} lacks a motion contract")
        motion = candidate.get("motion")
        if isinstance(motion, dict) and motion.get("looping") == "continuous":
            if motion.get("purpose") not in {"progress", "feedback"} or not motion.get("stop_condition"):
                errors.append(f"A11Y_ADAPTATION_MISSING: continuous motion {candidate.get('id')} needs functional purpose and stop condition")

    for rejection in manifest.get("rejections", []):
        if not isinstance(rejection, dict):
            continue
        if not set(rejection.get("source_ids", [])) <= set(sources):
            errors.append(f"SOURCE_INVALID: rejection {rejection.get('id')} references unknown sources")
    for conflict in manifest.get("contradictions", []):
        if not isinstance(conflict, dict):
            continue
        if not set(conflict.get("source_ids", [])) <= set(sources):
            errors.append("SOURCE_INVALID: contradiction references unknown sources")

    if manifest.get("verdict") == "grounded_proposal":
        required = {"micro": 1, "standard": 2, "deep": 3}[manifest.get("research_mode", "standard")]
        if len(manifest.get("candidates", [])) < required:
            errors.append(f"PROPOSAL_INSUFFICIENT: {manifest.get('research_mode')} mode requires at least {required} adapted candidate(s)")
        if not manifest.get("rejections"):
            errors.append("PROPOSAL_INSUFFICIENT: grounded proposal requires an explicit rejection")
        for target_id in target_ids:
            if not any(source.get("tier") == "primary-authority" and target_id in source.get("affected_targets", []) for source in sources.values()):
                errors.append(f"SOURCE_DIVERSITY: target {target_id} lacks its platform authority")
        if not any(source.get("tier") == "accessibility-authority" for source in sources.values()):
            errors.append("SOURCE_DIVERSITY: run lacks an accessibility authority")
        if not any(source.get("tier") == "shipped-product" for source in sources.values()):
            errors.append("SOURCE_DIVERSITY: run lacks shipped-product/flow evidence")
        if not any(source.get("tier") in {"implementation", "craft"} for source in sources.values()):
            errors.append("SOURCE_DIVERSITY: run lacks implementation/craft evidence")
        if manifest.get("freshness_claim") == "current":
            if manifest.get("network_mode") != "live":
                errors.append("LIVE_PROVENANCE_MISSING: current claim requires live retrieval")
            for source_id in referenced:
                source = sources.get(source_id, {})
                mode = source.get("retrieval_mode")
                if mode not in {"live", "tool-export"}:
                    errors.append(f"LIVE_PROVENANCE_MISSING: current candidate source {source_id} is stale or offline")
                    continue
                retrieved = parse_time(source.get("retrieved_at"))
                if not started or not completed or not retrieved or retrieved < started or retrieved > completed:
                    errors.append(f"LIVE_PROVENANCE_MISSING: source {source_id} retrieval is outside this run")
                if source.get("tier") in {"primary-authority", "accessibility-authority"}:
                    if mode != "live" or source.get("live_receipt") is None:
                        errors.append(f"LIVE_PROVENANCE_MISSING: authority source {source_id} lacks a bundled live receipt")
                        continue
                    checked = parse_time((source.get("live_receipt") or {}).get("checked_at"))
                    if not started or not completed or not checked or checked < started or checked > completed:
                        errors.append(f"LIVE_PROVENANCE_MISSING: source {source_id} receipt is outside this run")

    if manifest.get("verdict") in {"offline", "insufficient"} and manifest.get("freshness_claim") == "current":
        if not manifest.get("limitations"):
            errors.append("LIVE_PROVENANCE_MISSING: offline/insufficient current run must state limitations")
    return errors


def cmd_init(args: argparse.Namespace) -> int:
    repo = Path(args.repo).expanduser().resolve()
    context_path = Path(args.task_context).expanduser().resolve()
    if not repo.is_dir():
        raise ResearchError(f"repository directory does not exist: {repo}")
    context = read_json(context_path)
    errors = validate_task_context(context)
    if errors:
        raise ResearchError("; ".join(errors))
    mode = args.mode
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    context_hash = sha256_bytes(json.dumps(context, sort_keys=True, ensure_ascii=False).encode())
    run_id = args.run_id or f"{stamp}-{slug(context['task_id'])}-{context_hash[:8]}"
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", run_id):
        raise ResearchError("run id must use lowercase letters, digits, dot, underscore, or hyphen")
    run_dir = repo / ".ui-os" / "research" / "runs" / run_id
    if run_dir.exists():
        raise ResearchError(f"research run already exists: {run_dir}")
    run_dir.mkdir(parents=True)
    copied_context = run_dir / "task-context.json"
    write_json(copied_context, context)
    protected = protected_snapshot(repo)
    manifest = {
        "schema_version": "uios.research/v0.2",
        "run_id": run_id,
        "task": {
            "id": context["task_id"],
            "context_path": "task-context.json",
            "context_sha256": sha256_file(copied_context),
            "product_id": context["product"]["id"],
            "product_revision": git_revision(repo),
            "git_status_sha256": git_status_fingerprint(repo),
            "protected_snapshot_sha256": canonical_json_sha256(protected),
        },
        "research_mode": mode,
        "research_kinds": context["research_kinds"],
        "started_at": now_iso(),
        "completed_at": None,
        "network_mode": "offline",
        "freshness_claim": context.get("freshness_claim", "current"),
        "targets": context["targets"],
        "states": context.get("states", []),
        "accessibility_requirements": context.get("accessibility_requirements", []),
        "queries": [],
        "sources": [],
        "candidates": [],
        "rejections": [],
        "contradictions": [],
        "protected_files": protected,
        "limitations": ["Live retrieval has not run yet."],
        "brief": {"path": "pattern-intelligence-brief.md", "sha256": None, "bytes": 0},
        "verdict": "draft",
    }
    manifest_path = run_dir / "manifest.json"
    write_json(manifest_path, manifest)
    print(manifest_path)
    print(f"context_sha256={manifest['task']['context_sha256']}")
    print(f"protected_snapshot_sha256={manifest['task']['protected_snapshot_sha256']}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    path = Path(args.manifest).expanduser().resolve()
    manifest = read_json(path)
    errors = schema_errors(manifest)
    if not errors:
        errors.extend(semantic_errors(manifest, find_repo(path), path))
    if args.require_grounded and isinstance(manifest, dict) and manifest.get("verdict") != "grounded_proposal":
        errors.append(f"PROPOSAL_INSUFFICIENT: verdict is {manifest.get('verdict')!r}, not grounded_proposal")
    if args.require_grounded:
        if not args.expected_context_sha256 or not args.expected_protected_snapshot_sha256:
            errors.append("INDEPENDENT_HANDOFF_MISSING: grounded review requires both orchestrator handoff hashes")
        else:
            task = manifest.get("task", {}) if isinstance(manifest, dict) else {}
            if task.get("context_sha256") != args.expected_context_sha256:
                errors.append("TASK_STALE: context hash differs from the orchestrator handoff")
            if task.get("protected_snapshot_sha256") != args.expected_protected_snapshot_sha256:
                errors.append("PROTECTED_MUTATION: protected snapshot hash differs from the orchestrator handoff")
    if args.json:
        print(json.dumps({"manifest": str(path), "verdict": manifest.get("verdict") if isinstance(manifest, dict) else None, "valid": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    elif errors:
        print(f"Pattern Intelligence validation failed ({len(errors)} issue(s)):")
        for error in errors:
            print(f"- {error}")
    else:
        print(f"Pattern Intelligence manifest valid: {path}")
        print(f"Verdict: {manifest.get('verdict')} | mode: {manifest.get('research_mode')} | sources: {len(manifest.get('sources', []))}")
    return 1 if errors else 0


def cmd_close(args: argparse.Namespace) -> int:
    path = Path(args.manifest).expanduser().resolve()
    manifest = read_json(path)
    if not isinstance(manifest, dict):
        raise ResearchError("manifest must be an object")
    if manifest.get("verdict") != "draft":
        raise ResearchError("only a draft research run can be closed")
    manifest["completed_at"] = now_iso()
    manifest["verdict"] = args.verdict
    if args.verdict == "offline":
        manifest["network_mode"] = "offline"
    limitation = (args.limitation or "").strip()
    if limitation:
        manifest["limitations"] = list(dict.fromkeys([*manifest.get("limitations", []), limitation]))
    if args.verdict in {"offline", "insufficient"} and not manifest.get("limitations"):
        raise ResearchError(f"{args.verdict} requires --limitation or an existing limitation")
    write_json(path, manifest)
    print(path)
    return 0


def cmd_finalize(args: argparse.Namespace) -> int:
    """Atomically promote a complete draft to a grounded proposal or leave it unchanged."""
    path = Path(args.manifest).expanduser().resolve()
    manifest = read_json(path)
    if not isinstance(manifest, dict) or manifest.get("verdict") != "draft":
        raise ResearchError("finalize requires a draft manifest")
    candidate = json.loads(json.dumps(manifest))
    candidate["completed_at"] = now_iso()
    candidate["network_mode"] = args.network_mode
    candidate["verdict"] = "grounded_proposal"
    candidate["limitations"] = [
        item for item in candidate.get("limitations", [])
        if item != "Live retrieval has not run yet."
    ]
    errors = schema_errors(candidate)
    if not errors:
        errors.extend(semantic_errors(candidate, find_repo(path), path))
    if errors:
        raise ResearchError("cannot finalize:\n- " + "\n- ".join(errors))
    write_json(path, candidate)
    print(path)
    return 0


def cmd_review_receipt(args: argparse.Namespace) -> int:
    """Validate a grounded run against external handoff hashes and emit a bound review receipt."""
    path = Path(args.manifest).expanduser().resolve()
    manifest = read_json(path)
    errors = schema_errors(manifest)
    if not errors:
        errors.extend(semantic_errors(manifest, find_repo(path), path))
    if isinstance(manifest, dict) and manifest.get("verdict") != "grounded_proposal":
        errors.append(f"PROPOSAL_INSUFFICIENT: verdict is {manifest.get('verdict')!r}, not grounded_proposal")
    task = manifest.get("task", {}) if isinstance(manifest, dict) else {}
    if task.get("context_sha256") != args.expected_context_sha256:
        errors.append("TASK_STALE: context hash differs from the orchestrator handoff")
    if task.get("protected_snapshot_sha256") != args.expected_protected_snapshot_sha256:
        errors.append("PROTECTED_MUTATION: protected snapshot hash differs from the orchestrator handoff")
    if errors:
        raise ResearchError("cannot issue review receipt:\n- " + "\n- ".join(errors))
    receipt = sign_receipt({
        "schema_version": "uios.research-review/v0.2",
        "manifest_path": str(path),
        "manifest_sha256": sha256_file(path),
        "context_sha256": args.expected_context_sha256,
        "protected_snapshot_sha256": args.expected_protected_snapshot_sha256,
        "reviewed_at": now_iso(),
        "verdict": args.verdict,
        "reviewer": args.reviewer,
        "notes": args.note,
    })
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, receipt)
    print(output)
    return 0


def cmd_verify_review(args: argparse.Namespace) -> int:
    """Fail if a review receipt no longer binds the exact grounded manifest."""
    receipt_path = Path(args.receipt).expanduser().resolve()
    receipt = read_json(receipt_path)
    errors: list[str] = []
    if not isinstance(receipt, dict) or receipt.get("schema_version") != "uios.research-review/v0.2":
        errors.append("REVIEW_INVALID: unsupported or malformed receipt")
    else:
        if not verify_attestation(receipt):
            errors.append("REVIEW_INVALID: local research attestation is missing or invalid")
        manifest_path = Path(receipt.get("manifest_path", "")).expanduser().resolve()
        if receipt.get("verdict") != "pass":
            errors.append(f"REVIEW_INVALID: verdict is {receipt.get('verdict')!r}, not pass")
        if not manifest_path.is_file() or sha256_file(manifest_path) != receipt.get("manifest_sha256"):
            errors.append("REVIEW_STALE: manifest changed after independent review")
        elif manifest_path != Path(args.manifest).expanduser().resolve():
            errors.append("REVIEW_STALE: receipt belongs to a different manifest")
        if receipt.get("context_sha256") != args.expected_context_sha256:
            errors.append("REVIEW_STALE: context handoff hash differs")
        if receipt.get("protected_snapshot_sha256") != args.expected_protected_snapshot_sha256:
            errors.append("REVIEW_STALE: protected snapshot handoff hash differs")
        if manifest_path.is_file():
            current = read_json(manifest_path)
            current_errors = schema_errors(current)
            if not current_errors:
                current_errors.extend(semantic_errors(current, find_repo(manifest_path), manifest_path))
            if not isinstance(current, dict) or current.get("verdict") != "grounded_proposal":
                current_errors.append("PROPOSAL_INSUFFICIENT: reviewed manifest is not grounded_proposal")
            task = current.get("task", {}) if isinstance(current, dict) else {}
            if task.get("context_sha256") != args.expected_context_sha256:
                current_errors.append("TASK_STALE: current context differs from handoff")
            if task.get("protected_snapshot_sha256") != args.expected_protected_snapshot_sha256:
                current_errors.append("PROTECTED_MUTATION: current protected snapshot differs from handoff")
            errors.extend(f"REVIEW_STALE: {error}" for error in current_errors)
    if errors:
        if args.json:
            print(json.dumps({"valid": False, "errors": errors}, indent=2))
        else:
            print("Research review receipt invalid:")
            for error in errors:
                print(f"- {error}")
        return 1
    if args.json:
        print(json.dumps({"valid": True, "receipt": str(receipt_path)}, indent=2))
    else:
        print(f"Research review receipt valid: {receipt_path}")
    return 0


def cmd_export_design_source(args: argparse.Namespace) -> int:
    """Emit a CAS-importable envelope only after the exact live run and review revalidate."""
    manifest_path = Path(args.manifest).expanduser().resolve()
    receipt_path = Path(args.review_receipt).expanduser().resolve()
    manifest = read_json(manifest_path)
    receipt = read_json(receipt_path)
    errors = schema_errors(manifest)
    if not errors:
        errors.extend(semantic_errors(manifest, find_repo(manifest_path), manifest_path))
    if manifest.get("verdict") != "grounded_proposal" or manifest.get("network_mode") != "live":
        errors.append("PROPOSAL_INSUFFICIENT: design source export requires a live grounded proposal")
    task = manifest.get("task", {}) if isinstance(manifest, dict) else {}
    if not isinstance(receipt, dict) or not verify_attestation(receipt):
        errors.append("REVIEW_INVALID: design source export requires a locally attested review receipt")
    else:
        if receipt.get("verdict") != "pass" or receipt.get("manifest_sha256") != sha256_file(manifest_path):
            errors.append("REVIEW_STALE: design source review does not bind the exact grounded manifest")
        if receipt.get("context_sha256") != task.get("context_sha256") or receipt.get("protected_snapshot_sha256") != task.get("protected_snapshot_sha256"):
            errors.append("REVIEW_STALE: design source review handoff hashes differ")
    sources = {item.get("id"): item for item in manifest.get("sources", []) if isinstance(item, dict)}
    source = sources.get(args.source_id)
    if source is None:
        errors.append(f"SOURCE_INVALID: unknown source id {args.source_id!r}")
    elif source.get("retrieval_mode") != "live" or source.get("retriever", {}).get("mode") != "bundled-http" or source.get("live_receipt", {}).get("status") != 200:
        errors.append("LIVE_PROVENANCE_MISSING: exported design source must come from bundled live HTTP retrieval")
    if errors:
        raise ResearchError("cannot export design source:\n- " + "\n- ".join(errors))

    run_dir = manifest_path.parent
    source_artifact = (run_dir / source["artifact_path"]).resolve()
    output = Path(args.output_dir).expanduser().resolve()
    if output.exists() and any(output.iterdir()):
        raise ResearchError(f"output directory must be empty: {output}")
    output.mkdir(parents=True, exist_ok=True)
    source_copy = output / "source-artifact.bin"
    manifest_copy = output / "grounded-manifest.json"
    review_copy = output / "research-review.json"
    source_copy.write_bytes(source_artifact.read_bytes())
    manifest_copy.write_bytes(manifest_path.read_bytes())
    review_copy.write_bytes(receipt_path.read_bytes())

    def portable_ref(path: Path, media_type: str, source_tool: str) -> dict[str, Any]:
        return {
            "file": path.name, "sha256": sha256_file(path), "size_bytes": path.stat().st_size,
            "media_type": media_type, "source_tool": source_tool,
        }

    envelope = {
        "schema_version": "uios.research-receipt/v0.4",
        "publisher_id": source["publisher_id"], "locator": source["canonical_url"],
        "content_sha256": source["content_sha256"], "retrieved_at": source["retrieved_at"],
        "source_id": source["id"],
        "source_artifact": portable_ref(source_copy, "application/octet-stream", "pattern-intelligence-http"),
        "grounded_manifest": portable_ref(manifest_copy, "application/json", "pattern-intelligence"),
        "research_review": portable_ref(review_copy, "application/json", "pattern-intelligence-review"),
    }
    envelope_path = output / "design-source-envelope.json"
    write_json(envelope_path, envelope)
    print(envelope_path)
    return 0


def cmd_capture_source(args: argparse.Namespace) -> int:
    path = Path(args.manifest).expanduser().resolve()
    manifest = read_json(path)
    if not isinstance(manifest, dict) or manifest.get("verdict") != "draft":
        raise ResearchError("capture-source requires a draft manifest")
    source_path = Path(args.source_file).expanduser().resolve()
    if not source_path.is_file():
        raise ResearchError(f"source evidence file does not exist: {source_path}")
    source_id = args.source_id
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", source_id):
        raise ResearchError("source id must use lowercase letters, digits, dot, underscore, or hyphen")
    if any(item.get("id") == source_id for item in manifest.get("sources", [])):
        raise ResearchError(f"duplicate source id: {source_id}")
    if args.query_id not in {item.get("id") for item in manifest.get("queries", [])}:
        raise ResearchError(f"unknown query id: {args.query_id}")
    target_ids = set(args.target)
    known_targets = {item.get("id") for item in manifest.get("targets", [])}
    if not target_ids or not target_ids <= known_targets:
        raise ResearchError("--target must name one or more known target ids")
    parsed_url = urlparse(args.url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
        raise ResearchError("--url must be an absolute HTTP(S) URL")
    content = source_path.read_bytes()
    if len(content) < 32:
        raise ResearchError("source evidence is too small to be substantive")
    digest = sha256_bytes(content)
    suffix = source_path.suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
        suffix = ".bin"
    rel = f"objects/{source_id}-{digest[:12]}{suffix}"
    destination = path.parent / rel
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and sha256_file(destination) != digest:
        raise ResearchError(f"evidence destination collision: {destination}")
    if not destination.exists():
        destination.write_bytes(content)
    host = (parsed_url.hostname or "").lower()
    checked_at = args.checked_at or now_iso()
    if parse_time(checked_at) is None:
        raise ResearchError("--checked-at must be an ISO date-time")
    retriever_mode = "tool-export" if args.retrieval_mode == "tool-export" else "cache-import"
    source = {
        "id": source_id,
        "query_id": args.query_id,
        "title": args.title,
        "canonical_url": args.url,
        "publisher_id": publisher_owner(host),
        "tier": args.tier,
        "classification": args.classification,
        "retrieval_mode": args.retrieval_mode,
        "retrieved_at": checked_at,
        "opened_full_page": True,
        "content_sha256": digest,
        "artifact_path": rel,
        "artifact_sha256": digest,
        "artifact_bytes": len(content),
        "retriever": {"mode": retriever_mode, "tool": args.tool, "final_url": None},
        "live_receipt": None,
        "source_revision_date": args.source_revision_date,
        "license_status": args.license_status,
        "affected_targets": args.target,
        "claims": args.claim,
    }
    manifest.setdefault("sources", []).append(source)
    write_json(path, manifest)
    print(json.dumps({"source_id": source_id, "artifact": str(destination), "sha256": digest}, indent=2))
    return 0


def cmd_fetch_source(args: argparse.Namespace) -> int:
    path = Path(args.manifest).expanduser().resolve()
    manifest = read_json(path)
    if not isinstance(manifest, dict) or manifest.get("verdict") != "draft":
        raise ResearchError("fetch-source requires a draft manifest")
    if args.timeout <= 0 or args.max_bytes < 32:
        raise ResearchError("--timeout must be positive and --max-bytes must be at least 32")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", args.source_id):
        raise ResearchError("source id must use lowercase letters, digits, dot, underscore, or hyphen")
    parsed_url = urlparse(args.url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
        raise ResearchError("--url must be an absolute HTTP(S) URL")
    if any(item.get("id") == args.source_id for item in manifest.get("sources", [])):
        raise ResearchError(f"duplicate source id: {args.source_id}")
    if args.query_id not in {item.get("id") for item in manifest.get("queries", [])}:
        raise ResearchError(f"unknown query id: {args.query_id}")
    known_targets = {item.get("id") for item in manifest.get("targets", [])}
    if not set(args.target) or not set(args.target) <= known_targets:
        raise ResearchError("--target must name one or more known target ids")
    request = Request(args.url, headers={"User-Agent": "UIQualityOS/0.2 (+task-time-research)"})
    try:
        with urlopen(request, timeout=args.timeout) as response:
            status = int(response.status)
            if status != 200:
                raise ResearchError(f"unexpected HTTP status {status} for {args.url}")
            content = response.read(args.max_bytes + 1)
            if len(content) > args.max_bytes:
                raise ResearchError(f"source exceeds --max-bytes ({args.max_bytes})")
            if len(content) < 32:
                raise ResearchError("fetched source is too small to be substantive")
            final_url = response.geturl()
            headers = response.headers
    except HTTPError as exc:
        raise ResearchError(f"HTTP {exc.code} fetching {args.url}") from exc
    except URLError as exc:
        raise ResearchError(f"network error fetching {args.url}: {exc.reason}") from exc
    checked_at = now_iso()
    digest = sha256_bytes(content)
    content_type = (headers.get_content_type() or "").lower()
    suffix = ".html" if content_type in {"text/html", "application/xhtml+xml"} else ".txt" if content_type.startswith("text/") else ".bin"
    final_host = (urlparse(final_url).hostname or "").lower()
    final_parsed = urlparse(final_url)
    if final_parsed.scheme not in {"http", "https"} or not final_host:
        raise ResearchError("fetch redirected outside HTTP(S)")
    if publisher_owner(final_host) != publisher_owner((parsed_url.hostname or "").lower()):
        raise ResearchError("fetch redirected to a different publisher")
    rel = f"objects/{args.source_id}-{digest[:12]}{suffix}"
    destination = path.parent / rel
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    source = {
        "id": args.source_id,
        "query_id": args.query_id,
        "title": args.title,
        "canonical_url": args.url,
        "publisher_id": publisher_owner(final_host),
        "tier": args.tier,
        "classification": args.classification,
        "retrieval_mode": "live",
        "retrieved_at": checked_at,
        "opened_full_page": True,
        "content_sha256": digest,
        "artifact_path": rel,
        "artifact_sha256": digest,
        "artifact_bytes": len(content),
        "retriever": {"mode": "bundled-http", "tool": "pattern-intelligence-http", "final_url": final_url},
        "live_receipt": {
            "status": status,
            "checked_at": checked_at,
            "etag": headers.get("ETag"),
            "last_modified": headers.get("Last-Modified"),
        },
        "source_revision_date": args.source_revision_date,
        "license_status": args.license_status,
        "affected_targets": args.target,
        "claims": args.claim,
    }
    manifest.setdefault("sources", []).append(source)
    write_json(path, manifest)
    print(json.dumps({"source_id": args.source_id, "status": status, "final_url": final_url, "artifact": str(destination), "sha256": digest}, indent=2))
    return 0


def cmd_attach_brief(args: argparse.Namespace) -> int:
    path = Path(args.manifest).expanduser().resolve()
    manifest = read_json(path)
    if not isinstance(manifest, dict) or manifest.get("verdict") != "draft":
        raise ResearchError("attach-brief requires a draft manifest")
    source = Path(args.brief_file).expanduser().resolve()
    if not source.is_file() or source.stat().st_size < 80:
        raise ResearchError("brief must be an existing Markdown file with substantive content")
    destination = path.parent / "pattern-intelligence-brief.md"
    destination.write_bytes(source.read_bytes())
    manifest["brief"] = {
        "path": "pattern-intelligence-brief.md",
        "sha256": sha256_file(destination),
        "bytes": destination.stat().st_size,
    }
    write_json(path, manifest)
    print(destination)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pattern-intelligence", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="create a task-bound research run")
    init.add_argument("repo")
    init.add_argument("--task-context", required=True)
    init.add_argument("--mode", choices=["micro", "standard", "deep"], default="standard")
    init.add_argument("--run-id")
    init.set_defaults(func=cmd_init)
    validate = sub.add_parser("validate", help="validate provenance, diversity, adaptation, and immutability")
    validate.add_argument("manifest")
    validate.add_argument("--require-grounded", action="store_true")
    validate.add_argument("--expected-context-sha256")
    validate.add_argument("--expected-protected-snapshot-sha256")
    validate.add_argument("--json", action="store_true")
    validate.set_defaults(func=cmd_validate)
    close = sub.add_parser("close", help="close a draft honestly as offline or insufficient")
    close.add_argument("manifest")
    close.add_argument("--verdict", choices=["offline", "insufficient"], required=True)
    close.add_argument("--limitation")
    close.set_defaults(func=cmd_close)
    finalize = sub.add_parser("finalize", help="atomically validate and close a complete draft as a grounded proposal")
    finalize.add_argument("manifest")
    finalize.add_argument("--network-mode", choices=["live"], required=True)
    finalize.set_defaults(func=cmd_finalize)
    review = sub.add_parser("review-receipt", help="issue a manifest-bound independent research review receipt")
    review.add_argument("manifest")
    review.add_argument("--expected-context-sha256", required=True)
    review.add_argument("--expected-protected-snapshot-sha256", required=True)
    review.add_argument("--verdict", choices=["pass", "changes_required", "unverified"], required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--note", action="append", default=[])
    review.add_argument("--output", required=True)
    review.set_defaults(func=cmd_review_receipt)
    verify_review = sub.add_parser("verify-review", help="verify that a passing review receipt still binds the exact manifest")
    verify_review.add_argument("receipt")
    verify_review.add_argument("--manifest", required=True)
    verify_review.add_argument("--expected-context-sha256", required=True)
    verify_review.add_argument("--expected-protected-snapshot-sha256", required=True)
    verify_review.add_argument("--json", action="store_true")
    verify_review.set_defaults(func=cmd_verify_review)
    export_design = sub.add_parser("export-design-source", help="export a live source, grounded manifest, and attested review for design CAS import")
    export_design.add_argument("--manifest", required=True)
    export_design.add_argument("--review-receipt", required=True)
    export_design.add_argument("--source-id", required=True)
    export_design.add_argument("--output-dir", required=True)
    export_design.set_defaults(func=cmd_export_design_source)
    capture = sub.add_parser("capture-source", help="copy opened source evidence into the run and append a hashed source record")
    capture.add_argument("manifest")
    capture.add_argument("--source-id", required=True)
    capture.add_argument("--query-id", required=True)
    capture.add_argument("--source-file", required=True)
    capture.add_argument("--title", required=True)
    capture.add_argument("--url", required=True)
    capture.add_argument("--tier", required=True, choices=["primary-authority", "accessibility-authority", "shipped-product", "implementation", "craft", "community-inspiration"])
    capture.add_argument("--classification", required=True, choices=["normative", "platform-convention", "recommendation", "experiment", "inspiration"])
    capture.add_argument("--retrieval-mode", choices=["tool-export", "cache-only", "offline"], default="tool-export")
    capture.add_argument("--tool", required=True, help="tool/MCP/browser that produced the exported artifact")
    capture.add_argument("--checked-at")
    capture.add_argument("--source-revision-date")
    capture.add_argument("--license-status", required=True, choices=["linked-reference-only", "permitted-with-attribution", "unknown-no-copy", "first-party"])
    capture.add_argument("--target", action="append", required=True)
    capture.add_argument("--claim", action="append", required=True)
    capture.set_defaults(func=cmd_capture_source)
    fetch = sub.add_parser("fetch-source", help="perform a live HTTP fetch and append its actual response as evidence")
    fetch.add_argument("manifest")
    fetch.add_argument("--source-id", required=True)
    fetch.add_argument("--query-id", required=True)
    fetch.add_argument("--title", required=True)
    fetch.add_argument("--url", required=True)
    fetch.add_argument("--tier", required=True, choices=["primary-authority", "accessibility-authority", "shipped-product", "implementation", "craft", "community-inspiration"])
    fetch.add_argument("--classification", required=True, choices=["normative", "platform-convention", "recommendation", "experiment", "inspiration"])
    fetch.add_argument("--source-revision-date")
    fetch.add_argument("--license-status", required=True, choices=["linked-reference-only", "permitted-with-attribution", "unknown-no-copy", "first-party"])
    fetch.add_argument("--target", action="append", required=True)
    fetch.add_argument("--claim", action="append", required=True)
    fetch.add_argument("--timeout", type=float, default=20.0)
    fetch.add_argument("--max-bytes", type=int, default=8 * 1024 * 1024)
    fetch.set_defaults(func=cmd_fetch_source)
    brief = sub.add_parser("attach-brief", help="copy and hash the human-readable Pattern Intelligence Brief")
    brief.add_argument("manifest")
    brief.add_argument("--brief-file", required=True)
    brief.set_defaults(func=cmd_attach_brief)
    return parser


def main() -> int:
    try:
        args = build_parser().parse_args()
        return int(args.func(args))
    except ResearchError as exc:
        print(f"Pattern Intelligence error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
