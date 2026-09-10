#!/usr/bin/env python3
"""Content-addressed UI Quality OS design-delivery gate.

The tool never edits product source.  It only writes below ``.ui-os/design``
and, on explicit activation, updates the UIOS project/evidence contracts.
Validation is implemented with the Python standard library so the gate does
not become permissive when the optional ``jsonschema`` package is absent.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import mimetypes
import os
import re
import shutil
import stat
import sys
import types
import zlib
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable
from urllib.parse import urlparse


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TAXONOMY = PLUGIN_ROOT / "assets" / "style-taxonomy.json"
MODES = {"mechanical", "micro", "standard", "deep"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
HASH_RE = re.compile(r"^[a-f0-9]{64}$")

GROUP_KINDS = {
    "visual": {
        "high_fidelity_source",
        "rendered_preview",
        "component_state_board",
        "icon_asset",
        "imagery_asset",
    },
    "interaction": {
        "interactive_prototype",
        "state_transition_spec",
        "motion_spec",
        "reduced_motion_spec",
        "interaction_trace",
        "walkthrough_video",
    },
    "handoff": {
        "design_tokens",
        "component_code_map",
        "platform_mapping",
        "asset_license_manifest",
        "copy_state_spec",
        "acceptance_spec",
        "design_rationale",
        "responsive_spec",
        "accessibility_spec",
        "focus_input_spec",
        "deviation_log",
        "fidelity_contract",
    },
}
ALL_KINDS = set().union(*GROUP_KINDS.values())
FIDELITY_LANES = {
    "visual",
    "geometry",
    "semantic",
    "tokens",
    "content",
    "assets",
    "interaction",
    "motion",
    "accessibility",
    "focus",
}
FIDELITY_THRESHOLD_LIMITS = {
    "changed_pixel_ratio": 0.005,
    "max_channel_delta": 24,
    "geometry_delta_logical_units": 0.5,
    "motion_duration_delta_ms": 17,
    "motion_frame_delta": 1,
}
HARD_GATE_IDS = {
    "accessibility",
    "platform_native",
    "licensing",
    "safety_trust",
    "performance",
}
BUDGETS = {
    "mechanical": (0, 0, 0, 0),
    "micro": (3, 2, 1, 1),
    "standard": (6, 3, 2, 2),
    "deep": (10, 5, 3, 3),
}
# This is a fixed gate policy, not an author-controlled escape hatch.  It is
# used only after a complete approved-direction extension has verified its
# frozen parent, human delta approval, reuse map, target scope, and direction
# signature.  Any failure falls back to the ordinary mode budget.
APPROVED_EXTENSION_BUDGET = (1, 1, 1, 1)
EXTENSION_CLASSIFICATIONS = {
    "state_extension",
    "flow_extension",
    "content_extension",
    "component_variant",
    "platform_adaptation",
    "motion_extension",
}


class DeliveryError(Exception):
    """Expected user-facing contract or integrity failure."""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def is_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def parse_aware_timestamp(value: Any) -> datetime | None:
    """Parse an ISO timestamp only when its UTC offset is explicit."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else None


def canonical_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")


def pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha_json(value: Any) -> str:
    return sha_bytes(canonical_bytes(value))


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_id(value: Any, label: str, errors: list[str]) -> bool:
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        errors.append(f"{label} must match {ID_RE.pattern}")
        return False
    return True


def check_hash(value: Any, label: str, errors: list[str]) -> bool:
    if not isinstance(value, str) or not HASH_RE.fullmatch(value):
        errors.append(f"{label} must be a lowercase sha256")
        return False
    return True


def exact_keys(
    value: Any,
    required: set[str],
    label: str,
    errors: list[str],
    optional: set[str] | None = None,
) -> bool:
    if not isinstance(value, dict):
        errors.append(f"{label} must be an object")
        return False
    optional = optional or set()
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required - optional)
    if missing:
        errors.append(f"{label} missing keys: {', '.join(missing)}")
    if extra:
        errors.append(f"{label} has unsupported keys: {', '.join(extra)}")
    return not missing and not extra


def string_list(
    value: Any, label: str, errors: list[str], *, nonempty: bool = False
) -> list[str]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        errors.append(f"{label} must be an array of non-empty strings")
        return []
    if nonempty and not value:
        errors.append(f"{label} must not be empty")
    if len(value) != len(set(value)):
        errors.append(f"{label} must contain unique values")
    return value


def unique_object_ids(items: Any, label: str, errors: list[str]) -> set[str]:
    if not isinstance(items, list):
        errors.append(f"{label} must be an array")
        return set()
    seen: set[str] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"{label}[{index}] must be an object")
            continue
        value = item.get("id")
        if check_id(value, f"{label}[{index}].id", errors):
            if value in seen:
                errors.append(f"duplicate {label} id: {value}")
            seen.add(value)
    return seen


def project_fingerprint(project: dict[str, Any]) -> str:
    design = project.get("design") if isinstance(project.get("design"), dict) else {}
    payload = {
        "product": project.get("product"),
        "targets": project.get("targets"),
        "design_requirement": design.get("requirement"),
    }
    return sha_json(payload)


def is_approved_direction_extension(context: Any) -> bool:
    return bool(
        isinstance(context, dict)
        and context.get("schema_version") == "uios.design-context/v0.5"
        and isinstance(context.get("direction_extension"), dict)
        and context["direction_extension"].get("strategy")
        == "approved_direction_extension"
    )


def delivery_targets(context: Any, *, extension_valid: bool = True) -> list[str]:
    """Return the current delivery targets without erasing product targets.

    A malformed/unverified extension never narrows the target set.  Callers
    performing release or package checks must pass the verified extension
    result rather than trusting authored scope text.
    """
    if extension_valid and is_approved_direction_extension(context):
        scope = context.get("delivery_scope")
        if isinstance(scope, dict) and isinstance(scope.get("delivery_targets"), list):
            return list(scope["delivery_targets"])
    if isinstance(context, dict) and isinstance(context.get("targets"), list):
        return list(context["targets"])
    return []


def flattened_matrix(value: Any) -> set[tuple[str, str, str]]:
    return {
        (str(cell.get("target")), str(cell.get("surface")), str(state))
        for cell in (value if isinstance(value, list) else [])
        if isinstance(cell, dict)
        for state in cell.get("states", [])
        if isinstance(cell.get("target"), str)
        and isinstance(cell.get("surface"), str)
        and isinstance(state, str)
    }


def inherits_parent_coverage(context: dict[str, Any]) -> bool:
    """v0.1 frozen extensions retain their original delta-only semantics."""
    return (is_approved_direction_extension(context)
            and context.get("direction_extension", {}).get("schema_version")
            == "uios.approved-direction-extension/v0.2")


def inherited_extension_coverage(parent_package, scope):
    """Derived total, never an authored replacement for the approved delta."""
    parent = parent_package["coverage"]
    matrix = {}
    targets = set(scope["delivery_targets"])
    for cell in parent["target_state_matrix"] + scope["affected_matrix"]:
        if cell["target"] in targets:
            states = matrix.setdefault((cell["target"], cell["surface"]), [])
            states.extend(state for state in cell["states"] if state not in states)
    return {
        "key_flows": list(dict.fromkeys(parent["key_flows"] + scope["affected_flows"])),
        # Authored executable coverage must be demonstrated again by artifacts.
        "prototype_flows": [],
        "target_state_matrix": [
            {"target": target, "surface": surface, "states": states}
            for (target, surface), states in matrix.items()
        ],
    }


def extension_parent_package(repo, context):
    """Use only after direction verification, and recheck the pinned bytes."""
    ref = context["direction_extension"]["parent"]
    parent = run_path(repo, ref["run_id"])
    package = read_json(parent / "package.json", anchor=repo)
    if sha_json(package) != ref["design_package_sha256"]:
        raise DeliveryError("inherited parent design package hash is stale")
    return package


def extension_package_inheritance(repo, context, package):
    """Validate the total union and all exact inherited attachment descriptors."""
    parent = extension_parent_package(repo, context)
    expected = inherited_extension_coverage(parent, context["delivery_scope"])
    errors = []
    coverage = package.get("coverage", {})
    if coverage.get("key_flows") != expected["key_flows"]:
        errors.append("inherited package key_flows must equal parent flows plus approved delta flows")
    if flattened_matrix(coverage.get("target_state_matrix")) != flattened_matrix(expected["target_state_matrix"]):
        errors.append("inherited package total coverage must equal parent cells union approved delta cells; affected_matrix is delta only")
    reused_ids = {a["artifact_id"] for a in context["direction_extension"]["reuse"]}
    inherited = {a["id"]: a for a in parent["artifacts"] if a["id"] in reused_ids}
    actual = {a.get("id"): a for a in package.get("artifacts", []) if isinstance(a, dict)}
    for aid, artifact in inherited.items():
        if actual.get(aid) != artifact:
            errors.append(f"inherited artifact {aid!r} must retain its exact frozen parent descriptor and bytes")
    return errors, expected, inherited


def direction_signature(candidate: Any) -> dict[str, Any]:
    """Project a candidate to the frozen cross-platform direction identity.

    Per-target adaptations may grow for new states, but the style pack,
    experience topology, native platform profile, and protected product intent
    may not drift while claiming the reduced approved-extension budget.
    """
    if not isinstance(candidate, dict):
        return {}
    mappings: dict[str, Any] = {}
    raw_mappings = candidate.get("target_mappings")
    if isinstance(raw_mappings, dict):
        for target in sorted(raw_mappings):
            mapping = raw_mappings[target]
            if isinstance(mapping, dict):
                mappings[target] = {
                    "platform_profile": mapping.get("platform_profile"),
                    "protected_intent": mapping.get("protected_intent"),
                }
    return {
        "base_style_pack_id": candidate.get("base_style_pack_id"),
        "modifier_ids": candidate.get("modifier_ids"),
        "experience_template_id": candidate.get("experience_template_id"),
        "target_mappings": mappings,
    }


def effective_exploration_budget(
    context: Any, *, extension_valid: bool
) -> tuple[tuple[int, int, int, int], str]:
    mode = context.get("mode") if isinstance(context, dict) else None
    default = BUDGETS.get(str(mode), (999, 999, 999, 999))
    if not extension_valid or not is_approved_direction_extension(context):
        return default, "mode_default"
    extension = context.get("direction_extension", {})
    delta = extension.get("delta", {}) if isinstance(extension, dict) else {}
    if delta.get("visual_language_change") is True or delta.get(
        "layout_archetype_change"
    ) is True:
        return default, "full_reexploration"
    return APPROVED_EXTENSION_BUDGET, "approved_direction_extension"


def repo_path(value: str) -> Path:
    root = Path(value).expanduser().resolve()
    if not root.is_dir():
        raise DeliveryError(f"repository directory does not exist: {root}")
    return root


def run_path(repo: Path, run_id: str) -> Path:
    if not ID_RE.fullmatch(run_id):
        raise DeliveryError(f"invalid run id: {run_id!r}")
    return repo / ".ui-os" / "design" / "runs" / run_id


def assert_no_symlinks(
    anchor: Path, target: Path, *, allow_missing_leaf: bool = False
) -> None:
    """Reject symlinks in every existing component below a trusted anchor."""
    try:
        relative = target.relative_to(anchor)
    except ValueError as exc:
        raise DeliveryError(f"path escapes trusted root {anchor}: {target}") from exc
    current = anchor
    if anchor.exists() and anchor.is_symlink():
        raise DeliveryError(f"trusted root must not be a symlink: {anchor}")
    for index, part in enumerate(relative.parts):
        current = current / part
        try:
            metadata = current.lstat()
        except FileNotFoundError:
            if not allow_missing_leaf or index != len(relative.parts) - 1:
                continue
            return
        if stat.S_ISLNK(metadata.st_mode):
            raise DeliveryError(
                f"symlink is not allowed in UIOS delivery path: {current}"
            )


def ensure_internal_file(repo: Path, path: Path) -> None:
    assert_no_symlinks(repo, path)
    try:
        metadata = path.lstat()
    except FileNotFoundError as exc:
        raise DeliveryError(f"missing required file: {path}") from exc
    if not stat.S_ISREG(metadata.st_mode):
        raise DeliveryError(f"required path is not a regular file: {path}")


