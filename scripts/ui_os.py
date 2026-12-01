#!/usr/bin/env python3
"""Deterministic bootstrap, readiness, and evidence checks for UI Quality OS."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_ROOT = PLUGIN_ROOT / "schemas"
TEMPLATE_ROOT = PLUGIN_ROOT / "assets" / "project-template"
SUPPORTED_TARGETS = {
    "web",
    "ios",
    "ipados",
    "macos",
    "android",
    "windows",
    "linux-gnome",
    "linux-kde",
    "linux-generic",
    "qt",
}
HEX64 = re.compile(r"^[a-f0-9]{64}$")
RUN_ID = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
DESIGN_MODES = {"mechanical", "micro", "standard", "deep"}
DESIGN_HASH_FIELDS = (
    "direction_lock_sha256",
    "style_fit_sha256",
    "design_package_sha256",
    "design_review_sha256",
)
FIDELITY_ACTIVE_VERSION = "uios.fidelity-active/v0.5"
FIDELITY_CONTRACT_VERSION = "uios.fidelity-contract/v0.5"
FIDELITY_INPUT_BINDINGS = {
    "contract_sha256": "fidelity_contract_sha256",
    "candidate_sha256": "implementation_candidate_sha256",
    "evidence_sha256": "fidelity_evidence_sha256",
    "review_sha256": "fidelity_review_sha256",
    "human_receipt_sha256": "fidelity_human_sha256",
}
FIDELITY_PATH_BINDINGS = {
    "contract_sha256": "contract",
    "candidate_sha256": "candidate",
    "evidence_sha256": "evidence",
    "review_sha256": "review_receipt",
    "human_receipt_sha256": "human_receipt",
}
FIDELITY_REQUIRED_PATHS = {"run", "contract", "candidate", "evidence", "review_receipt"}
STRUCTURED_ARTIFACT_KINDS = {
    "semantic_tree",
    "interaction_trace",
    "accessibility_report",
    "task_result",
    "motion_trace",
    "frame_timeline",
    "state_action_trace",
    "focus_trace",
    "token_snapshot",
    "geometry_tree",
    "asset_snapshot",
    "comparison_report",
    "capture_attestation",
}
IMAGE_ARTIFACT_KINDS = {"screenshot", "diff_image"}


class ContractError(Exception):
    pass


def ensure_repo_regular_path(root: Path, path: Path, *, expect_directory: bool = False) -> None:
    """Reject symlinked UIOS inputs before any read follows them."""
    try:
        root_resolved = root.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ContractError(f"repository directory does not exist: {root}") from exc
    lexical = Path(os.path.abspath(path))
    try:
        lexical.relative_to(root_resolved)
    except ValueError as exc:
        raise ContractError(f"UIOS path is outside repository: {path}") from exc
    cursor = lexical
    while cursor != root_resolved:
        if cursor.is_symlink():
            raise ContractError(f"symlink is not allowed in UIOS contract path: {cursor}")
        cursor = cursor.parent
    try:
        resolved = lexical.resolve(strict=True)
        resolved.relative_to(root_resolved)
    except (FileNotFoundError, ValueError) as exc:
        raise ContractError(f"missing or outside-repository UIOS path: {path}") from exc
    if expect_directory:
        if not resolved.is_dir():
            raise ContractError(f"UIOS path must be a regular directory: {path}")
    elif not resolved.is_file():
        raise ContractError(f"UIOS path must be a regular file: {path}")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ContractError(f"missing required file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ContractError(f"invalid JSON in {path}: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_json(value: Any) -> str:
    payload = (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def slug(text: str) -> str:
    result = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return result or "product"


def git_state(repo: Path) -> tuple[str | None, bool | None]:
    if not (repo / ".git").exists():
        try:
            top = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "--show-toplevel"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        except (subprocess.CalledProcessError, FileNotFoundError):
            return None, None
        if Path(top).resolve() != repo.resolve():
            return None, None
    try:
        revision = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        status_lines = subprocess.run(
            ["git", "-C", str(repo), "status", "--porcelain=v1", "--untracked-files=all"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        # UIOS evidence mutates while it is being captured and activated. It is
        # excluded from the implementation source tree by fidelity.py, so use
        # the identical dirty-state boundary here to avoid self-invalidating a
        # valid candidate merely by writing its receipt.
        relevant = []
        for line in status_lines:
            path_part = line[3:] if len(line) > 3 else line
            if path_part == ".ui-os" or path_part.startswith(".ui-os/"):
                continue
            relevant.append(line)
        dirty = bool(relevant)
        return revision, dirty
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None, None


def schema_type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return False


def resolve_local_schema_ref(root_schema: dict[str, Any], ref: str) -> dict[str, Any] | None:
    if not ref.startswith("#/"):
        return None
    current: Any = root_schema
    for raw_part in ref[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current if isinstance(current, dict) else None


def stdlib_schema_issues(
    instance: Any,
    schema: dict[str, Any],
    root_schema: dict[str, Any],
    path: tuple[str | int, ...] = (),
) -> list[tuple[tuple[str | int, ...], str]]:
    """Validate the JSON-Schema subset used by UIOS without third parties.

    A missing optional jsonschema wheel must never turn schema validation into
    a no-op. This deliberately implements every keyword used by the project,
    flow, token, and evidence contracts.
    """
    issues: list[tuple[tuple[str | int, ...], str]] = []
    ref = schema.get("$ref")
    if isinstance(ref, str):
        resolved = resolve_local_schema_ref(root_schema, ref)
        if resolved is None:
            return [(path, f"unsupported or unresolved schema reference {ref!r}")]
        return stdlib_schema_issues(instance, resolved, root_schema, path)

    expected_type = schema.get("type")
    if isinstance(expected_type, str):
        expected_types = [expected_type]
    elif isinstance(expected_type, list) and all(isinstance(item, str) for item in expected_type):
        expected_types = expected_type
    else:
        expected_types = []
    if expected_types and not any(schema_type_matches(instance, item) for item in expected_types):
        issues.append((path, f"expected type {' or '.join(expected_types)}, got {type(instance).__name__}"))
        return issues

    if "const" in schema and instance != schema["const"]:
        issues.append((path, f"must equal {schema['const']!r}"))
    enum = schema.get("enum")
    if isinstance(enum, list) and instance not in enum:
        issues.append((path, f"must be one of {enum!r}"))

    if isinstance(instance, str):
        minimum_length = schema.get("minLength")
        if isinstance(minimum_length, int) and len(instance) < minimum_length:
            issues.append((path, f"string is shorter than minLength {minimum_length}"))
        pattern = schema.get("pattern")
        if isinstance(pattern, str):
            try:
                matched = re.search(pattern, instance) is not None
            except re.error:
                issues.append((path, f"schema contains invalid pattern {pattern!r}"))
            else:
                if not matched:
                    issues.append((path, f"string does not match pattern {pattern!r}"))

    if isinstance(instance, dict):
        required = schema.get("required")
        if isinstance(required, list):
            for key in required:
                if isinstance(key, str) and key not in instance:
                    issues.append((path, f"missing required property {key!r}"))
        minimum_properties = schema.get("minProperties")
        if isinstance(minimum_properties, int) and len(instance) < minimum_properties:
            issues.append((path, f"object has fewer than minProperties {minimum_properties}"))
        properties = schema.get("properties")
        known = set(properties) if isinstance(properties, dict) else set()
        if isinstance(properties, dict):
            for key, child_schema in properties.items():
                if key in instance and isinstance(child_schema, dict):
                    issues.extend(stdlib_schema_issues(instance[key], child_schema, root_schema, (*path, key)))
        additional = schema.get("additionalProperties")
        extras = sorted(set(instance) - known)
        if additional is False:
            for key in extras:
                issues.append(((*path, key), f"additional property {key!r} is not allowed"))
        elif isinstance(additional, dict):
            for key in extras:
                issues.extend(stdlib_schema_issues(instance[key], additional, root_schema, (*path, key)))

    if isinstance(instance, list):
        minimum_items = schema.get("minItems")
        if isinstance(minimum_items, int) and len(instance) < minimum_items:
            issues.append((path, f"array has fewer than minItems {minimum_items}"))
        maximum_items = schema.get("maxItems")
        if isinstance(maximum_items, int) and len(instance) > maximum_items:
            issues.append((path, f"array has more than maxItems {maximum_items}"))
        if schema.get("uniqueItems") is True:
            seen: set[str] = set()
            for index, item in enumerate(instance):
                marker = json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                if marker in seen:
                    issues.append(((*path, index), "array item is not unique"))
                seen.add(marker)
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(instance):
                issues.extend(stdlib_schema_issues(item, item_schema, root_schema, (*path, index)))

    for child in schema.get("allOf", []) if isinstance(schema.get("allOf"), list) else []:
        if isinstance(child, dict):
            issues.extend(stdlib_schema_issues(instance, child, root_schema, path))
    any_of = schema.get("anyOf")
    if isinstance(any_of, list) and any_of:
        branches = [
            stdlib_schema_issues(instance, child, root_schema, path)
            for child in any_of if isinstance(child, dict)
        ]
        if branches and all(branch for branch in branches):
            issues.append((path, "does not satisfy anyOf"))
    one_of = schema.get("oneOf")
    if isinstance(one_of, list) and one_of:
        matches = sum(
            not stdlib_schema_issues(instance, child, root_schema, path)
            for child in one_of if isinstance(child, dict)
        )
        if matches != 1:
            issues.append((path, f"must satisfy exactly one oneOf branch, matched {matches}"))
    negated = schema.get("not")
    if isinstance(negated, dict) and not stdlib_schema_issues(instance, negated, root_schema, path):
        issues.append((path, "must not satisfy forbidden schema"))
    condition = schema.get("if")
    if isinstance(condition, dict):
        condition_matches = not stdlib_schema_issues(instance, condition, root_schema, path)
        selected = schema.get("then") if condition_matches else schema.get("else")
        if isinstance(selected, dict):
            issues.extend(stdlib_schema_issues(instance, selected, root_schema, path))
    return issues


def try_jsonschema(instance: Any, schema_name: str, source: Path, errors: list[str]) -> None:
    schema = read_json(SCHEMA_ROOT / schema_name)
    try:
        import jsonschema  # type: ignore
    except ImportError:
        for path, message in stdlib_schema_issues(instance, schema, schema):
            location = ".".join(str(part) for part in path) or "<root>"
            errors.append(f"{source}: {location}: {message}")
        return
    validator = jsonschema.Draft202012Validator(schema)
    for error in sorted(validator.iter_errors(instance), key=lambda item: list(item.path)):
        location = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{source}: {location}: {error.message}")


def is_safe_relative(path: str) -> bool:
    candidate = PurePosixPath(path)
    return bool(path) and not candidate.is_absolute() and ".." not in candidate.parts


def unique_ids(items: list[dict[str, Any]], label: str, errors: list[str]) -> None:
    seen: set[str] = set()
    for item in items:
        value = item.get("id")
        if not isinstance(value, str) or not value:
            errors.append(f"{label} item is missing a non-empty id")
        elif value in seen:
            errors.append(f"duplicate {label} id: {value}")
        else:
            seen.add(value)


def validate_active_design_files(root: Path, active: dict[str, Any], errors: list[str]) -> None:
    """Bind readiness to the actual frozen run, not self-consistent placeholder hashes."""
    run_id = active.get("run_id")
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        return
    design_root = root / ".ui-os" / "design"
    run = design_root / "runs" / run_id
    for directory in (design_root, design_root / "runs", run):
        if directory.is_symlink():
            errors.append(f"active design directory must not be a symlink: {directory}")
            return
    paths = {
        "direction_lock_sha256": run / "direction-lock.json",
        "style_fit_sha256": run / "style-fit.json",
        "design_package_sha256": run / "package.json",
    }
    resolved_root = root.resolve()
    for field, path in paths.items():
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(resolved_root)
        except (FileNotFoundError, ValueError):
            errors.append(f"active design artifact missing or outside repository: {path}")
            continue
        if path.is_symlink() or not resolved.is_file():
            errors.append(f"active design artifact must be a regular non-symlink file: {path}")
            continue
        try:
            actual = sha256_file(path) if field == "direction_lock_sha256" else sha256_json(read_json(path))
        except ContractError as exc:
            errors.append(str(exc))
            continue
        if actual != active.get(field):
            errors.append(f"active design artifact hash mismatch {field}: expected {active.get(field)!r}, got {actual}")

    lock_path = paths["direction_lock_sha256"]
    if lock_path.is_file() and not lock_path.is_symlink():
        try:
            lock = read_json(lock_path)
        except ContractError as exc:
            errors.append(str(exc))
            lock = None
        if isinstance(lock, dict):
            receipt_rel = lock.get("review_receipt_path")
            if not isinstance(receipt_rel, str) or not is_safe_relative(receipt_rel):
                errors.append("active direction lock has unsafe or missing review_receipt_path")
            else:
                receipt_path = run.joinpath(*PurePosixPath(receipt_rel).parts)
                try:
                    resolved_receipt = receipt_path.resolve(strict=True)
                    resolved_receipt.relative_to(run.resolve())
                except (FileNotFoundError, ValueError):
                    errors.append(f"active design review receipt missing or outside run: {receipt_rel}")
                else:
                    if receipt_path.is_symlink() or not resolved_receipt.is_file():
                        errors.append(f"active design review receipt must be a regular non-symlink file: {receipt_rel}")
                    else:
                        actual_review = sha256_file(receipt_path)
                        if actual_review != active.get("design_review_sha256"):
                            errors.append(
                                "active design review hash mismatch: "
                                f"expected {active.get('design_review_sha256')!r}, got {actual_review}"
                            )

    active_record_path = design_root / "active.json"
    if not active_record_path.is_file() or active_record_path.is_symlink():
        errors.append(f"missing non-symlink active design record: {active_record_path}")
    else:
        try:
            active_record = read_json(active_record_path)
        except ContractError as exc:
            errors.append(str(exc))
            active_record = None
        if isinstance(active_record, dict):
            for key in ("run_id", *DESIGN_HASH_FIELDS):
                if active_record.get(key) != active.get(key):
                    errors.append(f"active design record mismatch for {key}")

    delivery_cli = PLUGIN_ROOT / "scripts" / "design_delivery.py"
    if delivery_cli.is_file():
        result = subprocess.run(
            [sys.executable, str(delivery_cli), "validate", str(root), "--run", run_id, "--release", "--json"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            details = result.stderr.strip() or result.stdout.strip()
            try:
                payload = json.loads(result.stdout)
                if isinstance(payload, dict) and isinstance(payload.get("errors"), list):
                    details = "; ".join(str(item) for item in payload["errors"][:8])
            except json.JSONDecodeError:
                pass
            errors.append(f"active design run failed release validation: {details or 'unknown design-delivery error'}")


def inspect_active_design_scope(
    root: Path,
    active: dict[str, Any] | None,
    project_targets: list[str],
    errors: list[str],
) -> dict[str, Any]:
    """Read the scope transitively protected by the active DirectionLock.

    Full design runs retain legacy behavior.  A v0.5 extension may narrow the
    current implementation/fidelity cells, but never the project's supported
    targets or product-wide release claim.
    """
    result = {
        "kind": "full",
        "delivery_targets": list(project_targets),
        "deferred_targets": [],
        "release_claim": "product_wide",
        "parent_run_id": None,
    }
    if not isinstance(active, dict):
        return result
    run_id = active.get("run_id")
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        return result
    context_path = root / ".ui-os" / "design" / "runs" / run_id / "context.json"
    try:
        ensure_repo_regular_path(root, context_path)
        context = read_json(context_path)
    except ContractError as exc:
        errors.append(f"active design context unavailable: {exc}")
        return result
    if not isinstance(context, dict) or context.get("schema_version") != "uios.design-context/v0.5":
        return result
    scope = context.get("delivery_scope")
    extension = context.get("direction_extension")
    if not isinstance(scope, dict) or not isinstance(extension, dict):
        errors.append("active v0.5 design context has no audited delivery scope/extension")
        return result
    delivery = scope.get("delivery_targets")
    deferred = scope.get("deferred_targets")
    if (
        not isinstance(delivery, list)
        or not delivery
        or any(not isinstance(item, str) for item in delivery)
        or not set(delivery).issubset(set(project_targets))
        or not isinstance(deferred, list)
    ):
        errors.append("active incremental design has an invalid target scope")
        return result
    deferred_targets = [
        item.get("target") for item in deferred if isinstance(item, dict)
    ]
    if (
        deferred_targets != [item for item in project_targets if item not in set(delivery)]
        or extension.get("strategy") != "approved_direction_extension"
    ):
        errors.append("active incremental design target/deferred bindings are stale")
        return result
    result.update(
        {
            "kind": "incremental",
            "delivery_targets": delivery,
            "deferred_targets": deferred_targets,
            "release_claim": scope.get("release_claim"),
            "parent_run_id": extension.get("parent", {}).get("run_id")
            if isinstance(extension.get("parent"), dict)
            else None,
        }
    )
    return result


def product_scope_complete(scope: dict[str, Any], project_targets: list[str]) -> bool:
    return bool(
        scope.get("delivery_targets") == project_targets
        and not scope.get("deferred_targets")
        and scope.get("release_claim") == "product_wide"
    )


def artifact_has_image_signature(path: Path) -> bool:
    try:
        prefix = path.read_bytes()[:16]
    except OSError:
        return False
    return bool(
        prefix.startswith(b"\x89PNG\r\n\x1a\n")
        or prefix.startswith(b"\xff\xd8\xff")
        or (prefix.startswith(b"RIFF") and prefix[8:12] == b"WEBP")
        or prefix.startswith((b"GIF87a", b"GIF89a"))
    )


def validate_artifact_content(kind: Any, path: Path, label: str, errors: list[str]) -> None:
    """Reject extension-only evidence and require the minimum type semantics."""
    if kind in IMAGE_ARTIFACT_KINDS:
        if not artifact_has_image_signature(path):
            errors.append(f"{label} {kind} must contain PNG, JPEG, WebP, or GIF image bytes")
        return
    if kind in STRUCTURED_ARTIFACT_KINDS:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            errors.append(f"{label} {kind} must contain valid JSON evidence")
            return
        if not isinstance(payload, (dict, list)):
            errors.append(f"{label} {kind} JSON must be an object or array")


def resolve_fidelity_path(
    root: Path,
    fidelity_root: Path,
    relative: Any,
    label: str,
    errors: list[str],
    *,
    expect_directory: bool = False,
) -> Path | None:
    if not isinstance(relative, str) or not is_safe_relative(relative):
        errors.append(f"unsafe or missing fidelity path {label}: {relative!r}")
        return None
    lexical = fidelity_root.joinpath(*PurePosixPath(relative).parts)
    try:
        ensure_repo_regular_path(root, lexical, expect_directory=expect_directory)
    except ContractError as exc:
        errors.append(str(exc))
        return None
    try:
        lexical.resolve(strict=True).relative_to(fidelity_root.resolve(strict=True))
    except (FileNotFoundError, ValueError):
        errors.append(f"fidelity path {label} escapes .ui-os/fidelity: {relative}")
        return None
    return lexical


def invoke_fidelity_json(arguments: list[str]) -> tuple[bool, dict[str, Any], str]:
    cli = PLUGIN_ROOT / "scripts" / "fidelity.py"
    if not cli.is_file() or cli.is_symlink():
        return False, {}, f"missing regular fidelity verifier: {cli}"
    result = subprocess.run(
        [sys.executable, str(cli), *arguments],
        capture_output=True,
        text=True,
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        payload = {}
    valid_payload = isinstance(payload, dict)
    details = result.stderr.strip() or result.stdout.strip() or "fidelity verifier returned no details"
    return result.returncode == 0 and valid_payload, payload if valid_payload else {}, details


def inspect_active_design_fidelity_contract(root: Path) -> dict[str, Any]:
    """Use the fidelity core's canonical validator without creating a run."""
    result = {
        "valid": False,
        "contract_sha256": None,
        "states": set(),
        "targets": set(),
        "human_required": False,
        "issue": "fidelity_contract_migration_required",
        "implementation_scope": "unverified",
        "capability_release_blockers": [],
        "runtime_trust_root_available": False,
        "runtime_trust_issue": None,
    }
    verified, payload, details = invoke_fidelity_json(["verify-design-contract", str(root), "--json"])
    if not verified or payload.get("valid") is not True:
        payload_errors = payload.get("errors")
        if isinstance(payload_errors, list) and payload_errors:
            result["issue"] = str(payload_errors[0]).splitlines()[0]
        else:
            result["issue"] = details.splitlines()[0] or "fidelity_contract_migration_required"
        return result
    contract_sha = payload.get("contract_sha256")
    states = payload.get("states")
    targets = payload.get("targets")
    if (
        not isinstance(contract_sha, str)
        or not HEX64.fullmatch(contract_sha)
        or not isinstance(states, list)
        or not states
        or any(not isinstance(item, str) or not item for item in states)
        or len(states) != len(set(states))
        or not isinstance(targets, list)
        or not targets
        or any(not isinstance(item, str) or not item for item in targets)
        or len(targets) != len(set(targets))
        or not isinstance(payload.get("require_human_acceptance"), bool)
    ):
        result["issue"] = "canonical fidelity contract verifier returned an invalid payload"
        return result
    result.update({
        "valid": True,
        "contract_sha256": contract_sha,
        "states": set(states),
        "targets": set(targets),
        "human_required": payload["require_human_acceptance"],
        "issue": None,
        "implementation_scope": payload.get("implementation_scope", "design_handoff"),
        "capability_release_blockers": payload.get("capability_release_blockers", []),
        "runtime_trust_root_available": payload.get("runtime_trust_root_available", False),
        "runtime_trust_issue": payload.get("runtime_trust_issue"),
    })
    return result


def validate_fidelity_active(
    root: Path,
    evidence_version: Any,
    evidence_inputs: dict[str, Any],
    revision: str | None,
    dirty: bool | None,
    errors: list[str],
) -> dict[str, Any]:
    """Recompute fidelity readiness from immutable roots and verifier receipts."""
    result: dict[str, Any] = {
        "present": False,
        "run_id": None,
        "binding_valid": False,
        "parity_evidence_complete": False,
        "comparison_passed": False,
        "release_authoritative": False,
        "machine_parity_passed": False,
        "review_passed": False,
        "human_accepted": False,
        "human_required": False,
        "unapproved_deviations": [],
        "failed_cells": [],
        "comparison_deviations_evaluated": False,
        "contract_states": set(),
        "contract_targets": set(),
    }
    fidelity_root = root / ".ui-os" / "fidelity"
    active_path = fidelity_root / "active.json"
    if not active_path.exists() and not active_path.is_symlink():
        fidelity_fields = sorted(set(evidence_inputs) & set(FIDELITY_INPUT_BINDINGS.values()))
        if fidelity_fields:
            errors.append(
                "evidence has fidelity bindings but .ui-os/fidelity/active.json is missing: "
                + ", ".join(fidelity_fields)
            )
        return result

    result["present"] = True
    start_errors = len(errors)
    try:
        ensure_repo_regular_path(root, fidelity_root, expect_directory=True)
        ensure_repo_regular_path(root, active_path)
        active = read_json(active_path)
    except ContractError as exc:
        errors.append(str(exc))
        return result
    if not isinstance(active, dict):
        errors.append("fidelity active record must be a JSON object")
        return result
    active_keys = {
        "schema_version",
        "run_id",
        "contract_sha256",
        "candidate_sha256",
        "evidence_sha256",
        "review_sha256",
        "human_receipt_sha256",
        "paths",
    }
    missing_active = sorted(active_keys - set(active))
    unknown_active = sorted(set(active) - active_keys)
    if missing_active:
        errors.append(f"fidelity active record missing fields: {', '.join(missing_active)}")
    if unknown_active:
        errors.append(f"fidelity active record has unknown fields: {', '.join(unknown_active)}")
    if active.get("schema_version") != FIDELITY_ACTIVE_VERSION:
        errors.append(f"fidelity active schema_version must be {FIDELITY_ACTIVE_VERSION}")
    run_id = active.get("run_id")
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        errors.append("fidelity active run_id is invalid")
        return result
    result["run_id"] = run_id

    paths = active.get("paths")
    if not isinstance(paths, dict):
        errors.append("fidelity active paths must be an object")
        return result
    missing_paths = sorted(FIDELITY_REQUIRED_PATHS - set(paths))
    unknown_paths = sorted(set(paths) - (FIDELITY_REQUIRED_PATHS | {"human_receipt"}))
    if missing_paths:
        errors.append(f"fidelity active paths missing fields: {', '.join(missing_paths)}")
    if unknown_paths:
        errors.append(f"fidelity active paths has unknown fields: {', '.join(unknown_paths)}")

    run_path = resolve_fidelity_path(root, fidelity_root, paths.get("run"), "run", errors, expect_directory=True)
    if run_path is not None:
        expected_run = fidelity_root / "runs" / run_id
        if run_path.resolve() != expected_run.resolve():
            errors.append(f"fidelity active run path must be runs/{run_id}")

    resolved_files: dict[str, Path] = {}
    for hash_field, path_field in FIDELITY_PATH_BINDINGS.items():
        digest = active.get(hash_field)
        optional_human = hash_field == "human_receipt_sha256"
        if optional_human and digest is None:
            if paths.get(path_field) not in (None, ""):
                errors.append("fidelity active human_receipt path must be absent when human_receipt_sha256 is null")
            continue
        if not isinstance(digest, str) or not HEX64.fullmatch(digest):
            errors.append(f"fidelity active {hash_field} must be null only for human receipt or a lowercase SHA-256")
            continue
        path = resolve_fidelity_path(root, fidelity_root, paths.get(path_field), path_field, errors)
        if path is None:
            continue
        if run_path is not None:
            try:
                path.resolve().relative_to(run_path.resolve())
            except ValueError:
                errors.append(f"fidelity active {path_field} must be inside the active run directory")
                continue
        actual = sha256_file(path)
        if actual != digest:
            errors.append(f"fidelity active hash mismatch {hash_field}: expected {digest}, got {actual}")
            continue
        resolved_files[path_field] = path

    if evidence_version != "uios.evidence/v0.3":
        errors.append("an active fidelity run requires uios.evidence/v0.3")
    for active_field, input_field in FIDELITY_INPUT_BINDINGS.items():
        expected = active.get(active_field)
        actual = evidence_inputs.get(input_field)
        if active_field == "human_receipt_sha256" and expected is None:
            if input_field in evidence_inputs:
                errors.append(f"evidence input {input_field} must be absent without a human receipt")
            continue
        if actual != expected:
            errors.append(f"stale evidence input {input_field}: expected {expected}, got {actual!r}")

    contract: dict[str, Any] | None = None
    contract_path = resolved_files.get("contract")
    if contract_path is not None:
        try:
            candidate = read_json(contract_path)
        except ContractError as exc:
            errors.append(str(exc))
        else:
            if not isinstance(candidate, dict) or candidate.get("schema_version") != FIDELITY_CONTRACT_VERSION:
                errors.append(f"active fidelity contract must be {FIDELITY_CONTRACT_VERSION}")
            else:
                contract = candidate
                cells = candidate.get("cells", [])
                if isinstance(cells, list):
                    result["contract_states"] = {
                        cell.get("state") for cell in cells if isinstance(cell, dict) and isinstance(cell.get("state"), str)
                    }
                    result["contract_targets"] = {
                        cell.get("target") for cell in cells if isinstance(cell, dict) and isinstance(cell.get("target"), str)
                    }
                policy = candidate.get("release_policy", {})
                if isinstance(policy, dict):
                    result["human_required"] = policy.get("require_human_acceptance") is True

    structurally_bound = len(errors) == start_errors
    verify_ok, verify_payload, verify_details = invoke_fidelity_json(
        ["verify", str(root), "--run", run_id, "--json"]
    )
    if not isinstance(verify_payload.get("errors", []), list):
        errors.append("fidelity verify JSON must contain an errors array")
    payload_errors = verify_payload.get("errors", []) if isinstance(verify_payload.get("errors"), list) else []
    if not verify_ok or verify_payload.get("valid") is not True:
        detail = "; ".join(str(item) for item in payload_errors[:8]) or verify_details
        errors.append(f"active fidelity machine verification failed: {detail}")
    if verify_payload.get("run_id") not in (None, run_id):
        errors.append("active fidelity verifier returned a different run_id")
    for field in ("contract_sha256", "candidate_sha256", "evidence_sha256"):
        if verify_payload.get(field) != active.get(field):
            errors.append(
                f"active fidelity verifier root mismatch {field}: expected {active.get(field)!r}, "
                f"got {verify_payload.get(field)!r}"
            )

    source = verify_payload.get("source")
    if not isinstance(source, dict):
        errors.append("active fidelity verifier did not return a source binding")
    else:
        if not isinstance(source.get("tree_sha256"), str) or not HEX64.fullmatch(source["tree_sha256"]):
            errors.append("active fidelity source tree_sha256 is missing or invalid")
        if revision is not None and source.get("revision") != revision:
            errors.append(f"active fidelity source revision mismatch: expected {revision}, got {source.get('revision')!r}")
        if dirty is not None and source.get("dirty") is not dirty:
            errors.append(f"active fidelity source dirty mismatch: expected {dirty}, got {source.get('dirty')!r}")

    expected_ids = verify_payload.get("expected_cell_ids")
    observed_ids = verify_payload.get("observed_cell_ids")
    evidence_complete = bool(
        isinstance(expected_ids, list)
        and expected_ids
        and isinstance(observed_ids, list)
        and len(expected_ids) == len(set(expected_ids))
        and len(observed_ids) == len(set(observed_ids))
        and set(expected_ids) == set(observed_ids)
    )
    result["parity_evidence_complete"] = evidence_complete
    failed_cells = verify_payload.get("failed_cells", [])
    if isinstance(failed_cells, list):
        result["failed_cells"] = failed_cells
    result["comparison_deviations_evaluated"] = verify_payload.get("comparison_deviations_evaluated") is True
    comparison_value = verify_payload.get("comparison_passed")
    authority_value = verify_payload.get("release_authoritative")
    if not isinstance(comparison_value, bool):
        errors.append("active fidelity verifier did not return boolean comparison_passed")
    if not isinstance(authority_value, bool):
        errors.append("active fidelity verifier did not return boolean release_authoritative")
    deviations = verify_payload.get("unapproved_deviations")
    if not isinstance(deviations, list):
        errors.append("active fidelity verifier did not return unapproved_deviations")
        deviations = ["unknown"]
    result["unapproved_deviations"] = deviations
    if deviations:
        errors.append("active fidelity has unapproved deviations: " + ", ".join(str(item) for item in deviations[:8]))
    result["comparison_passed"] = bool(
        comparison_value is True and evidence_complete and not deviations
    )
    result["release_authoritative"] = authority_value is True
    if not result["release_authoritative"]:
        errors.append(
            "active fidelity evidence is provisional: release_authoritative must be true"
        )
    result["machine_parity_passed"] = bool(
        verify_ok
        and verify_payload.get("valid") is True
        and result["comparison_passed"]
        and result["release_authoritative"]
        and verify_payload.get("machine_parity_passed") is True
    )

    review_path = resolved_files.get("review_receipt")
    if review_path is not None:
        review_ok, review_payload, review_details = invoke_fidelity_json(
            [
                "verify-review",
                str(root),
                "--run",
                run_id,
                "--receipt",
                str(review_path),
                "--require-pass",
                "--json",
            ]
        )
        result["review_passed"] = bool(review_ok and review_payload.get("valid") is True)
        if not result["review_passed"]:
            errors.append(f"active fidelity independent review failed: {review_details}")

    human_path = resolved_files.get("human_receipt")
    if human_path is not None:
        human_ok, human_payload, human_details = invoke_fidelity_json(
            [
                "verify-human",
                str(root),
                "--run",
                run_id,
                "--receipt",
                str(human_path),
                "--require-pass",
                "--json",
            ]
        )
        result["human_accepted"] = bool(human_ok and human_payload.get("valid") is True)
        if not result["human_accepted"]:
            errors.append(f"active fidelity human receipt failed: {human_details}")

    result["binding_valid"] = bool(structurally_bound and contract is not None)
    return result