def read_json(path: Path, *, anchor: Path | None = None) -> Any:
    if anchor is not None:
        ensure_internal_file(anchor, path)
    elif path.is_symlink() or not path.is_file():
        raise DeliveryError(f"required JSON is missing or not a regular file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DeliveryError(f"invalid JSON in {path}: {exc}") from exc


def atomic_bytes(path: Path, payload: bytes, *, anchor: Path) -> None:
    assert_no_symlinks(anchor, path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    assert_no_symlinks(anchor, path, allow_missing_leaf=True)
    if path.exists() and path.is_symlink():
        raise DeliveryError(f"refusing to replace symlink: {path}")
    temp = path.parent / f".{path.name}.tmp-{os.getpid()}-{os.urandom(4).hex()}"
    descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def write_json(path: Path, value: Any, *, anchor: Path) -> None:
    atomic_bytes(path, pretty_bytes(value), anchor=anchor)


def parse_csv(values: Iterable[str] | None) -> list[str]:
    result: list[str] = []
    for value in values or []:
        result.extend(part.strip() for part in value.split(",") if part.strip())
    return list(dict.fromkeys(result))


def validate_taxonomy(value: Any) -> list[str]:
    errors: list[str] = []

    def grammar_rules(grammar: Any, fields: set[str], label: str) -> None:
        if not exact_keys(grammar, fields, label, errors):
            return
        for field in sorted(fields):
            rules = string_list(
                grammar.get(field), f"{label}.{field}", errors, nonempty=True
            )
            for rule_index, rule in enumerate(rules):
                if not rule.strip():
                    errors.append(
                        f"{label}.{field}[{rule_index}] must contain non-whitespace guidance"
                    )

    def text_object(item: Any, fields: set[str], label: str) -> None:
        if not exact_keys(item, fields, label, errors):
            return
        for field in sorted(fields):
            field_value = item.get(field)
            if not isinstance(field_value, str) or not field_value.strip():
                errors.append(f"{label}.{field} must be a non-empty string")

    required = {
        "schema_version",
        "taxonomy_id",
        "updated_at",
        "axes",
        "style_packs",
        "experience_templates",
    }
    if not exact_keys(value, required, "taxonomy", errors):
        return errors
    if value.get("schema_version") != "uios.style-taxonomy/v0.4":
        errors.append("taxonomy.schema_version must be uios.style-taxonomy/v0.4")
    check_id(value.get("taxonomy_id"), "taxonomy.taxonomy_id", errors)
    if not is_timestamp(value.get("updated_at")):
        errors.append("taxonomy.updated_at must be an ISO-8601 timestamp")
    axes = value.get("axes")
    axis_ids = unique_object_ids(axes, "taxonomy.axes", errors)
    if not isinstance(axes, list) or len(axes) < 8:
        errors.append("taxonomy.axes must contain at least 8 stable axes")
    for index, axis in enumerate(axes if isinstance(axes, list) else []):
        label = f"taxonomy.axes[{index}]"
        if not exact_keys(
            axis, {"id", "display_name", "low", "high", "description"}, label, errors
        ):
            continue
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(axis.get("id", ""))):
            errors.append(f"{label}.id must be a stable snake_case id")
        for key in ("display_name", "low", "high", "description"):
            if not isinstance(axis.get(key), str) or not axis[key]:
                errors.append(f"{label}.{key} must be a non-empty string")
    packs = value.get("style_packs")
    unique_object_ids(packs, "taxonomy.style_packs", errors)
    if not isinstance(packs, list) or not packs:
        errors.append("taxonomy.style_packs must not be empty")
    for index, pack in enumerate(packs if isinstance(packs, list) else []):
        label = f"taxonomy.style_packs[{index}]"
        keys = {
            "id",
            "display_name",
            "description",
            "vector",
            "visual_grammar",
            "interaction_grammar",
            "motion_grammar",
            "suitable_contexts",
            "contraindications",
            "status",
        }
        if not exact_keys(pack, keys, label, errors):
            continue
        if pack.get("status") not in {"baseline", "approved_overlay", "deprecated"}:
            errors.append(f"{label}.status is invalid")
        vector = pack.get("vector")
        if not isinstance(vector, dict) or set(vector) != axis_ids:
            errors.append(
                f"{label}.vector must define every taxonomy axis exactly once"
            )
        else:
            for axis_id, score in vector.items():
                if (
                    isinstance(score, bool)
                    or not isinstance(score, (int, float))
                    or not 0 <= score <= 1
                ):
                    errors.append(f"{label}.vector.{axis_id} must be in [0,1]")
        for key in ("display_name", "description"):
            if not isinstance(pack.get(key), str) or not pack[key]:
                errors.append(f"{label}.{key} must be a non-empty string")
        grammar_rules(
            pack.get("visual_grammar"),
            {
                "typography",
                "color",
                "geometry",
                "surface",
                "iconography",
                "imagery",
                "layout_rhythm",
            },
            f"{label}.visual_grammar",
        )
        grammar_rules(
            pack.get("interaction_grammar"),
            {"feedback", "disclosure", "emphasis", "control_treatment"},
            f"{label}.interaction_grammar",
        )
        grammar_rules(
            pack.get("motion_grammar"),
            {"state", "navigation", "asynchronous", "reduced_motion", "avoid"},
            f"{label}.motion_grammar",
        )
        string_list(pack.get("suitable_contexts"), f"{label}.suitable_contexts", errors)
        string_list(pack.get("contraindications"), f"{label}.contraindications", errors)
    templates = value.get("experience_templates")
    unique_object_ids(templates, "taxonomy.experience_templates", errors)
    if not isinstance(templates, list) or not templates:
        errors.append("taxonomy.experience_templates must not be empty")
    for index, template in enumerate(templates if isinstance(templates, list) else []):
        label = f"taxonomy.experience_templates[{index}]"
        keys = {
            "id",
            "display_name",
            "jobs",
            "surfaces",
            "states",
            "navigation_model",
            "flow_topology",
            "first_run_strategy",
            "expert_path",
            "recovery_pattern",
            "adaptive_rules",
        }
        if not exact_keys(template, keys, label, errors):
            continue
        if (
            not isinstance(template.get("display_name"), str)
            or not template["display_name"]
        ):
            errors.append(f"{label}.display_name must be non-empty")
        for key in ("jobs", "surfaces", "states"):
            string_list(template.get(key), f"{label}.{key}", errors, nonempty=True)
        text_object(
            template.get("navigation_model"),
            {"primary", "secondary", "location_memory"},
            f"{label}.navigation_model",
        )
        text_object(
            template.get("flow_topology"),
            {"shape", "entry_points", "completion_signal"},
            f"{label}.flow_topology",
        )
        text_object(
            template.get("first_run_strategy"),
            {"entry", "guidance", "success"},
            f"{label}.first_run_strategy",
        )
        expert = template.get("expert_path")
        if exact_keys(
            expert, {"accelerators", "bypasses"}, f"{label}.expert_path", errors
        ):
            grammar_rules(expert, {"accelerators", "bypasses"}, f"{label}.expert_path")
        text_object(
            template.get("recovery_pattern"),
            {"preserve", "explain", "resume"},
            f"{label}.recovery_pattern",
        )
        adaptive_rules = template.get("adaptive_rules")
        if not isinstance(adaptive_rules, list) or not adaptive_rules:
            errors.append(f"{label}.adaptive_rules must be a non-empty array")
        else:
            for rule_index, rule in enumerate(adaptive_rules):
                text_object(
                    rule,
                    {"when", "adapt", "preserve"},
                    f"{label}.adaptive_rules[{rule_index}]",
                )
    return errors


def validate_claims(
    items: Any,
    label: str,
    evidence_ids: set[str],
    errors: list[str],
    *,
    facts: bool = False,
) -> None:
    if not isinstance(items, list):
        errors.append(f"{label} must be an array")
        return
    for index, item in enumerate(items):
        item_label = f"{label}[{index}]"
        if not exact_keys(
            item, {"statement", "evidence_ids", "confidence"}, item_label, errors
        ):
            continue
        if not isinstance(item.get("statement"), str) or not item["statement"]:
            errors.append(f"{item_label}.statement must be non-empty")
        refs = string_list(
            item.get("evidence_ids"), f"{item_label}.evidence_ids", errors
        )
        if facts and not refs:
            errors.append(f"{item_label} is labeled fact but has no evidence_id")
        unknown = sorted(set(refs) - evidence_ids)
        if unknown:
            errors.append(
                f"{item_label} references unknown evidence: {', '.join(unknown)}"
            )
        score = item.get("confidence")
        if (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not 0 <= score <= 1
        ):
            errors.append(f"{item_label}.confidence must be in [0,1]")


def validate_target_state_matrix(
    value: Any,
    label: str,
    errors: list[str],
    *,
    allowed_targets: set[str],
    require_target_coverage: set[str] | None = None,
) -> None:
    if not isinstance(value, list):
        errors.append(f"{label} must be an array")
        return
    seen: set[tuple[str, str]] = set()
    seen_targets: set[str] = set()
    for index, cell in enumerate(value):
        item_label = f"{label}[{index}]"
        if not exact_keys(cell, {"target", "surface", "states"}, item_label, errors):
            continue
        target = cell.get("target")
        surface = cell.get("surface")
        if not isinstance(target, str) or target not in allowed_targets:
            errors.append(f"{item_label}.target is outside the declared delivery scope")
        else:
            seen_targets.add(target)
        if not isinstance(surface, str) or not surface.strip():
            errors.append(f"{item_label}.surface must be non-empty")
        states = string_list(
            cell.get("states"), f"{item_label}.states", errors, nonempty=True
        )
        if any(not state.strip() for state in states):
            errors.append(f"{item_label}.states must contain non-whitespace values")
        key = (str(target), str(surface))
        if key in seen:
            errors.append(f"duplicate target-state matrix cell: {target}/{surface}")
        seen.add(key)
    if require_target_coverage is not None and seen_targets != require_target_coverage:
        missing = sorted(require_target_coverage - seen_targets)
        extra = sorted(seen_targets - require_target_coverage)
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if extra:
            details.append("extra " + ", ".join(extra))
        errors.append(
            f"{label} must cover every current delivery target exactly"
            + (f" ({'; '.join(details)})" if details else "")
        )


def validate_delivery_scope_structure(value: Any, targets: list[str], *, inherited_coverage: bool = False) -> list[str]:
    errors: list[str] = []
    keys = {
        "kind",
        "delivery_targets",
        "deferred_targets",
        "affected_flows",
        "affected_matrix",
        "cross_target_impact",
        "release_claim",
    }
    if not exact_keys(value, keys, "context.delivery_scope", errors):
        return errors
    if value.get("kind") != "incremental":
        errors.append("context.delivery_scope.kind must be incremental")
    current = string_list(
        value.get("delivery_targets"),
        "context.delivery_scope.delivery_targets",
        errors,
        nonempty=True,
    )
    target_set = set(targets)
    if sorted(set(current) - target_set):
        errors.append("context.delivery_scope.delivery_targets contains non-project targets")
    if current != [target for target in targets if target in set(current)]:
        errors.append(
            "context.delivery_scope.delivery_targets must preserve project target order"
        )
    deferred = value.get("deferred_targets")
    deferred_order: list[str] = []
    if not isinstance(deferred, list):
        errors.append("context.delivery_scope.deferred_targets must be an array")
    else:
        for index, item in enumerate(deferred):
            label = f"context.delivery_scope.deferred_targets[{index}]"
            if not exact_keys(item, {"target", "reason"}, label, errors):
                continue
            target = item.get("target")
            if not isinstance(target, str) or target not in target_set:
                errors.append(f"{label}.target must be a project target")
            else:
                deferred_order.append(target)
            reason = item.get("reason")
            if not isinstance(reason, str) or len(reason.strip()) < 20:
                errors.append(f"{label}.reason must be substantive (at least 20 characters)")
        if len(deferred_order) != len(set(deferred_order)):
            errors.append("context.delivery_scope.deferred_targets must be unique")
    expected_deferred = [target for target in targets if target not in set(current)]
    if deferred_order != expected_deferred:
        errors.append(
            "context.delivery_scope.deferred_targets must exactly preserve every non-delivery project target"
        )
    affected_flows = string_list(
        value.get("affected_flows"),
        "context.delivery_scope.affected_flows",
        errors,
        nonempty=True,
    )
    if any(not item.strip() for item in affected_flows):
        errors.append("context.delivery_scope.affected_flows must be substantive")
    validate_target_state_matrix(
        value.get("affected_matrix"),
        "context.delivery_scope.affected_matrix",
        errors,
        allowed_targets=set(current),
        require_target_coverage=(None if inherited_coverage and value.get("cross_target_impact") == "target_isolated" else set(current)),
    )
    if not flattened_matrix(value.get("affected_matrix")):
        errors.append("context.delivery_scope.affected_matrix must declare changed/new cells")
    impact = value.get("cross_target_impact")
    if impact not in {"target_isolated", "shared"}:
        errors.append(
            "context.delivery_scope.cross_target_impact must be target_isolated or shared"
        )
    if impact == "shared" and current != targets:
        errors.append(
            "shared cross-target impact requires every project target in delivery_targets"
        )
    expected_claim = "product_wide" if current == targets else "scoped_only"
    if value.get("release_claim") != expected_claim:
        errors.append(
            f"context.delivery_scope.release_claim must be {expected_claim} for this target scope"
        )
    return errors


def validate_direction_extension_structure(value: Any) -> list[str]:
    errors: list[str] = []
    keys = {"schema_version", "strategy", "parent", "delta", "approval", "reuse"}
    if not exact_keys(value, keys, "context.direction_extension", errors):
        return errors
    if value.get("schema_version") not in {"uios.approved-direction-extension/v0.1", "uios.approved-direction-extension/v0.2"}:
        errors.append(
            "context.direction_extension.schema_version must be uios.approved-direction-extension/v0.1 or v0.2"
        )
    if value.get("strategy") != "approved_direction_extension":
        errors.append(
            "context.direction_extension.strategy must be approved_direction_extension"
        )
    parent = value.get("parent")
    parent_keys = {
        "run_id",
        "direction_lock_sha256",
        "context_sha256",
        "catalog_sha256",
        "style_fit_sha256",
        "design_package_sha256",
        "taxonomy_sha256",
        "design_review_sha256",
        "selected_candidate_id",
        "selection_sha256",
        "direction_signature_sha256",
    }
    if exact_keys(parent, parent_keys, "context.direction_extension.parent", errors):
        check_id(parent.get("run_id"), "context.direction_extension.parent.run_id", errors)
        check_id(
            parent.get("selected_candidate_id"),
            "context.direction_extension.parent.selected_candidate_id",
            errors,
        )
        for key in parent_keys - {"run_id", "selected_candidate_id"}:
            check_hash(parent.get(key), f"context.direction_extension.parent.{key}", errors)
    delta = value.get("delta")
    delta_keys = {
        "id",
        "summary",
        "rationale",
        "classifications",
        "visual_language_change",
        "layout_archetype_change",
        "affected_flows",
        "affected_matrix",
    }
    if exact_keys(delta, delta_keys, "context.direction_extension.delta", errors):
        check_id(delta.get("id"), "context.direction_extension.delta.id", errors)
        for key in ("summary", "rationale"):
            text = delta.get(key)
            if not isinstance(text, str) or len(text.strip()) < 20:
                errors.append(
                    f"context.direction_extension.delta.{key} must be substantive (at least 20 characters)"
                )
        classes = set(
            string_list(
                delta.get("classifications"),
                "context.direction_extension.delta.classifications",
                errors,
                nonempty=True,
            )
        )
        unknown = sorted(classes - EXTENSION_CLASSIFICATIONS)
        if unknown:
            errors.append(
                "context.direction_extension.delta.classifications contains unknown values: "
                + ", ".join(unknown)
            )
        for key in ("visual_language_change", "layout_archetype_change"):
            if not isinstance(delta.get(key), bool):
                errors.append(f"context.direction_extension.delta.{key} must be boolean")
        string_list(
            delta.get("affected_flows"),
            "context.direction_extension.delta.affected_flows",
            errors,
            nonempty=True,
        )
        # The target set is checked by delivery_scope; validate the shape here.
        validate_target_state_matrix(
            delta.get("affected_matrix"),
            "context.direction_extension.delta.affected_matrix",
            errors,
            allowed_targets={
                str(cell.get("target"))
                for cell in delta.get("affected_matrix", [])
                if isinstance(cell, dict) and isinstance(cell.get("target"), str)
            },
        )
    approval = value.get("approval")
    if exact_keys(
        approval,
        {"selected_by", "approved_at", "approval_note", "evidence_ref"},
        "context.direction_extension.approval",
        errors,
    ):
        selector = approval.get("selected_by")
        if not isinstance(selector, str) or not re.fullmatch(
            r"human-user:[a-z0-9][a-z0-9._-]*", selector.casefold()
        ):
            errors.append(
                "context.direction_extension.approval.selected_by must use human-user:<id>"
            )
        if parse_aware_timestamp(approval.get("approved_at")) is None:
            errors.append(
                "context.direction_extension.approval.approved_at must be an ISO timestamp with an explicit timezone"
            )
        note = approval.get("approval_note")
        if not isinstance(note, str) or len(note.strip()) < 20:
            errors.append(
                "context.direction_extension.approval.approval_note must preserve substantive explicit approval"
            )
        ref = approval.get("evidence_ref")
        if exact_keys(
            ref,
            {"path", "sha256", "size_bytes", "media_type", "source_tool"},
            "context.direction_extension.approval.evidence_ref",
            errors,
        ):
            check_hash(
                ref.get("sha256"),
                "context.direction_extension.approval.evidence_ref.sha256",
                errors,
            )
            if not isinstance(ref.get("path"), str) or not ref["path"].startswith(
                "objects/"
            ):
                errors.append(
                    "context.direction_extension.approval.evidence_ref.path must be a run CAS path"
                )
            if not isinstance(ref.get("size_bytes"), int) or isinstance(
                ref.get("size_bytes"), bool
            ) or ref["size_bytes"] <= 0:
                errors.append(
                    "context.direction_extension.approval.evidence_ref.size_bytes must be positive"
                )
            for key in ("media_type", "source_tool"):
                if not isinstance(ref.get(key), str) or not ref[key]:
                    errors.append(
                        f"context.direction_extension.approval.evidence_ref.{key} must be non-empty"
                    )
    reuse = value.get("reuse")
    if not isinstance(reuse, list) or not reuse:
        errors.append(
            "context.direction_extension.reuse must bind at least one unchanged parent artifact"
        )
    else:
        seen: set[str] = set()
        for index, item in enumerate(reuse):
            label = f"context.direction_extension.reuse[{index}]"
            if not exact_keys(
                item,
                {"artifact_id", "sha256", "targets", "surfaces", "states", "flows"},
                label,
                errors,
            ):
                continue
            artifact_id = item.get("artifact_id")
            if check_id(artifact_id, f"{label}.artifact_id", errors):
                if artifact_id in seen:
                    errors.append(f"duplicate reused artifact id: {artifact_id}")
                seen.add(artifact_id)
            check_hash(item.get("sha256"), f"{label}.sha256", errors)
            for key in ("targets", "surfaces", "states"):
                string_list(item.get(key), f"{label}.{key}", errors, nonempty=True)
            string_list(item.get("flows"), f"{label}.flows", errors)
    return errors


def validate_context(value: Any, project: dict[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    base_keys = {
        "schema_version",
        "run_id",
        "mode",
        "project",
        "targets",
        "audiences",
        "jobs",
        "brand",
        "content",
        "constraints",
        "evidence",
        "unknowns",
    }
    version = value.get("schema_version") if isinstance(value, dict) else None
    keys = (
        base_keys | {"delivery_scope", "direction_extension"}
        if version == "uios.design-context/v0.5"
        else base_keys
    )
    if not exact_keys(value, keys, "context", errors):
        return errors
    if version not in {"uios.design-context/v0.4", "uios.design-context/v0.5"}:
        errors.append(
            "context.schema_version must be uios.design-context/v0.4 or uios.design-context/v0.5"
        )
    check_id(value.get("run_id"), "context.run_id", errors)
    if value.get("mode") not in MODES:
        errors.append("context.mode is invalid")
    project_context = value.get("project")
    pkeys = {
        "id",
        "name",
        "product_class",
        "lifecycle",
        "trust_context",
        "contract_fingerprint",
    }
    if exact_keys(project_context, pkeys, "context.project", errors):
        for key in ("id", "name", "product_class", "lifecycle", "trust_context"):
            if (
                not isinstance(project_context.get(key), str)
                or not project_context[key]
            ):
                errors.append(f"context.project.{key} must be non-empty")
        check_hash(
            project_context.get("contract_fingerprint"),
            "context.project.contract_fingerprint",
            errors,
        )
        if project is not None and project_context.get(
            "contract_fingerprint"
        ) != project_fingerprint(project):
            errors.append("context project contract fingerprint is stale")
    targets = string_list(
        value.get("targets"), "context.targets", errors, nonempty=True
    )
    if project is not None and targets != project.get("targets"):
        errors.append("context.targets must exactly preserve project target order")
    if version == "uios.design-context/v0.5":
        if value.get("mode") == "mechanical":
            errors.append(
                "approved direction extensions cannot downgrade material work to mechanical"
            )
        errors.extend(validate_delivery_scope_structure(value.get("delivery_scope"), targets, inherited_coverage=inherits_parent_coverage(value)))
        errors.extend(
            validate_direction_extension_structure(value.get("direction_extension"))
        )
        scope = value.get("delivery_scope")
        extension = value.get("direction_extension")
        delta = extension.get("delta") if isinstance(extension, dict) else None
        if isinstance(scope, dict) and isinstance(delta, dict):
            if delta.get("affected_flows") != scope.get("affected_flows"):
                errors.append(
                    "direction extension affected_flows must exactly match delivery_scope"
                )
            if flattened_matrix(delta.get("affected_matrix")) != flattened_matrix(
                scope.get("affected_matrix")
            ):
                errors.append(
                    "direction extension affected_matrix must exactly match delivery_scope"
                )
    evidence = value.get("evidence")
    evidence_ids = unique_object_ids(evidence, "context.evidence", errors)
    for index, item in enumerate(evidence if isinstance(evidence, list) else []):
        label = f"context.evidence[{index}]"
        if not exact_keys(
            item, {"id", "kind", "locator", "captured_at", "sha256"}, label, errors
        ):
            continue
        if item.get("kind") not in {
            "conversation",
            "local_experience",
            "project_artifact",
            "user_research",
            "analytics",
            "official_guidance",
            "live_research",
        }:
            errors.append(f"{label}.kind is invalid")
        if not isinstance(item.get("locator"), str) or not item["locator"]:
            errors.append(f"{label}.locator must be non-empty")
        if not is_timestamp(item.get("captured_at")):
            errors.append(f"{label}.captured_at must be an ISO timestamp")
        check_hash(item.get("sha256"), f"{label}.sha256", errors)
    audiences = value.get("audiences")
    unique_object_ids(audiences, "context.audiences", errors)
    if not isinstance(audiences, list) or not audiences:
        errors.append("context.audiences must not be empty")
    for index, audience in enumerate(audiences if isinstance(audiences, list) else []):
        label = f"context.audiences[{index}]"
        if not exact_keys(
            audience, {"id", "name", "facts", "hypotheses", "unknowns"}, label, errors
        ):
            continue
        if not isinstance(audience.get("name"), str) or not audience["name"]:
            errors.append(f"{label}.name must be non-empty")
        validate_claims(
            audience.get("facts"), f"{label}.facts", evidence_ids, errors, facts=True
        )
        validate_claims(
            audience.get("hypotheses"), f"{label}.hypotheses", evidence_ids, errors
        )
        string_list(audience.get("unknowns"), f"{label}.unknowns", errors)
    string_list(value.get("jobs"), "context.jobs", errors, nonempty=True)
    for block_name in ("brand", "content", "constraints"):
        block = value.get(block_name)
        label = f"context.{block_name}"
        if not exact_keys(block, {"facts", "hypotheses", "unknowns"}, label, errors):
            continue
        validate_claims(
            block.get("facts"), f"{label}.facts", evidence_ids, errors, facts=True
        )
        validate_claims(
            block.get("hypotheses"), f"{label}.hypotheses", evidence_ids, errors
        )
        string_list(block.get("unknowns"), f"{label}.unknowns", errors)
    string_list(value.get("unknowns"), "context.unknowns", errors)
    return errors


def validate_research_bundle(
    repo: Path, run: Path, receipt: dict[str, Any], label: str, errors: list[str]
) -> None:
    """Bind a catalog source to real source bytes, a grounded run, and its independent review."""
    envelope_path = validate_cas_ref(
        repo,
        run,
        receipt.get("research_manifest_ref"),
        f"{label}.research_manifest_ref",
        errors,
    )
    envelope = parse_json_artifact(
        envelope_path, f"{label}.research_manifest_ref", errors
    )
    envelope_keys = {
        "schema_version",
        "publisher_id",
        "locator",
        "content_sha256",
        "source_id",
        "source_artifact_ref",
        "grounded_manifest_ref",
        "research_review_ref",
    }
    if not exact_keys(
        envelope, envelope_keys, f"{label}.research_manifest_ref payload", errors
    ):
        return
    if envelope.get("schema_version") != "uios.research-receipt/v0.4":
        errors.append(
            f"{label}.research_manifest_ref payload schema_version is invalid"
        )
    for key in ("publisher_id", "locator", "content_sha256"):
        if envelope.get(key) != receipt.get(key):
            errors.append(f"{label}.research_manifest_ref does not bind {key}")
    owner = publisher_owner(str(receipt.get("locator", "")))
    if not owner or normalized_identity(
        receipt.get("publisher_id")
    ) != normalized_identity(owner):
        errors.append(f"{label}.publisher_id does not match the owner of locator")

    source_path = validate_cas_ref(
        repo,
        run,
        envelope.get("source_artifact_ref"),
        f"{label}.source_artifact_ref",
        errors,
    )
    if source_path is not None and sha_file(source_path) != receipt.get(
        "content_sha256"
    ):
        errors.append(
            f"{label}.source_artifact_ref does not contain the claimed source bytes"
        )

    grounded_path = validate_cas_ref(
        repo,
        run,
        envelope.get("grounded_manifest_ref"),
        f"{label}.grounded_manifest_ref",
        errors,
    )
    grounded = parse_json_artifact(
        grounded_path, f"{label}.grounded_manifest_ref", errors
    )
    if (
        not isinstance(grounded, dict)
        or grounded.get("schema_version") != "uios.research/v0.2"
    ):
        errors.append(
            f"{label}.grounded_manifest_ref must contain uios.research/v0.2 JSON"
        )
        grounded = {}
    elif (
        grounded.get("verdict") != "grounded_proposal"
        or grounded.get("network_mode") != "live"
    ):
        errors.append(f"{label}.grounded_manifest_ref is not a live grounded proposal")
    source_id = envelope.get("source_id")
    sources = (
        grounded.get("sources", []) if isinstance(grounded.get("sources"), list) else []
    )
    matched = next(
        (
            item
            for item in sources
            if isinstance(item, dict) and item.get("id") == source_id
        ),
        None,
    )
    if matched is None:
        errors.append(
            f"{label}.grounded_manifest_ref does not contain source_id {source_id!r}"
        )
    else:
        expected_source = {
            "canonical_url": receipt.get("locator"),
            "publisher_id": receipt.get("publisher_id"),
            "content_sha256": receipt.get("content_sha256"),
            "artifact_sha256": receipt.get("content_sha256"),
            "retrieved_at": receipt.get("retrieved_at"),
        }
        for key, expected_value in expected_source.items():
            if matched.get(key) != expected_value:
                errors.append(f"{label}.grounded source does not bind {key}")
        retriever = matched.get("retriever", {})
        live_receipt = matched.get("live_receipt", {})
        if (
            matched.get("retrieval_mode") != "live"
            or retriever.get("mode") != "bundled-http"
        ):
            errors.append(
                f"{label}.grounded source was not captured by the bundled live retriever"
            )
        if (
            retriever.get("final_url") != receipt.get("locator")
            or live_receipt.get("status") != 200
        ):
            errors.append(
                f"{label}.grounded source lacks a matching successful live receipt"
            )
        if not matched.get("opened_full_page"):
            errors.append(f"{label}.grounded source is snippet-only")
        if (
            source_path is not None
            and matched.get("artifact_bytes") != source_path.stat().st_size
        ):
            errors.append(f"{label}.grounded source artifact size is stale")

    review_path = validate_cas_ref(
        repo,
        run,
        envelope.get("research_review_ref"),
        f"{label}.research_review_ref",
        errors,
    )
    review = parse_json_artifact(review_path, f"{label}.research_review_ref", errors)
    review_keys = {
        "schema_version",
        "manifest_path",
        "manifest_sha256",
        "context_sha256",
        "protected_snapshot_sha256",
        "reviewed_at",
        "verdict",
        "reviewer",
        "notes",
        "attestation",
    }
    if not exact_keys(
        review, review_keys, f"{label}.research_review_ref payload", errors
    ):
        return
    if (
        review.get("schema_version") != "uios.research-review/v0.2"
        or review.get("verdict") != "pass"
    ):
        errors.append(f"{label}.research_review_ref is not a passing research review")
    attestation = review.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {
        "key_id",
        "algorithm",
        "signature",
    }:
        errors.append(f"{label}.research_review_ref lacks local research attestation")
    else:
        key_path = (
            Path(
                os.environ.get(
                    "UIOS_DATA_HOME", Path.home() / ".codex" / "ui-quality-os"
                )
            ).expanduser()
            / "attestation"
            / "local-research-v1.key"
        )
        if key_path.is_symlink() or not key_path.is_file():
            errors.append(
                f"{label}.research_review_ref local attestation key is unavailable"
            )
        else:
            import hmac

            unsigned = {key: review[key] for key in review if key != "attestation"}
            payload = json.dumps(
                unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
            expected_signature = hmac.new(
                key_path.read_bytes(), payload, hashlib.sha256
            ).hexdigest()
            if (
                attestation.get("key_id") != "uios-local-research-v1"
                or attestation.get("algorithm") != "hmac-sha256"
                or not hmac.compare_digest(
                    str(attestation.get("signature", "")), expected_signature
                )
            ):
                errors.append(
                    f"{label}.research_review_ref local attestation is invalid"
                )
    if grounded_path is not None and review.get("manifest_sha256") != sha_file(
        grounded_path
    ):
        errors.append(
            f"{label}.research_review_ref does not bind the grounded manifest"
        )
    task = grounded.get("task", {}) if isinstance(grounded, dict) else {}
    if review.get("context_sha256") != task.get("context_sha256"):
        errors.append(f"{label}.research_review_ref context binding is stale")
    if review.get("protected_snapshot_sha256") != task.get("protected_snapshot_sha256"):
        errors.append(
            f"{label}.research_review_ref protected snapshot binding is stale"
        )
    if (
        not is_timestamp(review.get("reviewed_at"))
        or not isinstance(review.get("reviewer"), str)
        or not review["reviewer"]
    ):
        errors.append(f"{label}.research_review_ref reviewer metadata is invalid")


def validate_catalog(
    value: Any,
    context: dict[str, Any],
    taxonomy: dict[str, Any],
    repo: Path | None = None,
    run: Path | None = None,
) -> list[str]:
    errors: list[str] = []
    if not exact_keys(
        value,
        {"schema_version", "run_id", "bindings", "freshness", "entries"},
        "catalog",
        errors,
    ):
        return errors
    if value.get("schema_version") != "uios.style-catalog/v0.4":
        errors.append("catalog.schema_version must be uios.style-catalog/v0.4")
    if value.get("run_id") != context.get("run_id"):
        errors.append("catalog.run_id does not match context")
    bindings = value.get("bindings")
    if exact_keys(
        bindings, {"context_sha256", "taxonomy_sha256"}, "catalog.bindings", errors
    ):
        expected = {
            "context_sha256": sha_json(context),
            "taxonomy_sha256": sha_json(taxonomy),
        }
        for key, digest in expected.items():
            check_hash(bindings.get(key), f"catalog.bindings.{key}", errors)
            if bindings.get(key) != digest:
                errors.append(f"catalog binding {key} is stale")
    freshness = value.get("freshness")
    source_ids: set[str] = set()
    if exact_keys(
        freshness,
        {"status", "researched_at", "triggers", "source_receipts"},
        "catalog.freshness",
        errors,
    ):
        if freshness.get("status") not in {
            "not_required",
            "refresh_required",
            "current",
            "stale",
            "blocked",
        }:
            errors.append("catalog.freshness.status is invalid")
        researched_at = freshness.get("researched_at")
        if researched_at is not None and not is_timestamp(researched_at):
            errors.append(
                "catalog.freshness.researched_at must be null or ISO timestamp"
            )
        string_list(freshness.get("triggers"), "catalog.freshness.triggers", errors)
        receipts = freshness.get("source_receipts")
        source_ids = unique_object_ids(
            receipts, "catalog.freshness.source_receipts", errors
        )
        for index, receipt in enumerate(receipts if isinstance(receipts, list) else []):
            label = f"catalog.freshness.source_receipts[{index}]"
            if not exact_keys(
                receipt,
                {
                    "id",
                    "publisher_id",
                    "locator",
                    "retrieved_at",
                    "content_sha256",
                    "license",
                    "research_manifest_ref",
                },
                label,
                errors,
            ):
                continue
            check_id(receipt.get("publisher_id"), f"{label}.publisher_id", errors)
            if not isinstance(receipt.get("locator"), str) or not receipt["locator"]:
                errors.append(f"{label}.locator must be non-empty")
            if not is_timestamp(receipt.get("retrieved_at")):
                errors.append(f"{label}.retrieved_at must be an ISO timestamp")
            check_hash(receipt.get("content_sha256"), f"{label}.content_sha256", errors)
            if not isinstance(receipt.get("license"), str) or not receipt["license"]:
                errors.append(f"{label}.license must be non-empty")
            if repo is None or run is None:
                errors.append(
                    f"{label}.research_manifest_ref cannot be verified without a run root"
                )
            else:
                validate_research_bundle(repo, run, receipt, label, errors)
    entries = value.get("entries")
    unique_object_ids(entries, "catalog.entries", errors)
    axis_ids = {
        item.get("id") for item in taxonomy.get("axes", []) if isinstance(item, dict)
    }
    targets = set(context.get("targets", []))
    for index, entry in enumerate(entries if isinstance(entries, list) else []):
        label = f"catalog.entries[{index}]"
        keys = {
            "id",
            "kind",
            "display_name",
            "cluster_id",
            "vector",
            "structure",
            "suitable_contexts",
            "contraindications",
            "target_compatibility",
            "source_ids",
            "visual_evidence_refs",
            "license",
            "freshness",
        }
        if not exact_keys(entry, keys, label, errors):
            continue
        if entry.get("kind") not in {
            "visual_language",
            "layout_archetype",
            "interaction_composition",
            "motion_language",
            "asset_language",
        }:
            errors.append(f"{label}.kind is invalid")
        check_id(entry.get("cluster_id"), f"{label}.cluster_id", errors)
        if not isinstance(entry.get("display_name"), str) or not entry["display_name"]:
            errors.append(f"{label}.display_name must be non-empty")
        vector = entry.get("vector")
        if not isinstance(vector, dict) or not vector:
            errors.append(f"{label}.vector must not be empty")
        else:
            unknown_axes = sorted(set(vector) - axis_ids)
            if unknown_axes:
                errors.append(
                    f"{label}.vector has unknown axes: {', '.join(unknown_axes)}"
                )
            for axis, score in vector.items():
                if (
                    isinstance(score, bool)
                    or not isinstance(score, (int, float))
                    or not 0 <= score <= 1
                ):
                    errors.append(f"{label}.vector.{axis} must be in [0,1]")
        for key in ("structure", "suitable_contexts", "contraindications"):
            string_list(entry.get(key), f"{label}.{key}", errors)
        compatibility = entry.get("target_compatibility")
        if not isinstance(compatibility, dict) or set(compatibility) != targets:
            errors.append(
                f"{label}.target_compatibility must cover every context target exactly"
            )
        elif any(
            status not in {"native", "adaptable", "poor", "unknown"}
            for status in compatibility.values()
        ):
            errors.append(f"{label}.target_compatibility contains invalid status")
        refs = string_list(
            entry.get("source_ids"), f"{label}.source_ids", errors, nonempty=True
        )
        missing = sorted(set(refs) - source_ids)
        if missing:
            errors.append(
                f"{label} references unknown source receipts: {', '.join(missing)}"
            )
        visual_refs = entry.get("visual_evidence_refs")
        if not isinstance(visual_refs, list):
            errors.append(f"{label}.visual_evidence_refs must be an array")
        elif repo is not None and run is not None:
            for ref_index, ref in enumerate(visual_refs):
                ref_label = f"{label}.visual_evidence_refs[{ref_index}]"
                evidence_path = validate_cas_ref(repo, run, ref, ref_label, errors)
                if evidence_path is not None and not str(
                    ref.get("media_type", "")
                ).startswith(("image/", "text/html")):
                    errors.append(
                        f"{ref_label}.media_type must be image/* or text/html"
                    )
        elif visual_refs:
            errors.append(
                f"{label}.visual_evidence_refs cannot be verified without a run root"
            )
        if not isinstance(entry.get("license"), str) or not entry["license"]:
            errors.append(f"{label}.license must be non-empty")
        if entry.get("freshness") not in {"current", "stale", "unknown"}:
            errors.append(f"{label}.freshness is invalid")
    return errors


def capability_summary(style_fit: Any) -> dict[str, Any]:
    """Projection only: callers must validate the style fit and its bound evidence."""
    stage = style_fit.get("capability_stage") if isinstance(style_fit, dict) else None
    if not isinstance(stage, dict):
        return {"scope": "design_handoff", "stage_sha256": None, "release_blockers": []}
    return {
        "scope": "implementation_only",
        "stage_sha256": sha_json(stage),
        "release_blockers": stage.get("runtime_obligations", []),
    }


def validate_capability_stage(
    style_fit: dict[str, Any],
    context: dict[str, Any],
    *,
    repo: Path | None,
    run: Path | None,
) -> list[str]:
    """Authorize remediation work, never reinterpret a runtime unknown/fail as pass.

    Existing hard-gate observations stay intact. Only design-sufficient,
    evidence-bound runtime gaps may enter an implementation-only review.
    Licensing and safety/trust are never deferrable by this route.
    """
    errors: list[str] = []
    stage = style_fit.get("capability_stage")
    if not exact_keys(stage, {
        "schema_version", "scope", "project_targets", "implementation_targets",
        "design_assessments", "runtime_obligations", "release_policy",
    }, "capability_stage", errors):
        return errors
    if stage.get("schema_version") != "uios.capability-stage/v0.1":
        errors.append("capability_stage.schema_version must be uios.capability-stage/v0.1")
    if stage.get("scope") != "implementation_only" or stage.get("release_policy") != "blocked_until_new_reviewed_design":
        errors.append("capability_stage must be implementation_only with release blocked until a new reviewed design")
    if context.get("mode") == "mechanical":
        errors.append("capability staging is material work; mechanical mode is forbidden")
    if stage.get("project_targets") != context.get("targets"):
        errors.append("capability_stage.project_targets must preserve all product targets")
    targets = delivery_targets(context)
    if stage.get("implementation_targets") != targets:
        errors.append("capability_stage.implementation_targets must preserve the entire delivery scope")
    if repo is None or run is None:
        errors.append("capability_stage requires run-bound CAS evidence validation")

    def evidence(refs: Any, label: str) -> None:
        if not isinstance(refs, list) or not refs:
            errors.append(f"{label} must contain content-addressed evidence")
            return
        if repo is not None and run is not None:
            for i, ref in enumerate(refs):
                validate_cas_ref(repo, run, ref, f"{label}[{i}]", errors)

    def substantive(item: dict[str, Any], names: tuple[str, ...], label: str) -> None:
        for name in names:
            text = item.get(name)
            if not isinstance(text, str) or len(text.strip()) < 20:
                errors.append(f"{label}.{name} must be substantive (at least 20 characters)")

    raw_gates = style_fit.get("hard_gates", [])
    gates = {g.get("id"): g.get("status") for g in raw_gates if isinstance(g, dict)} if isinstance(raw_gates, list) else {}
    unresolved = {name for name, status in gates.items() if status in {"unknown", "fail"}}
    eligible = {"accessibility", "platform_native", "performance"}
    if not unresolved or not unresolved.issubset(eligible):
        errors.append("capability staging requires unresolved runtime gates only; licensing/safety or an empty plan cannot be staged")

    assessments = stage.get("design_assessments")
    seen_assessments: set[str] = set()
    for i, item in enumerate(assessments if isinstance(assessments, list) else []):
        label = f"capability_stage.design_assessments[{i}]"
        if not exact_keys(item, {"gate", "status", "targets", "rationale", "evidence_refs"}, label, errors):
            continue
        gate = item.get("gate")
        if not isinstance(gate, str) or gate not in unresolved or gate in seen_assessments:
            errors.append(f"{label}.gate must uniquely identify an unresolved eligible gate")
        else:
            seen_assessments.add(gate)
        if item.get("status") != "pass" or item.get("targets") != targets:
            errors.append(f"{label} must pass design-side assessment for every implementation target")
        substantive(item, ("rationale",), label)
        evidence(item.get("evidence_refs"), f"{label}.evidence_refs")
    if not isinstance(assessments, list) or seen_assessments != unresolved:
        errors.append("capability_stage.design_assessments must exactly cover unresolved gates")

    obligations = stage.get("runtime_obligations")
    ids: set[str] = set()
    by_gate: dict[str, list[str]] = {}
    if not isinstance(obligations, list) or not obligations:
        errors.append("capability_stage.runtime_obligations must be non-empty")
    for i, item in enumerate(obligations if isinstance(obligations, list) else []):
        label = f"capability_stage.runtime_obligations[{i}]"
        if not exact_keys(item, {
            "id", "gate", "target", "kind", "status", "stack", "source_url",
            "observed_at", "description", "owner", "remediation", "verification",
            "evidence_refs",
        }, label, errors):
            continue
        oid = item.get("id")
        if check_id(oid, f"{label}.id", errors):
            if oid in ids:
                errors.append(f"{label}.id is duplicated")
            ids.add(oid)
        gate, status = item.get("gate"), item.get("status")
        if not isinstance(gate, str) or gate not in unresolved or gate not in eligible:
            errors.append(f"{label}.gate must preserve an unresolved eligible hard gate")
        else:
            by_gate.setdefault(gate, []).append(status)
        if item.get("target") not in targets:
            errors.append(f"{label}.target must be a current implementation target")
        if not isinstance(status, str) or status not in {"unsupported", "unverified"}:
            errors.append(f"{label}.status cannot claim pass, supported, or not_applicable")
        kind = item.get("kind")
        if not isinstance(kind, str) or kind not in {"framework_capability", "runtime_validation", "reference_fallback"}:
            errors.append(f"{label}.kind is invalid")
        if kind == "reference_fallback" and (gate != "platform_native" or status != "unverified"):
            errors.append(f"{label} reference fallback must remain platform_native/unverified")
        url = item.get("source_url")
        if not isinstance(url, str) or not urlparse(url).netloc or urlparse(url).scheme != "https":
            errors.append(f"{label}.source_url must identify the current HTTPS authority")
        observed = parse_aware_timestamp(item.get("observed_at"))
        if observed is None or observed > datetime.now(timezone.utc):
            errors.append(f"{label}.observed_at must be a non-future timezone-qualified timestamp")
        for key in ("stack", "owner"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                errors.append(f"{label}.{key} must be non-empty")
        substantive(item, ("description", "remediation", "verification"), label)
        evidence(item.get("evidence_refs"), f"{label}.evidence_refs")
    if set(by_gate) != unresolved:
        errors.append("capability_stage.runtime_obligations must explain every unresolved gate")
    for gate, statuses in by_gate.items():
        expected = "fail" if "unsupported" in statuses else "unknown"
        if gates.get(gate) != expected:
            errors.append(f"hard gate {gate} must remain {expected}; runtime obligations are not passes")
    return errors


def validate_style_fit(
    value: Any,
    context: dict[str, Any],
    catalog: dict[str, Any],
    taxonomy: dict[str, Any],
    *,
    quality_gates: bool = True,
    repo: Path | None = None,
    run: Path | None = None,
) -> list[str]:
    errors: list[str] = []
    keys = {
        "schema_version",
        "run_id",
        "mode",
        "bindings",
        "hard_gates",
        "candidates",
        "selection",
        "rejections",
        "unknowns",
    }
    staged = isinstance(value, dict) and value.get("schema_version") == "uios.style-fit/v0.5"
    if staged:
        keys.add("capability_stage")
    if not exact_keys(value, keys, "style_fit", errors):
        return errors
    if value.get("schema_version") not in {"uios.style-fit/v0.4", "uios.style-fit/v0.5"}:
        errors.append("style_fit.schema_version must be uios.style-fit/v0.4 or v0.5")
    if value.get("run_id") != context.get("run_id") or value.get("mode") != context.get(
        "mode"
    ):
        errors.append("style_fit run_id/mode does not match context")
    bindings = value.get("bindings")
    if exact_keys(
        bindings,
        {"context_sha256", "catalog_sha256", "taxonomy_sha256"},
        "style_fit.bindings",
        errors,
    ):
        expected = {
            "context_sha256": sha_json(context),
            "catalog_sha256": sha_json(catalog),
            "taxonomy_sha256": sha_json(taxonomy),
        }
        for key, digest in expected.items():
            check_hash(bindings.get(key), f"style_fit.bindings.{key}", errors)
            if bindings.get(key) != digest:
                errors.append(f"style_fit binding {key} is stale")
    hard_gates = value.get("hard_gates")
    stage_errors = (
        validate_capability_stage(value, context, repo=repo, run=run) if staged else []
    )
    errors.extend(stage_errors)
    staged_gates = {
        item["gate"] for item in value["capability_stage"]["design_assessments"]
    } if staged and not stage_errors else set()
    gate_ids = unique_object_ids(hard_gates, "style_fit.hard_gates", errors)
    if gate_ids != HARD_GATE_IDS:
        errors.append(
            "style_fit.hard_gates must contain accessibility, platform_native, licensing, safety_trust, and performance"
        )
    for index, gate in enumerate(hard_gates if isinstance(hard_gates, list) else []):
        label = f"style_fit.hard_gates[{index}]"
        if not exact_keys(
            gate, {"id", "status", "evidence", "rationale"}, label, errors
        ):
            continue
        if gate.get("status") not in {"pass", "fail", "unknown", "not_applicable"}:
            errors.append(f"{label}.status is invalid")
        string_list(gate.get("evidence"), f"{label}.evidence", errors)
        if not isinstance(gate.get("rationale"), str) or not gate["rationale"]:
            errors.append(f"{label}.rationale must be non-empty")
        if (
            quality_gates
            and value.get("mode") != "mechanical"
            and gate.get("status") not in {"pass", "not_applicable"}
            and gate.get("id") not in staged_gates
        ):
            errors.append(f"hard gate {gate.get('id')} is not resolved")
    candidates = value.get("candidates")
    candidate_ids = unique_object_ids(candidates, "style_fit.candidates", errors)
    pack_ids = {
        item.get("id")
        for item in taxonomy.get("style_packs", [])
        if isinstance(item, dict)
    }
    template_ids = {
        item.get("id")
        for item in taxonomy.get("experience_templates", [])
        if isinstance(item, dict)
    }
    catalog_ids = {
        item.get("id") for item in catalog.get("entries", []) if isinstance(item, dict)
    }
    context_targets = set(context.get("targets", []))
    for index, candidate in enumerate(
        candidates if isinstance(candidates, list) else []
    ):
        label = f"style_fit.candidates[{index}]"
        ckeys = {
            "id",
            "display_name",
            "base_style_pack_id",
            "modifier_ids",
            "experience_template_id",
            "catalog_entry_ids",
            "why_fit",
            "why_not",
            "unknowns",
            "current_source_ids",
            "historical_experience_ids",
            "rationale",
            "tradeoffs",
            "confidence",
            "target_mappings",
        }
        if not exact_keys(candidate, ckeys, label, errors):
            continue
        if candidate.get("base_style_pack_id") not in pack_ids:
            errors.append(f"{label}.base_style_pack_id is unknown")
        modifiers = string_list(
            candidate.get("modifier_ids"), f"{label}.modifier_ids", errors
        )
        if len(modifiers) > 2:
            errors.append(f"{label}.modifier_ids may contain at most two influences")
        if sorted(set(modifiers) - pack_ids):
            errors.append(f"{label}.modifier_ids references unknown style packs")
        if candidate.get("experience_template_id") not in template_ids:
            errors.append(f"{label}.experience_template_id is unknown")
        entry_refs = string_list(
            candidate.get("catalog_entry_ids"), f"{label}.catalog_entry_ids", errors
        )
        if sorted(set(entry_refs) - catalog_ids):
            errors.append(
                f"{label}.catalog_entry_ids references unknown catalog entries"
            )
        for key in ("display_name", "rationale"):
            if not isinstance(candidate.get(key), str) or not candidate[key]:
                errors.append(f"{label}.{key} must be non-empty")
        string_list(
            candidate.get("tradeoffs"), f"{label}.tradeoffs", errors, nonempty=True
        )
        if not isinstance(candidate.get("why_fit"), str) or not candidate["why_fit"]:
            errors.append(f"{label}.why_fit must be non-empty")
        if not isinstance(candidate.get("why_not"), str) or not candidate["why_not"]:
            errors.append(
                f"{label}.why_not must name contraindications or rejected contexts"
            )
        string_list(candidate.get("unknowns"), f"{label}.unknowns", errors)
        source_refs = string_list(
            candidate.get("current_source_ids"), f"{label}.current_source_ids", errors
        )
        known_sources = {
            receipt.get("id")
            for receipt in catalog.get("freshness", {}).get("source_receipts", [])
            if isinstance(receipt, dict)
        }
        if sorted(set(source_refs) - known_sources):
            errors.append(
                f"{label}.current_source_ids references unknown current research"
            )
        if quality_gates and value.get("mode") != "mechanical" and not source_refs:
            errors.append(
                f"{label}.current_source_ids must identify current research independently from historical experience"
            )
        string_list(
            candidate.get("historical_experience_ids"),
            f"{label}.historical_experience_ids",
            errors,
        )
        confidence = candidate.get("confidence")
        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not 0 <= confidence <= 1
        ):
            errors.append(f"{label}.confidence must be in [0,1]")
        mappings = candidate.get("target_mappings")
        if not isinstance(mappings, dict) or set(mappings) != context_targets:
            errors.append(
                f"{label}.target_mappings must cover every context target exactly"
            )
        else:
            for target, mapping in mappings.items():
                map_label = f"{label}.target_mappings.{target}"
                if not exact_keys(
                    mapping,
                    {"platform_profile", "adaptations", "protected_intent"},
                    map_label,
                    errors,
                ):
                    continue
                if (
                    not isinstance(mapping.get("platform_profile"), str)
                    or not mapping["platform_profile"]
                ):
                    errors.append(f"{map_label}.platform_profile must be non-empty")
                string_list(
                    mapping.get("adaptations"), f"{map_label}.adaptations", errors
                )
                string_list(
                    mapping.get("protected_intent"),
                    f"{map_label}.protected_intent",
                    errors,
                    nonempty=True,
                )
    selection = value.get("selection")
    if exact_keys(
        selection,
        {
            "status",
            "selected_candidate_id",
            "selected_by",
            "selected_at",
            "approval_note",
        },
        "style_fit.selection",
        errors,
    ):
        status_value = selection.get("status")
        if status_value not in {"pending", "selected", "not_required"}:
            errors.append("style_fit.selection.status is invalid")
        if status_value == "selected":
            if selection.get("selected_candidate_id") not in candidate_ids:
                errors.append("style_fit.selection references an unknown candidate")
            if (
                not isinstance(selection.get("selected_by"), str)
                or not selection["selected_by"]
            ):
                errors.append(
                    "style_fit.selection.selected_by must identify the human selector"
                )
            elif not re.fullmatch(
                r"human-user:[a-z0-9][a-z0-9._-]*", selection["selected_by"].casefold()
            ):
                errors.append(
                    "style_fit.selection.selected_by must use human-user:<id>"
                )
            if not is_timestamp(selection.get("selected_at")):
                errors.append(
                    "style_fit.selection.selected_at must be an ISO timestamp"
                )
            if (
                not isinstance(selection.get("approval_note"), str)
                or not selection["approval_note"]
            ):
                errors.append("style_fit.selection.approval_note must be non-empty")
            elif len(selection["approval_note"].strip()) < 20:
                errors.append(
                    "style_fit.selection.approval_note must preserve substantive explicit selection rationale"
                )
        elif any(
            selection.get(key) is not None
            for key in (
                "selected_candidate_id",
                "selected_by",
                "selected_at",
                "approval_note",
            )
        ):
            errors.append("non-selected style_fit selection fields must be null")
        if value.get("mode") == "mechanical" and status_value != "not_required":
            errors.append("mechanical mode selection must be not_required")
        if (
            quality_gates
            and value.get("mode") != "mechanical"
            and status_value != "selected"
        ):
            errors.append("material design requires explicit human style selection")
        if quality_gates and status_value == "selected" and any(
            gate.get("status") in {"unknown", "fail"}
            and gate.get("id") not in staged_gates
            for gate in (hard_gates or [])
            if isinstance(gate, dict)
        ):
            errors.append(
                "style direction cannot be selected while a hard gate is unknown or failed"
            )
    rejections = value.get("rejections")
    if not isinstance(rejections, list):
        errors.append("style_fit.rejections must be an array")
    else:
        for index, rejection in enumerate(rejections):
            label = f"style_fit.rejections[{index}]"
            if not exact_keys(rejection, {"candidate_id", "reason"}, label, errors):
                continue
            if rejection.get("candidate_id") not in candidate_ids:
                errors.append(f"{label}.candidate_id is unknown")
            if not isinstance(rejection.get("reason"), str) or not rejection["reason"]:
                errors.append(f"{label}.reason must be non-empty")
    string_list(value.get("unknowns"), "style_fit.unknowns", errors)
    return errors


def validate_artifact_path(
    repo: Path, run: Path, artifact: dict[str, Any], label: str, errors: list[str]
) -> None:
    rel = artifact.get("path")
    digest = artifact.get("sha256")
    if not isinstance(rel, str) or "\\" in rel:
        errors.append(f"{label}.path is invalid")
        return
    candidate = PurePosixPath(rel)
    if candidate.is_absolute() or ".." in candidate.parts or "." in candidate.parts:
        errors.append(f"{label}.path is unsafe")
        return
    if not check_hash(digest, f"{label}.sha256", errors):
        return
    expected = f"objects/{digest[:2]}/{digest}"
    if rel != expected:
        errors.append(f"{label}.path is not canonical CAS path {expected}")
        return
    path = run.joinpath(*candidate.parts)
    try:
        ensure_internal_file(repo, path)
    except DeliveryError as exc:
        errors.append(str(exc))
        return
    if sha_file(path) != digest:
        errors.append(f"{label} artifact hash mismatch")
    size = artifact.get("size_bytes")
    if (
        not isinstance(size, int)
        or isinstance(size, bool)
        or size <= 0
        or path.stat().st_size != size
    ):
        errors.append(f"{label}.size_bytes is stale or invalid")


def png_ihdr_dimensions(path: Path) -> tuple[int, int]:
    """Decode and CRC-check the mandatory first PNG IHDR chunk."""
    raw = path.read_bytes()
    signature = b"\x89PNG\r\n\x1a\n"
    if len(raw) < 33 or raw[:8] != signature:
        raise DeliveryError("reference preview is not a complete PNG")
    length = int.from_bytes(raw[8:12], "big")
    kind = raw[12:16]
    if length != 13 or kind != b"IHDR":
        raise DeliveryError(
            "reference preview PNG must begin with one canonical IHDR chunk"
        )
    payload = raw[16:29]
    expected_crc = int.from_bytes(raw[29:33], "big")
    if zlib.crc32(kind + payload) & 0xFFFFFFFF != expected_crc:
        raise DeliveryError("reference preview PNG IHDR CRC is invalid")
    width, height = (
        int.from_bytes(payload[:4], "big"),
        int.from_bytes(payload[4:8], "big"),
    )
    if width < 1 or height < 1:
        raise DeliveryError("reference preview PNG IHDR dimensions must be positive")
    return width, height


def validate_cas_ref(
    repo: Path,
    run: Path,
    value: Any,
    label: str,
    errors: list[str],
    *,
    require_source_tool: bool = True,
) -> Path | None:
    keys = {"path", "sha256", "size_bytes", "media_type"} | (
        {"source_tool"} if require_source_tool else set()
    )
    if not exact_keys(value, keys, label, errors):
        return None
    if require_source_tool and (
        not isinstance(value.get("source_tool"), str) or not value["source_tool"]
    ):
        errors.append(f"{label}.source_tool must be non-empty")
    if not isinstance(value.get("media_type"), str) or not value["media_type"]:
        errors.append(f"{label}.media_type must be non-empty")
    validate_artifact_path(repo, run, value, label, errors)
    rel = value.get("path")
    if not isinstance(rel, str) or not rel.startswith("objects/"):
        return None
    path = run.joinpath(*PurePosixPath(rel).parts)
    return path if path.is_file() and not path.is_symlink() else None


def parse_json_artifact(path: Path | None, label: str, errors: list[str]) -> Any:
    if path is None:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"{label} must contain valid UTF-8 JSON: {exc}")
        return None


def normalized_identity(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def identity_subject(value: Any) -> str:
    text = str(value or "").casefold()
    for prefix in ("human-user:", "human-designer:", "independent-agent:"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    return normalized_identity(text)


def publisher_owner(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    groups = {
        "apple": {"apple.com"},
        "google": {
            "google.com",
            "google.dev",
            "android.com",
            "material.io",
            "design.google",
            "chromium.org",
            "chrome.com",
        },
        "microsoft": {"microsoft.com", "microsoft.design"},
        "mozilla": {"mozilla.org"},
        "w3c": {"w3.org"},
        "figma": {"figma.com"},
        "storybook": {"storybook.js.org"},
    }
    for owner, domains in groups.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return owner
    parts = [part for part in host.split(".") if part]
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def looks_like_placeholder_text(text: str) -> bool:
    return bool(
        re.search(
            r"\b(todo|tbd|fixme|placeholder|lorem ipsum|self[- ]assert(?:ed|ion)?)\b",
            text,
            re.IGNORECASE,
        )
    )


def read_artifact_text(path: Path | None, label: str, errors: list[str]) -> str | None:
    if path is None:
        return None
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        errors.append(f"{label} must be UTF-8 text for semantic validation")
        return None


def has_dtcg_value(value: Any) -> bool:
    if isinstance(value, dict):
        if "$value" in value:
            return True
        return any(has_dtcg_value(child) for child in value.values())
    if isinstance(value, list):
        return any(has_dtcg_value(child) for child in value)
    return False


def count_dtcg_values(value: Any) -> int:
    if isinstance(value, dict):
        return (1 if "$value" in value else 0) + sum(
            count_dtcg_values(child) for child in value.values()
        )
    if isinstance(value, list):
        return sum(count_dtcg_values(child) for child in value)
    return 0


def validate_handoff_semantics(
    kind: str, path: Path | None, context: dict[str, Any], label: str, errors: list[str]
) -> None:
    machine_kinds = {
        "design_tokens",
        "component_code_map",
        "platform_mapping",
        "asset_license_manifest",
        "responsive_spec",
        "accessibility_spec",
        "focus_input_spec",
        "deviation_log",
    }
    if kind not in machine_kinds:
        return
    data = parse_json_artifact(path, label, errors)
    if not isinstance(data, dict):
        if data is not None:
            errors.append(f"{label} must contain a JSON object")
        return
    if looks_like_placeholder_text(json.dumps(data, ensure_ascii=False)):
        errors.append(f"{label} contains placeholder or self-asserted content")
    if kind == "design_tokens":
        declared = str(data.get("format", "")).lower().replace(" ", "")
        if not has_dtcg_value(data) and "dtcg2025.10" not in declared:
            errors.append(
                f"{label} must contain at least one DTCG $value token or declare format DTCG 2025.10"
            )
        if count_dtcg_values(data) < 5:
            errors.append(
                f"{label} must provide a substantive semantic DTCG token delta"
            )
    elif kind == "component_code_map":
        components = data.get("components")
        if not isinstance(components, (list, dict)) or not components:
            errors.append(f"{label} must declare a non-empty components map")
        elif isinstance(components, dict):
            for component_id, mapping in components.items():
                if not isinstance(mapping, dict) or not mapping.get("design"):
                    errors.append(
                        f"{label} component {component_id!r} must bind an exact design reference"
                    )
                    continue
                for target in context.get("targets", []):
                    if not mapping.get(target):
                        errors.append(
                            f"{label} component {component_id!r} lacks code mapping for {target}"
                        )
    elif kind == "platform_mapping":
        mappings = data.get("targets")
        if not isinstance(mappings, dict) or set(mappings) != set(
            context.get("targets", [])
        ):
            errors.append(f"{label} must map every context target exactly")
        else:
            for target, mapping in mappings.items():
                if (
                    not isinstance(mapping, dict)
                    or not mapping.get("navigation")
                    or not mapping.get("input")
                ):
                    errors.append(
                        f"{label} target {target!r} needs concrete navigation and input mappings"
                    )
    elif kind == "asset_license_manifest":
        assets = data.get("assets")
        if not (
            (isinstance(assets, list) and assets)
            or data.get("no_external_assets") is True
        ):
            errors.append(
                f"{label} must list licensed assets or explicitly set no_external_assets=true"
            )
        elif isinstance(assets, list):
            for index, asset in enumerate(assets):
                if not isinstance(asset, dict) or not all(
                    asset.get(key) for key in ("id", "source", "license")
                ):
                    errors.append(
                        f"{label} asset[{index}] must bind id, source, and license"
                    )
    elif kind == "responsive_spec":
        if not data.get("breakpoints") and not data.get("adaptive_strategies"):
            errors.append(f"{label} must declare breakpoints or adaptive_strategies")
    elif kind == "accessibility_spec":
        if not isinstance(data.get("checks"), list) or len(data["checks"]) < 5:
            errors.append(
                f"{label} must declare at least five concrete accessibility checks"
            )
    elif kind == "focus_input_spec":
        if (
            not isinstance(data.get("focus_order"), list)
            or len(data["focus_order"]) < 3
        ):
            errors.append(f"{label} must declare a concrete multi-step focus_order")
        if (
            not isinstance(data.get("input_methods"), list)
            or len(data["input_methods"]) < 2
        ):
            errors.append(f"{label} must declare all relevant input_methods")
    elif kind == "deviation_log":
        if not isinstance(data.get("deviations"), list):
            errors.append(f"{label} must explicitly contain a deviations array")
        if not isinstance(data.get("policy"), str) or len(data["policy"].strip()) < 40:
            errors.append(f"{label} must define a substantive deviation policy")


def validate_design_artifact_semantics(
    kind: str, path: Path | None, media_type: str, label: str, errors: list[str]
) -> None:
    """Reject artifacts whose declared role is contradicted by their actual bytes."""
    if path is None:
        return
    if kind == "high_fidelity_source":
        allowed = {
            "image/svg+xml",
            "text/html",
            "application/x-figma",
            "application/x-penpot",
        }
        if media_type not in allowed:
            errors.append(
                f"{label} editable high_fidelity_source must be SVG, HTML, Figma, or Penpot—not {media_type!r}"
            )
        if media_type == "image/svg+xml":
            text = read_artifact_text(path, label, errors)
            if text is not None:
                lowered = text.lower()
                drawing_nodes = len(
                    re.findall(
                        r"<(path|rect|circle|ellipse|line|polyline|polygon|text|image|g)\b",
                        lowered,
                    )
                )
                if "<svg" not in lowered or not re.search(
                    r"\b(viewbox|width)\s*=", lowered
                ):
                    errors.append(f"{label} does not contain a sized SVG document")
                if len(text.encode("utf-8")) < 600 or drawing_nodes < 6:
                    errors.append(
                        f"{label} SVG is too insubstantial to be a high-fidelity frame"
                    )
        elif media_type == "text/html":
            text = read_artifact_text(path, label, errors)
            if text is not None:
                lowered = text.lower()
                if "<html" not in lowered and "<!doctype html" not in lowered:
                    errors.append(f"{label} does not contain an HTML document")
                if len(text.encode("utf-8")) < 1000 or "<style" not in lowered:
                    errors.append(
                        f"{label} HTML is too insubstantial to be a high-fidelity frame"
                    )
    elif kind == "rendered_preview":
        allowed_prefixes = ("image/png", "image/jpeg", "image/webp", "image/svg+xml")
        if media_type not in allowed_prefixes:
            errors.append(
                f"{label} rendered_preview must be a rendered image—not {media_type!r}"
            )
        else:
            raw = path.read_bytes()
            valid = (
                (media_type == "image/png" and raw.startswith(b"\x89PNG\r\n\x1a\n"))
                or (media_type == "image/jpeg" and raw.startswith(b"\xff\xd8\xff"))
                or (
                    media_type == "image/webp"
                    and len(raw) >= 12
                    and raw[:4] == b"RIFF"
                    and raw[8:12] == b"WEBP"
                )
                or (
                    media_type == "image/svg+xml"
                    and b"<svg" in raw[:4096].lower()
                    and len(raw) >= 300
                )
            )
            if not valid:
                errors.append(
                    f"{label} bytes do not match a substantive {media_type} preview"
                )
    elif kind == "interactive_prototype":
        if media_type not in {"text/html", "application/javascript"}:
            errors.append(
                f"{label} executable prototype must be HTML or JavaScript—not {media_type!r}"
            )
        text = read_artifact_text(path, label, errors)
        if text is not None:
            lowered = text.lower()
            has_control = (
                bool(re.search(r"<(button|a|input|select|textarea)\b", lowered))
                or 'role="button"' in lowered
                or "role='button'" in lowered
            )
            has_behavior = bool(
                re.search(
                    r"addEventListener\s*\(|onclick\s*=|onchange\s*=|<script\b",
                    text,
                    re.IGNORECASE,
                )
            )
            if len(text.encode("utf-8")) < 800 or not has_control or not has_behavior:
                errors.append(
                    f"{label} executable prototype lacks a real interactive control or behavior"
                )


def validate_text_spec(
    kind: str, path: Path | None, label: str, errors: list[str]
) -> None:
    requirements = {
        "state_transition_spec": (180, ("state", "focus", "error")),
        "motion_spec": (180, ("motion", "ms", "purpose")),
        "reduced_motion_spec": (160, ("reduced", "motion", "meaning")),
        "copy_state_spec": (180, ("state", "error", "action")),
        "acceptance_spec": (240, ("acceptance", "flow", "evidence")),
        "design_rationale": (220, ("rationale", "task", "target")),
    }
    if kind not in requirements:
        return
    text = read_artifact_text(path, label, errors)
    if text is None:
        return
    minimum, terms = requirements[kind]
    lowered = text.casefold()
    if len(text.strip()) < minimum or looks_like_placeholder_text(text):
        errors.append(
            f"{label} is placeholder or too short for an implementation handoff"
        )
    missing = [term for term in terms if term not in lowered]
    if missing:
        errors.append(f"{label} is missing required semantics: {', '.join(missing)}")


def validate_prototype_manifest(
    repo: Path,
    run: Path,
    value: Any,
    artifact_flows: set[str],
    prototype_path: Path | None,
    label: str,
    errors: list[str],
) -> set[str]:
    path = validate_cas_ref(
        repo,
        run,
        value,
        f"{label}.prototype_manifest",
        errors,
        require_source_tool=True,
    )
    manifest = parse_json_artifact(path, f"{label}.prototype_manifest", errors)
    if not isinstance(manifest, dict):
        return set()
    prototype_text = read_artifact_text(prototype_path, label, errors) or ""
    if manifest.get("schema_version") != "uios.prototype-manifest/v0.4":
        errors.append(
            f"{label}.prototype_manifest schema_version must be uios.prototype-manifest/v0.4"
        )
    flows = manifest.get("flows")
    flow_ids = unique_object_ids(flows, f"{label}.prototype_manifest.flows", errors)
    for index, flow in enumerate(flows if isinstance(flows, list) else []):
        flow_label = f"{label}.prototype_manifest.flows[{index}]"
        if not exact_keys(flow, {"id", "states", "actions"}, flow_label, errors):
            continue
        states = set(
            string_list(
                flow.get("states"), f"{flow_label}.states", errors, nonempty=True
            )
        )
        for state in states:
            if (
                f'data-uios-state="{state}"' not in prototype_text
                and f"data-uios-state='{state}'" not in prototype_text
            ):
                errors.append(
                    f"{flow_label} state {state!r} is not bound to prototype markup"
                )
        actions = flow.get("actions")
        if not isinstance(actions, list) or not actions:
            errors.append(
                f"{flow_label}.actions must contain at least one real transition"
            )
            continue
        for action_index, action in enumerate(actions):
            action_label = f"{flow_label}.actions[{action_index}]"
            if not exact_keys(
                action, {"id", "from_state", "to_state", "input"}, action_label, errors
            ):
                continue
            check_id(action.get("id"), f"{action_label}.id", errors)
            if (
                action.get("from_state") not in states
                or action.get("to_state") not in states
            ):
                errors.append(
                    f"{action_label} transition states must exist in its flow"
                )
            if not isinstance(action.get("input"), str) or not action["input"]:
                errors.append(
                    f"{action_label}.input must identify a real control or gesture"
                )
            action_id = action.get("id")
            if (
                isinstance(action_id, str)
                and f'data-uios-action="{action_id}"' not in prototype_text
                and f"data-uios-action='{action_id}'" not in prototype_text
            ):
                errors.append(f"{action_label} is not bound to a prototype control")
    if not artifact_flows.issubset(flow_ids):
        errors.append(f"{label}.prototype_manifest does not cover every artifact flow")
    return flow_ids


def design_artifact_set_sha256(artifacts: Any) -> str:
    """Bind a fidelity contract to every non-contract artifact and its declared scope.

    The contract itself is excluded to avoid a circular digest.  The projection
    deliberately includes both the CAS digest and the semantic annotations: a
    renderer cannot replace a frame, widen its target/state scope, or add a new
    design artifact without making the already-authored contract stale.
    """
    projection = []
    for artifact in artifacts if isinstance(artifacts, list) else []:
        if (
            not isinstance(artifact, dict)
            or artifact.get("kind") == "fidelity_contract"
        ):
            continue
        projection.append(
            {
                key: artifact.get(key)
                for key in (
                    "id",
                    "group",
                    "kind",
                    "path",
                    "sha256",
                    "size_bytes",
                    "media_type",
                    "source_name",
                    "editable",
                    "executable",
                    "targets",
                    "surfaces",
                    "states",
                    "flows",
                    "prototype_manifest",
                )
            }
        )
    projection.sort(key=lambda item: str(item.get("id", "")))
    return sha_json(projection)


def _finite_number(
    value: Any,
    label: str,
    errors: list[str],
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{label} must be a finite number")
        return False
    number = float(value)
    if number != number or number in {float("inf"), float("-inf")}:
        errors.append(f"{label} must be a finite number")
        return False
    if minimum is not None and number < minimum:
        errors.append(f"{label} must be >= {minimum}")
    if maximum is not None and number > maximum:
        errors.append(f"{label} exceeds frozen hard limit {maximum}")
    return True


def _validate_bounds(
    value: Any, label: str, errors: list[str], *, normalized: bool = False
) -> tuple[float, float, float, float] | None:
    if not exact_keys(value, {"x", "y", "width", "height"}, label, errors):
        return None
    numbers: list[float] = []
    for key in ("x", "y", "width", "height"):
        minimum = 0.0 if key in {"x", "y"} else 0.000001
        maximum = 1.0 if normalized else None
        if not _finite_number(
            value.get(key), f"{label}.{key}", errors, minimum=minimum, maximum=maximum
        ):
            return None
        numbers.append(float(value[key]))
    x, y, width, height = numbers
    if normalized and (x + width > 1.0 or y + height > 1.0):
        errors.append(f"{label} must stay inside normalized canvas bounds")
    return x, y, width, height


def _validate_fidelity_assertions(
    assertions: Any,
    label: str,
    *,
    target: str,
    environment: dict[str, Any],
    component_semantics: set[str],
    artifacts_by_id: dict[str, dict[str, Any]],
    errors: list[str],
) -> None:
    required = {
        "semantic_nodes",
        "tokens",
        "content",
        "assets",
        "focus_order",
        "interactions",
        "motion",
        "accessibility",
    }
    if not exact_keys(assertions, required, label, errors):
        return

    nodes = assertions.get("semantic_nodes")
    node_ids: set[str] = set()
    node_by_id: dict[str, dict[str, Any]] = {}
    viewport = environment.get("viewport") if isinstance(environment, dict) else None
    viewport_width = viewport.get("width") if isinstance(viewport, dict) else None
    viewport_height = viewport.get("height") if isinstance(viewport, dict) else None
    if not isinstance(nodes, list) or not nodes:
        errors.append(f"{label}.semantic_nodes must be a non-empty array")
    else:
        node_keys = {
            "id",
            "role",
            "parent",
            "order",
            "bounds",
            "name",
            "enabled",
            "visible",
            "focusable",
            "actions",
            "component_id",
        }
        for index, node in enumerate(nodes):
            node_label = f"{label}.semantic_nodes[{index}]"
            if not exact_keys(node, node_keys, node_label, errors):
                continue
            node_id = node.get("id")
            if check_id(node_id, f"{node_label}.id", errors):
                if node_id in node_ids:
                    errors.append(f"duplicate semantic node id in {label}: {node_id}")
                node_ids.add(node_id)
                node_by_id[node_id] = node
            for key in ("role", "name"):
                if not isinstance(node.get(key), str) or not node[key].strip():
                    errors.append(f"{node_label}.{key} must be a non-empty string")
            parent = node.get("parent")
            if parent is not None and (not isinstance(parent, str) or not parent):
                errors.append(
                    f"{node_label}.parent must be null or a non-empty semantic id"
                )
            order = node.get("order")
            if isinstance(order, bool) or not isinstance(order, int) or order < 0:
                errors.append(f"{node_label}.order must be a non-negative integer")
            bounds = _validate_bounds(
                node.get("bounds"), f"{node_label}.bounds", errors
            )
            if (
                bounds
                and isinstance(viewport_width, (int, float))
                and isinstance(viewport_height, (int, float))
            ):
                x, y, width, height = bounds
                if (
                    x + width > float(viewport_width) + 0.5
                    or y + height > float(viewport_height) + 0.5
                ):
                    errors.append(
                        f"{node_label}.bounds exceeds its fixed environment viewport"
                    )
            for key in ("enabled", "visible", "focusable"):
                if not isinstance(node.get(key), bool):
                    errors.append(f"{node_label}.{key} must be boolean")
            string_list(node.get("actions"), f"{node_label}.actions", errors)
            component_id = node.get("component_id")
            if (
                not isinstance(component_id, str)
                or component_id not in component_semantics
            ):
                errors.append(
                    f"{node_label}.component_id must map to a component semantic_id for target {target}"
                )
        for node_id, node in node_by_id.items():
            parent = node.get("parent")
            if parent is not None and parent not in node_ids:
                errors.append(
                    f"{label}.semantic node {node_id!r} references unknown parent {parent!r}"
                )

    tokens = assertions.get("tokens")
    if not isinstance(tokens, list) or not tokens:
        errors.append(f"{label}.tokens must be a non-empty array")
    else:
        seen_tokens: set[str] = set()
        for index, token in enumerate(tokens):
            token_label = f"{label}.tokens[{index}]"
            if not exact_keys(token, {"id", "value"}, token_label, errors):
                continue
            token_id = token.get("id")
            if not isinstance(token_id, str) or not token_id.strip():
                errors.append(f"{token_label}.id must be non-empty")
            elif token_id in seen_tokens:
                errors.append(f"duplicate token assertion: {token_id}")
            else:
                seen_tokens.add(token_id)
            if token.get("value") is None:
                errors.append(f"{token_label}.value must freeze an expected value")

    content = assertions.get("content")
    if not isinstance(content, list) or not content:
        errors.append(f"{label}.content must be a non-empty array")
    else:
        for index, item in enumerate(content):
            item_label = f"{label}.content[{index}]"
            if not exact_keys(item, {"node_id", "text", "locale"}, item_label, errors):
                continue
            if (
                not isinstance(item.get("node_id"), str)
                or item.get("node_id") not in node_ids
            ):
                errors.append(f"{item_label}.node_id is unknown")
            if not isinstance(item.get("text"), str):
                errors.append(f"{item_label}.text must be a string")
            if item.get("locale") != environment.get("locale"):
                errors.append(
                    f"{item_label}.locale must equal the fixed environment locale"
                )

    assets = assertions.get("assets")
    if not isinstance(assets, list) or not assets:
        errors.append(f"{label}.assets must be a non-empty array")
    else:
        for index, item in enumerate(assets):
            item_label = f"{label}.assets[{index}]"
            if not exact_keys(
                item, {"node_id", "asset_id", "sha256"}, item_label, errors
            ):
                continue
            if (
                not isinstance(item.get("node_id"), str)
                or item.get("node_id") not in node_ids
            ):
                errors.append(f"{item_label}.node_id is unknown")
            asset_id = item.get("asset_id")
            asset = artifacts_by_id.get(asset_id) if isinstance(asset_id, str) else None
            if asset is None:
                errors.append(
                    f"{item_label}.asset_id references an unknown package artifact"
                )
            else:
                if item.get("sha256") != asset.get("sha256"):
                    errors.append(f"{item_label}.sha256 is stale")
                if not str(asset.get("media_type", "")).startswith("image/"):
                    errors.append(
                        f"{item_label}.asset_id must reference an image artifact"
                    )
            check_hash(item.get("sha256"), f"{item_label}.sha256", errors)

    focus_order = string_list(
        assertions.get("focus_order"), f"{label}.focus_order", errors, nonempty=True
    )
    for node_id in focus_order:
        node = node_by_id.get(node_id)
        if node is None:
            errors.append(
                f"{label}.focus_order references unknown semantic node {node_id!r}"
            )
        elif node.get("focusable") is not True:
            errors.append(
                f"{label}.focus_order node {node_id!r} is not marked focusable"
            )
    expected_focus_order = [
        node_id
        for node_id, node in sorted(
            node_by_id.items(),
            key=lambda item: (
                item[1].get("order")
                if isinstance(item[1].get("order"), int)
                and not isinstance(item[1].get("order"), bool)
                else 0,
                item[0],
            ),
        )
        if node.get("focusable") is True
        and node.get("visible") is True
        and node.get("enabled") is True
    ]
    if focus_order != expected_focus_order:
        errors.append(
            f"{label}.focus_order must exactly match enabled visible focusable semantic node order"
        )

    interactions = assertions.get("interactions")
    asserted_actions: set[tuple[str, str]] = set()
    if not isinstance(interactions, list) or not interactions:
        errors.append(f"{label}.interactions must be a non-empty array")
    else:
        for index, item in enumerate(interactions):
            item_label = f"{label}.interactions[{index}]"
            if not exact_keys(
                item,
                {"action_id", "node_id", "trigger", "result_state"},
                item_label,
                errors,
            ):
                continue
            node_id = item.get("node_id")
            node = node_by_id.get(node_id) if isinstance(node_id, str) else None
            if node is None:
                errors.append(f"{item_label}.node_id is unknown")
            elif item.get("action_id") not in node.get("actions", []):
                errors.append(
                    f"{item_label}.action_id is not declared by its semantic node"
                )
            elif isinstance(item.get("action_id"), str):
                asserted_actions.add((node_id, item["action_id"]))
            for key in ("action_id", "trigger", "result_state"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    errors.append(f"{item_label}.{key} must be non-empty")
    declared_actions = {
        (node_id, action_id)
        for node_id, node in node_by_id.items()
        for action_id in node.get("actions", [])
        if isinstance(action_id, str)
    }
    if asserted_actions != declared_actions:
        errors.append(
            f"{label}.interactions must exactly cover every semantic node action"
        )

    motion = assertions.get("motion")
    if not isinstance(motion, list) or not motion:
        errors.append(f"{label}.motion must be a non-empty array")
    else:
        for index, item in enumerate(motion):
            item_label = f"{label}.motion[{index}]"
            if not exact_keys(
                item,
                {
                    "id",
                    "node_id",
                    "property",
                    "duration_ms",
                    "frame_count",
                    "easing",
                    "reduced_motion",
                },
                item_label,
                errors,
            ):
                continue
            if (
                not isinstance(item.get("node_id"), str)
                or item.get("node_id") not in node_ids
            ):
                errors.append(f"{item_label}.node_id is unknown")
            for key in ("id", "property", "easing", "reduced_motion"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    errors.append(f"{item_label}.{key} must be non-empty")
            _finite_number(
                item.get("duration_ms"), f"{item_label}.duration_ms", errors, minimum=0
            )
            frame_count = item.get("frame_count")
            if (
                isinstance(frame_count, bool)
                or not isinstance(frame_count, int)
                or frame_count < 0
            ):
                errors.append(
                    f"{item_label}.frame_count must be a non-negative integer"
                )

    accessibility = assertions.get("accessibility")
    if not isinstance(accessibility, list) or not accessibility:
        errors.append(f"{label}.accessibility must be a non-empty array")
    else:
        for index, item in enumerate(accessibility):
            item_label = f"{label}.accessibility[{index}]"
            if not exact_keys(
                item,
                {"node_id", "standard", "criterion", "expected"},
                item_label,
                errors,
            ):
                continue
            if (
                not isinstance(item.get("node_id"), str)
                or item.get("node_id") not in node_ids
            ):
                errors.append(f"{item_label}.node_id is unknown")
            for key in ("standard", "criterion", "expected"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    errors.append(f"{item_label}.{key} must be non-empty")


def validate_fidelity_contract(
    contract: Any,
    context: dict[str, Any],
    package: dict[str, Any],
    contract_artifact: dict[str, Any],
    repo: Path,
    run: Path,
    *,
    mode: str,
    delivery_target_scope: list[str] | None = None,
    scoped_delivery: bool = False,
) -> list[str]:
    """Validate the design-stage executable truth for 1:1 implementation.

    This is intentionally independent from any later implementation report:
    it freezes what must be measured before an implementation agent starts.
    """
    errors: list[str] = []
    top_keys = {
        "schema_version",
        "design_run_id",
        "environments",
        "comparison_policies",
        "components",
        "cells",
        "release_policy",
    }
    if not exact_keys(contract, top_keys, "fidelity_contract", errors):
        return errors
    if contract.get("schema_version") != "uios.fidelity-contract/v0.5":
        errors.append(
            "fidelity_contract.schema_version must be uios.fidelity-contract/v0.5"
        )
    if contract.get("design_run_id") != context.get("run_id"):
        errors.append("fidelity_contract.design_run_id is stale")
    if contract_artifact.get("media_type") != "application/json":
        errors.append("fidelity_contract package artifact must use application/json")
    required_target_order = (
        list(delivery_target_scope)
        if delivery_target_scope is not None
        else list(context.get("targets", []))
    )
    context_targets = set(required_target_order)
    target_scope_label = "current delivery" if scoped_delivery else "context"

    environments = contract.get("environments")
    environment_ids = unique_object_ids(
        environments, "fidelity_contract.environments", errors
    )
    environment_by_id: dict[str, dict[str, Any]] = {}
    if not isinstance(environments, list) or not environments:
        errors.append("fidelity_contract.environments must be a non-empty array")
    else:
        environment_keys = {
            "id",
            "target",
            "viewport",
            "scale",
            "theme",
            "locale",
            "text_scale",
            "input",
            "renderer",
            "font_hash",
            "capture_fps",
        }
        for index, environment in enumerate(environments):
            label = f"fidelity_contract.environments[{index}]"
            if not exact_keys(environment, environment_keys, label, errors):
                continue
            environment_id = environment.get("id")
            if isinstance(environment_id, str):
                environment_by_id[environment_id] = environment
            if (
                not isinstance(environment.get("target"), str)
                or environment.get("target") not in context_targets
            ):
                errors.append(f"{label}.target is not a current delivery target")
            viewport = environment.get("viewport")
            if exact_keys(viewport, {"width", "height"}, f"{label}.viewport", errors):
                for dimension in ("width", "height"):
                    value = viewport.get(dimension)
                    if (
                        isinstance(value, bool)
                        or not isinstance(value, int)
                        or value <= 0
                    ):
                        errors.append(
                            f"{label}.viewport.{dimension} must be a positive fixed integer"
                        )
            _finite_number(
                environment.get("scale"),
                f"{label}.scale",
                errors,
                minimum=0.25,
                maximum=8,
            )
            _finite_number(
                environment.get("text_scale"),
                f"{label}.text_scale",
                errors,
                minimum=0.5,
                maximum=4,
            )
            _finite_number(
                environment.get("capture_fps"),
                f"{label}.capture_fps",
                errors,
                minimum=0.000001,
                maximum=360,
            )
            for key in ("theme", "locale", "input"):
                if (
                    not isinstance(environment.get(key), str)
                    or not environment[key].strip()
                ):
                    errors.append(f"{label}.{key} must be a fixed non-empty string")
            renderer = environment.get("renderer")
            if exact_keys(
                renderer, {"name", "version", "backend"}, f"{label}.renderer", errors
            ):
                for key in ("name", "version", "backend"):
                    if (
                        not isinstance(renderer.get(key), str)
                        or not renderer[key].strip()
                    ):
                        errors.append(
                            f"{label}.renderer.{key} must be fixed and non-empty"
                        )
            check_hash(environment.get("font_hash"), f"{label}.font_hash", errors)

    policies = contract.get("comparison_policies")
    policy_ids = unique_object_ids(
        policies, "fidelity_contract.comparison_policies", errors
    )
    policy_by_id: dict[str, dict[str, Any]] = {}
    if not isinstance(policies, list) or not policies:
        errors.append("fidelity_contract.comparison_policies must be a non-empty array")
    else:
        for index, policy in enumerate(policies):
            label = f"fidelity_contract.comparison_policies[{index}]"
            if not exact_keys(
                policy, {"id", "mode", "thresholds", "masks"}, label, errors
            ):
                continue
            if isinstance(policy.get("id"), str):
                policy_by_id[policy["id"]] = policy
            if policy.get("mode") not in {"exact", "antialias"}:
                errors.append(f"{label}.mode must be exact or antialias")
            thresholds = policy.get("thresholds")
            if exact_keys(
                thresholds,
                set(FIDELITY_THRESHOLD_LIMITS),
                f"{label}.thresholds",
                errors,
            ):
                for key, limit in FIDELITY_THRESHOLD_LIMITS.items():
                    _finite_number(
                        thresholds.get(key),
                        f"{label}.thresholds.{key}",
                        errors,
                        minimum=0,
                        maximum=limit,
                    )
                if policy.get("mode") == "exact" and any(
                    thresholds.get(key) != 0 for key in FIDELITY_THRESHOLD_LIMITS
                ):
                    errors.append(f"{label} exact comparison requires zero thresholds")
            masks = policy.get("masks")
            if not isinstance(masks, list):
                errors.append(f"{label}.masks must be an array")
            else:
                mask_ids: set[str] = set()
                total_area = 0.0
                for mask_index, mask in enumerate(masks):
                    mask_label = f"{label}.masks[{mask_index}]"
                    if not exact_keys(
                        mask, {"id", "reason", "bounds"}, mask_label, errors
                    ):
                        continue
                    mask_id = mask.get("id")
                    if check_id(mask_id, f"{mask_label}.id", errors):
                        if mask_id in mask_ids:
                            errors.append(f"duplicate mask id in {label}: {mask_id}")
                        mask_ids.add(mask_id)
                    if (
                        not isinstance(mask.get("reason"), str)
                        or len(mask["reason"].strip()) < 12
                    ):
                        errors.append(
                            f"{mask_label}.reason must predeclare a substantive dynamic-region reason"
                        )
                    bounds = _validate_bounds(
                        mask.get("bounds"),
                        f"{mask_label}.bounds",
                        errors,
                        normalized=True,
                    )
                    if bounds:
                        _x, _y, width, height = bounds
                        area = width * height
                        total_area += area
                        if area >= 1.0:
                            errors.append(f"{mask_label} must not mask the full canvas")
                if total_area > 0.25:
                    errors.append(
                        f"{label}.masks may not hide more than 25% of the canvas"
                    )

    components = contract.get("components")
    component_semantics_by_target: dict[str, set[str]] = {
        target: set() for target in context_targets
    }
    if not isinstance(components, list) or not components:
        errors.append("fidelity_contract.components must be a non-empty array")
    else:
        seen_design_nodes: set[tuple[str, str]] = set()
        seen_semantics: set[tuple[str, str]] = set()
        component_keys = {
            "target",
            "design_node_id",
            "semantic_id",
            "expected_code_symbol",
            "runtime_locator",
        }
        for index, component in enumerate(components):
            label = f"fidelity_contract.components[{index}]"
            if not exact_keys(component, component_keys, label, errors):
                continue
            target = component.get("target")
            if not isinstance(target, str) or target not in context_targets:
                errors.append(f"{label}.target is not a current delivery target")
                continue
            for key in (
                "design_node_id",
                "semantic_id",
                "expected_code_symbol",
                "runtime_locator",
            ):
                if (
                    not isinstance(component.get(key), str)
                    or not component[key].strip()
                ):
                    errors.append(f"{label}.{key} must be non-empty")
            semantic_id = component.get("semantic_id")
            if isinstance(semantic_id, str) and semantic_id:
                component_semantics_by_target[target].add(semantic_id)
            design_key = (target, str(component.get("design_node_id")))
            semantic_key = (target, str(semantic_id))
            if design_key in seen_design_nodes:
                errors.append(
                    f"duplicate component design node mapping: {target}/{design_key[1]}"
                )
            if semantic_key in seen_semantics:
                errors.append(
                    f"duplicate component semantic mapping: {target}/{semantic_key[1]}"
                )
            seen_design_nodes.add(design_key)
            seen_semantics.add(semantic_key)
        for target in sorted(context_targets):
            if not component_semantics_by_target[target]:
                errors.append(
                    f"fidelity_contract.components must map design to runtime for target {target}"
                )

    artifacts = package.get("artifacts") if isinstance(package, dict) else []
    artifacts_by_id = {
        item.get("id"): item
        for item in artifacts
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    matrix = (
        package.get("coverage", {}).get("target_state_matrix", [])
        if isinstance(package, dict)
        else []
    )
    expected_cells = {
        (cell.get("target"), cell.get("surface"), state)
        for cell in matrix
        if isinstance(cell, dict)
        for state in cell.get("states", [])
        if isinstance(state, str)
    }
    cells = contract.get("cells")
    actual_cells: set[tuple[Any, Any, Any]] = set()
    referenced_previews: set[str] = set()
    used_environment_ids: set[str] = set()
    used_policy_ids: set[str] = set()
    if not isinstance(cells, list) or not cells:
        errors.append("fidelity_contract.cells must be a non-empty array")
    else:
        cell_keys = {
            "target",
            "surface",
            "state",
            "environment_id",
            "criticality",
            "reference_artifact_id",
            "required_lanes",
            "assertions",
            "comparison_policy_id",
        }
        for index, cell in enumerate(cells):
            label = f"fidelity_contract.cells[{index}]"
            if not exact_keys(cell, cell_keys, label, errors):
                continue
            target, surface, state = (
                cell.get("target"),
                cell.get("surface"),
                cell.get("state"),
            )
            safe_target = target if isinstance(target, str) else repr(target)
            safe_surface = surface if isinstance(surface, str) else repr(surface)
            safe_state = state if isinstance(state, str) else repr(state)
            key = (safe_target, safe_surface, safe_state)
            if key in actual_cells:
                errors.append(f"duplicate fidelity cell: {target}/{surface}/{state}")
            actual_cells.add(key)
            if not isinstance(target, str) or target not in context_targets:
                errors.append(f"{label}.target is not a current delivery target")
            for field in ("surface", "state"):
                if not isinstance(cell.get(field), str) or not cell[field].strip():
                    errors.append(f"{label}.{field} must be non-empty")
            if cell.get("criticality") not in {"critical", "high", "medium", "low"}:
                errors.append(
                    f"{label}.criticality must be critical, high, medium, or low"
                )
            environment_id = cell.get("environment_id")
            environment = (
                environment_by_id.get(environment_id)
                if isinstance(environment_id, str)
                else None
            )
            if environment is None:
                errors.append(f"{label}.environment_id is unknown")
                environment = {}
            else:
                used_environment_ids.add(environment_id)
                if environment.get("target") != target:
                    errors.append(
                        f"{label}.environment_id is bound to a different target"
                    )
            policy_id = cell.get("comparison_policy_id")
            if not isinstance(policy_id, str) or policy_id not in policy_by_id:
                errors.append(f"{label}.comparison_policy_id is unknown")
            else:
                used_policy_ids.add(policy_id)
            lanes = set(
                string_list(
                    cell.get("required_lanes"),
                    f"{label}.required_lanes",
                    errors,
                    nonempty=True,
                )
            )
            unknown_lanes = sorted(lanes - FIDELITY_LANES)
            if unknown_lanes:
                errors.append(
                    f"{label}.required_lanes contains unknown lanes: {', '.join(unknown_lanes)}"
                )
            if mode in {"standard", "deep"} and lanes != FIDELITY_LANES:
                missing = sorted(FIDELITY_LANES - lanes)
                errors.append(
                    f"{label}.required_lanes must contain the complete fidelity lane set; missing: {', '.join(missing)}"
                )
            reference_id = cell.get("reference_artifact_id")
            reference = (
                artifacts_by_id.get(reference_id)
                if isinstance(reference_id, str)
                else None
            )
            if reference is None:
                errors.append(
                    f"{label}.reference_artifact_id references an unknown package artifact"
                )
            else:
                if reference_id in referenced_previews:
                    errors.append(
                        f"{label}.reference_artifact_id cannot reuse a generic preview across fidelity cells"
                    )
                referenced_previews.add(reference_id)
                if (
                    reference.get("kind") != "rendered_preview"
                    or reference.get("group") != "visual"
                ):
                    errors.append(
                        f"{label}.reference_artifact_id must bind a package rendered_preview"
                    )
                if reference.get("media_type") != "image/png":
                    errors.append(f"{label} reference preview must be image/png")
                if (
                    reference.get("targets") != [target]
                    or reference.get("surfaces") != [surface]
                    or reference.get("states") != [state]
                ):
                    errors.append(
                        f"{label} reference preview must annotate exactly the same target/surface/state"
                    )
                reference_rel = reference.get("path")
                if isinstance(reference_rel, str) and reference_rel.startswith(
                    "objects/"
                ):
                    reference_path = run.joinpath(*PurePosixPath(reference_rel).parts)
                    try:
                        ensure_internal_file(repo, reference_path)
                        width, height = png_ihdr_dimensions(reference_path)
                        viewport = (
                            environment.get("viewport")
                            if isinstance(environment, dict)
                            else None
                        )
                        scale = (
                            environment.get("scale")
                            if isinstance(environment, dict)
                            else None
                        )
                        if (
                            isinstance(viewport, dict)
                            and isinstance(scale, (int, float))
                            and not isinstance(scale, bool)
                        ):
                            expected_size = (
                                round(viewport["width"] * scale),
                                round(viewport["height"] * scale),
                            )
                            if (width, height) != expected_size:
                                errors.append(
                                    f"{label} reference PNG dimensions {(width, height)} do not equal "
                                    f"contract viewport*scale {expected_size}"
                                )
                    except (DeliveryError, KeyError, TypeError) as exc:
                        errors.append(f"{label} reference PNG IHDR is invalid: {exc}")
            _validate_fidelity_assertions(
                cell.get("assertions"),
                f"{label}.assertions",
                target=str(target),
                environment=environment,
                component_semantics=component_semantics_by_target.get(
                    str(target), set()
                ),
                artifacts_by_id=artifacts_by_id,
                errors=errors,
            )

    if actual_cells != expected_cells:
        missing = sorted(expected_cells - actual_cells, key=repr)
        extra = sorted(actual_cells - expected_cells, key=repr)
        if missing:
            errors.append(
                f"fidelity_contract cells miss package target-state coverage: {missing}"
            )
        if extra:
            errors.append(
                f"fidelity_contract cells exceed package target-state coverage: {extra}"
            )
    if {target for target, _surface, _state in actual_cells} != context_targets:
        errors.append(
            f"fidelity_contract cells must cover every {target_scope_label} target"
        )
    if used_environment_ids != environment_ids:
        errors.append(
            "fidelity_contract environments must be used exactly by its cells"
        )
    if used_policy_ids != policy_ids:
        errors.append(
            "fidelity_contract comparison policies must be used exactly by its cells"
        )
    all_preview_ids = {
        artifact.get("id")
        for artifact in artifacts
        if isinstance(artifact, dict) and artifact.get("kind") == "rendered_preview"
    }
    if referenced_previews != all_preview_ids:
        errors.append(
            "fidelity_contract cells must bind every package rendered_preview exactly once"
        )

    release_policy = contract.get("release_policy")
    release_keys = {
        "scope",
        "context_sha256",
        "design_artifacts_sha256",
        "attestation_trust_root_sha256",
        "require_all_cells",
        "allow_unsupported",
        "require_independent_review",
        "require_human_acceptance",
    }
    if exact_keys(
        release_policy, release_keys, "fidelity_contract.release_policy", errors
    ):
        expected_scope = (
            "focused"
            if scoped_delivery or mode not in {"standard", "deep"}
            else "full"
        )
        if release_policy.get("scope") not in {"full", "focused"}:
            errors.append(
                "fidelity_contract.release_policy.scope must be full or focused"
            )
        elif (
            mode in {"standard", "deep"}
            and release_policy.get("scope") != expected_scope
        ):
            errors.append(
                "standard/deep fidelity contract release scope must match the audited delivery scope"
            )
        if release_policy.get("context_sha256") != sha_json(context):
            errors.append("fidelity_contract.release_policy.context_sha256 is stale")
        check_hash(
            release_policy.get("context_sha256"),
            "fidelity_contract.release_policy.context_sha256",
            errors,
        )
        expected_artifacts_hash = design_artifact_set_sha256(artifacts)
        if release_policy.get("design_artifacts_sha256") != expected_artifacts_hash:
            errors.append(
                "fidelity_contract.release_policy.design_artifacts_sha256 is stale"
            )
        check_hash(
            release_policy.get("design_artifacts_sha256"),
            "fidelity_contract.release_policy.design_artifacts_sha256",
            errors,
        )
        check_hash(
            release_policy.get("attestation_trust_root_sha256"),
            "fidelity_contract.release_policy.attestation_trust_root_sha256",
            errors,
        )
        for key in (
            "require_all_cells",
            "allow_unsupported",
            "require_independent_review",
            "require_human_acceptance",
        ):
            if not isinstance(release_policy.get(key), bool):
                errors.append(f"fidelity_contract.release_policy.{key} must be boolean")
        if mode in {"standard", "deep"}:
            required_values = {
                "require_all_cells": True,
                "allow_unsupported": False,
                "require_independent_review": True,
                "require_human_acceptance": True,
            }
            for key, expected in required_values.items():
                if release_policy.get(key) is not expected:
                    errors.append(
                        f"standard/deep fidelity_contract.release_policy.{key} must be {str(expected).lower()}"
                    )
    return errors


def validate_package(
    value: Any,
    context: dict[str, Any],
    catalog: dict[str, Any],
    style_fit: dict[str, Any],
    taxonomy: dict[str, Any],
    repo: Path,
    run: Path,
    *,
    quality_gates: bool = True,
    extension_valid: bool = False,
) -> list[str]:
    errors: list[str] = []
    package_targets = delivery_targets(context, extension_valid=extension_valid)
    package_target_set = set(package_targets)
    inherited_artifacts = {}
    total_coverage = None
    package_keys = {
        "schema_version", "run_id", "mode", "bindings", "status", "coverage", "artifacts",
    }
    if isinstance(value, dict) and value.get("schema_version") == "uios.design-package/v0.9":
        package_keys.add("capability_closure")
    if not exact_keys(
        value,
        package_keys,
        "package",
        errors,
    ):
        return errors
    if extension_valid and inherits_parent_coverage(context):
        try:
            inheritance_errors, total_coverage, inherited_artifacts = extension_package_inheritance(repo, context, value)
            errors.extend(inheritance_errors)
        except (DeliveryError, KeyError, TypeError, ValueError, OSError) as exc:
            errors.append(f"extension package inheritance: {exc}")
    if value.get("schema_version") not in {"uios.design-package/v0.4", "uios.design-package/v0.9"}:
        errors.append("package.schema_version must be uios.design-package/v0.4 or v0.9")
    if value.get("run_id") != context.get("run_id") or value.get("mode") != context.get(
        "mode"
    ):
        errors.append("package run_id/mode does not match context")
    if value.get("status") not in {"draft", "candidate"}:
        errors.append("package.status is invalid")
    bindings = value.get("bindings")
    if exact_keys(
        bindings,
        {"context_sha256", "catalog_sha256", "style_fit_sha256", "taxonomy_sha256"},
        "package.bindings",
        errors,
    ):
        expected = {
            "context_sha256": sha_json(context),
            "catalog_sha256": sha_json(catalog),
            "style_fit_sha256": sha_json(style_fit),
            "taxonomy_sha256": sha_json(taxonomy),
        }
        for key, digest in expected.items():
            check_hash(bindings.get(key), f"package.bindings.{key}", errors)
            if bindings.get(key) != digest:
                errors.append(f"package binding {key} is stale")
    coverage = value.get("coverage")
    key_flows: list[str] = []
    prototype_flows: list[str] = []
    if exact_keys(
        coverage,
        {"key_flows", "prototype_flows", "target_state_matrix"},
        "package.coverage",
        errors,
    ):
        key_flows = string_list(
            coverage.get("key_flows"), "package.coverage.key_flows", errors
        )
        prototype_flows = string_list(
            coverage.get("prototype_flows"), "package.coverage.prototype_flows", errors
        )
        if not set(prototype_flows).issubset(set(key_flows)):
            errors.append(
                "package.coverage.prototype_flows must be a subset of key_flows"
            )
        matrix = coverage.get("target_state_matrix")
        if not isinstance(matrix, list):
            errors.append("package.coverage.target_state_matrix must be an array")
        else:
            seen_cells: set[tuple[str, str]] = set()
            for index, cell in enumerate(matrix):
                label = f"package.coverage.target_state_matrix[{index}]"
                if not exact_keys(cell, {"target", "surface", "states"}, label, errors):
                    continue
                target = cell.get("target")
                surface = cell.get("surface")
                if target not in package_target_set:
                    errors.append(f"{label}.target is not a current delivery target")
                if not isinstance(surface, str) or not surface:
                    errors.append(f"{label}.surface must be non-empty")
                string_list(
                    cell.get("states"), f"{label}.states", errors, nonempty=True
                )
                key = (str(target), str(surface))
                if key in seen_cells:
                    errors.append(
                        f"duplicate target-state matrix cell: {target}/{surface}"
                    )
                seen_cells.add(key)
    artifacts = value.get("artifacts")
    unique_object_ids(artifacts, "package.artifacts", errors)
    groups: dict[str, list[dict[str, Any]]] = {key: [] for key in GROUP_KINDS}
    for index, artifact in enumerate(artifacts if isinstance(artifacts, list) else []):
        label = f"package.artifacts[{index}]"
        keys = {
            "id",
            "group",
            "kind",
            "path",
            "sha256",
            "size_bytes",
            "media_type",
            "source_name",
            "editable",
            "executable",
            "targets",
            "surfaces",
            "states",
            "flows",
            "prototype_manifest",
        }
        if not exact_keys(artifact, keys, label, errors):
            continue
        group = artifact.get("group")
        kind = artifact.get("kind")
        if group not in GROUP_KINDS:
            errors.append(f"{label}.group is invalid")
        elif kind not in GROUP_KINDS[group]:
            errors.append(f"{label}.kind {kind!r} is incompatible with group {group!r}")
        else:
            groups[group].append(artifact)
        for boolean_key in ("editable", "executable"):
            if not isinstance(artifact.get(boolean_key), bool):
                errors.append(f"{label}.{boolean_key} must be boolean")
        for text_key in ("media_type", "source_name"):
            if not isinstance(artifact.get(text_key), str) or not artifact[text_key]:
                errors.append(f"{label}.{text_key} must be non-empty")
        targets = string_list(artifact.get("targets"), f"{label}.targets", errors)
        if sorted(set(targets) - package_target_set):
            errors.append(f"{label}.targets contains targets outside current delivery scope")
        if extension_valid:
            scope = context.get("delivery_scope", {})
            inherited = inherited_artifacts.get(artifact.get("id")) == artifact
            aggregate_contract = total_coverage is not None and kind == "fidelity_contract"
            affected_flows = set((total_coverage if aggregate_contract else scope).get("key_flows" if aggregate_contract else "affected_flows", []))
            unknown_flows = sorted(set(artifact.get("flows", [])) - affected_flows)
            if unknown_flows and not inherited:
                errors.append(
                    f"{label}.flows exceeds approved affected flows: {', '.join(unknown_flows)}"
                )
            affected_cells = flattened_matrix((total_coverage if aggregate_contract else scope).get("target_state_matrix" if aggregate_contract else "affected_matrix", []))
            artifact_targets = artifact.get("targets", [])
            artifact_surfaces = artifact.get("surfaces", [])
            artifact_states = artifact.get("states", [])
            if artifact_targets and artifact_surfaces and artifact_states:
                artifact_cells = {
                    (target, surface, state)
                    for target in artifact_targets
                    for surface in artifact_surfaces
                    for state in artifact_states
                }
                outside = sorted(artifact_cells - affected_cells)
                if outside and not inherited:
                    errors.append(
                        f"{label} contains cells outside the approved delta: {outside}"
                    )
        for list_key in ("surfaces", "states", "flows"):
            string_list(artifact.get(list_key), f"{label}.{list_key}", errors)
        validate_artifact_path(repo, run, artifact, label, errors)
        artifact_path = None
        if isinstance(artifact.get("path"), str) and artifact["path"].startswith(
            "objects/"
        ):
            artifact_path = run.joinpath(*PurePosixPath(artifact["path"]).parts)
        validate_design_artifact_semantics(
            str(kind), artifact_path, str(artifact.get("media_type", "")), label, errors
        )
        validate_text_spec(str(kind), artifact_path, label, errors)
        validate_handoff_semantics(str(kind), artifact_path, context, label, errors)
        if kind == "interactive_prototype":
            if artifact.get("executable"):
                validate_prototype_manifest(
                    repo,
                    run,
                    artifact.get("prototype_manifest"),
                    set(artifact.get("flows", [])),
                    artifact_path,
                    label,
                    errors,
                )
            elif artifact.get("prototype_manifest") is not None:
                errors.append(
                    f"{label}.prototype_manifest cannot make a non-executable artifact executable"
                )
        elif artifact.get("prototype_manifest") is not None:
            errors.append(
                f"{label}.prototype_manifest is only valid for interactive_prototype"
            )
    fidelity_artifacts = [
        item
        for item in (artifacts if isinstance(artifacts, list) else [])
        if isinstance(item, dict) and item.get("kind") == "fidelity_contract"
    ]
    if len(fidelity_artifacts) > 1:
        errors.append(
            "design package must contain at most one authoritative fidelity_contract"
        )
    elif fidelity_artifacts:
        fidelity_artifact = fidelity_artifacts[0]
        if fidelity_artifact.get("targets") != package_targets:
            errors.append(
                "fidelity_contract artifact targets must exactly preserve current delivery target order"
            )
        fidelity_path = None
        if isinstance(fidelity_artifact.get("path"), str) and fidelity_artifact[
            "path"
        ].startswith("objects/"):
            fidelity_path = run.joinpath(
                *PurePosixPath(fidelity_artifact["path"]).parts
            )
        contract = parse_json_artifact(fidelity_path, "fidelity_contract", errors)
        if isinstance(contract, dict):
            errors.extend(
                validate_fidelity_contract(
                    contract,
                    context,
                    value,
                    fidelity_artifact,
                    repo,
                    run,
                    mode=str(value.get("mode", "")),
                    delivery_target_scope=package_targets,
                    scoped_delivery=package_targets
                    != list(context.get("targets", [])),
                )
            )
        elif contract is not None:
            errors.append("fidelity_contract must contain a JSON object")
    if quality_gates:
        mode = value.get("mode")
        if style_fit.get("schema_version") == "uios.style-fit/v0.5":
            stage = style_fit.get("capability_stage", {})
            required_evidence = {
                "accessibility": {"accessibility_spec", "focus_input_spec"},
                "platform_native": {"platform_mapping"},
                "performance": {"acceptance_spec", "motion_spec"},
            }
            assessments = stage.get("design_assessments", []) if isinstance(stage, dict) else []
            for assessment in assessments if isinstance(assessments, list) else []:
                if not isinstance(assessment, dict):
                    continue
                gate = assessment.get("gate")
                if not isinstance(gate, str):
                    continue
                refs = assessment.get("evidence_refs", [])
                hashes = {ref.get("sha256") for ref in refs if isinstance(ref, dict) and isinstance(ref.get("sha256"), str)} if isinstance(refs, list) else set()
                for target in package_targets:
                    kinds = {a.get("kind") for a in value.get("artifacts", [])
                             if isinstance(a, dict) and a.get("sha256") in hashes
                             and target in a.get("targets", [])}
                    if not required_evidence.get(gate, set()).issubset(kinds):
                        errors.append(f"staged design assessment {gate}/{target} must reference the actual target-scoped handoff artifacts: {sorted(required_evidence.get(gate, set()))}")
        (
            (min_entries, min_clusters, min_layouts, min_candidates),
            budget_source,
        ) = effective_exploration_budget(
            context, extension_valid=extension_valid
        )
        entries = catalog.get("entries", [])
        clusters = {
            item.get("cluster_id") for item in entries if isinstance(item, dict)
        }
        layouts = [
            item
            for item in entries
            if isinstance(item, dict) and item.get("kind") == "layout_archetype"
        ]
        budget_label = (
            "approved direction extension"
            if budget_source == "approved_direction_extension"
            else f"{mode} mode"
        )
        if len(entries) < min_entries:
            errors.append(
                f"{budget_label} requires at least {min_entries} current catalog entries"
            )
        if len(clusters) < min_clusters:
            errors.append(
                f"{budget_label} requires at least {min_clusters} distinct style clusters"
            )
        if len(layouts) < min_layouts:
            errors.append(
                f"{budget_label} requires at least {min_layouts} layout archetypes"
            )
        if len(style_fit.get("candidates", [])) < min_candidates:
            errors.append(
                f"{budget_label} requires at least {min_candidates} rendered direction candidates"
            )
        freshness = catalog.get("freshness", {}).get("status")
        if mode == "mechanical":
            if freshness != "not_required":
                errors.append("mechanical mode catalog freshness must be not_required")
        elif freshness != "current":
            errors.append("material design requires a current on-use style catalog")
        if mode != "mechanical":
            receipt_publishers = {
                receipt.get("id"): publisher_owner(str(receipt.get("locator", "")))
                for receipt in catalog.get("freshness", {}).get("source_receipts", [])
                if isinstance(receipt, dict)
            }
            adopted_ids = {
                entry_id
                for candidate in style_fit.get("candidates", [])
                if isinstance(candidate, dict)
                for entry_id in candidate.get("catalog_entry_ids", [])
            }
            entry_by_id = {
                entry.get("id"): entry for entry in entries if isinstance(entry, dict)
            }
            for entry_id in sorted(adopted_ids):
                entry = entry_by_id.get(entry_id)
                if not entry:
                    continue
                if not entry.get("visual_evidence_refs"):
                    errors.append(
                        f"adopted catalog entry {entry_id} requires actual content-addressed visual evidence"
                    )
                publishers = {
                    receipt_publishers.get(source_id)
                    for source_id in entry.get("source_ids", [])
                }
                publishers.discard(None)
                if len(publishers) < 2:
                    errors.append(
                        f"adopted catalog entry {entry_id} requires two independent publishers"
                    )
            for group in GROUP_KINDS:
                if not groups[group]:
                    errors.append(
                        f"material design package is missing {group} artifacts"
                    )
            if not key_flows:
                errors.append("material design package must declare key flows")
            matrix_targets = (
                {
                    cell.get("target")
                    for cell in coverage.get("target_state_matrix", [])
                    if isinstance(cell, dict)
                }
                if isinstance(coverage, dict)
                else set()
            )
            if matrix_targets != package_target_set:
                errors.append(
                    "material design target-state matrix must cover every current delivery target"
                )
            if extension_valid and not inherits_parent_coverage(context):
                scope = context.get("delivery_scope", {})
                if key_flows != list(scope.get("affected_flows", [])):
                    errors.append(
                        "incremental package key_flows must exactly match approved affected_flows"
                    )
                if flattened_matrix(
                    coverage.get("target_state_matrix", [])
                ) != flattened_matrix(scope.get("affected_matrix", [])):
                    errors.append(
                        "incremental package target-state matrix must exactly match approved affected_matrix"
                    )
        if mode in {"micro", "standard", "deep"}:
            if len(fidelity_artifacts) != 1:
                errors.append(
                    "micro/standard/deep handoff package requires exactly one valid fidelity_contract"
                )
        if mode in {"standard", "deep"}:
            if not any(
                item.get("kind") == "high_fidelity_source" and item.get("editable")
                for item in groups["visual"]
            ):
                errors.append("standard/deep requires an editable high_fidelity_source")
            if not any(
                item.get("kind") == "rendered_preview" for item in groups["visual"]
            ):
                errors.append("standard/deep requires a rendered_preview")
            prototypes = [
                item
                for item in groups["interaction"]
                if item.get("kind") == "interactive_prototype"
                and item.get("executable")
            ]
            if not prototypes:
                errors.append(
                    "standard/deep requires an executable or clickable interactive_prototype"
                )
            prototype_artifact_flows = {
                flow for item in prototypes for flow in item.get("flows", [])
            }
            if not set(key_flows).issubset(set(prototype_flows)) or not set(
                key_flows
            ).issubset(prototype_artifact_flows):
                errors.append(
                    "standard/deep executable prototype must cover every declared key flow"
                )
            required_interaction = {
                "state_transition_spec",
                "motion_spec",
                "reduced_motion_spec",
            }
            present_interaction = {item.get("kind") for item in groups["interaction"]}
            for missing in sorted(required_interaction - present_interaction):
                errors.append(f"standard/deep interaction package is missing {missing}")
            required_handoff = {
                "design_tokens",
                "component_code_map",
                "platform_mapping",
                "asset_license_manifest",
                "copy_state_spec",
                "acceptance_spec",
                "design_rationale",
                "responsive_spec",
                "accessibility_spec",
                "focus_input_spec",
                "deviation_log",
                "fidelity_contract",
            }
            present_handoff = {item.get("kind") for item in groups["handoff"]}
            for missing in sorted(required_handoff - present_handoff):
                errors.append(f"standard/deep handoff package is missing {missing}")
    return errors


def load_documents(
    repo: Path, run_id: str
) -> tuple[
    Path,
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
]:
    run = run_path(repo, run_id)
    project = read_json(repo / ".ui-os" / "project.json", anchor=repo)
    taxonomy = read_json(run / "taxonomy.json", anchor=repo)
    context = read_json(run / "context.json", anchor=repo)
    catalog = read_json(run / "catalog.json", anchor=repo)
    style_fit = read_json(run / "style-fit.json", anchor=repo)
    package = read_json(run / "package.json", anchor=repo)
    return run, project, taxonomy, context, catalog, style_fit, package


def validate_run(
    repo: Path,
    run_id: str,
    *,
    require_frozen: bool = False,
    _validation_stack: tuple[str, ...] = (),
) -> tuple[list[str], dict[str, Any], tuple[Any, ...]]:
    if run_id in _validation_stack:
        raise DeliveryError(
            "approved direction extension parent cycle: "
            + " -> ".join(_validation_stack + (run_id,))
        )
    run, project, taxonomy, context, catalog, style_fit, package = load_documents(
        repo, run_id
    )
    errors: list[str] = []
    errors.extend(validate_taxonomy(taxonomy))
    context_errors = validate_context(context, project)
    errors.extend(context_errors)
    errors.extend(validate_catalog(catalog, context, taxonomy, repo, run))
    errors.extend(
        validate_style_fit(style_fit, context, catalog, taxonomy, quality_gates=True, repo=repo, run=run)
    )
    extension_errors: list[str] = []
    extension_summary = {
        "strategy": "mode_default",
        "parent_run_id": None,
        "project_targets": list(context.get("targets", [])),
        "delivery_targets": list(context.get("targets", [])),
        "deferred_targets": [],
        "affected_flows": [],
        "affected_cells": 0,
        "extension_valid": False,
    }
    if is_approved_direction_extension(context):
        if context_errors:
            extension_errors.append(
                "approved direction extension is structurally invalid; ordinary mode budget and full target coverage remain required"
            )
        else:
            extension_errors, extension_summary = validate_direction_extension(
                repo,
                run,
                context,
                style_fit,
                validation_stack=_validation_stack,
            )
        errors.extend(extension_errors)
    extension_valid = bool(
        is_approved_direction_extension(context)
        and not context_errors
        and not extension_errors
        and extension_summary.get("extension_valid")
    )
    errors.extend(
        validate_package(
            package,
            context,
            catalog,
            style_fit,
            taxonomy,
            repo,
            run,
            quality_gates=True,
            extension_valid=extension_valid,
        )
    )
    if extension_valid:
        errors.extend(validate_staged_extension_contract(repo, run, context, package))
    if package.get("schema_version") == "uios.design-package/v0.9":
        spec = importlib.util.spec_from_file_location("uios_design_closure", PLUGIN_ROOT / "scripts/capability_closure.py")
        closure = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(closure)
        errors.extend(closure.validate(
            types.SimpleNamespace(**globals()), repo, run, context, style_fit, package,
            _validation_stack + (run_id,),
        ))
    frozen = False
    lock_path = run / "direction-lock.json"
    if lock_path.exists():
        try:
            lock = read_json(lock_path, anchor=repo)
            lock_errors = validate_lock(
                repo, run, lock, context, catalog, style_fit, package, taxonomy
            )
            errors.extend(lock_errors)
            frozen = not lock_errors
        except DeliveryError as exc:
            errors.append(str(exc))
    elif require_frozen:
        errors.append("design direction is not frozen")
    budget, budget_source = effective_exploration_budget(
        context, extension_valid=extension_valid
    )
    summary = {
        "schema_version": "uios.design-delivery-report/v0.5",
        "run_id": run_id,
        "mode": context.get("mode"),
        "design_strategy": budget_source,
        "parent_run_id": extension_summary.get("parent_run_id"),
        "project_targets": extension_summary.get("project_targets"),
        "delivery_targets": delivery_targets(
            context, extension_valid=extension_valid
        ),
        "deferred_targets": extension_summary.get("deferred_targets"),
        "affected_flows": extension_summary.get("affected_flows"),
        "affected_cells": extension_summary.get("affected_cells"),
        "effective_exploration_budget": {
            "catalog_entries": budget[0],
            "style_clusters": budget[1],
            "layout_archetypes": budget[2],
            "direction_candidates": budget[3],
        },
        "extension_valid": extension_valid,
        "catalog_entries": len(catalog.get("entries", []))
        if isinstance(catalog, dict)
        else 0,
        "candidates": len(style_fit.get("candidates", []))
        if isinstance(style_fit, dict)
        else 0,
        "artifacts": len(package.get("artifacts", []))
        if isinstance(package, dict)
        else 0,
        "human_selected": style_fit.get("selection", {}).get("status") == "selected",
        "implementation_scope": capability_summary(style_fit)["scope"],
        "capability_stage_sha256": capability_summary(style_fit)["stage_sha256"],
        "capability_release_blockers": capability_summary(style_fit)["release_blockers"],
        "capability_release_ready": not capability_summary(style_fit)["release_blockers"] and not errors,
        "frozen": frozen,
        "errors": errors,
    }
    return (
        errors,
        summary,
        (run, project, taxonomy, context, catalog, style_fit, package),
    )


def validate_review(
    repo: Path,
    run: Path,
    receipt: Any,
    context: dict[str, Any],
    catalog: dict[str, Any],
    style_fit: dict[str, Any],
    package: dict[str, Any],
    taxonomy: dict[str, Any],
    *,
    require_pass: bool = True,
) -> list[str]:
    errors: list[str] = []
    keys = {
        "schema_version",
        "run_id",
        "mode",
        "reviewer",
        "verdict",
        "issued_at",
        "bindings",
        "selected_candidate_id",
        "findings",
    }
    staged = style_fit.get("schema_version") == "uios.style-fit/v0.5"
    if staged:
        keys |= {"scope", "capability_stage_sha256"}
    if not exact_keys(receipt, keys, "review", errors):
        return errors
    version = "uios.design-review/v0.5" if staged else "uios.design-review/v0.4"
    if receipt.get("schema_version") != version:
        errors.append(f"review.schema_version must be {version}")
    if staged and (
        receipt.get("scope") != "implementation_only"
        or receipt.get("capability_stage_sha256") != sha_json(style_fit.get("capability_stage"))
    ):
        errors.append("staged design review must bind implementation_only scope and exact capability stage hash")
    if receipt.get("run_id") != context.get("run_id") or receipt.get(
        "mode"
    ) != context.get("mode"):
        errors.append("review run_id/mode does not match")
    reviewer = receipt.get("reviewer")
    if exact_keys(reviewer, {"id", "kind"}, "review.reviewer", errors):
        if not isinstance(reviewer.get("id"), str) or not reviewer["id"]:
            errors.append("review.reviewer.id must be non-empty")
        allowed_kinds = {"independent_ai", "human_designer", "mechanical_gate"}
        if reviewer.get("kind") not in allowed_kinds:
            errors.append("review.reviewer.kind is invalid")
        expected_prefix = {
            "independent_ai": "independent-agent:",
            "human_designer": "human-designer:",
            "mechanical_gate": "uios-mechanical-gate",
        }.get(reviewer.get("kind"))
        if (
            expected_prefix
            and reviewer.get("kind") != "mechanical_gate"
            and not str(reviewer.get("id", "")).casefold().startswith(expected_prefix)
        ):
            errors.append(f"review.reviewer.id must use {expected_prefix}<id>")
        selector = style_fit.get("selection", {}).get("selected_by")
        if selector and identity_subject(reviewer.get("id")) == identity_subject(
            selector
        ):
            errors.append("design reviewer must be independent from the human selector")
    verdict = receipt.get("verdict")
    if verdict not in {"pass", "changes_required", "unverified", "not_required"}:
        errors.append("review.verdict is invalid")
    if require_pass and context.get("mode") != "mechanical" and verdict != "pass":
        errors.append("material design review must pass")
    if context.get("mode") == "mechanical" and (
        verdict != "not_required" or reviewer.get("kind") != "mechanical_gate"
    ):
        errors.append("mechanical mode requires the deterministic mechanical waiver")
    if not is_timestamp(receipt.get("issued_at")):
        errors.append("review.issued_at must be an ISO timestamp")
    expected = {
        "context_sha256": sha_json(context),
        "catalog_sha256": sha_json(catalog),
        "style_fit_sha256": sha_json(style_fit),
        "design_package_sha256": sha_json(package),
        "taxonomy_sha256": sha_json(taxonomy),
    }
    bindings = receipt.get("bindings")
    if exact_keys(bindings, set(expected), "review.bindings", errors):
        for key, digest in expected.items():
            if bindings.get(key) != digest:
                errors.append(f"review binding {key} is stale")
    selected = style_fit.get("selection", {}).get("selected_candidate_id")
    if receipt.get("selected_candidate_id") != selected:
        errors.append("review selected_candidate_id is stale")
    string_list(receipt.get("findings"), "review.findings", errors)
    return errors


def resolve_receipt(repo: Path, run: Path, value: str) -> Path:
    receipts = run / "receipts"
    candidate = (
        receipts / f"{value}.json"
        if HASH_RE.fullmatch(value)
        else Path(value).expanduser()
    )
    if not candidate.is_absolute():
        candidate = run / candidate
    lexical = Path(os.path.abspath(candidate))
    try:
        lexical.relative_to(receipts)
    except ValueError as exc:
        raise DeliveryError(
            "review receipt must be content-addressed under the run receipts directory"
        ) from exc
    ensure_internal_file(repo, lexical)
    expected_name = f"{sha_file(lexical)}.json"
    if lexical.name != expected_name:
        raise DeliveryError(
            f"review receipt filename is not its content hash: expected {expected_name}"
        )
    return lexical


def validate_lock(
    repo: Path,
    run: Path,
    lock: Any,
    context: dict[str, Any],
    catalog: dict[str, Any],
    style_fit: dict[str, Any],
    package: dict[str, Any],
    taxonomy: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    keys = {
        "schema_version",
        "run_id",
        "mode",
        "selected_candidate_id",
        "frozen_at",
        "bindings",
        "review_receipt_path",
        "forbidden_patterns",
        "implementation_freedom",
    }
    if not exact_keys(lock, keys, "direction_lock", errors):
        return errors
    if lock.get("schema_version") != "uios.direction-lock/v0.4":
        errors.append("direction_lock.schema_version must be uios.direction-lock/v0.4")
    if lock.get("run_id") != context.get("run_id") or lock.get("mode") != context.get(
        "mode"
    ):
        errors.append("direction_lock run_id/mode does not match")
    if lock.get("selected_candidate_id") != style_fit.get("selection", {}).get(
        "selected_candidate_id"
    ):
        errors.append("direction_lock selected candidate is stale")
    if not is_timestamp(lock.get("frozen_at")):
        errors.append("direction_lock.frozen_at must be an ISO timestamp")
    string_list(
        lock.get("forbidden_patterns"), "direction_lock.forbidden_patterns", errors
    )
    freedom = lock.get("implementation_freedom")
    if exact_keys(
        freedom,
        {"fixed", "degrees_of_freedom"},
        "direction_lock.implementation_freedom",
        errors,
    ):
        string_list(
            freedom.get("fixed"),
            "direction_lock.implementation_freedom.fixed",
            errors,
            nonempty=True,
        )
        string_list(
            freedom.get("degrees_of_freedom"),
            "direction_lock.implementation_freedom.degrees_of_freedom",
            errors,
        )
    expected = {
        "context_sha256": sha_json(context),
        "catalog_sha256": sha_json(catalog),
        "style_fit_sha256": sha_json(style_fit),
        "design_package_sha256": sha_json(package),
        "taxonomy_sha256": sha_json(taxonomy),
    }
    bindings = lock.get("bindings")
    if not isinstance(bindings, dict) or set(bindings) != set(expected) | {
        "design_review_sha256"
    }:
        errors.append("direction_lock.bindings has invalid keys")
    else:
        for key, digest in expected.items():
            if bindings.get(key) != digest:
                errors.append(f"direction_lock binding {key} is stale")
    receipt_rel = lock.get("review_receipt_path")
    if not isinstance(receipt_rel, str) or not receipt_rel.startswith("receipts/"):
        errors.append("direction_lock.review_receipt_path is invalid")
    else:
        try:
            receipt_path = resolve_receipt(repo, run, receipt_rel)
            receipt_hash = sha_file(receipt_path)
            if (
                isinstance(bindings, dict)
                and bindings.get("design_review_sha256") != receipt_hash
            ):
                errors.append("direction_lock design_review_sha256 is stale")
            receipt = read_json(receipt_path, anchor=repo)
            errors.extend(
                validate_review(
                    repo,
                    run,
                    receipt,
                    context,
                    catalog,
                    style_fit,
                    package,
                    taxonomy,
                    require_pass=True,
                )
            )
        except DeliveryError as exc:
            errors.append(str(exc))
    return errors


def staged_inheritance_errors(parent_context, parent_fit, context, fit):
    """An approved direction may be reused; unresolved facts may not be erased."""
    old = parent_fit.get("capability_stage")
    if not isinstance(old, dict):
        return []
    errors = []
    new = fit.get("capability_stage")
    if fit.get("schema_version") != "uios.style-fit/v0.5" or not isinstance(new, dict):
        return ["staged extension must remain implementation_only; use independently signed capability closure to resolve debt"]
    if context.get("targets") != parent_context.get("targets"):
        errors.append("staged extension must preserve original product target order")
    if delivery_targets(context) != delivery_targets(parent_context):
        errors.append("staged extension cannot drop/change original delivery targets")
    if context.get("delivery_scope", {}).get("deferred_targets", []) != parent_context.get("delivery_scope", {}).get("deferred_targets", []):
        errors.append("staged extension must preserve original deferred targets and reasons")
    for key in ("schema_version", "scope", "project_targets", "implementation_targets", "release_policy"):
        if new.get(key) != old.get(key):
            errors.append(f"staged extension inherited {key} changed")
    items = new.get("runtime_obligations", [])
    by_id = {o.get("id"): o for o in items if isinstance(o, dict)} if isinstance(items, list) else {}
    for obligation in old.get("runtime_obligations", []):
        if by_id.get(obligation["id"]) != obligation:
            errors.append(f"staged extension must retain exact original obligation {obligation['id']} and its evidence")
    debt_gates = {o["gate"] for o in old.get("runtime_obligations", [])}
    new_gates = {g.get("id"): g for g in fit.get("hard_gates", []) if isinstance(g, dict)}
    for gate in parent_fit.get("hard_gates", []):
        if gate["id"] in debt_gates and new_gates.get(gate["id"]) != gate:
            errors.append(f"staged extension must retain original hard gate observation {gate['id']}")
    return errors


def staged_contract_delta(old, new, *, affected_matrix=None, target_scope=None):
    errors = []
    # Successor bindings MUST change, and are checked against the actual child
    # by validate_fidelity_contract. They are not a permission to change policy.
    rebound = {"context_sha256", "design_artifacts_sha256"}
    if target_scope is not None:
        rebound.add("scope")  # Independently checked against audited targets.
    def policy(value):
        return {k: v for k, v in value.get("release_policy", {}).items() if k not in rebound}
    if policy(new) != policy(old):
        errors.append("staged extension cannot change exact trust root or release policy")
    def cells(contract):
        return {tuple(c[k] for k in ("target", "surface", "state", "environment_id")): c for c in contract["cells"]
                if target_scope is None or c["target"] in target_scope}
    old_cells, new_cells = cells(old), cells(new)
    required_policies = {c["comparison_policy_id"] for c in old_cells.values()}
    new_policies = {p["id"]: p for p in new.get("comparison_policies", [])}
    for p in old.get("comparison_policies", []):
        if p["id"] in required_policies and new_policies.get(p["id"]) != p:
            errors.append("staged extension cannot change original comparison policies/masks/tolerances")
    if not old_cells.keys() <= new_cells.keys():
        errors.append("staged extension cannot omit a parent target/surface/state/environment cell")
    changed = flattened_matrix(affected_matrix)
    for cid in old_cells.keys() & new_cells.keys():
        if (set(old_cells[cid]["required_lanes"]) != set(new_cells[cid]["required_lanes"])
            or old_cells[cid].get("comparison_policy_id") != new_cells[cid].get("comparison_policy_id")
            or old_cells[cid].get("criticality") != new_cells[cid].get("criticality")):
            errors.append("staged extension cannot weaken parent cell lanes or comparison policy")
        if cid[:3] not in changed and old_cells[cid] != new_cells[cid]:
            errors.append(f"unchanged inherited fidelity cell {cid} must preserve exact baseline and assertions; declare a real change in affected_matrix instead")
    used_envs = {cid[3] for cid in old_cells}
    new_envs = {e["id"]: e for e in new.get("environments", [])}
    for env in old.get("environments", []):
        if env["id"] in used_envs and new_envs.get(env["id"]) != env:
            errors.append("inherited fidelity environment must remain exact; append a new environment instead of rewriting old evidence")
    unchanged_nodes = {(cid[0], n["id"]) for cid, cell in old_cells.items() if cid[:3] not in changed
                       for n in cell.get("assertions", {}).get("semantic_nodes", [])}
    new_components = {(c["target"], c["semantic_id"]): c for c in new.get("components", [])}
    for component in old.get("components", []):
        key = component["target"], component["semantic_id"]
        if key in unchanged_nodes and new_components.get(key) != component:
            errors.append("unchanged inherited component mapping must remain exact")
    return errors


def validate_staged_extension_contract(repo, run, context, package):
    """Final design gate, not authoring preflight: allow attaching new artifacts first."""
    try:
        parent = run_path(repo, context["direction_extension"]["parent"]["run_id"])
        fit = read_json(parent / "style-fit.json", anchor=repo)
        if not isinstance(fit.get("capability_stage"), dict) and not inherits_parent_coverage(context):
            return []
        parent_package = read_json(parent / "package.json", anchor=repo)
        def contract(root, value):
            matches = [a for a in value["artifacts"] if a.get("kind") == "fidelity_contract"]
            if len(matches) != 1:
                raise DeliveryError("staged extension requires exactly one parent and successor fidelity contract")
            artifact = matches[0]
            path = root / artifact["path"]
            ensure_internal_file(repo, path)
            if sha_file(path) != artifact["sha256"]:
                raise DeliveryError("staged extension fidelity contract digest changed")
            return read_json(path, anchor=repo)
        return staged_contract_delta(
            contract(parent, parent_package), contract(run, package),
            affected_matrix=context["delivery_scope"]["affected_matrix"],
            target_scope=delivery_targets(context),
        )
    except (DeliveryError, KeyError, TypeError, ValueError, OSError) as exc:
        return [f"staged extension contract inheritance: {exc}"]


def validate_direction_extension(
    repo: Path,
    run: Path,
    context: dict[str, Any],
    style_fit: dict[str, Any],
    *,
    validation_stack: tuple[str, ...] = (),
) -> tuple[list[str], dict[str, Any]]:
    """Verify the immutable parent, human delta approval, and reuse claims.

    The returned boolean is the sole authority for using a narrowed budget or
    scoped target matrix.  Authored flags alone never narrow either gate.
    """
    default_summary = {
        "strategy": "mode_default",
        "parent_run_id": None,
        "project_targets": list(context.get("targets", [])),
        "delivery_targets": list(context.get("targets", [])),
        "deferred_targets": [],
        "affected_flows": [],
        "affected_cells": 0,
        "extension_valid": False,
    }
    if not is_approved_direction_extension(context):
        return [], default_summary

    errors: list[str] = []
    extension = context.get("direction_extension", {})
    scope = context.get("delivery_scope", {})
    parent_ref = extension.get("parent", {}) if isinstance(extension, dict) else {}
    delta = extension.get("delta", {}) if isinstance(extension, dict) else {}
    parent_id = parent_ref.get("run_id") if isinstance(parent_ref, dict) else None
    summary = {
        "strategy": "approved_direction_extension",
        "parent_run_id": parent_id,
        "project_targets": list(context.get("targets", [])),
        "delivery_targets": list(scope.get("delivery_targets", []))
        if isinstance(scope, dict)
        else [],
        "deferred_targets": [
            item.get("target")
            for item in scope.get("deferred_targets", [])
            if isinstance(scope, dict) and isinstance(item, dict)
        ],
        "affected_flows": list(scope.get("affected_flows", []))
        if isinstance(scope, dict) and isinstance(scope.get("affected_flows"), list)
        else [],
        "affected_cells": len(flattened_matrix(scope.get("affected_matrix", [])))
        if isinstance(scope, dict)
        else 0,
        "extension_valid": False,
    }
    if not isinstance(parent_id, str) or not ID_RE.fullmatch(parent_id):
        errors.append("approved direction extension parent run_id is invalid")
        return errors, summary
    if parent_id == context.get("run_id") or parent_id in validation_stack:
        errors.append("approved direction extension contains a parent cycle")
        return errors, summary

    try:
        parent_errors, parent_summary, parent_docs = validate_run(
            repo,
            parent_id,
            require_frozen=True,
            _validation_stack=validation_stack + (str(context.get("run_id")),),
        )
    except DeliveryError as exc:
        errors.append(f"approved direction extension parent cannot be loaded: {exc}")
        return errors, summary
    if parent_errors or not parent_summary.get("frozen"):
        displayed = parent_errors[:12] or ["parent direction is not frozen"]
        errors.extend(
            f"approved direction extension parent is invalid: {item}"
            for item in displayed
        )
        if len(parent_errors) > len(displayed):
            errors.append(
                f"approved direction extension parent has {len(parent_errors) - len(displayed)} additional issue(s)"
            )
        return errors, summary

    (
        parent_run,
        _parent_project,
        parent_taxonomy,
        parent_context,
        parent_catalog,
        parent_style_fit,
        parent_package,
    ) = parent_docs
    errors.extend(staged_inheritance_errors(parent_context, parent_style_fit, context, style_fit))
    if parent_context.get("mode") != context.get("mode"):
        errors.append(
            "approved direction extension must preserve the frozen parent mode; mode downgrade is forbidden"
        )
    parent_lock_path = parent_run / "direction-lock.json"
    try:
        parent_lock = read_json(parent_lock_path, anchor=repo)
    except DeliveryError as exc:
        errors.append(f"approved direction extension parent lock is unavailable: {exc}")
        return errors, summary
    lock_bindings = (
        parent_lock.get("bindings") if isinstance(parent_lock.get("bindings"), dict) else {}
    )
    expected_parent = {
        "run_id": parent_id,
        "direction_lock_sha256": sha_file(parent_lock_path),
        "context_sha256": sha_json(parent_context),
        "catalog_sha256": sha_json(parent_catalog),
        "style_fit_sha256": sha_json(parent_style_fit),
        "design_package_sha256": sha_json(parent_package),
        "taxonomy_sha256": sha_json(parent_taxonomy),
        "design_review_sha256": lock_bindings.get("design_review_sha256"),
        "selected_candidate_id": parent_style_fit.get("selection", {}).get(
            "selected_candidate_id"
        ),
        "selection_sha256": sha_json(parent_style_fit.get("selection")),
    }
    selected_parent = next(
        (
            item
            for item in parent_style_fit.get("candidates", [])
            if isinstance(item, dict)
            and item.get("id") == expected_parent["selected_candidate_id"]
        ),
        None,
    )
    if selected_parent is None:
        errors.append("approved direction extension parent human selection is missing")
        expected_parent["direction_signature_sha256"] = None
    else:
        expected_parent["direction_signature_sha256"] = sha_json(
            direction_signature(selected_parent)
        )
    for key, expected in expected_parent.items():
        if parent_ref.get(key) != expected:
            errors.append(
                f"approved direction extension parent binding {key} is stale or mismatched"
            )

    approval = extension.get("approval", {})
    approval_ref = approval.get("evidence_ref") if isinstance(approval, dict) else None
    approval_path = validate_cas_ref(
        repo,
        run,
        approval_ref,
        "context.direction_extension.approval.evidence_ref",
        errors,
    )
    if approval_path is not None:
        if approval_ref.get("media_type") not in {
            "text/plain",
            "text/markdown",
            "application/json",
        }:
            errors.append(
                "direction extension approval evidence must be UTF-8 text or JSON"
            )
        try:
            approval_text = approval_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append("direction extension approval evidence must be valid UTF-8")
        else:
            note = approval.get("approval_note")
            if isinstance(note, str) and note.strip() not in approval_text:
                errors.append(
                    "direction extension approval_note must appear verbatim in its content-addressed evidence"
                )
    parent_frozen_at = parse_aware_timestamp(parent_lock.get("frozen_at"))
    approved_at = parse_aware_timestamp(approval.get("approved_at"))
    if parent_frozen_at is None:
        errors.append(
            "frozen parent direction timestamp must include an explicit timezone for an approved extension"
        )
    if approved_at is not None and parent_frozen_at is not None:
        if approved_at < parent_frozen_at:
            errors.append(
                "direction extension approval predates the frozen parent direction"
            )

    parent_artifacts = {
        item.get("id"): item
        for item in parent_package.get("artifacts", [])
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    affected = flattened_matrix(scope.get("affected_matrix", []))
    if inherits_parent_coverage(context):
        expected_reuse = unchanged_parent_artifacts(parent_package, scope.get("affected_matrix"), target_scope=scope.get("delivery_targets", []))
        if extension.get("reuse") != expected_reuse:
            errors.append("inherited extension reuse must retain every eligible unchanged state-scoped parent artifact exactly")
    for item in extension.get("reuse", []):
        if not isinstance(item, dict):
            continue
        artifact_id = item.get("artifact_id")
        parent_artifact = parent_artifacts.get(artifact_id)
        if parent_artifact is None:
            errors.append(
                f"direction extension reused artifact {artifact_id!r} is absent from the frozen parent"
            )
            continue
        expected = {
            "artifact_id": artifact_id,
            "sha256": parent_artifact.get("sha256"),
            "targets": parent_artifact.get("targets"),
            "surfaces": parent_artifact.get("surfaces"),
            "states": parent_artifact.get("states"),
            "flows": parent_artifact.get("flows"),
        }
        if item != expected:
            errors.append(
                f"direction extension reused artifact {artifact_id!r} scope/hash is stale"
            )
            continue
        reused_cells = {
            (target, surface, state)
            for target in item.get("targets", [])
            for surface in item.get("surfaces", [])
            for state in item.get("states", [])
        }
        if reused_cells & affected:
            errors.append(
                f"direction extension reused artifact {artifact_id!r} overlaps changed/new cells"
            )

    narrowed = not (
        delta.get("visual_language_change") is True
        or delta.get("layout_archetype_change") is True
    )
    parent_signature = expected_parent.get("direction_signature_sha256")
    if narrowed and isinstance(parent_signature, str):
        for candidate in style_fit.get("candidates", []):
            if isinstance(candidate, dict) and sha_json(
                direction_signature(candidate)
            ) != parent_signature:
                errors.append(
                    f"candidate {candidate.get('id')!r} changes the frozen direction signature; full mode exploration is required"
                )
    selection = style_fit.get("selection", {})
    if isinstance(selection, dict) and selection.get("status") == "selected":
        if selection.get("selected_by") != approval.get("selected_by"):
            errors.append(
                "current direction selection must use the human identity bound to the delta approval"
            )
        selected_at = parse_aware_timestamp(selection.get("selected_at"))
        if selected_at is None:
            errors.append(
                "current direction selection timestamp must include an explicit timezone"
            )
        if selected_at is not None and approved_at is not None:
            if selected_at < approved_at:
                errors.append("current direction selection predates delta approval")

    summary["extension_valid"] = not errors
    return errors, summary


def sync_bindings(
    repo: Path,
    run: Path,
    taxonomy: dict[str, Any],
    context: dict[str, Any],
    catalog: dict[str, Any],
    style_fit: dict[str, Any],
    package: dict[str, Any],
) -> None:
    if (run / "direction-lock.json").exists():
        raise DeliveryError(
            "run is frozen; create a new run instead of mutating its bindings"
        )
    taxonomy_errors = validate_taxonomy(taxonomy)
    context_errors = validate_context(
        context, read_json(repo / ".ui-os" / "project.json", anchor=repo)
    )
    extension_errors: list[str] = []
    if not context_errors and is_approved_direction_extension(context):
        extension_errors, _extension_summary = validate_direction_extension(
            repo, run, context, style_fit
        )
    if taxonomy_errors or context_errors or extension_errors:
        raise DeliveryError(
            "cannot sync invalid taxonomy/context/direction extension:\n- "
            + "\n- ".join(taxonomy_errors + context_errors + extension_errors)
        )
    catalog["bindings"] = {
        "context_sha256": sha_json(context),
        "taxonomy_sha256": sha_json(taxonomy),
    }
    write_json(run / "catalog.json", catalog, anchor=repo)
    catalog_errors = validate_catalog(catalog, context, taxonomy, repo, run)
    if catalog_errors:
        raise DeliveryError(
            "cannot sync invalid catalog:\n- " + "\n- ".join(catalog_errors)
        )
    style_fit["bindings"] = {
        "context_sha256": sha_json(context),
        "catalog_sha256": sha_json(catalog),
        "taxonomy_sha256": sha_json(taxonomy),
    }
    write_json(run / "style-fit.json", style_fit, anchor=repo)
    structural_fit_errors = validate_style_fit(
        style_fit, context, catalog, taxonomy, quality_gates=False, repo=repo, run=run
    )
    if structural_fit_errors:
        raise DeliveryError(
            "cannot sync invalid style fit:\n- " + "\n- ".join(structural_fit_errors)
        )
    package["bindings"] = {
        "context_sha256": sha_json(context),
        "catalog_sha256": sha_json(catalog),
        "style_fit_sha256": sha_json(style_fit),
        "taxonomy_sha256": sha_json(taxonomy),
    }
    write_json(run / "package.json", package, anchor=repo)


def make_initial_documents(
    project: dict[str, Any], taxonomy: dict[str, Any], run_id: str, mode: str
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    product = project.get("product") if isinstance(project.get("product"), dict) else {}
    primary_users = (
        product.get("primary_users")
        if isinstance(product.get("primary_users"), list)
        else []
    )
    audiences = [
        {
            "id": re.sub(r"[^a-z0-9._-]+", "-", str(user).lower()).strip("-")
            or f"audience-{index + 1}",
            "name": str(user),
            "facts": [],
            "hypotheses": [],
            "unknowns": [
                "skill, frequency, urgency, environment, and accessibility needs need evidence"
            ],
        }
        for index, user in enumerate(primary_users)
        if str(user).strip()
    ]
    if not audiences:
        audiences = [
            {
                "id": "primary-audience",
                "name": "Primary audience",
                "facts": [],
                "hypotheses": [],
                "unknowns": ["audience profile requires evidence"],
            }
        ]
    jobs = (
        product.get("critical_jobs")
        if isinstance(product.get("critical_jobs"), list)
        and product.get("critical_jobs")
        else ["complete the primary task"]
    )
    context = {
        "schema_version": "uios.design-context/v0.4",
        "run_id": run_id,
        "mode": mode,
        "project": {
            "id": str(product.get("id") or "product"),
            "name": str(product.get("name") or "Product"),
            "product_class": "unknown",
            "lifecycle": "unknown",
            "trust_context": "unknown",
            "contract_fingerprint": project_fingerprint(project),
        },
        "targets": list(project.get("targets") or []),
        "audiences": audiences,
        "jobs": jobs,
        "brand": {
            "facts": [],
            "hypotheses": [],
            "unknowns": ["brand voice and visual equity need evidence"],
        },
        "content": {
            "facts": [],
            "hypotheses": [],
            "unknowns": [
                "density, localization, and content variability need evidence"
            ],
        },
        "constraints": {
            "facts": [],
            "hypotheses": [],
            "unknowns": [
                "performance, accessibility, framework, and legacy constraints need evidence"
            ],
        },
        "evidence": [],
        "unknowns": [
            "replace unknowns with sourced facts before material direction selection"
        ],
    }
    catalog = {
        "schema_version": "uios.style-catalog/v0.4",
        "run_id": run_id,
        "bindings": {
            "context_sha256": sha_json(context),
            "taxonomy_sha256": sha_json(taxonomy),
        },
        "freshness": {
            "status": "not_required" if mode == "mechanical" else "refresh_required",
            "researched_at": None,
            "triggers": ["on_use"],
            "source_receipts": [],
        },
        "entries": [],
    }
    gates = [
        {
            "id": gate,
            "status": "not_applicable" if mode == "mechanical" else "unknown",
            "evidence": [],
            "rationale": "Mechanical change has no visual or interaction impact."
            if mode == "mechanical"
            else "Resolve from current project and target evidence.",
        }
        for gate in sorted(HARD_GATE_IDS)
    ]
    style_fit = {
        "schema_version": "uios.style-fit/v0.4",
        "run_id": run_id,
        "mode": mode,
        "bindings": {
            "context_sha256": sha_json(context),
            "catalog_sha256": sha_json(catalog),
            "taxonomy_sha256": sha_json(taxonomy),
        },
        "hard_gates": gates,
        "candidates": [],
        "selection": {
            "status": "not_required" if mode == "mechanical" else "pending",
            "selected_candidate_id": None,
            "selected_by": None,
            "selected_at": None,
            "approval_note": None,
        },
        "rejections": [],
        "unknowns": [],
    }
    package = {
        "schema_version": "uios.design-package/v0.4",
        "run_id": run_id,
        "mode": mode,
        "bindings": {
            "context_sha256": sha_json(context),
            "catalog_sha256": sha_json(catalog),
            "style_fit_sha256": sha_json(style_fit),
            "taxonomy_sha256": sha_json(taxonomy),
        },
        "status": "draft",
        "coverage": {"key_flows": [], "prototype_flows": [], "target_state_matrix": []},
        "artifacts": [],
    }
    return context, catalog, style_fit, package


def cmd_init(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run = run_path(repo, args.run_id)
    if run.exists():
        raise DeliveryError(f"design run already exists: {run}")
    project = read_json(repo / ".ui-os" / "project.json", anchor=repo)
    taxonomy_source = (
        Path(args.taxonomy).expanduser() if args.taxonomy else DEFAULT_TAXONOMY
    )
    if taxonomy_source.is_symlink() or not taxonomy_source.is_file():
        raise DeliveryError(
            f"taxonomy source is missing or a symlink: {taxonomy_source}"
        )
    taxonomy = read_json(taxonomy_source)
    taxonomy_errors = validate_taxonomy(taxonomy)
    if taxonomy_errors:
        raise DeliveryError(
            "invalid style taxonomy:\n- " + "\n- ".join(taxonomy_errors)
        )
    project_design = (
        project.get("design") if isinstance(project.get("design"), dict) else {}
    )
    requirement = project_design.get("requirement")
    if requirement and requirement != args.mode:
        raise DeliveryError(
            f"run mode {args.mode} does not match project.design.requirement {requirement}"
        )
    run.mkdir(parents=True)
    (run / "objects").mkdir()
    (run / "receipts").mkdir()
    context, catalog, style_fit, package = make_initial_documents(
        project, taxonomy, args.run_id, args.mode
    )
    write_json(run / "taxonomy.json", taxonomy, anchor=repo)
    write_json(run / "context.json", context, anchor=repo)
    write_json(run / "catalog.json", catalog, anchor=repo)
    write_json(run / "style-fit.json", style_fit, anchor=repo)
    write_json(run / "package.json", package, anchor=repo)
    print(f"Initialized UIOS design run: {run}")
    print(f"Mode: {args.mode} | taxonomy snapshot: {sha_json(taxonomy)}")
    print("Product source was not modified")
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run, _project, taxonomy, context, catalog, style_fit, package = load_documents(
        repo, args.run
    )
    sync_bindings(repo, run, taxonomy, context, catalog, style_fit, package)
    print("Synchronized explicit run bindings; prior review receipts are now stale")
    return 0


def cas_copy(repo: Path, run: Path, source: Path) -> tuple[str, str, int]:
    source = Path(os.path.abspath(source.expanduser()))
    try:
        metadata = source.lstat()
    except FileNotFoundError as exc:
        raise DeliveryError(f"artifact source does not exist: {source}") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise DeliveryError(
            f"artifact source must be a regular non-symlink file: {source}"
        )
    if metadata.st_size <= 0:
        raise DeliveryError("empty design artifacts are not accepted")
    digest = sha_file(source)
    rel = f"objects/{digest[:2]}/{digest}"
    destination = run.joinpath(*PurePosixPath(rel).parts)
    if destination.exists():
        ensure_internal_file(repo, destination)
        if sha_file(destination) != digest:
            raise DeliveryError(f"CAS collision or tampering at {destination}")
    else:
        atomic_bytes(destination, source.read_bytes(), anchor=repo)
    return rel, digest, metadata.st_size


def cas_ref(
    repo: Path,
    run: Path,
    source: Path,
    *,
    source_tool: str,
    media_type: str | None = None,
) -> dict[str, Any]:
    rel, digest, size = cas_copy(repo, run, source)
    return {
        "path": rel,
        "sha256": digest,
        "size_bytes": size,
        "media_type": media_type
        or mimetypes.guess_type(str(source))[0]
        or "application/json",
        "source_tool": source_tool,
    }


def cmd_cas_import(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run = run_path(repo, args.run)
    ensure_internal_file(repo, run / "context.json")
    if (run / "direction-lock.json").exists():
        raise DeliveryError("run is frozen; CAS is immutable")
    ref = cas_ref(repo, run, Path(args.file), source_tool=args.source_tool)
    print(json.dumps(ref, ensure_ascii=False, indent=2))
    return 0


def cmd_import_research_source(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run, _project, _taxonomy, _context, _catalog, _style_fit, _package = load_documents(
        repo, args.run
    )
    bundle = Path(args.bundle).expanduser().resolve()
    envelope_path = bundle / "design-source-envelope.json"
    if (
        bundle.is_symlink()
        or not bundle.is_dir()
        or envelope_path.is_symlink()
        or not envelope_path.is_file()
    ):
        raise DeliveryError(
            "research source bundle must be a regular directory with design-source-envelope.json"
        )
    portable = read_json(envelope_path)
    keys = {
        "schema_version",
        "publisher_id",
        "locator",
        "content_sha256",
        "retrieved_at",
        "source_id",
        "source_artifact",
        "grounded_manifest",
        "research_review",
    }
    if (
        not isinstance(portable, dict)
        or set(portable) != keys
        or portable.get("schema_version") != "uios.research-receipt/v0.4"
    ):
        raise DeliveryError("research source bundle envelope is invalid")

    imported: dict[str, dict[str, Any]] = {}
    for field in ("source_artifact", "grounded_manifest", "research_review"):
        item = portable.get(field)
        if not isinstance(item, dict) or set(item) != {
            "file",
            "sha256",
            "size_bytes",
            "media_type",
            "source_tool",
        }:
            raise DeliveryError(f"research source bundle {field} metadata is invalid")
        filename = item.get("file")
        if not isinstance(filename, str) or Path(filename).name != filename:
            raise DeliveryError(f"research source bundle {field} filename is unsafe")
        source = bundle / filename
        if (
            source.is_symlink()
            or not source.is_file()
            or sha_file(source) != item.get("sha256")
            or source.stat().st_size != item.get("size_bytes")
        ):
            raise DeliveryError(f"research source bundle {field} hash/size is stale")
        imported[field] = cas_ref(
            repo,
            run,
            source,
            source_tool=str(item.get("source_tool")),
            media_type=str(item.get("media_type")),
        )

    envelope = {
        "schema_version": portable["schema_version"],
        "publisher_id": portable["publisher_id"],
        "locator": portable["locator"],
        "content_sha256": portable["content_sha256"],
        "source_id": portable["source_id"],
        "source_artifact_ref": imported["source_artifact"],
        "grounded_manifest_ref": imported["grounded_manifest"],
        "research_review_ref": imported["research_review"],
    }
    temporary = bundle / ".uios-import-envelope.tmp.json"
    temporary.write_bytes(pretty_bytes(envelope))
    try:
        envelope_ref = cas_ref(
            repo,
            run,
            temporary,
            source_tool="uios-research-design-handoff",
            media_type="application/json",
        )
    finally:
        temporary.unlink(missing_ok=True)
    result = {
        "id": args.source_id or portable["source_id"],
        "publisher_id": portable["publisher_id"],
        "locator": portable["locator"],
        "retrieved_at": portable["retrieved_at"],
        "content_sha256": portable["content_sha256"],
        "license": args.license,
        "research_manifest_ref": envelope_ref,
    }
    validation_errors: list[str] = []
    validate_research_bundle(
        repo, run, result, "imported research source", validation_errors
    )
    if validation_errors:
        raise DeliveryError(
            "research source bundle failed verification:\n- "
            + "\n- ".join(validation_errors)
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_attach(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run, _project, taxonomy, context, catalog, style_fit, package = load_documents(
        repo, args.run
    )
    if (run / "direction-lock.json").exists():
        raise DeliveryError("run is frozen; create a new run rather than mutating it")
    pre_errors = (
        validate_taxonomy(taxonomy)
        + validate_context(
            context, read_json(repo / ".ui-os" / "project.json", anchor=repo)
        )
        + validate_catalog(catalog, context, taxonomy, repo, run)
        + validate_style_fit(style_fit, context, catalog, taxonomy, quality_gates=False, repo=repo, run=run)
    )
    extension_valid = False
    if not pre_errors and is_approved_direction_extension(context):
        extension_errors, extension_summary = validate_direction_extension(
            repo, run, context, style_fit
        )
        pre_errors += extension_errors
        extension_valid = not extension_errors and bool(
            extension_summary.get("extension_valid")
        )
    if pre_errors:
        raise DeliveryError(
            "run bindings or structures are invalid; use sync after editing:\n- "
            + "\n- ".join(pre_errors)
        )
    group, kind = args.group, args.kind
    if kind not in GROUP_KINDS[group]:
        raise DeliveryError(f"kind {kind} is not valid for group {group}")
    rel, digest, size = cas_copy(repo, run, Path(args.file))
    artifact_id = args.artifact_id or f"{group}-{kind}-{digest[:12]}"
    if not ID_RE.fullmatch(artifact_id):
        raise DeliveryError(f"invalid artifact id: {artifact_id!r}")
    if any(item.get("id") == artifact_id for item in package.get("artifacts", [])):
        raise DeliveryError(f"artifact id already exists: {artifact_id}")
    allowed_targets = delivery_targets(context, extension_valid=extension_valid)
    targets = parse_csv(args.target) or allowed_targets
    unknown_targets = sorted(set(targets) - set(allowed_targets))
    if unknown_targets:
        raise DeliveryError(
            f"artifact targets outside current delivery scope: {', '.join(unknown_targets)}"
        )
    surfaces = parse_csv(args.surface)
    states = parse_csv(args.state)
    flows = parse_csv(args.flow)
    if extension_valid:
        scope = context["delivery_scope"]
        total = (inherited_extension_coverage(extension_parent_package(repo, context), scope)
                 if inherits_parent_coverage(context) and kind == "fidelity_contract" else None)
        extra_flows = sorted(set(flows) - set(total["key_flows"] if total is not None else scope["affected_flows"]))
        if extra_flows:
            raise DeliveryError(
                "artifact flows exceed approved affected scope: "
                + ", ".join(extra_flows)
            )
        if surfaces and states:
            requested_cells = {
                (target, surface, state)
                for target in targets
                for surface in surfaces
                for state in states
            }
            outside = sorted(
                requested_cells - flattened_matrix(total["target_state_matrix"] if total is not None else scope["affected_matrix"])
            )
            if outside:
                raise DeliveryError(
                    f"artifact target/surface/state cells exceed approved delta: {outside}"
                )
    media_type = (
        args.media_type
        or mimetypes.guess_type(args.file)[0]
        or "application/octet-stream"
    )
    prototype_manifest = None
    if args.prototype_manifest:
        if kind != "interactive_prototype":
            raise DeliveryError(
                "--prototype-manifest is only valid for interactive_prototype"
            )
        prototype_manifest = cas_ref(
            repo,
            run,
            Path(args.prototype_manifest),
            source_tool=args.prototype_tool or "unknown",
        )
    if kind == "interactive_prototype" and args.executable and not prototype_manifest:
        raise DeliveryError(
            "executable interactive_prototype requires --prototype-manifest with real states and actions"
        )
    artifact = {
        "id": artifact_id,
        "group": group,
        "kind": kind,
        "path": rel,
        "sha256": digest,
        "size_bytes": size,
        "media_type": media_type,
        "source_name": Path(args.file).name,
        "editable": bool(args.editable),
        "executable": bool(args.executable),
        "targets": targets,
        "surfaces": surfaces,
        "states": states,
        "flows": flows,
        "prototype_manifest": prototype_manifest,
    }
    package.setdefault("artifacts", []).append(artifact)
    coverage = package.setdefault(
        "coverage", {"key_flows": [], "prototype_flows": [], "target_state_matrix": []}
    )
    coverage["key_flows"] = list(dict.fromkeys(coverage.get("key_flows", []) + flows))
    if kind == "interactive_prototype" and args.executable:
        coverage["prototype_flows"] = list(
            dict.fromkeys(coverage.get("prototype_flows", []) + flows)
        )
    if surfaces and states:
        for target in targets:
            for surface in surfaces:
                existing = next(
                    (
                        cell
                        for cell in coverage["target_state_matrix"]
                        if cell.get("target") == target
                        and cell.get("surface") == surface
                    ),
                    None,
                )
                if existing:
                    existing["states"] = list(
                        dict.fromkeys(existing.get("states", []) + states)
                    )
                else:
                    coverage["target_state_matrix"].append(
                        {"target": target, "surface": surface, "states": states}
                    )
    package["bindings"] = {
        "context_sha256": sha_json(context),
        "catalog_sha256": sha_json(catalog),
        "style_fit_sha256": sha_json(style_fit),
        "taxonomy_sha256": sha_json(taxonomy),
    }
    write_json(run / "package.json", package, anchor=repo)
    print(json.dumps(artifact, ensure_ascii=False, indent=2))
    return 0


def tree_sha256(root: Path, *, allow_authoring_links: bool = False) -> str:
    digest = hashlib.sha256()
    if root.is_symlink() or not root.is_dir():
        raise DeliveryError(f"run root must be a regular directory: {root}")
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        if path.is_symlink():
            # Authoring tool installations may have .bin links. Preserve their
            # link bytes without dereferencing; never accept links in CAS,
            # receipts, contracts or other authoritative run inputs.
            relative = path.relative_to(root)
            if not allow_authoring_links or relative.parts[0] != "authoring":
                raise DeliveryError(f"run trees may not contain symlinks: {path}")
            encoded = relative.as_posix().encode("utf-8")
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
            digest.update(hashlib.sha256(b"symlink\x00" + os.fsencode(os.readlink(path))).digest())
            continue
        if path.is_dir():
            continue
        if not path.is_file():
            raise DeliveryError(f"run trees may contain only regular files: {path}")
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(bytes.fromhex(sha_file(path)))
    return digest.hexdigest()


def cmd_clone_draft(args: argparse.Namespace) -> int:
    """Create a new authoring baseline; preserve original observations and bytes."""
    repo = repo_path(args.repo)
    source, _project, taxonomy, context, catalog, style_fit, package = load_documents(repo, args.from_run)
    destination = run_path(repo, args.new_run)
    if destination.exists() or destination.is_symlink():
        raise DeliveryError("destination run already exists")
    if (source / "direction-lock.json").exists() or package.get("status") != "draft":
        raise DeliveryError("clone-draft requires an unfrozen mutable draft")
    before = tree_sha256(source, allow_authoring_links=True)
    try:
        shutil.copytree(source, destination, symlinks=True)
        receipts = destination / "receipts"
        if receipts.exists():
            shutil.rmtree(receipts)
        receipts.mkdir()
        for doc, name in ((context, "context.json"), (catalog, "catalog.json"),
                          (style_fit, "style-fit.json"), (package, "package.json")):
            doc["run_id"] = args.new_run
            write_json(destination / name, doc, anchor=repo)
        sync_bindings(repo, destination, taxonomy, context, catalog, style_fit, package)
        if tree_sha256(source, allow_authoring_links=True) != before:
            raise DeliveryError("source draft changed during clone")
    except Exception:
        if destination.exists():
            shutil.rmtree(destination)
        raise
    print(json.dumps({
        "source_run": args.from_run, "source_run_sha256": before,
        "source_preserved": True, "new_run": args.new_run,
        "implementation_authorized": False,
        "note": "Draft only. Rebind authored run IDs/fidelity artifacts and complete design or implementation-only review before freeze.",
    }, indent=2))
    return 0


def validate_extension_scope_manifest(value: Any) -> list[str]:
    errors: list[str] = []
    keys = {
        "schema_version",
        "delta_id",
        "summary",
        "rationale",
        "classifications",
        "visual_language_change",
        "layout_archetype_change",
        "delivery_targets",
        "deferred_targets",
        "affected_flows",
        "affected_matrix",
        "cross_target_impact",
        "release_claim",
    }
    if not exact_keys(value, keys, "extension_scope", errors):
        return errors
    if value.get("schema_version") != "uios.extension-scope/v0.1":
        errors.append(
            "extension_scope.schema_version must be uios.extension-scope/v0.1"
        )
    check_id(value.get("delta_id"), "extension_scope.delta_id", errors)
    for key in ("summary", "rationale"):
        item = value.get(key)
        if not isinstance(item, str) or len(item.strip()) < 20:
            errors.append(
                f"extension_scope.{key} must be substantive (at least 20 characters)"
            )
    classes = set(
        string_list(
            value.get("classifications"),
            "extension_scope.classifications",
            errors,
            nonempty=True,
        )
    )
    unknown = sorted(classes - EXTENSION_CLASSIFICATIONS)
    if unknown:
        errors.append(
            "extension_scope.classifications contains unknown values: "
            + ", ".join(unknown)
        )
    for key in ("visual_language_change", "layout_archetype_change"):
        if not isinstance(value.get(key), bool):
            errors.append(f"extension_scope.{key} must be boolean")
    # Reuse the exact target/scope validator used by design validation.
    scope = {
        "kind": "incremental",
        "delivery_targets": value.get("delivery_targets"),
        "deferred_targets": value.get("deferred_targets"),
        "affected_flows": value.get("affected_flows"),
        "affected_matrix": value.get("affected_matrix"),
        "cross_target_impact": value.get("cross_target_impact"),
        "release_claim": value.get("release_claim"),
    }
    # Project targets are injected by cmd_migrate_extension; validate the
    # generic fields here and the exact complement there.
    current = value.get("delivery_targets")
    deferred = value.get("deferred_targets")
    inferred_targets = (
        list(current) if isinstance(current, list) else []
    ) + [
        item.get("target")
        for item in (deferred if isinstance(deferred, list) else [])
        if isinstance(item, dict) and isinstance(item.get("target"), str)
    ]
    errors.extend(validate_delivery_scope_structure(scope, inferred_targets, inherited_coverage=True))
    return errors


def unchanged_parent_artifacts(
    parent_package: dict[str, Any], affected_matrix: Any, *, target_scope: list[str] | None = None
) -> list[dict[str, Any]]:
    affected = flattened_matrix(affected_matrix)
    result: list[dict[str, Any]] = []
    for artifact in parent_package.get("artifacts", []):
        if not isinstance(artifact, dict):
            continue
        # A fidelity contract binds its own run and the complete artifact set;
        # it must always be newly authored, never carried as a stale attachment.
        if artifact.get("kind") == "fidelity_contract":
            continue
        targets = artifact.get("targets")
        surfaces = artifact.get("surfaces")
        states = artifact.get("states")
        if not all(isinstance(item, list) and item for item in (targets, surfaces, states)):
            continue
        if target_scope is not None and not set(targets) <= set(target_scope):
            continue
        cells = {
            (target, surface, state)
            for target in targets
            for surface in surfaces
            for state in states
        }
        if cells & affected:
            continue
        result.append(
            {
                "artifact_id": artifact.get("id"),
                "sha256": artifact.get("sha256"),
                "targets": targets,
                "surfaces": surfaces,
                "states": states,
                "flows": artifact.get("flows", []),
            }
        )
    return result


def cmd_migrate_extension(args: argparse.Namespace) -> int:
    """Clone a draft into an audited extension run without mutating the draft."""
    repo = repo_path(args.repo)
    source_run = run_path(repo, args.from_run)
    new_run = run_path(repo, args.new_run)
    if new_run.exists():
        raise DeliveryError(f"destination design run already exists: {new_run}")
    if (source_run / "direction-lock.json").exists():
        raise DeliveryError(
            "source run is frozen; migrate from a mutable draft and preserve frozen runs"
        )
    (
        _source,
        project,
        taxonomy,
        context,
        catalog,
        style_fit,
        package,
    ) = load_documents(repo, args.from_run)
    if is_approved_direction_extension(context):
        raise DeliveryError(
            "source run is already an approved direction extension; create a fresh draft before extending again"
        )
    if package.get("status") != "draft":
        raise DeliveryError("source run must remain a mutable draft")
    scope_manifest = read_json(Path(args.scope_file).expanduser().resolve())
    scope_errors = validate_extension_scope_manifest(scope_manifest)
    project_targets = list(project.get("targets", []))
    scope = {
        "kind": "incremental",
        "delivery_targets": scope_manifest.get("delivery_targets"),
        "deferred_targets": scope_manifest.get("deferred_targets"),
        "affected_flows": scope_manifest.get("affected_flows"),
        "affected_matrix": scope_manifest.get("affected_matrix"),
        "cross_target_impact": scope_manifest.get("cross_target_impact"),
        "release_claim": scope_manifest.get("release_claim"),
    }
    scope_errors.extend(validate_delivery_scope_structure(scope, project_targets, inherited_coverage=True))
    if scope_errors:
        raise DeliveryError(
            "invalid extension scope manifest:\n- " + "\n- ".join(scope_errors)
        )
    if not re.fullmatch(
        r"human-user:[a-z0-9][a-z0-9._-]*", args.selected_by.casefold()
    ):
        raise DeliveryError("--selected-by must use human-user:<id>")
    if len(args.approval_note.strip()) < 20:
        raise DeliveryError("--approval-note must preserve substantive explicit approval")
    approved_at_value = parse_aware_timestamp(args.approved_at)
    if approved_at_value is None:
        raise DeliveryError(
            "--approved-at must be an ISO timestamp from the approval event with an explicit timezone"
        )
    if approved_at_value > datetime.now(timezone.utc):
        raise DeliveryError("--approved-at cannot be in the future")
    approval_source = Path(args.approval_evidence).expanduser().resolve()
    if approval_source.is_symlink() or not approval_source.is_file():
        raise DeliveryError("--approval-evidence must be a regular non-symlink file")
    try:
        approval_text = approval_source.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise DeliveryError("--approval-evidence must be valid UTF-8") from exc
    if args.approval_note.strip() not in approval_text:
        raise DeliveryError(
            "--approval-note must appear verbatim in --approval-evidence"
        )

    parent_errors, parent_summary, parent_docs = validate_run(
        repo, args.parent_run, require_frozen=True
    )
    if parent_errors or not parent_summary.get("frozen"):
        raise DeliveryError(
            "parent direction must be a fully valid reviewed frozen run:\n- "
            + "\n- ".join(parent_errors or ["direction is not frozen"])
        )
    (
        parent_run,
        _parent_project,
        parent_taxonomy,
        parent_context,
        parent_catalog,
        parent_style_fit,
        parent_package,
    ) = parent_docs
    inherited_stage = parent_style_fit.get("capability_stage")
    if isinstance(inherited_stage, dict):
        # New draft only. Parent/source remain untouched, including original
        # failures. Existing authored staged debt is validated, never replaced.
        if style_fit.get("capability_stage") is None:
            style_fit["schema_version"] = "uios.style-fit/v0.5"
            style_fit["capability_stage"] = copy.deepcopy(inherited_stage)
            debt_gates = {o["gate"] for o in inherited_stage["runtime_obligations"]}
            inherited_gates = {g["id"]: g for g in parent_style_fit["hard_gates"] if g["id"] in debt_gates}
            style_fit["hard_gates"] = [copy.deepcopy(inherited_gates.get(g["id"], g)) for g in style_fit["hard_gates"]]
        draft_context = dict(context, delivery_scope=scope, direction_extension={"strategy": "approved_direction_extension"}, schema_version="uios.design-context/v0.5")
        inheritance_errors = staged_inheritance_errors(parent_context, parent_style_fit, draft_context, style_fit)
        if inheritance_errors:
            raise DeliveryError("cannot migrate staged direction extension:\n- " + "\n- ".join(inheritance_errors))
    if context.get("mode") != parent_context.get("mode"):
        raise DeliveryError(
            "source draft mode must exactly match the frozen parent; mode downgrade is forbidden"
        )
    if context.get("mode") == "mechanical":
        raise DeliveryError("material direction extensions cannot use mechanical mode")
    parent_lock_path = parent_run / "direction-lock.json"
    parent_lock = read_json(parent_lock_path, anchor=repo)
    parent_selection = parent_style_fit.get("selection", {})
    selected_candidate_id = parent_selection.get("selected_candidate_id")
    selected_parent = next(
        (
            item
            for item in parent_style_fit.get("candidates", [])
            if isinstance(item, dict) and item.get("id") == selected_candidate_id
        ),
        None,
    )
    if selected_parent is None:
        raise DeliveryError("frozen parent has no resolvable human-selected candidate")
    reuse = unchanged_parent_artifacts(
        parent_package, scope_manifest.get("affected_matrix"), target_scope=scope["delivery_targets"]
    )
    if not reuse:
        raise DeliveryError(
            "no unchanged state-scoped parent artifacts can be reused; affected_matrix must contain only changed/new cells, not unchanged inherited coverage. If all parent cells really change, use ordinary full exploration"
        )
    total_coverage = inherited_extension_coverage(parent_package, scope)
    inherited_ids = {item["artifact_id"] for item in reuse}
    inherited_artifacts = [a for a in parent_package["artifacts"] if a["id"] in inherited_ids]
    source_artifacts = {a["id"]: a for a in package.get("artifacts", [])}
    for artifact in inherited_artifacts:
        if artifact["id"] in source_artifacts and source_artifacts[artifact["id"]] != artifact:
            raise DeliveryError(f"source draft artifact {artifact['id']!r} conflicts with an unchanged frozen parent artifact; explicitly rename/remove the unapproved draft attachment before retrying")
    source_digest = tree_sha256(source_run)
    assert_no_symlinks(repo, source_run)

    try:
        shutil.copytree(source_run, new_run, symlinks=False)
        receipts = new_run / "receipts"
        if receipts.exists():
            shutil.rmtree(receipts)
        receipts.mkdir()
        (new_run / "direction-lock.json").unlink(missing_ok=True)
        for artifact in inherited_artifacts:
            source_errors = []
            validate_artifact_path(repo, parent_run, artifact, "inherited artifact", source_errors)
            if source_errors:
                raise DeliveryError("cannot inherit parent artifact:\n- " + "\n- ".join(source_errors))
            rel, digest, size = cas_copy(repo, new_run, parent_run / artifact["path"])
            if (rel, digest, size) != (artifact["path"], artifact["sha256"], artifact["size_bytes"]):
                raise DeliveryError("inherited artifact identity changed")
            ref = artifact.get("prototype_manifest")
            if ref is not None:
                source = validate_cas_ref(repo, parent_run, ref, "inherited prototype manifest", source_errors)
                if source_errors or source is None:
                    raise DeliveryError("cannot inherit invalid parent prototype manifest")
                if cas_copy(repo, new_run, source) != (ref["path"], ref["sha256"], ref["size_bytes"]):
                    raise DeliveryError("inherited prototype manifest identity changed")
            if artifact["id"] not in source_artifacts:
                package.setdefault("artifacts", []).append(copy.deepcopy(artifact))
        if isinstance(inherited_stage, dict):
            for item in inherited_stage["runtime_obligations"] + inherited_stage["design_assessments"]:
                for ref in item["evidence_refs"]:
                    ref_errors = []
                    source = validate_cas_ref(repo, parent_run, ref, "inherited stage evidence", ref_errors)
                    if ref_errors or source is None:
                        raise DeliveryError("cannot inherit invalid parent stage evidence")
                    rel, digest, size = cas_copy(repo, new_run, source)
                    if (rel, digest, size) != (ref["path"], ref["sha256"], ref["size_bytes"]):
                        raise DeliveryError("inherited stage evidence identity changed")

        approval_ref = cas_ref(
            repo,
            new_run,
            approval_source,
            source_tool="human-conversation-evidence",
            media_type=mimetypes.guess_type(str(approval_source))[0] or "text/plain",
        )
        lock_bindings = parent_lock.get("bindings", {})
        context["schema_version"] = "uios.design-context/v0.5"
        context["run_id"] = args.new_run
        context["delivery_scope"] = scope
        context["direction_extension"] = {
            "schema_version": "uios.approved-direction-extension/v0.2",
            "strategy": "approved_direction_extension",
            "parent": {
                "run_id": args.parent_run,
                "direction_lock_sha256": sha_file(parent_lock_path),
                "context_sha256": sha_json(parent_context),
                "catalog_sha256": sha_json(parent_catalog),
                "style_fit_sha256": sha_json(parent_style_fit),
                "design_package_sha256": sha_json(parent_package),
                "taxonomy_sha256": sha_json(parent_taxonomy),
                "design_review_sha256": lock_bindings.get("design_review_sha256"),
                "selected_candidate_id": selected_candidate_id,
                "selection_sha256": sha_json(parent_selection),
                "direction_signature_sha256": sha_json(
                    direction_signature(selected_parent)
                ),
            },
            "delta": {
                "id": scope_manifest["delta_id"],
                "summary": scope_manifest["summary"],
                "rationale": scope_manifest["rationale"],
                "classifications": scope_manifest["classifications"],
                "visual_language_change": scope_manifest[
                    "visual_language_change"
                ],
                "layout_archetype_change": scope_manifest[
                    "layout_archetype_change"
                ],
                "affected_flows": scope_manifest["affected_flows"],
                "affected_matrix": scope_manifest["affected_matrix"],
            },
            "approval": {
                "selected_by": args.selected_by,
                "approved_at": args.approved_at,
                "approval_note": args.approval_note,
                "evidence_ref": approval_ref,
            },
            "reuse": reuse,
        }
        evidence_id = f"direction-extension-approval-{approval_ref['sha256'][:12]}"
        context.setdefault("evidence", []).append(
            {
                "id": evidence_id,
                "kind": "conversation",
                "locator": approval_ref["path"],
                "captured_at": args.approved_at,
                "sha256": approval_ref["sha256"],
            }
        )
        catalog["run_id"] = args.new_run
        style_fit["run_id"] = args.new_run
        style_fit["selection"] = {
            "status": "pending",
            "selected_candidate_id": None,
            "selected_by": None,
            "selected_at": None,
            "approval_note": None,
        }
        package["run_id"] = args.new_run
        package["status"] = "draft"
        package["coverage"] = total_coverage
        write_json(new_run / "context.json", context, anchor=repo)
        write_json(new_run / "catalog.json", catalog, anchor=repo)
        write_json(new_run / "style-fit.json", style_fit, anchor=repo)
        write_json(new_run / "package.json", package, anchor=repo)
        sync_bindings(
            repo, new_run, taxonomy, context, catalog, style_fit, package
        )
        if tree_sha256(source_run) != source_digest:
            raise DeliveryError("source draft changed during migration")
    except Exception:
        if new_run.exists():
            shutil.rmtree(new_run)
        raise

    budget, budget_source = effective_exploration_budget(
        context, extension_valid=True
    )
    result = {
        "schema_version": "uios.extension-migration/v0.1",
        "source_run": args.from_run,
        "source_run_sha256": source_digest,
        "source_preserved": True,
        "new_run": args.new_run,
        "parent_run": args.parent_run,
        "parent_direction_lock_sha256": sha_file(parent_lock_path),
        "design_strategy": budget_source,
        "effective_exploration_budget": {
            "catalog_entries": budget[0],
            "style_clusters": budget[1],
            "layout_archetypes": budget[2],
            "direction_candidates": budget[3],
        },
        "project_targets": project_targets,
        "delivery_targets": scope["delivery_targets"],
        "deferred_targets": [item["target"] for item in scope["deferred_targets"]],
        "affected_flows": scope["affected_flows"],
        "affected_cells": len(flattened_matrix(scope["affected_matrix"])),
        "coverage_semantics": "inherited_parent_union_delta",
        "total_coverage_cells": len(flattened_matrix(total_coverage["target_state_matrix"])),
        "reused_parent_artifacts": len(reuse),
        "next_commands": [
            f"python3 {Path(__file__).resolve()} validate {repo} --run {args.new_run} --json",
            f"python3 {Path(__file__).resolve()} select {repo} --run {args.new_run} --candidate <approved-direction-candidate-id> --selected-by {args.selected_by} --approval-note <verbatim-substantive-approval>",
        ],
        "note": "The destination remains a draft. Current research, one direction-preserving rendered candidate, all changed/new state artifacts, fidelity, hard gates, independent review, and runtime authority remain mandatory.",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_select(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run, _project, taxonomy, context, catalog, style_fit, package = load_documents(
        repo, args.run
    )
    if (run / "direction-lock.json").exists():
        raise DeliveryError("run is frozen; selection cannot be changed")
    if context.get("mode") == "mechanical":
        raise DeliveryError("mechanical mode does not select a visual direction")
    candidate_ids = {
        item.get("id")
        for item in style_fit.get("candidates", [])
        if isinstance(item, dict)
    }
    if args.candidate not in candidate_ids:
        raise DeliveryError(f"unknown candidate: {args.candidate}")
    if not re.fullmatch(
        r"human-user:[a-z0-9][a-z0-9._-]*", args.selected_by.casefold()
    ):
        raise DeliveryError("--selected-by must use the explicit human-user:<id> lane")
    if len(args.approval_note.strip()) < 20:
        raise DeliveryError(
            "--approval-note must preserve a substantive explicit selection rationale"
        )
    if is_approved_direction_extension(context):
        extension_errors, extension_summary = validate_direction_extension(
            repo, run, context, style_fit
        )
        if extension_errors or not extension_summary.get("extension_valid"):
            raise DeliveryError(
                "cannot select against an invalid approved direction extension:\n- "
                + "\n- ".join(extension_errors or ["extension did not verify"])
            )
        approval = context["direction_extension"]["approval"]
        if args.selected_by != approval.get("selected_by"):
            raise DeliveryError(
                "--selected-by must exactly match the human identity bound to the delta approval"
            )
        approved_at = datetime.fromisoformat(
            str(approval.get("approved_at")).replace("Z", "+00:00")
        )
        if datetime.now(timezone.utc) < approved_at:
            raise DeliveryError("delta approval timestamp is in the future")
    style_fit["selection"] = {
        "status": "selected",
        "selected_candidate_id": args.candidate,
        "selected_by": args.selected_by,
        "selected_at": now_iso(),
        "approval_note": args.approval_note,
    }
    style_fit["bindings"] = {
        "context_sha256": sha_json(context),
        "catalog_sha256": sha_json(catalog),
        "taxonomy_sha256": sha_json(taxonomy),
    }
    write_json(run / "style-fit.json", style_fit, anchor=repo)
    package["bindings"] = {
        "context_sha256": sha_json(context),
        "catalog_sha256": sha_json(catalog),
        "style_fit_sha256": sha_json(style_fit),
        "taxonomy_sha256": sha_json(taxonomy),
    }
    write_json(run / "package.json", package, anchor=repo)
    print(f"Recorded explicit human selection: {args.candidate} by {args.selected_by}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    errors, summary, _docs = validate_run(repo, args.run, require_frozen=args.release)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    elif errors:
        print(f"UIOS design delivery validation failed ({len(errors)} issue(s)):")
        for error in errors:
            print(f"- {error}")
    else:
        print(f"UIOS design delivery passed: {args.run}")
        print(
            f"Mode: {summary['mode']} | artifacts: {summary['artifacts']} | frozen: {summary['frozen']}"
        )
    return 1 if errors else 0


def create_receipt(repo: Path, run: Path, receipt: dict[str, Any]) -> tuple[Path, str]:
    payload = pretty_bytes(receipt)
    digest = sha_bytes(payload)
    path = run / "receipts" / f"{digest}.json"
    if path.exists():
        ensure_internal_file(repo, path)
        if path.read_bytes() != payload:
            raise DeliveryError("receipt CAS collision")
    else:
        atomic_bytes(path, payload, anchor=repo)
    return path, digest


def cmd_review_receipt(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    errors, _summary, docs = validate_run(repo, args.run)
    run, _project, taxonomy, context, catalog, style_fit, package = docs
    if context.get("mode") == "mechanical":
        raise DeliveryError(
            "mechanical waiver is generated by freeze; an agent must not self-review it"
        )
    if package.get("status") != "candidate":
        raise DeliveryError("independent review requires designer-owned submit first")
    required_prefix = (
        "independent-agent:"
        if args.reviewer_kind == "independent_ai"
        else "human-designer:"
    )
    if not args.reviewer.casefold().startswith(required_prefix) or not identity_subject(
        args.reviewer
    ):
        raise DeliveryError(f"--reviewer must use the {required_prefix}<id> lane")
    if identity_subject(args.reviewer) == identity_subject(
        style_fit.get("selection", {}).get("selected_by")
    ):
        raise DeliveryError(
            "design reviewer must be independent from the human selector"
        )
    staged = style_fit.get("schema_version") == "uios.style-fit/v0.5"
    expected_scope = "implementation_only" if staged else "design_handoff"
    if getattr(args, "scope", "design_handoff") != expected_scope:
        raise DeliveryError(f"review scope must explicitly be {expected_scope}")
    if staged and getattr(args, "capability_stage_sha256", None) != sha_json(style_fit.get("capability_stage")):
        raise DeliveryError("implementation-only review requires --capability-stage-sha256 of the inspected obligation plan")
    if args.verdict == "pass" and errors:
        raise DeliveryError(
            "cannot issue pass receipt for a failing package:\n- " + "\n- ".join(errors)
        )
    receipt = {
        "schema_version": "uios.design-review/v0.4",
        "run_id": args.run,
        "mode": context["mode"],
        "reviewer": {"id": args.reviewer, "kind": args.reviewer_kind},
        "verdict": args.verdict,
        "issued_at": now_iso(),
        "bindings": {
            "context_sha256": sha_json(context),
            "catalog_sha256": sha_json(catalog),
            "style_fit_sha256": sha_json(style_fit),
            "design_package_sha256": sha_json(package),
            "taxonomy_sha256": sha_json(taxonomy),
        },
        "selected_candidate_id": style_fit.get("selection", {}).get(
            "selected_candidate_id"
        ),
        "findings": args.finding or [],
    }
    if staged:
        receipt.update({
            "schema_version": "uios.design-review/v0.5",
            "scope": "implementation_only",
            "capability_stage_sha256": sha_json(style_fit["capability_stage"]),
        })
    path, digest = create_receipt(repo, run, receipt)
    print(
        json.dumps(
            {"receipt": str(path), "sha256": digest, "verdict": args.verdict}, indent=2
        )
    )
    return 0


def cmd_submit(args: argparse.Namespace) -> int:
    """Designer-owned transition from mutable draft to review candidate."""
    repo = repo_path(args.repo)
    run, _project, taxonomy, context, catalog, style_fit, package = load_documents(
        repo, args.run
    )
    if (run / "direction-lock.json").exists():
        raise DeliveryError("run is already frozen")
    if package.get("status") == "candidate":
        print("Design package is already submitted for independent review")
        return 0
    package["status"] = "candidate"
    package["bindings"] = {
        "context_sha256": sha_json(context),
        "catalog_sha256": sha_json(catalog),
        "style_fit_sha256": sha_json(style_fit),
        "taxonomy_sha256": sha_json(taxonomy),
    }
    write_json(run / "package.json", package, anchor=repo)
    errors, _summary, _docs = validate_run(repo, args.run)
    if errors:
        package["status"] = "draft"
        write_json(run / "package.json", package, anchor=repo)
        raise DeliveryError(
            "cannot submit an invalid package:\n- " + "\n- ".join(errors)
        )
    print("Design package submitted; independent reviewer must not mutate it")
    return 0


def cmd_verify_review(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run, _project, taxonomy, context, catalog, style_fit, package = load_documents(
        repo, args.run
    )
    receipt_path = resolve_receipt(repo, run, args.receipt)
    receipt = read_json(receipt_path, anchor=repo)
    errors = validate_review(
        repo,
        run,
        receipt,
        context,
        catalog,
        style_fit,
        package,
        taxonomy,
        require_pass=args.require_pass,
    )
    result = {
        "receipt": str(receipt_path),
        "sha256": sha_file(receipt_path),
        "valid": not errors,
        "errors": errors,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    elif errors:
        print("Design review receipt verification failed:")
        for error in errors:
            print(f"- {error}")
    else:
        print(f"Design review receipt verified: {result['sha256']}")
    return 1 if errors else 0


def mechanical_receipt(
    context: dict[str, Any],
    catalog: dict[str, Any],
    style_fit: dict[str, Any],
    package: dict[str, Any],
    taxonomy: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": "uios.design-review/v0.4",
        "run_id": context["run_id"],
        "mode": "mechanical",
        "reviewer": {"id": "uios-mechanical-gate", "kind": "mechanical_gate"},
        "verdict": "not_required",
        "issued_at": now_iso(),
        "bindings": {
            "context_sha256": sha_json(context),
            "catalog_sha256": sha_json(catalog),
            "style_fit_sha256": sha_json(style_fit),
            "design_package_sha256": sha_json(package),
            "taxonomy_sha256": sha_json(taxonomy),
        },
        "selected_candidate_id": None,
        "findings": [],
    }


def cmd_freeze(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    errors, _summary, docs = validate_run(repo, args.run)
    run, _project, taxonomy, context, catalog, style_fit, package = docs
    if errors:
        raise DeliveryError(
            "cannot freeze invalid design package:\n- " + "\n- ".join(errors)
        )
    if context.get("mode") != "mechanical" and package.get("status") != "candidate":
        raise DeliveryError(
            "material design package must be submitted as candidate before freeze"
        )
    lock_path = run / "direction-lock.json"
    if lock_path.exists():
        existing = read_json(lock_path, anchor=repo)
        lock_errors = validate_lock(
            repo, run, existing, context, catalog, style_fit, package, taxonomy
        )
        if lock_errors:
            raise DeliveryError(
                "existing direction lock is stale or invalid:\n- "
                + "\n- ".join(lock_errors)
            )
        print(f"Direction already frozen: {sha_file(lock_path)}")
        return 0
    if context.get("mode") == "mechanical":
        receipt_path, receipt_hash = create_receipt(
            repo,
            run,
            mechanical_receipt(context, catalog, style_fit, package, taxonomy),
        )
    else:
        if not args.review_receipt:
            raise DeliveryError(
                "material design freeze requires --review-receipt from an independent reviewer"
            )
        receipt_path = resolve_receipt(repo, run, args.review_receipt)
        receipt_hash = sha_file(receipt_path)
        receipt = read_json(receipt_path, anchor=repo)
        review_errors = validate_review(
            repo,
            run,
            receipt,
            context,
            catalog,
            style_fit,
            package,
            taxonomy,
            require_pass=True,
        )
        if review_errors:
            raise DeliveryError(
                "cannot freeze with invalid review receipt:\n- "
                + "\n- ".join(review_errors)
            )
    lock = {
        "schema_version": "uios.direction-lock/v0.4",
        "run_id": args.run,
        "mode": context["mode"],
        "selected_candidate_id": style_fit.get("selection", {}).get(
            "selected_candidate_id"
        ),
        "frozen_at": now_iso(),
        "bindings": {
            "context_sha256": sha_json(context),
            "catalog_sha256": sha_json(catalog),
            "style_fit_sha256": sha_json(style_fit),
            "design_package_sha256": sha_json(package),
            "taxonomy_sha256": sha_json(taxonomy),
            "design_review_sha256": receipt_hash,
        },
        "review_receipt_path": str(receipt_path.relative_to(run).as_posix()),
        "forbidden_patterns": args.forbidden_pattern or [],
        "implementation_freedom": {
            "fixed": args.fixed
            or [
                "selected style intent",
                "critical flow hierarchy",
                "state semantics",
                "accessibility behavior",
            ],
            "degrees_of_freedom": args.degree_of_freedom or [],
        },
    }
    write_json(lock_path, lock, anchor=repo)
    print(
        json.dumps(
            {
                "direction_lock": str(lock_path),
                "sha256": sha_file(lock_path),
                "design_review_sha256": receipt_hash,
            },
            indent=2,
        )
    )
    return 0


def cmd_activate(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    errors, _summary, docs = validate_run(repo, args.run, require_frozen=True)
    run, project, taxonomy, context, catalog, style_fit, package = docs
    if errors:
        raise DeliveryError(
            "cannot activate invalid or unfrozen design:\n- " + "\n- ".join(errors)
        )
    if project.get("schema_version") != "uios.project/v0.2":
        raise DeliveryError("activation requires uios.project/v0.2")
    design = project.get("design")
    if not isinstance(design, dict) or set(design) != {"requirement", "active"}:
        raise DeliveryError(
            "project.design must contain exactly requirement and active"
        )
    if design.get("requirement") != context.get("mode"):
        raise DeliveryError("project.design.requirement does not match design run mode")
    lock_path = run / "direction-lock.json"
    lock = read_json(lock_path, anchor=repo)
    review_hash = lock["bindings"]["design_review_sha256"]
    active = {
        "run_id": args.run,
        "direction_lock_sha256": sha_file(lock_path),
        "style_fit_sha256": sha_json(style_fit),
        "design_package_sha256": sha_json(package),
        "design_review_sha256": review_hash,
    }
    current = design.get("active")
    if current is not None and current != active and not args.replace:
        raise DeliveryError(
            "a different design is already active; use --replace only after intentional supersession"
        )
    project["design"]["active"] = active
    project_path = repo / ".ui-os" / "project.json"
    write_json(project_path, project, anchor=repo)
    evidence_path = repo / ".ui-os" / "evidence" / "manifest.json"
    evidence = read_json(evidence_path, anchor=repo)
    evidence["schema_version"] = "uios.evidence/v0.2"
    inputs = evidence.setdefault("inputs", {})
    inputs["contract_sha256"] = sha_file(project_path)
    for key, filename in (
        ("flows_sha256", "flows.json"),
        ("tokens_sha256", "tokens.json"),
    ):
        source = repo / ".ui-os" / filename
        ensure_internal_file(repo, source)
        inputs[key] = sha_file(source)
    inputs.update(
        {
            "direction_lock_sha256": active["direction_lock_sha256"],
            "style_fit_sha256": active["style_fit_sha256"],
            "design_package_sha256": active["design_package_sha256"],
            "design_review_sha256": active["design_review_sha256"],
        }
    )
    write_json(evidence_path, evidence, anchor=repo)
    active_record = {
        "schema_version": "uios.design-active/v0.4",
        "activated_at": now_iso(),
        **active,
        "paths": {
            "run": f"runs/{args.run}",
            "direction_lock": f"runs/{args.run}/direction-lock.json",
            "style_fit": f"runs/{args.run}/style-fit.json",
            "design_package": f"runs/{args.run}/package.json",
            "review_receipt": f"runs/{args.run}/{lock['review_receipt_path']}",
        },
    }
    write_json(repo / ".ui-os" / "design" / "active.json", active_record, anchor=repo)
    print(json.dumps(active_record, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="uios-design-delivery", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser(
        "init", help="snapshot taxonomy and create a run-scoped design contract"
    )
    init.add_argument("repo")
    init.add_argument("--run-id", required=True)
    init.add_argument("--mode", choices=sorted(MODES), required=True)
    init.add_argument("--taxonomy")
    init.set_defaults(func=cmd_init)
    sync = sub.add_parser(
        "sync", help="explicitly rebind downstream documents after authored changes"
    )
    sync.add_argument("repo")
    sync.add_argument("--run", required=True)
    sync.set_defaults(func=cmd_sync)
    attach = sub.add_parser(
        "attach", help="copy a design artifact into CAS and update package coverage"
    )
    attach.add_argument("repo")
    attach.add_argument("--run", required=True)
    attach.add_argument("--group", choices=sorted(GROUP_KINDS), required=True)
    attach.add_argument("--kind", choices=sorted(ALL_KINDS), required=True)
    attach.add_argument("--file", required=True)
    attach.add_argument("--artifact-id")
    attach.add_argument("--media-type")
    attach.add_argument("--editable", action="store_true")
    attach.add_argument("--executable", action="store_true")
    attach.add_argument("--target", action="append")
    attach.add_argument("--surface", action="append")
    attach.add_argument("--state", action="append")
    attach.add_argument("--flow", action="append")
    attach.add_argument(
        "--prototype-manifest",
        help="JSON state/action graph required for executable prototypes",
    )
    attach.add_argument("--prototype-tool")
    attach.set_defaults(func=cmd_attach)
    cas_import_parser = sub.add_parser(
        "cas-import",
        help="safely import research/render/prototype evidence and print a pasteable CAS ref",
    )
    cas_import_parser.add_argument("repo")
    cas_import_parser.add_argument("--run", required=True)
    cas_import_parser.add_argument("--file", required=True)
    cas_import_parser.add_argument("--source-tool", required=True)
    cas_import_parser.set_defaults(func=cmd_cas_import)
    import_research = sub.add_parser(
        "import-research-source",
        help="verify and import a pattern-intelligence design-source bundle",
    )
    import_research.add_argument("repo")
    import_research.add_argument("--run", required=True)
    import_research.add_argument("--bundle", required=True)
    import_research.add_argument("--source-id")
    import_research.add_argument("--license", required=True)
    import_research.set_defaults(func=cmd_import_research_source)
    migrate_extension = sub.add_parser(
        "migrate-extension",
        help=(
            "non-destructively clone a draft into an audited extension of a reviewed frozen direction"
        ),
    )
    migrate_extension.add_argument("repo")
    migrate_extension.add_argument("--from-run", required=True)
    migrate_extension.add_argument("--new-run", required=True)
    migrate_extension.add_argument("--parent-run", required=True)
    migrate_extension.add_argument(
        "--scope-file", required=True, help="uios.extension-scope/v0.1 JSON"
    )
    migrate_extension.add_argument(
        "--approval-evidence",
        required=True,
        help="UTF-8 transcript/file containing the exact approval note",
    )
    migrate_extension.add_argument("--selected-by", required=True)
    migrate_extension.add_argument("--approved-at", required=True)
    migrate_extension.add_argument("--approval-note", required=True)
    migrate_extension.set_defaults(func=cmd_migrate_extension)
    select = sub.add_parser(
        "select", help="record an explicit human-selected direction"
    )
    select.add_argument("repo")
    select.add_argument("--run", required=True)
    select.add_argument("--candidate", required=True)
    select.add_argument("--selected-by", required=True)
    select.add_argument("--approval-note", required=True)
    select.set_defaults(func=cmd_select)
    validate = sub.add_parser(
        "validate", help="strictly validate design research, fit, artifacts, and hashes"
    )
    validate.add_argument("repo")
    validate.add_argument("--run", required=True)
    validate.add_argument("--json", action="store_true")
    validate.add_argument("--release", action="store_true")
    validate.set_defaults(func=cmd_validate)
    review = sub.add_parser(
        "review-receipt",
        help="issue a content-addressed independent design review receipt",
    )
    review.add_argument("repo")
    review.add_argument("--run", required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument(
        "--reviewer-kind", choices=["independent_ai", "human_designer"], required=True
    )
    review.add_argument(
        "--verdict", choices=["pass", "changes_required", "unverified"], required=True
    )
    review.add_argument("--finding", action="append")
    review.add_argument("--scope", choices=["design_handoff", "implementation_only"], default="design_handoff")
    review.add_argument("--capability-stage-sha256")
    review.set_defaults(func=cmd_review_receipt)
    clone = sub.add_parser("clone-draft", help="non-destructively fork an unfrozen draft; does not authorize implementation")
    clone.add_argument("repo")
    clone.add_argument("--from-run", required=True)
    clone.add_argument("--new-run", required=True)
    clone.set_defaults(func=cmd_clone_draft)
    submit = sub.add_parser(
        "submit", help="designer-owned transition to immutable review candidate"
    )
    submit.add_argument("repo")
    submit.add_argument("--run", required=True)
    submit.set_defaults(func=cmd_submit)
    verify = sub.add_parser(
        "verify-review", help="verify reviewer independence and stale bindings"
    )
    verify.add_argument("repo")
    verify.add_argument("--run", required=True)
    verify.add_argument("--receipt", required=True)
    verify.add_argument("--require-pass", action="store_true")
    verify.add_argument("--json", action="store_true")
    verify.set_defaults(func=cmd_verify_review)
    freeze = sub.add_parser("freeze", help="freeze the reviewed direction and package")
    freeze.add_argument("repo")
    freeze.add_argument("--run", required=True)
    freeze.add_argument("--review-receipt")
    freeze.add_argument("--forbidden-pattern", action="append")
    freeze.add_argument("--fixed", action="append")
    freeze.add_argument("--degree-of-freedom", action="append")
    freeze.set_defaults(func=cmd_freeze)
    activate = sub.add_parser(
        "activate", help="activate a frozen design in project/evidence v0.2"
    )
    activate.add_argument("repo")
    activate.add_argument("--run", required=True)
    activate.add_argument("--replace", action="store_true")
    activate.set_defaults(func=cmd_activate)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except DeliveryError as exc:
        print(f"UIOS design delivery error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