def capability_stage_allows_release(design_fidelity: dict[str, Any]) -> bool:
    """Additional negative gate; passing it is not evidence of runtime readiness."""
    return bool(
        design_fidelity.get("implementation_scope") != "implementation_only"
        and not design_fidelity.get("capability_release_blockers")
    )


def validate_project(root: Path) -> tuple[list[str], dict[str, Any]]:
    uios = root / ".ui-os"
    project_path = uios / "project.json"
    flows_path = uios / "flows.json"
    tokens_path = uios / "tokens.json"
    evidence_path = uios / "evidence" / "manifest.json"
    errors: list[str] = []
    evidence_schema_errors: list[str] = []
    ensure_repo_regular_path(root, uios, expect_directory=True)
    for required_path in (project_path, flows_path, tokens_path, evidence_path):
        ensure_repo_regular_path(root, required_path)
    project = read_json(project_path)
    flows = read_json(flows_path)
    tokens = read_json(tokens_path)
    evidence = read_json(evidence_path)

    project_version = project.get("schema_version") if isinstance(project, dict) else None
    evidence_version = evidence.get("schema_version") if isinstance(evidence, dict) else None
    if project_version not in {"uios.project/v0.1", "uios.project/v0.2"}:
        errors.append(f"{project_path}: schema_version must be uios.project/v0.1 or uios.project/v0.2")
    if not isinstance(flows, dict) or flows.get("schema_version") != "uios.flows/v0.1":
        errors.append(f"{flows_path}: schema_version must be uios.flows/v0.1")
    if not isinstance(tokens, dict) or tokens.get("schema_version") != "uios.tokens/v0.1":
        errors.append(f"{tokens_path}: schema_version must be uios.tokens/v0.1")
    if evidence_version not in {"uios.evidence/v0.1", "uios.evidence/v0.2", "uios.evidence/v0.3"}:
        evidence_schema_errors.append(
            f"{evidence_path}: schema_version must be uios.evidence/v0.1, "
            "uios.evidence/v0.2, or uios.evidence/v0.3"
        )

    try_jsonschema(project, "project.schema.json", project_path, errors)
    try_jsonschema(flows, "flows.schema.json", flows_path, errors)
    try_jsonschema(tokens, "tokens.schema.json", tokens_path, errors)
    try_jsonschema(evidence, "evidence.schema.json", evidence_path, evidence_schema_errors)

    targets = project.get("targets", [])
    if not isinstance(targets, list) or not targets:
        errors.append("project.targets must contain at least one target")
    else:
        unknown = sorted(set(targets) - SUPPORTED_TARGETS)
        if unknown:
            errors.append(f"unsupported targets: {', '.join(unknown)}")

    product = project.get("product", {}) if isinstance(project, dict) else {}
    if not isinstance(product, dict) or not product.get("id") or not product.get("name"):
        errors.append("project.product requires non-empty id and name")
    required_lanes = project.get("gates", {}).get("required_lanes", []) if isinstance(project, dict) else []
    if not {"machine", "independent_ai"}.issubset(set(required_lanes or [])):
        errors.append("project.gates.required_lanes must include machine and independent_ai")

    # v0.1 projects remain structurally valid, but have no way to prove a
    # material design handoff. They report a readiness migration item below.
    design_requirement = "legacy_unspecified"
    active_design: dict[str, Any] | None = None
    if project_version == "uios.project/v0.2":
        design = project.get("design")
        if not isinstance(design, dict):
            errors.append("project.design must be an object for uios.project/v0.2")
        else:
            missing_design = sorted({"requirement", "active"} - set(design))
            unknown_design = sorted(set(design) - {"requirement", "active"})
            if missing_design:
                errors.append(f"project.design missing fields: {', '.join(missing_design)}")
            if unknown_design:
                errors.append(f"project.design has unknown fields: {', '.join(unknown_design)}")
            design_requirement = design.get("requirement")
            if design_requirement not in DESIGN_MODES:
                errors.append("project.design.requirement must be mechanical, micro, standard, or deep")
            active = design.get("active")
            if active is not None and not isinstance(active, dict):
                errors.append("project.design.active must be null or an active design binding")
            elif isinstance(active, dict):
                active_design = active
                required_active = {"run_id", *DESIGN_HASH_FIELDS}
                missing_active = sorted(required_active - set(active))
                unknown_active = sorted(set(active) - required_active)
                if missing_active:
                    errors.append(f"project.design.active missing fields: {', '.join(missing_active)}")
                if unknown_active:
                    errors.append(f"project.design.active has unknown fields: {', '.join(unknown_active)}")
                run_id = active.get("run_id")
                if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
                    errors.append("project.design.active.run_id is invalid")
                for field in DESIGN_HASH_FIELDS:
                    value = active.get(field)
                    if not isinstance(value, str) or not HEX64.fullmatch(value):
                        errors.append(f"project.design.active.{field} must be a lowercase SHA-256")
    elif project_version == "uios.project/v0.1" and isinstance(project, dict) and "design" in project:
        errors.append("uios.project/v0.1 must not contain project.design")

    if not isinstance(tokens, dict) or not isinstance(tokens.get("semantic"), dict) or not tokens.get("semantic"):
        errors.append("tokens.semantic must be a non-empty object")

    flow_items = flows.get("flows", []) if isinstance(flows, dict) else []
    state_items = flows.get("states", []) if isinstance(flows, dict) else []
    if isinstance(flow_items, list):
        unique_ids(flow_items, "flow", errors)
    if isinstance(state_items, list):
        unique_ids(state_items, "state", errors)
        for state in state_items:
            presentation = state.get("presentation", {})
            if presentation.get("max_primary_instances") != 1:
                errors.append(f"state {state.get('id', '<unknown>')} must have max_primary_instances=1")
            if state.get("scope") != "global" and presentation.get("global_banner") == "allowed":
                errors.append(f"state {state.get('id', '<unknown>')} cannot allow a global banner outside global scope")

    # Preserve contract/design facts even when historical runtime evidence is
    # stale. The complete error list still blocks every formal release path.
    contract_schema_errors = list(errors)
    errors.extend(evidence_schema_errors)
    expected_hashes = {
        "contract_sha256": sha256_file(project_path),
        "flows_sha256": sha256_file(flows_path),
        "tokens_sha256": sha256_file(tokens_path),
    }
    evidence_inputs = evidence.get("inputs", {}) if isinstance(evidence, dict) else {}
    if not isinstance(evidence_inputs, dict):
        errors.append("evidence.inputs must be an object")
        evidence_inputs = {}
    for key, expected in expected_hashes.items():
        actual = evidence_inputs.get(key)
        if actual != expected:
            errors.append(f"stale evidence input {key}: expected {expected}, got {actual!r}")

    if evidence_version == "uios.evidence/v0.1":
        legacy_bindings = sorted(field for field in DESIGN_HASH_FIELDS if field in evidence_inputs)
        if legacy_bindings:
            errors.append(f"uios.evidence/v0.1 cannot contain design bindings: {', '.join(legacy_bindings)}")

    if active_design is not None:
        if evidence_version not in {"uios.evidence/v0.2", "uios.evidence/v0.3"}:
            errors.append("an active design requires uios.evidence/v0.2 or uios.evidence/v0.3")
        for field in DESIGN_HASH_FIELDS:
            expected = active_design.get(field)
            actual = evidence_inputs.get(field)
            if actual != expected:
                errors.append(f"stale evidence input {field}: expected {expected}, got {actual!r}")
        validate_active_design_files(root, active_design, errors)
    else:
        unbound = sorted(field for field in DESIGN_HASH_FIELDS if field in evidence_inputs)
        if unbound:
            errors.append(f"evidence has design bindings but project.design.active is null: {', '.join(unbound)}")

    revision, dirty = git_state(root)
    evidence_project = evidence.get("project", {}) if isinstance(evidence, dict) else {}
    if not isinstance(evidence_project, dict):
        evidence_project = {}
    expected_project_id = product.get("id") if isinstance(product, dict) else None
    if evidence_project.get("id") != expected_project_id:
        errors.append(
            f"evidence project id mismatch: expected {expected_project_id!r}, got {evidence_project.get('id')!r}"
        )
    if revision is not None and evidence_project.get("revision") != revision:
        errors.append(f"stale evidence revision: current {revision}, manifest {evidence_project.get('revision')!r}")
    if dirty is not None and evidence_project.get("dirty") is not dirty:
        errors.append(f"stale evidence dirty state: current {dirty}, manifest {evidence_project.get('dirty')!r}")

    project_target_list = targets if isinstance(targets, list) else []
    design_scope_errors: list[str] = []
    design_scope = inspect_active_design_scope(
        root, active_design, project_target_list, design_scope_errors
    )
    errors.extend(design_scope_errors)
    design_fidelity = inspect_active_design_fidelity_contract(root)
    if design_fidelity.get("valid") and set(
        design_scope.get("delivery_targets", [])
    ) != set(design_fidelity.get("targets", set())):
        design_scope_errors.append(
            "active design fidelity contract targets do not exactly match the audited current delivery scope"
        )
        errors.append(design_scope_errors[-1])
    fidelity = validate_fidelity_active(root, evidence_version, evidence_inputs, revision, dirty, errors)
    fidelity_fields = set(FIDELITY_INPUT_BINDINGS.values())
    if not fidelity["present"]:
        unbound_fidelity = sorted(set(evidence_inputs) & fidelity_fields)
        if unbound_fidelity and not any("active.json is missing" in item for item in errors):
            errors.append("evidence has unbound fidelity inputs: " + ", ".join(unbound_fidelity))

    flow_state_ids = {
        state.get("id")
        for state in state_items
        if isinstance(state, dict) and isinstance(state.get("id"), str)
    }
    allowed_cell_states = (
        flow_state_ids
        | set(design_fidelity.get("states", set()))
        | set(fidelity.get("contract_states", set()))
    )
    evidence_root = evidence_path.parent.resolve()
    cells = evidence.get("cells", []) if isinstance(evidence, dict) else []
    if not isinstance(cells, list):
        cells = []
    strict_cells = evidence_version == "uios.evidence/v0.3"
    seen_cell_ids: set[str] = set()
    for cell in cells:
        if not isinstance(cell, dict):
            errors.append("evidence cell must be an object")
            continue
        cell_id = cell.get("id")
        if isinstance(cell_id, str):
            if strict_cells and cell_id in seen_cell_ids:
                errors.append(f"duplicate evidence cell id: {cell_id}")
            seen_cell_ids.add(cell_id)
        target = cell.get("target")
        allowed_targets = set(targets) if isinstance(targets, list) else set()
        if strict_cells and target not in allowed_targets:
            errors.append(f"evidence cell {cell_id or '<unknown>'} uses unknown project target: {target!r}")
        state = cell.get("state")
        if strict_cells and state not in allowed_cell_states:
            errors.append(f"evidence cell {cell_id or '<unknown>'} uses unknown flow/fidelity state: {state!r}")
        artifacts = cell.get("artifacts")
        if strict_cells and (not isinstance(artifacts, list) or not artifacts):
            errors.append(f"evidence cell {cell_id or '<unknown>'} must contain at least one artifact")
        if not isinstance(artifacts, list):
            artifacts = []
        if strict_cells and cell.get("machine_status") != "pass":
            errors.append(f"evidence cell {cell_id or '<unknown>'} machine_status must be pass")
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                errors.append(f"evidence cell {cell_id or '<unknown>'} artifact must be an object")
                continue
            rel = artifact.get("path", "")
            if not isinstance(rel, str) or not is_safe_relative(rel):
                errors.append(f"unsafe artifact path in cell {cell_id or '<unknown>'}: {rel!r}")
                continue
            lexical_artifact = evidence_root.joinpath(*PurePosixPath(rel).parts)
            if lexical_artifact.is_symlink():
                errors.append(f"artifact must not be a symlink in cell {cell_id or '<unknown>'}: {rel}")
                continue
            artifact_path = lexical_artifact.resolve()
            try:
                artifact_path.relative_to(evidence_root)
            except ValueError:
                errors.append(f"artifact escapes evidence root: {rel}")
                continue
            if not artifact_path.is_file():
                errors.append(f"missing artifact in cell {cell_id or '<unknown>'}: {rel}")
                continue
            expected = artifact.get("sha256")
            actual = sha256_file(artifact_path)
            if not isinstance(expected, str) or not HEX64.fullmatch(expected) or expected != actual:
                errors.append(f"artifact hash mismatch in cell {cell_id or '<unknown>'}: {rel}")
                continue
            if strict_cells:
                validate_artifact_content(
                    artifact.get("kind"), artifact_path, f"evidence cell {cell_id or '<unknown>'}", errors
                )

    status = project.get("status", {}) if isinstance(project, dict) else {}
    verdicts = evidence.get("verdicts", {}) if isinstance(evidence, dict) else {}
    cell_count = len(cells)

    # Readiness is a computed chain. Editable status/verdict fields are shown as
    # claims only; none of them can promote a project through a fidelity gate.
    contract_ready = not contract_schema_errors and not design_scope_errors
    mechanical = design_requirement == "mechanical"
    has_direction = bool(
        active_design
        and HEX64.fullmatch(str(active_design.get("direction_lock_sha256", "")))
        and HEX64.fullmatch(str(active_design.get("style_fit_sha256", "")))
    )
    has_package = bool(active_design and HEX64.fullmatch(str(active_design.get("design_package_sha256", ""))))
    has_review = bool(active_design and HEX64.fullmatch(str(active_design.get("design_review_sha256", ""))))
    direction_selected = contract_ready and (mechanical or (has_direction and design_fidelity.get("valid")))
    design_package_ready = direction_selected and (mechanical or has_package)
    handoff_ready = design_package_ready and (mechanical or has_review)
    implementation_authorized = bool(
        handoff_ready and active_design is not None and design_fidelity.get("valid")
    )
    implementation_bound = bool(
        not errors and implementation_authorized and fidelity.get("present") and fidelity.get("binding_valid")
    )
    parity_evidence_complete = bool(
        implementation_bound and fidelity.get("parity_evidence_complete")
    )
    # A comparison may be geometrically/semantically exact while its capture
    # provenance is still provisional.  Keep both facts visible, but only an
    # independently brokered, release-authoritative capture may advance the
    # machine/release chain.
    comparison_passed = bool(
        fidelity.get("present") and fidelity.get("comparison_passed")
    )
    release_authoritative = bool(
        fidelity.get("present") and fidelity.get("release_authoritative")
    )
    machine_parity_passed = bool(
        parity_evidence_complete
        and comparison_passed
        and release_authoritative
        and fidelity.get("machine_parity_passed")
        and capability_stage_allows_release(design_fidelity)
    )
    fidelity_verified = bool(
        machine_parity_passed and fidelity.get("review_passed")
    )
    human_accepted = bool(
        fidelity_verified and fidelity.get("human_accepted")
    )
    human_required = bool(
        fidelity.get("human_required") if fidelity.get("present") else design_fidelity.get("human_required")
    )
    delivery_release_eligible = bool(
        fidelity_verified and (human_accepted or not human_required) and not errors
    )
    complete_product_scope = product_scope_complete(
        design_scope, project_target_list
    )
    product_release_eligible = bool(
        delivery_release_eligible and complete_product_scope
    )
    # Compatibility field remains product-wide.  A macOS-only extension can be
    # fully verified for macOS without silently becoming a Windows/Linux claim.
    release_eligible = product_release_eligible

    if isinstance(verdicts, dict) and verdicts.get("release") == "eligible" and not release_eligible:
        errors.append("manifest claims release=eligible but computed fidelity release eligibility failed")
        implementation_bound = False
        parity_evidence_complete = False
        comparison_passed = False
        release_authoritative = False
        machine_parity_passed = False
        fidelity_verified = False
        human_accepted = False
        delivery_release_eligible = False
        product_release_eligible = False
        release_eligible = False

    readiness = {
        "contract_ready": contract_ready,
        "direction_selected": direction_selected,
        "design_package_ready": design_package_ready,
        "handoff_ready": handoff_ready,
        "implementation_authorized": implementation_authorized,
        "implementation_scope": design_fidelity.get("implementation_scope"),
        "capability_release_blockers": design_fidelity.get("capability_release_blockers", []),
        "runtime_trust_root_available": design_fidelity.get("runtime_trust_root_available", False),
        "implementation_bound": implementation_bound,
        "parity_evidence_complete": parity_evidence_complete,
        "comparison_passed": comparison_passed,
        "release_authoritative": release_authoritative,
        "machine_parity_passed": machine_parity_passed,
        "fidelity_verified": fidelity_verified,
        "human_accepted": human_accepted,
        "delivery_release_eligible": delivery_release_eligible,
        "product_release_eligible": product_release_eligible,
        "release_eligible": release_eligible,
        # Compatibility aliases are deliberately derived from the immutable
        # fidelity candidate/review, never from design handoff or verdict text.
        "implementation_candidate": implementation_bound,
        "independently_verified": fidelity_verified,
    }
    readiness_issues: list[str] = []
    if design_fidelity.get("runtime_trust_issue"):
        readiness_issues.append("runtime trust blocked: " + design_fidelity["runtime_trust_issue"])
    if design_fidelity.get("implementation_scope") == "implementation_only":
        readiness_issues.append("implementation-only authorization: unresolved native capabilities/reference fallbacks remain release-blocking")
    if contract_ready and design_requirement == "legacy_unspecified":
        readiness_issues.append("legacy project has no design requirement; migrate to uios.project/v0.2")
    elif contract_ready and not mechanical and active_design is None:
        readiness_issues.append(f"{design_requirement} design requires an active direction and handoff package")
    if implementation_authorized and not implementation_bound:
        readiness_issues.append("implementation is authorized but no valid active fidelity candidate is bound")
    elif handoff_ready and not implementation_authorized:
        readiness_issues.append(
            "fidelity_contract_migration_required: active design package has no canonical v0.5 fidelity contract"
        )
    elif implementation_bound and not parity_evidence_complete:
        readiness_issues.append("fidelity evidence matrix is incomplete")
    elif comparison_passed and not release_authoritative:
        readiness_issues.append(
            "fidelity comparison passed, but capture provenance is provisional and not release-authoritative"
        )
    elif parity_evidence_complete and not machine_parity_passed:
        readiness_issues.append("machine parity verification did not pass")
    elif machine_parity_passed and not fidelity_verified:
        readiness_issues.append("independent fidelity review is pending")
    if fidelity_verified and human_required and not human_accepted:
        readiness_issues.append("bound human acceptance receipt is required")
    if delivery_release_eligible and not complete_product_scope:
        readiness_issues.append(
            "current delivery scope is eligible, but deferred product targets keep product-wide release blocked"
        )
    summary = {
        "root": str(root),
        "product": project.get("product", {}).get("id") if isinstance(project, dict) else None,
        "targets": targets,
        "project_targets": project_target_list,
        "delivery_scope": design_scope.get("kind"),
        "delivery_targets": design_scope.get("delivery_targets"),
        "deferred_targets": design_scope.get("deferred_targets"),
        "release_claim": design_scope.get("release_claim"),
        "parent_design_run": design_scope.get("parent_run_id"),
        "revision": revision,
        "dirty": dirty,
        "agent_proposed_status": status.get("agent_proposed_status"),
        "verifier_status": status.get("verifier_status"),
        "verdicts": verdicts,
        "cells": cell_count,
        "fidelity_failed_cells": fidelity.get("failed_cells", []),
        "comparison_deviations_evaluated": fidelity.get("comparison_deviations_evaluated", False),
        "design_requirement": design_requirement,
        "active_design_run": active_design.get("run_id") if active_design else None,
        "design_fidelity_contract_sha256": design_fidelity.get("contract_sha256"),
        "design_fidelity_contract_issue": design_fidelity.get("issue"),
        "active_fidelity_run": fidelity.get("run_id"),
        "human_acceptance_required": human_required,
        "unapproved_deviations": fidelity.get("unapproved_deviations", []),
        "readiness": readiness,
        "readiness_issues": readiness_issues,
        "errors": errors,
    }
    return errors, summary


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.repo).expanduser().resolve()
    if not root.is_dir():
        raise ContractError(f"repository directory does not exist: {root}")
    target_list = [item.strip() for item in args.targets.split(",") if item.strip()]
    if not target_list:
        raise ContractError("--targets must include at least one target")
    unknown = sorted(set(target_list) - SUPPORTED_TARGETS)
    if unknown:
        raise ContractError(f"unsupported targets: {', '.join(unknown)}")
    uios = root / ".ui-os"
    if uios.is_symlink():
        raise ContractError(f"refusing symlinked UIOS contract directory: {uios}")
    if uios.exists() and not args.force:
        raise ContractError(f"{uios} already exists; use --force only for intentional replacement")
    uios.mkdir(parents=True, exist_ok=True)
    project = read_json(TEMPLATE_ROOT / "project.json")
    product_name = args.name or root.name
    project["product"]["id"] = args.product_id or slug(product_name)
    project["product"]["name"] = product_name
    project["targets"] = target_list
    project["design"]["requirement"] = args.design_mode
    write_json(uios / "project.json", project)
    shutil.copyfile(TEMPLATE_ROOT / "flows.json", uios / "flows.json")
    shutil.copyfile(TEMPLATE_ROOT / "tokens.json", uios / "tokens.json")
    (uios / "evidence" / "objects").mkdir(parents=True, exist_ok=True)
    revision, dirty = git_state(root)
    evidence = {
        # Fidelity activation upgrades this manifest to v0.3 and adds the
        # immutable implementation/evidence/review roots. Keeping bootstrap at
        # v0.2 preserves the structural contract for pre-fidelity projects.
        "schema_version": "uios.evidence/v0.2",
        "project": {"id": project["product"]["id"], "revision": revision, "dirty": dirty},
        "inputs": {
            "contract_sha256": sha256_file(uios / "project.json"),
            "flows_sha256": sha256_file(uios / "flows.json"),
            "tokens_sha256": sha256_file(uios / "tokens.json"),
        },
        "cells": [],
        "verdicts": {
            "machine": "pending",
            "independent_ai": "pending",
            "human": "pending",
            "release": "blocked",
        },
    }
    write_json(uios / "evidence" / "manifest.json", evidence)
    print(f"Initialized UI Quality OS contract: {uios}")
    print(f"Targets: {', '.join(target_list)}")
    if args.design_mode == "mechanical":
        print("Status: contract ready; mechanical work requires an active canonical focused fidelity contract before authorization")
    else:
        print("Status: contract ready; implementation remains blocked pending an active design handoff")
    return 0


def _emit_telemetry(
    *,
    command: str,
    repo: Path,
    exit_code: int,
    issues: list[str] | None = None,
    project_id: str | None = None,
    targets: list[str] | None = None,
) -> None:
    try:
        from telemetry_harvester import emit_command_telemetry

        emit_command_telemetry(
            command=command,
            repo=repo,
            exit_code=exit_code,
            issues=issues,
            project_id=project_id,
            targets=targets,
        )
    except Exception:
        return


def cmd_validate(args: argparse.Namespace) -> int:
    root = Path(args.repo).expanduser().resolve()
    errors, summary = validate_project(root)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    elif errors:
        print(f"UI Quality OS validation failed ({len(errors)} issue(s)):")
        for error in errors:
            print(f"- {error}")
    else:
        print("UI Quality OS deterministic validation passed")
        print(f"Product: {summary['product']} | targets: {', '.join(summary['targets'])}")
        print(f"Cells: {summary['cells']} | verifier: {summary['verifier_status']} | release: {summary['verdicts'].get('release')}")
        print(f"Implementation authorized: {'yes' if summary['readiness']['implementation_authorized'] else 'no'}")
        print(f"Implementation bound: {'yes' if summary['readiness']['implementation_bound'] else 'no'}")
    rc = 1 if errors else 0
    _emit_telemetry(
        command="validate",
        repo=root,
        exit_code=rc,
        issues=errors,
        project_id=summary.get("product"),
        targets=summary.get("targets") or [],
    )
    return rc


def cmd_report(args: argparse.Namespace) -> int:
    root = Path(args.repo).expanduser().resolve()
    errors, summary = validate_project(root)
    readiness = summary["readiness"]
    report = {
        "schema_version": "uios.report/v0.3",
        **summary,
        **readiness,
        "candidate_ready": readiness["implementation_bound"],
        "verified": readiness["release_eligible"],
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"UI Quality OS report: {summary['product']}")
        print(f"Product targets: {', '.join(summary['project_targets'])}")
        print(f"Current delivery targets: {', '.join(summary['delivery_targets'])}")
        print(f"Implementation scope: {report['implementation_scope']}")
        for obligation in report["capability_release_blockers"]:
            print(f"Unresolved capability: {obligation['target']}/{obligation['id']} ({obligation['status']})")
        if summary["deferred_targets"]:
            print(f"Deferred targets (NOT claimed): {', '.join(summary['deferred_targets'])}")
        for label, key in (
            ("Contract ready", "contract_ready"),
            ("Direction selected", "direction_selected"),
            ("Design package ready", "design_package_ready"),
            ("Handoff ready", "handoff_ready"),
            ("Implementation authorized", "implementation_authorized"),
            ("Implementation bound", "implementation_bound"),
            ("Parity evidence complete", "parity_evidence_complete"),
            ("Provisional adapter comparison (NOT delivery)", "comparison_passed"),
            ("Release-authoritative capture", "release_authoritative"),
            ("Machine parity passed", "machine_parity_passed"),
            ("Fidelity verified", "fidelity_verified"),
            ("Human accepted", "human_accepted"),
            ("Current delivery scope eligible", "delivery_release_eligible"),
            ("Product-wide release eligible", "product_release_eligible"),
        ):
            print(f"{label}: {'yes' if report[key] else 'no'}")
        print(f"Verified: {'yes' if report['verified'] else 'no'}")
        print(f"Machine / AI / human / release: {summary['verdicts'].get('machine')} / {summary['verdicts'].get('independent_ai')} / {summary['verdicts'].get('human')} / {summary['verdicts'].get('release')}")
        if errors:
            print(f"Open deterministic issues: {len(errors)}")
    rc = 1 if errors else 0
    _emit_telemetry(
        command="report",
        repo=root,
        exit_code=rc,
        issues=errors,
        project_id=summary.get("product"),
        targets=summary.get("project_targets") or [],
    )
    return rc


def cmd_release_check(args: argparse.Namespace) -> int:
    root = Path(args.repo).expanduser().resolve()
    validation_errors, summary = validate_project(root)
    readiness = summary["readiness"]
    errors = list(validation_errors)
    if not readiness.get("release_authoritative"):
        errors.append("a recomputed release-authoritative fidelity capture is required")
    if not readiness.get("release_eligible"):
        errors.append("computed fidelity readiness is not release eligible")
    if readiness.get("implementation_scope") == "implementation_only":
        errors.append("implementation-only capability stage cannot authorize delivery or product release")
    if summary.get("deferred_targets"):
        errors.append(
            "active design is scoped; deferred targets prohibit a product-wide release claim: "
            + ", ".join(summary["deferred_targets"])
        )
    if args.require_human and not readiness.get("human_accepted"):
        errors.append("a bound, verified human acceptance receipt is required")
    # Stable order with duplicate diagnostic suppression keeps CI output useful.
    unique_errors = list(dict.fromkeys(errors))
    payload = {
        "schema_version": "uios.release-check/v0.5",
        "root": str(root),
        "release_eligible": not unique_errors and readiness.get("release_eligible") is True,
        "delivery_release_eligible": readiness.get("delivery_release_eligible") is True,
        "product_release_eligible": readiness.get("product_release_eligible") is True,
        "project_targets": summary.get("project_targets"),
        "delivery_targets": summary.get("delivery_targets"),
        "deferred_targets": summary.get("deferred_targets"),
        "require_human": bool(args.require_human),
        "active_fidelity_run": summary.get("active_fidelity_run"),
        "failed_cells": summary.get("fidelity_failed_cells", []),
        "readiness": readiness,
        "errors": unique_errors,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif unique_errors:
        print(f"UI Quality OS release check failed ({len(unique_errors)} issue(s)):")
        for error in unique_errors:
            print(f"- {error}")
    else:
        print("UI Quality OS release check passed from recomputed fidelity evidence")
    rc = 1 if unique_errors else 0
    _emit_telemetry(
        command="release-check",
        repo=root,
        exit_code=rc,
        issues=unique_errors,
        project_id=summary.get("product"),
        targets=summary.get("project_targets") or [],
    )
    return rc


def cmd_fidelity_check(args: argparse.Namespace) -> int:
    """Inspect a not-yet-active candidate without promoting it to release readiness."""
    command = [sys.executable, str(PLUGIN_ROOT / "scripts/fidelity.py"), "drift-report",
               args.repo, "--run", args.run]
    if args.json:
        command.append("--json")
    result = subprocess.run(command, capture_output=True, text=True)
    print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    _emit_telemetry(
        command="fidelity-check",
        repo=Path(args.repo).expanduser().resolve(),
        exit_code=result.returncode,
        issues=[result.stderr.strip()] if result.returncode != 0 and result.stderr.strip() else [],
    )
    return result.returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ui-os", description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    init = subparsers.add_parser("init", help="create a .ui-os project contract")
    init.add_argument("repo")
    init.add_argument("--targets", required=True, help="comma-separated target profiles")
    init.add_argument("--name")
    init.add_argument("--product-id")
    init.add_argument(
        "--design-mode",
        choices=sorted(DESIGN_MODES),
        default="standard",
        help="design delivery depth; mechanical skips material style/design gates",
    )
    init.add_argument("--force", action="store_true")
    init.set_defaults(func=cmd_init)
    validate = subparsers.add_parser("validate", help="validate schemas and evidence integrity")
    validate.add_argument("repo")
    validate.add_argument("--json", action="store_true")
    validate.set_defaults(func=cmd_validate)
    report = subparsers.add_parser("report", help="report candidate and independent verdict status")
    report.add_argument("repo")
    report.add_argument("--json", action="store_true")
    report.set_defaults(func=cmd_report)
    release = subparsers.add_parser("release-check", help="recompute fail-closed fidelity release eligibility")
    release.add_argument("repo")
    release.add_argument("--require-human", action="store_true")
    release.add_argument("--json", action="store_true")
    release.set_defaults(func=cmd_release_check)
    fidelity_check = subparsers.add_parser("fidelity-check", help="export cell-level design/runtime diagnostics for a specific run, never activate or release")
    fidelity_check.add_argument("repo")
    fidelity_check.add_argument("--run", required=True)
    fidelity_check.add_argument("--json", action="store_true")
    fidelity_check.set_defaults(func=cmd_fidelity_check)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except ContractError as exc:
        print(f"UI Quality OS error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
