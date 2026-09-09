#!/usr/bin/env python3
"""Fail-closed UI Quality OS v0.5 implementation-conformance gate.

The design package is the truth.  This tool snapshots its fidelity contract,
binds an implementation candidate to source/build bytes, imports runtime
captures into a local CAS, independently recomputes every required lane, and
imports externally attested approval receipts.  Local HMAC protects CAS record
integrity only; release authority always comes from the contract-pinned trust
root.  No caller-supplied score or verdict is used.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import importlib.util
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import types
import zlib
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
HASH_RE = re.compile(r"^[a-f0-9]{64}$")
IMPLEMENTER_RE = re.compile(r"^implementation-agent:([A-Za-z0-9._-]+)$")
REVIEWER_RE = re.compile(r"^(?:independent-agent|human-designer):([A-Za-z0-9._-]+)$")
HUMAN_RE = re.compile(r"^human-user:([A-Za-z0-9._-]+)$")
KNOWN_LANES = {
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
NON_VISUAL_LANES = KNOWN_LANES - {"visual"}
AA_MAX_CHANNEL_DELTA = 24
AA_MAX_DIFFERENT_RATIO = 0.005
GEOMETRY_MAX_DELTA = 0.5
MOTION_DURATION_MAX_DELTA_MS = 17
MOTION_FRAME_MAX_DELTA = 1
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PLUGIN_ROOT = Path(__file__).resolve().parents[1]


class FidelityError(Exception):
    """Expected fail-closed contract or integrity error."""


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


def canonical_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")


def pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha_json(value: Any) -> str:
    return sha_bytes(canonical_bytes(value))


def repo_path(value: str) -> Path:
    root = Path(value).expanduser().resolve()
    if not root.is_dir():
        raise FidelityError(f"repository directory does not exist: {root}")
    return root


def fidelity_root(repo: Path) -> Path:
    return repo / ".ui-os" / "fidelity"


def run_path(repo: Path, run_id: str) -> Path:
    if not ID_RE.fullmatch(run_id):
        raise FidelityError(f"invalid run id: {run_id!r}")
    return fidelity_root(repo) / "runs" / run_id


def assert_regular(path: Path, *, label: str, anchor: Path | None = None) -> Path:
    if path.is_symlink():
        raise FidelityError(f"{label} must not be a symlink: {path}")
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError as exc:
        raise FidelityError(f"{label} does not exist: {path}") from exc
    if not resolved.is_file():
        raise FidelityError(f"{label} must be a regular file: {path}")
    if anchor is not None:
        trusted = anchor.resolve()
        absolute = path.absolute()
        try:
            relative = absolute.relative_to(trusted)
        except ValueError as exc:
            raise FidelityError(f"{label} escapes its trusted root: {path}") from exc
        cursor = trusted
        for part in relative.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise FidelityError(f"{label} crosses a symlink: {cursor}")
        try:
            resolved.relative_to(trusted)
        except ValueError as exc:
            raise FidelityError(f"{label} escapes its trusted root: {path}") from exc
    return resolved


def ensure_no_symlink_path(anchor: Path, target: Path) -> None:
    anchor = anchor.resolve()
    try:
        relative = target.absolute().relative_to(anchor)
    except ValueError as exc:
        raise FidelityError(f"path escapes trusted root: {target}") from exc
    cursor = anchor
    for part in relative.parts:
        cursor = cursor / part
        if cursor.exists() and cursor.is_symlink():
            raise FidelityError(f"symlink is not allowed in protected path: {cursor}")


def read_json(path: Path, *, label: str, anchor: Path | None = None) -> dict[str, Any]:
    resolved = assert_regular(path, label=label, anchor=anchor)
    try:
        value = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FidelityError(f"{label} is not valid UTF-8 JSON: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise FidelityError(f"{label} must contain a JSON object")
    return value


def write_bytes(path: Path, data: bytes, *, anchor: Path) -> None:
    ensure_no_symlink_path(anchor, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ensure_no_symlink_path(anchor, path.parent)
    if path.exists() and path.is_symlink():
        raise FidelityError(f"refusing to replace symlink: {path}")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass


def write_json(
    path: Path, value: Any, *, anchor: Path, canonical: bool = False
) -> None:
    write_bytes(
        path,
        canonical_bytes(value) if canonical else pretty_bytes(value),
        anchor=anchor,
    )


def write_once(path: Path, data: bytes, *, anchor: Path) -> None:
    """Publish an immutable local record; a retry must not replace history."""
    ensure_no_symlink_path(anchor, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ensure_no_symlink_path(anchor, path.parent)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError as exc:
        raise FidelityError(
            f"immutable record already exists: {path}; use a new run id"
        ) from exc
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def exact_keys(
    value: Any, required: set[str], optional: set[str], label: str, errors: list[str]
) -> bool:
    if not isinstance(value, dict):
        errors.append(f"{label} must be an object")
        return False
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required - optional)
    if missing:
        errors.append(f"{label} missing keys: {', '.join(missing)}")
    if extra:
        errors.append(f"{label} has unknown keys: {', '.join(extra)}")
    return not missing and not extra


def id_value(value: Any, label: str, errors: list[str]) -> bool:
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        errors.append(f"{label} must match {ID_RE.pattern}")
        return False
    return True


def unique_strings(
    value: Any, label: str, errors: list[str], *, nonempty: bool = True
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


def safe_cas_path(root: Path, rel: Any, digest: Any, label: str) -> Path:
    if (
        not isinstance(rel, str)
        or not isinstance(digest, str)
        or not HASH_RE.fullmatch(digest)
    ):
        raise FidelityError(f"{label} has an invalid CAS path or sha256")
    expected = f"objects/{digest[:2]}/{digest}"
    if (
        rel != expected
        or PurePosixPath(rel).is_absolute()
        or ".." in PurePosixPath(rel).parts
    ):
        raise FidelityError(
            f"{label} path is not the canonical CAS path for its sha256"
        )
    path = root.joinpath(*PurePosixPath(rel).parts)
    assert_regular(path, label=label, anchor=root)
    if sha_file(path) != digest:
        raise FidelityError(f"{label} CAS bytes do not match sha256")
    return path


def cas_put(root: Path, data: bytes, media_type: str) -> dict[str, Any]:
    digest = sha_bytes(data)
    path = root / "objects" / digest[:2] / digest
    if path.exists():
        assert_regular(path, label="existing CAS object", anchor=root)
        if path.read_bytes() != data:
            raise FidelityError(f"CAS collision or stale object: {digest}")
    else:
        write_bytes(path, data, anchor=root)
    return {
        "path": f"objects/{digest[:2]}/{digest}",
        "sha256": digest,
        "size_bytes": len(data),
        "media_type": media_type,
    }


def cas_read(root: Path, ref: Any, label: str) -> bytes:
    if not isinstance(ref, dict):
        raise FidelityError(f"{label} must be a CAS reference")
    required = {"path", "sha256", "size_bytes", "media_type"}
    if set(ref) != required:
        raise FidelityError(
            f"{label} CAS reference must contain exactly {sorted(required)}"
        )
    path = safe_cas_path(root, ref.get("path"), ref.get("sha256"), label)
    data = path.read_bytes()
    if ref.get("size_bytes") != len(data):
        raise FidelityError(f"{label} CAS size is stale")
    if not isinstance(ref.get("media_type"), str) or not ref["media_type"]:
        raise FidelityError(f"{label} CAS media_type is invalid")
    return data


def design_artifact_path(
    design_run: Path, artifact: dict[str, Any], label: str
) -> Path:
    digest = artifact.get("sha256")
    path = safe_cas_path(design_run, artifact.get("path"), digest, label)
    if artifact.get("size_bytes") != path.stat().st_size:
        raise FidelityError(f"{label} size is stale")
    return path


def load_active_design(
    repo: Path,
) -> tuple[dict[str, Any], Path, dict[str, Any], dict[str, dict[str, Any]]]:
    design_root = repo / ".ui-os" / "design"
    active = read_json(
        design_root / "active.json", label="active design record", anchor=repo
    )
    verify_design_release_state(repo, active)
    design_run_id = active.get("run_id")
    if not isinstance(design_run_id, str) or not ID_RE.fullmatch(design_run_id):
        raise FidelityError("active design run_id is invalid")
    design_run = design_root / "runs" / design_run_id
    package = read_json(
        design_run / "package.json", label="active design package", anchor=repo
    )
    if package.get("run_id") != design_run_id:
        raise FidelityError("active design package run_id is stale")
    expected_package = active.get("design_package_sha256")
    if not isinstance(expected_package, str) or expected_package != sha_json(package):
        raise FidelityError("active design package hash does not match active.json")
    artifacts_value = package.get("artifacts")
    if not isinstance(artifacts_value, list):
        raise FidelityError("active design package artifacts must be an array")
    artifacts: dict[str, dict[str, Any]] = {}
    for index, artifact in enumerate(artifacts_value):
        if not isinstance(artifact, dict):
            raise FidelityError(
                f"active design package artifact[{index}] must be an object"
            )
        artifact_id = artifact.get("id")
        if (
            not isinstance(artifact_id, str)
            or not ID_RE.fullmatch(artifact_id)
            or artifact_id in artifacts
        ):
            raise FidelityError(
                f"active design package has invalid or duplicate artifact id at index {index}"
            )
        design_artifact_path(design_run, artifact, f"design artifact {artifact_id}")
        artifacts[artifact_id] = artifact
    return active, design_run, package, artifacts


def verify_design_release_state(repo: Path, active: dict[str, Any]) -> None:
    """Verify a frozen design handoff (possibly implementation-only), not runtime release."""
    module_path = PLUGIN_ROOT / "scripts" / "design_delivery.py"
    spec = importlib.util.spec_from_file_location(
        "uios_design_delivery_for_fidelity", module_path
    )
    if spec is None or spec.loader is None:
        raise FidelityError("canonical design-delivery validator cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise FidelityError(
            f"canonical design-delivery validator failed to load: {exc}"
        ) from exc
    run_id = active.get("run_id")
    if not isinstance(run_id, str) or not ID_RE.fullmatch(run_id):
        raise FidelityError("active design run_id is invalid")
    try:
        errors, summary, docs = module.validate_run(repo, run_id, require_frozen=True)
    except Exception as exc:
        raise FidelityError(
            f"canonical design release validation failed: {exc}"
        ) from exc
    if errors or not summary.get("frozen"):
        raise FidelityError(
            "active design is not a fully reviewed frozen baseline:\n- "
            + "\n- ".join(errors or ["direction is not frozen"])
        )
    run, project, _taxonomy, context, _catalog, style_fit, package = docs
    lock = read_json(
        run / "direction-lock.json", label="active design direction lock", anchor=repo
    )
    review_rel = lock.get("review_receipt_path")
    if not isinstance(review_rel, str):
        raise FidelityError(
            "active design direction lock review receipt path is invalid"
        )
    expected_paths = {
        "run": f"runs/{run_id}",
        "direction_lock": f"runs/{run_id}/direction-lock.json",
        "style_fit": f"runs/{run_id}/style-fit.json",
        "design_package": f"runs/{run_id}/package.json",
        "review_receipt": f"runs/{run_id}/{review_rel}",
    }
    expected_active = {
        "schema_version": "uios.design-active/v0.4",
        "run_id": run_id,
        "direction_lock_sha256": sha_file(run / "direction-lock.json"),
        "style_fit_sha256": sha_json(style_fit),
        "design_package_sha256": sha_json(package),
        "design_review_sha256": lock.get("bindings", {}).get("design_review_sha256"),
        "paths": expected_paths,
    }
    if set(active) != set(expected_active) | {"activated_at"}:
        raise FidelityError(
            "active design record has missing or unknown release fields"
        )
    if not is_timestamp(active.get("activated_at")):
        raise FidelityError("active design activated_at is invalid")
    for key, expected in expected_active.items():
        if active.get(key) != expected:
            raise FidelityError(f"active design release binding is stale: {key}")
    design = project.get("design") if isinstance(project, dict) else None
    project_active = design.get("active") if isinstance(design, dict) else None
    project_expected = {
        key: expected_active[key]
        for key in (
            "run_id",
            "direction_lock_sha256",
            "style_fit_sha256",
            "design_package_sha256",
            "design_review_sha256",
        )
    }
    if (
        not isinstance(design, dict)
        or design.get("requirement") != context.get("mode")
        or project_active != project_expected
    ):
        raise FidelityError(
            "project.design.active does not match the reviewed frozen design release"
        )


def contract_artifact(
    repo: Path,
    *,
    require_runtime_trust: bool = True,
) -> tuple[dict[str, Any], bytes, dict[str, Any], Path, dict[str, dict[str, Any]]]:
    active, design_run, package, artifacts = load_active_design(repo)
    matches = [
        item for item in artifacts.values() if item.get("kind") == "fidelity_contract"
    ]
    if len(matches) != 1:
        raise FidelityError(
            f"active design package must contain exactly one fidelity_contract artifact, found {len(matches)}"
        )
    artifact = matches[0]
    if artifact.get("media_type") != "application/json":
        raise FidelityError(
            "fidelity_contract artifact must use media_type application/json"
        )
    path = design_artifact_path(design_run, artifact, "fidelity contract artifact")
    raw = path.read_bytes()
    try:
        contract = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FidelityError(
            f"fidelity_contract artifact is not valid UTF-8 JSON: {exc}"
        ) from exc
    if not isinstance(contract, dict):
        raise FidelityError("fidelity_contract artifact must contain a JSON object")
    errors = validate_contract(
        contract, active.get("run_id"), artifacts, design_run, package
    )
    if errors:
        raise FidelityError("invalid fidelity contract:\n- " + "\n- ".join(errors))
    if require_runtime_trust:
        pinned_trust_root(contract["release_policy"]["attestation_trust_root_sha256"])
    return contract, raw, artifact, design_run, artifacts


def design_artifact_set_sha256(artifacts: Any) -> str:
    keys = (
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
    projection = (
        [
            {key: artifact.get(key) for key in keys}
            for artifact in artifacts
            if isinstance(artifact, dict)
            and artifact.get("kind") != "fidelity_contract"
        ]
        if isinstance(artifacts, list)
        else []
    )
    projection.sort(key=lambda item: str(item.get("id", "")))
    return sha_json(projection)


def contract_cell_id(cell: dict[str, Any]) -> str:
    values = [
        str(cell.get(key, ""))
        for key in ("target", "surface", "state", "environment_id")
    ]
    joined = ".".join(values)
    return joined if ID_RE.fullmatch(joined) else f"cell-{sha_json(values)[:24]}"


def _finite(value: Any, minimum: float, maximum: float) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    number = float(value)
    return (
        number == number
        and number not in {float("inf"), float("-inf")}
        and minimum <= number <= maximum
    )


def validate_contract(
    contract: dict[str, Any],
    active_design_run_id: Any,
    artifacts: dict[str, dict[str, Any]],
    design_run: Path,
    package: dict[str, Any],
) -> list[str]:
    """Validate the executable contract using the design-delivery canonical v0.5 shape."""
    errors: list[str] = []
    top = {
        "schema_version",
        "design_run_id",
        "environments",
        "comparison_policies",
        "components",
        "cells",
        "release_policy",
    }
    exact_keys(contract, top, set(), "fidelity contract", errors)
    if contract.get("schema_version") != "uios.fidelity-contract/v0.5":
        errors.append(
            "fidelity contract schema_version must be uios.fidelity-contract/v0.5"
        )
    if contract.get("design_run_id") != active_design_run_id:
        errors.append(
            "fidelity contract design_run_id does not match the active design run"
        )

    environments: dict[str, dict[str, Any]] = {}
    env_keys = {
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
    envs = contract.get("environments")
    if not isinstance(envs, list) or not envs:
        errors.append("environments must be a non-empty array")
    else:
        for index, env in enumerate(envs):
            label = f"environments[{index}]"
            if not exact_keys(env, env_keys, set(), label, errors):
                continue
            env_id = env.get("id")
            if id_value(env_id, f"{label}.id", errors):
                if env_id in environments:
                    errors.append(f"duplicate environment id: {env_id}")
                environments[env_id] = env
            if not isinstance(env.get("target"), str) or not env["target"]:
                errors.append(f"{label}.target must be non-empty")
            viewport = env.get("viewport")
            if (
                not isinstance(viewport, dict)
                or set(viewport) != {"width", "height"}
                or any(
                    type(viewport.get(k)) is not int or viewport[k] < 1
                    for k in ("width", "height")
                )
            ):
                errors.append(
                    f"{label}.viewport must contain positive integer width and height"
                )
            if not _finite(env.get("scale"), 0.25, 8):
                errors.append(f"{label}.scale must be fixed between 0.25 and 8")
            if not _finite(env.get("text_scale"), 0.5, 4):
                errors.append(f"{label}.text_scale must be fixed between 0.5 and 4")
            if not _finite(env.get("capture_fps"), 0.000001, 360):
                errors.append(f"{label}.capture_fps must be fixed between 0 and 360")
            for key in ("theme", "locale", "input"):
                if not isinstance(env.get(key), str) or not env[key].strip():
                    errors.append(f"{label}.{key} must be fixed and non-empty")
            renderer = env.get("renderer")
            if (
                not isinstance(renderer, dict)
                or set(renderer) != {"name", "version", "backend"}
                or any(
                    not isinstance(renderer.get(k), str) or not renderer[k].strip()
                    for k in ("name", "version", "backend")
                )
            ):
                errors.append(f"{label}.renderer must freeze name/version/backend")
            if not isinstance(env.get("font_hash"), str) or not HASH_RE.fullmatch(
                env["font_hash"]
            ):
                errors.append(f"{label}.font_hash must be a lowercase sha256")

    policies: dict[str, dict[str, Any]] = {}
    threshold_limits = {
        "changed_pixel_ratio": AA_MAX_DIFFERENT_RATIO,
        "max_channel_delta": AA_MAX_CHANNEL_DELTA,
        "geometry_delta_logical_units": GEOMETRY_MAX_DELTA,
        "motion_duration_delta_ms": MOTION_DURATION_MAX_DELTA_MS,
        "motion_frame_delta": MOTION_FRAME_MAX_DELTA,
    }
    policy_items = contract.get("comparison_policies")
    if not isinstance(policy_items, list) or not policy_items:
        errors.append("comparison_policies must be a non-empty array")
    else:
        for index, policy in enumerate(policy_items):
            label = f"comparison_policies[{index}]"
            if not exact_keys(
                policy, {"id", "mode", "thresholds", "masks"}, set(), label, errors
            ):
                continue
            policy_id = policy.get("id")
            if id_value(policy_id, f"{label}.id", errors):
                if policy_id in policies:
                    errors.append(f"duplicate comparison policy id: {policy_id}")
                policies[policy_id] = policy
            mode = policy.get("mode")
            if mode not in {"exact", "antialias"}:
                errors.append(f"{label}.mode must be exact or antialias")
            thresholds = policy.get("thresholds")
            if not isinstance(thresholds, dict) or set(thresholds) != set(
                threshold_limits
            ):
                errors.append(
                    f"{label}.thresholds must freeze all five canonical thresholds"
                )
            else:
                for name, limit in threshold_limits.items():
                    if not _finite(thresholds.get(name), 0, limit):
                        errors.append(
                            f"{label}.thresholds.{name} exceeds frozen hard limit {limit}"
                        )
                if mode == "exact" and any(value != 0 for value in thresholds.values()):
                    errors.append(f"{label} exact policy requires zero thresholds")
            masks = policy.get("masks")
            if not isinstance(masks, list):
                errors.append(f"{label}.masks must be frozen in the contract")
            else:
                seen_masks: set[str] = set()
                area = 0.0
                for mask_index, mask in enumerate(masks):
                    mask_label = f"{label}.masks[{mask_index}]"
                    if not exact_keys(
                        mask, {"id", "reason", "bounds"}, set(), mask_label, errors
                    ):
                        continue
                    mask_id = mask.get("id")
                    if id_value(mask_id, f"{mask_label}.id", errors):
                        if mask_id in seen_masks:
                            errors.append(f"duplicate mask id: {mask_id}")
                        seen_masks.add(mask_id)
                    if (
                        not isinstance(mask.get("reason"), str)
                        or len(mask["reason"].strip()) < 12
                    ):
                        errors.append(
                            f"{mask_label}.reason must substantively predeclare the dynamic region"
                        )
                    bounds = mask.get("bounds")
                    if (
                        not isinstance(bounds, dict)
                        or set(bounds) != {"x", "y", "width", "height"}
                        or any(
                            not _finite(
                                bounds.get(k), 0 if k in {"x", "y"} else 0.000001, 1
                            )
                            for k in bounds
                        )
                    ):
                        errors.append(
                            f"{mask_label}.bounds must be normalized inside the canvas"
                        )
                    else:
                        if (
                            bounds["x"] + bounds["width"] > 1
                            or bounds["y"] + bounds["height"] > 1
                        ):
                            errors.append(f"{mask_label}.bounds escapes the canvas")
                        area += bounds["width"] * bounds["height"]
                if area > 0.25:
                    errors.append(
                        f"{label}.masks may not hide more than 25% of the canvas"
                    )

    component_semantics: dict[str, set[str]] = {}
    components = contract.get("components")
    component_keys = {
        "target",
        "design_node_id",
        "semantic_id",
        "expected_code_symbol",
        "runtime_locator",
    }
    if not isinstance(components, list) or not components:
        errors.append("components must be a non-empty array")
    else:
        seen_design: set[tuple[str, str]] = set()
        seen_semantic: set[tuple[str, str]] = set()
        for index, component in enumerate(components):
            label = f"components[{index}]"
            if not exact_keys(component, component_keys, set(), label, errors):
                continue
            target = component.get("target")
            for key in component_keys:
                if (
                    not isinstance(component.get(key), str)
                    or not component[key].strip()
                ):
                    errors.append(f"{label}.{key} must be non-empty")
            if isinstance(target, str):
                semantic = str(component.get("semantic_id", ""))
                component_semantics.setdefault(target, set()).add(semantic)
                design_key, semantic_key = (
                    (target, str(component.get("design_node_id"))),
                    (target, semantic),
                )
                if design_key in seen_design or semantic_key in seen_semantic:
                    errors.append(
                        f"{label} duplicates a design-node or semantic mapping"
                    )
                seen_design.add(design_key)
                seen_semantic.add(semantic_key)

    matrix = (
        package.get("coverage", {}).get("target_state_matrix", [])
        if isinstance(package.get("coverage"), dict)
        else []
    )
    matrix_cells = {
        (item.get("target"), item.get("surface"), state)
        for item in matrix
        if isinstance(item, dict)
        for state in item.get("states", [])
        if isinstance(state, str)
    }
    cells = contract.get("cells")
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
    assertion_keys = {
        "semantic_nodes",
        "tokens",
        "content",
        "assets",
        "focus_order",
        "interactions",
        "motion",
        "accessibility",
    }
    actual_cells: set[tuple[str, str, str]] = set()
    cell_ids: set[str] = set()
    referenced_previews: set[str] = set()
    used_envs: set[str] = set()
    used_policies: set[str] = set()
    package_mode = package.get("mode")
    if not isinstance(cells, list) or not cells:
        errors.append("cells must be a non-empty array")
    else:
        for index, cell in enumerate(cells):
            label = f"cells[{index}]"
            if not exact_keys(cell, cell_keys, set(), label, errors):
                continue
            target, surface, state = (
                cell.get("target"),
                cell.get("surface"),
                cell.get("state"),
            )
            if any(
                not isinstance(value, str) or not value
                for value in (target, surface, state)
            ):
                errors.append(f"{label}.target/surface/state must be non-empty strings")
                continue
            tuple_key = (target, surface, state)
            if tuple_key in actual_cells:
                errors.append(f"duplicate fidelity cell: {tuple_key}")
            actual_cells.add(tuple_key)
            derived_id = contract_cell_id(cell)
            if derived_id in cell_ids:
                errors.append(f"derived fidelity cell id collides: {derived_id}")
            cell_ids.add(derived_id)
            if cell.get("criticality") not in {"critical", "high", "medium", "low"}:
                errors.append(f"{label}.criticality is unknown")
            env = environments.get(cell.get("environment_id"))
            if env is None or env.get("target") != target:
                errors.append(
                    f"{label}.environment_id is unknown or bound to another target"
                )
            else:
                used_envs.add(cell["environment_id"])
            if cell.get("comparison_policy_id") not in policies:
                errors.append(f"{label}.comparison_policy_id is unknown")
            else:
                used_policies.add(cell["comparison_policy_id"])
            lanes = unique_strings(
                cell.get("required_lanes"), f"{label}.required_lanes", errors
            )
            unknown = sorted(set(lanes) - KNOWN_LANES)
            if unknown:
                errors.append(f"{label} requires unknown lanes: {', '.join(unknown)}")
            if package_mode in {"standard", "deep"} and set(lanes) != KNOWN_LANES:
                errors.append(
                    f"{label}.required_lanes must contain all ten fidelity lanes"
                )
            assertions = cell.get("assertions")
            if (
                not isinstance(assertions, dict)
                or set(assertions) != assertion_keys
                or any(not assertions[key] for key in assertion_keys)
            ):
                errors.append(
                    f"{label}.assertions must contain all eight non-empty canonical groups"
                )
            else:
                nodes = assertions["semantic_nodes"]
                if not isinstance(nodes, list) or not nodes:
                    errors.append(
                        f"{label}.assertions.semantic_nodes must be non-empty"
                    )
                else:
                    node_ids = {
                        node.get("id") for node in nodes if isinstance(node, dict)
                    }
                    if not node_ids.issubset(component_semantics.get(target, set())):
                        errors.append(
                            f"{label}.assertions semantic nodes are not mapped by components"
                        )
                motion = assertions["motion"]
                motion_keys = {
                    "id",
                    "node_id",
                    "property",
                    "duration_ms",
                    "frame_count",
                    "easing",
                    "reduced_motion",
                }
                if not isinstance(motion, list) or not motion:
                    errors.append(
                        f"{label}.assertions.motion must be a non-empty array"
                    )
                else:
                    for motion_index, item in enumerate(motion):
                        motion_label = f"{label}.assertions.motion[{motion_index}]"
                        if not exact_keys(
                            item, motion_keys, set(), motion_label, errors
                        ):
                            continue
                        if (
                            not isinstance(item.get("reduced_motion"), str)
                            or not item["reduced_motion"]
                        ):
                            errors.append(
                                f"{motion_label}.reduced_motion must be frozen"
                            )
                        if (
                            type(item.get("frame_count")) is not int
                            or item["frame_count"] < 0
                        ):
                            errors.append(
                                f"{motion_label}.frame_count must be a non-negative integer"
                            )
                        if not _finite(item.get("duration_ms"), 0, 600000):
                            errors.append(
                                f"{motion_label}.duration_ms must be a non-negative finite number"
                            )
                if (
                    not isinstance(assertions["interactions"], list)
                    or not assertions["interactions"]
                ):
                    errors.append(f"{label}.assertions.interactions must be non-empty")
            reference = artifacts.get(cell.get("reference_artifact_id"))
            if reference is None:
                errors.append(f"{label}.reference_artifact_id is unknown")
            else:
                ref_id = str(cell["reference_artifact_id"])
                if ref_id in referenced_previews:
                    errors.append(
                        f"{label}.reference_artifact_id reuses a generic preview"
                    )
                referenced_previews.add(ref_id)
                if (
                    reference.get("kind") != "rendered_preview"
                    or reference.get("group") != "visual"
                    or reference.get("media_type") != "image/png"
                ):
                    errors.append(
                        f"{label}.reference_artifact_id must be a visual rendered_preview PNG"
                    )
                if (
                    reference.get("targets") != [target]
                    or reference.get("surfaces") != [surface]
                    or reference.get("states") != [state]
                ):
                    errors.append(
                        f"{label}.reference_artifact_id scope does not exactly match the cell"
                    )
                try:
                    width, height, _pixels = decode_png(
                        design_artifact_path(
                            design_run, reference, f"{label} visual reference"
                        )
                    )
                    if isinstance(env, dict):
                        viewport = env.get("viewport")
                        scale = env.get("scale")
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
                except FidelityError as exc:
                    errors.append(str(exc))
    if actual_cells != matrix_cells:
        errors.append(
            f"fidelity cells must exactly equal package target-state coverage: expected {sorted(matrix_cells)}, observed {sorted(actual_cells)}"
        )
    if used_envs != set(environments):
        errors.append("every fidelity environment must be used exactly by cells")
    if used_policies != set(policies):
        errors.append("every comparison policy must be used")
    all_previews = {
        item_id
        for item_id, item in artifacts.items()
        if item.get("kind") == "rendered_preview"
    }
    if referenced_previews != all_previews:
        errors.append("fidelity cells must bind every rendered preview exactly once")

    release = contract.get("release_policy")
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
    if not exact_keys(release, release_keys, set(), "release_policy", errors):
        pass
    else:
        if release.get("scope") not in {"full", "focused"}:
            errors.append("release_policy.scope must be full or focused")
        if not isinstance(
            release.get("attestation_trust_root_sha256"), str
        ) or not HASH_RE.fullmatch(release["attestation_trust_root_sha256"]):
            errors.append(
                "release_policy.attestation_trust_root_sha256 must be a lowercase sha256"
            )
        if package_mode in {"standard", "deep"} and release.get("scope") != "full":
            errors.append("standard/deep release_policy.scope must be full")
        try:
            context = read_json(
                design_run / "context.json", label="design context", anchor=design_run
            )
            expected_context_sha = sha_json(context)
        except FidelityError as exc:
            errors.append(str(exc))
            expected_context_sha = None
        if release.get("context_sha256") != expected_context_sha:
            errors.append("release_policy.context_sha256 is stale")
        expected_artifacts_sha = design_artifact_set_sha256(package.get("artifacts"))
        if release.get("design_artifacts_sha256") != expected_artifacts_sha:
            errors.append("release_policy.design_artifacts_sha256 is stale")
        strict = {
            "require_all_cells": True,
            "allow_unsupported": False,
            "require_independent_review": True,
        }
        if package_mode in {"standard", "deep"}:
            strict["require_human_acceptance"] = True
        for key, expected in strict.items():
            if release.get(key) is not expected:
                errors.append(f"release_policy.{key} must be {str(expected).lower()}")
        if not isinstance(release.get("require_human_acceptance"), bool):
            errors.append("release_policy.require_human_acceptance must be boolean")
    return errors


def mapping(values: Iterable[str], label: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise FidelityError(f"{label} must use target=value: {value!r}")
        target, item = value.split("=", 1)
        if not target or not item or target in result:
            raise FidelityError(
                f"{label} contains an empty or duplicate target: {value!r}"
            )
        result[target] = item
    return result


def hash_tree(path: Path, *, source_root: Path | None = None) -> tuple[str, int, str]:
    path = path.expanduser().resolve()
    if path.is_symlink() or not path.exists():
        raise FidelityError(f"hash input is missing or a symlink: {path}")
    if path.is_file():
        return sha_file(path), path.stat().st_size, "file"
    entries: list[dict[str, Any]] = []
    total = 0
    for child in sorted(
        path.rglob("*"), key=lambda item: item.relative_to(path).as_posix()
    ):
        rel = child.relative_to(path)
        if source_root is not None and rel.parts and rel.parts[0] in {".git", ".ui-os"}:
            continue
        if child.is_symlink():
            raise FidelityError(f"source/build tree contains symlink: {child}")
        if child.is_dir():
            continue
        if not child.is_file():
            raise FidelityError(
                f"source/build tree contains unsupported filesystem node: {child}"
            )
        digest = sha_file(child)
        size = child.stat().st_size
        total += size
        entries.append(
            {
                "path": rel.as_posix(),
                "sha256": digest,
                "size_bytes": size,
                "mode": stat.S_IMODE(child.stat().st_mode),
            }
        )
    if not entries:
        raise FidelityError(f"source/build tree has no regular files: {path}")
    return sha_json(entries), total, "directory"


def git_state(repo: Path) -> tuple[str | None, bool]:
    probe = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    if probe.returncode != 0 or probe.stdout.strip() != "true":
        return None, True
    revision = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True
    )
    status_result = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain=v1", "--untracked-files=all"],
        capture_output=True,
        text=True,
    )
    if revision.returncode != 0 or status_result.returncode != 0:
        raise FidelityError("could not read git revision/dirty state")
    relevant = []
    for line in status_result.stdout.splitlines():
        path_part = line[3:] if len(line) > 3 else line
        if path_part == ".ui-os" or path_part.startswith(".ui-os/"):
            continue
        relevant.append(line)
    return revision.stdout.strip(), bool(relevant)


def source_state(repo: Path) -> dict[str, Any]:
    digest, _size, _kind = hash_tree(repo, source_root=repo)
    revision, dirty = git_state(repo)
    return {"tree_sha256": digest, "revision": revision, "dirty": dirty}


def load_contract_snapshot(
    repo: Path, run_id: str, *, require_current: bool = True
) -> tuple[Path, dict[str, Any], str, dict[str, dict[str, Any]], Path]:
    run = run_path(repo, run_id)
    contract_path = run / "contract.json"
    contract = read_json(contract_path, label="fidelity contract snapshot", anchor=repo)
    contract_sha = sha_file(contract_path)
    current_contract, raw, _artifact, design_run, artifacts = contract_artifact(repo)
    if require_current:
        if sha_bytes(raw) != contract_sha or current_contract != contract:
            raise FidelityError(
                "fidelity contract snapshot is stale against the active design package"
            )
    return run, contract, contract_sha, artifacts, design_run


def design_capability_stage(repo: Path, design_run: Path) -> dict[str, Any] | None:
    """Read only after the canonical design validator has checked the full binding."""
    fit = read_json(design_run / "style-fit.json", label="design capability stage", anchor=repo)
    stage = fit.get("capability_stage")
    return stage if isinstance(stage, dict) else None


def capability_blocked_lanes(obligation: dict[str, Any]) -> set[str]:
    if obligation["kind"] == "reference_fallback":
        return {"visual", "geometry", "tokens", "assets"}
    return {
        "accessibility": {"accessibility"},
        "platform_native": {"semantic", "interaction", "focus"},
        "performance": {"motion"},
    }[obligation["gate"]]


def apply_capability_blocks(cells: list[dict[str, Any]], obligations: list[dict[str, Any]]) -> list[str]:
    """Known native gaps cannot be laundered by an all-pass adapter observation."""
    errors = []
    for item in obligations:
        errors.append(f"unresolved capability {item['id']} ({item['target']}/{item['status']}): {item['description']}")
        for cell in cells:
            if cell["target"] != item["target"]:
                continue
            for lane in capability_blocked_lanes(item) & set(cell["lanes"]):
                cell["lanes"][lane] = lane_result(False, item["status"], {
                    "obligation_id": item["id"],
                    "reason": item["description"],
                    "required_resolution": item["verification"],
                    "observed_comparison": cell["lanes"][lane],
                })
            cell["pass"] = False
    return errors


def build_implementation_plan(repo: Path, run_id: str) -> tuple[dict[str, Any], bytes]:
    """Project the approved design, never ask an implementer to invent its own checklist.

    Preparing coding instructions does not exercise runtime authority. Every runtime
    command still takes the default, trust-enforcing contract_artifact path.
    """
    run_path(repo, run_id)  # validate id before deriving any paths
    contract, raw, _artifact, design_run, artifacts = contract_artifact(
        repo, require_runtime_trust=False
    )
    active = read_json(
        repo / ".ui-os/design/active.json", label="active design", anchor=repo
    )
    lock = read_json(
        design_run / "direction-lock.json", label="direction lock", anchor=repo
    )
    stage = design_capability_stage(repo, design_run)
    protected = {
        repo / ".ui-os/design/active.json",
        repo / ".ui-os/flows.json",
        repo / ".ui-os/tokens.json",
        *(
            design_run / name
            for name in (
                "context.json",
                "catalog.json",
                "taxonomy.json",
                "style-fit.json",
                "package.json",
                "direction-lock.json",
            )
        ),
        design_run / lock["review_receipt_path"],
        *(
            design_artifact_path(design_run, item, f"plan artifact {item['id']}")
            for item in artifacts.values()
        ),
    }
    protected_files = []
    package = read_json(design_run / "package.json", label="design package", anchor=repo)
    closure = package.get("capability_closure")
    if isinstance(closure, dict):
        ref = closure.get("resolution_receipt_ref")
        cas_read(design_run, ref, "capability closure receipt")
        protected.add(design_run / ref["path"])
    if stage is not None:
        for item in stage["design_assessments"] + stage["runtime_obligations"]:
            for ref in item["evidence_refs"]:
                protected.add(design_run / ref["path"])
    for path in sorted(protected, key=lambda item: item.relative_to(repo).as_posix()):
        path = assert_regular(path, label="protected design input", anchor=repo)
        protected_files.append(
            {
                "path": path.relative_to(repo).as_posix(),
                "sha256": sha_file(path),
                "size_bytes": path.stat().st_size,
            }
        )

    def artifact_ref(item: dict[str, Any]) -> dict[str, Any]:
        path = design_artifact_path(design_run, item, f"plan artifact {item['id']}")
        return {
            "id": item["id"],
            "kind": item["kind"],
            "path": path.relative_to(repo).as_posix(),
            "sha256": item["sha256"],
            "size_bytes": item["size_bytes"],
            "media_type": item["media_type"],
            "targets": item["targets"],
            "surfaces": item["surfaces"],
            "states": item["states"],
            "flows": item["flows"],
        }

    environments = {item["id"]: item for item in contract["environments"]}
    policies = {item["id"]: item for item in contract["comparison_policies"]}
    orders = []
    for cell in sorted(contract["cells"], key=contract_cell_id):
        applicable = [
            item
            for item in artifacts.values()
            if all(
                not item.get(plural) or cell[singular] in item[plural]
                for singular, plural in (
                    ("target", "targets"),
                    ("surface", "surfaces"),
                    ("state", "states"),
                )
            )
        ]
        order = {
            "cell_id": contract_cell_id(cell),
            "target": cell["target"],
            "surface": cell["surface"],
            "state": cell["state"],
            "criticality": cell["criticality"],
            "environment": environments[cell["environment_id"]],
            "reference": artifact_ref(artifacts[cell["reference_artifact_id"]]),
            "comparison_policy": policies[cell["comparison_policy_id"]],
            "required_lanes": cell["required_lanes"],
            "assertions": cell["assertions"],
            "components": cell_components(contract, cell),
            "supporting_artifacts": [
                artifact_ref(item)
                for item in sorted(applicable, key=lambda item: item["id"])
                if item["group"] in {"interaction", "handoff"}
            ],
        }
        if stage is not None:
            obligations = [item for item in stage["runtime_obligations"] if item["target"] == cell["target"]]
            order["capability_obligation_ids"] = [item["id"] for item in obligations]
            order["reference_status"] = (
                "provisional" if any(item["kind"] == "reference_fallback" for item in obligations)
                else "approved_target_reference"
            )
        orders.append({**order, "work_order_sha256": sha_json(order)})
    plan = {
        "schema_version": "uios.implementation-plan/v0.5.1",
        "run_id": run_id,
        "design_run_id": contract["design_run_id"],
        "bindings": {
            **{
                key: active[key]
                for key in (
                    "direction_lock_sha256",
                    "style_fit_sha256",
                    "design_package_sha256",
                    "design_review_sha256",
                )
            },
            "fidelity_contract_sha256": sha_bytes(raw),
            "design_asset_root_sha256": sha_json(protected_files),
        },
        "protected_files": protected_files,
        "implementation_freedom": lock["implementation_freedom"],
        "work_orders": orders,
        "release_eligible": False,
    }
    if stage is not None:
        plan["schema_version"] = "uios.implementation-plan/v0.7"
        plan["capability_stage"] = stage
    return plan, raw


def ensure_implementation_plan(
    repo: Path, run_id: str, *, check_only: bool = False
) -> tuple[dict[str, Any], str]:
    plan, raw = build_implementation_plan(repo, run_id)
    run = run_path(repo, run_id)
    ensure_no_symlink_path(repo, run)
    path = run / "implementation-plan.json"
    snapshot = run / "contract.json"
    if snapshot.exists():
        if (
            assert_regular(
                snapshot, label="contract snapshot", anchor=repo
            ).read_bytes()
            != raw
        ):
            raise FidelityError(
                "contract snapshot is stale; preserve the old run and create a new run id"
            )
    elif check_only or path.exists():
        raise FidelityError(
            "implementation contract snapshot is missing; prepare a new implementation plan"
        )
    if path.exists():
        actual = read_json(path, label="implementation plan", anchor=repo)
        if actual != plan:
            raise FidelityError(
                "implementation plan/design roots have drifted; do not rewrite the baseline; create a reviewed design round trip and a new run"
            )
    elif check_only or (run / "candidate.json").exists() or (run / "captures").exists():
        raise FidelityError(
            "implementation plan is missing; legacy candidates cannot be retrofitted, create a new run id"
        )
    else:
        if not snapshot.exists():
            write_once(snapshot, raw, anchor=repo)
        write_once(path, canonical_bytes(plan), anchor=repo)
    return plan, sha_file(path)


def cmd_implementation_plan(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    plan, digest = ensure_implementation_plan(repo, args.run, check_only=args.check)
    result = {
        "valid": True,
        "implementation_plan_sha256": digest,
        "path": str(run_path(repo, args.run) / "implementation-plan.json"),
        "repository": str(repo),
        "plan": plan,
        "release_eligible": False,
        "note": "Coding instructions only; not runtime comparison, independent review, or delivery acceptance.",
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"Approved-design implementation plan: {result['path']}\nSHA-256: {digest}"
        )
        for order in plan["work_orders"]:
            print(
                f"- {order['cell_id']}\n  reference: {repo / order['reference']['path']}\n  lanes: {', '.join(order['required_lanes'])}"
            )
        print(result["note"])
    return 0


def validate_candidate(
    candidate: dict[str, Any], run_id: str, contract_sha: str, contract: dict[str, Any]
) -> list[str]:
    errors: list[str] = []
    required = {
        "schema_version",
        "run_id",
        "contract_sha256",
        "implementer",
        "implementer_principal",
        "registered_at",
        "source",
        "targets",
        "implementation_plan_sha256",
        "design_asset_root_sha256",
    }
    exact_keys(candidate, required, set(), "implementation candidate", errors)
    if candidate.get("schema_version") != "uios.implementation-candidate/v0.5.1":
        errors.append(
            "implementation candidate requires v0.5.1 plan binding; preserve legacy evidence and register in a new run"
        )
    for key in ("implementation_plan_sha256", "design_asset_root_sha256"):
        if not isinstance(candidate.get(key), str) or not HASH_RE.fullmatch(
            candidate[key]
        ):
            errors.append(f"implementation candidate {key} is missing or invalid")
    if (
        candidate.get("run_id") != run_id
        or candidate.get("contract_sha256") != contract_sha
    ):
        errors.append("implementation candidate run/contract binding is stale")
    if not isinstance(
        candidate.get("implementer"), str
    ) or not IMPLEMENTER_RE.fullmatch(candidate["implementer"]):
        errors.append("implementer must use implementation-agent:<id>")
    principal = candidate.get("implementer_principal")
    principal_keys = {
        "identity",
        "key_id",
        "trust_level",
        "challenge",
        "receipt_sha256",
        "receipt_path",
    }
    if not isinstance(principal, dict) or set(principal) != principal_keys:
        errors.append("implementation candidate principal binding is invalid")
    else:
        if (
            principal.get("identity") != candidate.get("implementer")
            or not isinstance(principal.get("key_id"), str)
            or not principal["key_id"]
        ):
            errors.append(
                "implementation candidate principal identity/key binding is stale"
            )
        if principal.get("trust_level") not in {"test_only", "root_attested"}:
            errors.append("implementation candidate principal trust level is unknown")
        if not isinstance(principal.get("challenge"), str) or not HASH_RE.fullmatch(
            principal["challenge"]
        ):
            errors.append("implementation candidate principal challenge is invalid")
        if not isinstance(
            principal.get("receipt_sha256"), str
        ) or not HASH_RE.fullmatch(principal["receipt_sha256"]):
            errors.append("implementation candidate principal receipt root is invalid")
        if (
            not isinstance(principal.get("receipt_path"), str)
            or not principal["receipt_path"]
        ):
            errors.append("implementation candidate principal receipt path is invalid")
    source = candidate.get("source")
    if (
        not isinstance(source, dict)
        or set(source) != {"tree_sha256", "revision", "dirty"}
        or not HASH_RE.fullmatch(str(source.get("tree_sha256", "")))
        or not isinstance(source.get("dirty"), bool)
        or not (
            source.get("revision") is None or isinstance(source.get("revision"), str)
        )
    ):
        errors.append("implementation candidate source binding is invalid")
    expected_targets = {
        cell.get("target")
        for cell in contract.get("cells", [])
        if isinstance(cell, dict)
    }
    targets = candidate.get("targets")
    observed_targets: set[str] = set()
    if not isinstance(targets, list) or not targets:
        errors.append("implementation candidate targets must be non-empty")
    else:
        for index, target in enumerate(targets):
            label = f"implementation candidate targets[{index}]"
            if not exact_keys(
                target,
                {"target", "build", "app_id", "adapter", "process_nonce"},
                set(),
                label,
                errors,
            ):
                continue
            name = target.get("target")
            if not isinstance(name, str) or not name or name in observed_targets:
                errors.append(f"{label}.target is empty or duplicate")
            observed_targets.add(name)
            if (
                not isinstance(target.get("app_id"), str)
                or not target["app_id"]
                or not isinstance(target.get("adapter"), str)
                or not target["adapter"]
            ):
                errors.append(f"{label} app_id/adapter must be non-empty")
            if not isinstance(
                target.get("process_nonce"), str
            ) or not HASH_RE.fullmatch(target["process_nonce"]):
                errors.append(f"{label}.process_nonce is invalid")
            build = target.get("build")
            if not isinstance(build, dict) or set(build) != {
                "path",
                "sha256",
                "size_bytes",
                "kind",
            }:
                errors.append(f"{label}.build is invalid")
            elif (
                not isinstance(build.get("path"), str)
                or not HASH_RE.fullmatch(str(build.get("sha256", "")))
                or type(build.get("size_bytes")) is not int
                or build["size_bytes"] < 1
                or build.get("kind") not in {"file", "directory"}
            ):
                errors.append(f"{label}.build binding is invalid")
    if observed_targets != expected_targets:
        errors.append(
            f"implementation target set must equal contract target set: expected {sorted(expected_targets)}, observed {sorted(observed_targets)}"
        )
    return errors


def load_candidate(
    repo: Path, run_id: str, contract: dict[str, Any], contract_sha: str
) -> tuple[dict[str, Any], Path, str]:
    path = run_path(repo, run_id) / "candidate.json"
    candidate = read_json(path, label="implementation candidate", anchor=repo)
    errors = validate_candidate(candidate, run_id, contract_sha, contract)
    try:
        plan, plan_sha = ensure_implementation_plan(repo, run_id, check_only=True)
        if candidate.get("implementation_plan_sha256") != plan_sha:
            errors.append("implementation candidate plan root is stale")
        if (
            candidate.get("design_asset_root_sha256")
            != plan["bindings"]["design_asset_root_sha256"]
        ):
            errors.append("implementation candidate design asset root is stale")
    except FidelityError as exc:
        errors.append(str(exc))
    principal = candidate.get("implementer_principal")
    if isinstance(principal, dict) and not errors:
        try:
            receipt_path = fidelity_root(repo) / PurePosixPath(
                principal["receipt_path"]
            )
            receipt_path = assert_regular(
                receipt_path,
                label="implementation principal receipt",
                anchor=run_path(repo, run_id),
            )
            if sha_file(receipt_path) != principal["receipt_sha256"]:
                raise FidelityError("implementation principal receipt root is stale")
            receipt = read_json(
                receipt_path,
                label="implementation principal receipt",
                anchor=run_path(repo, run_id),
            )
            receipt_errors, observed_principal = validate_implementer_receipt(
                repo,
                run_id,
                contract,
                contract_sha,
                candidate["implementer"],
                candidate["source"],
                candidate["targets"],
                receipt,
            )
            if receipt_errors:
                errors.extend(receipt_errors)
            expected_projection = {
                key: principal[key]
                for key in ("identity", "key_id", "trust_level", "challenge")
            }
            if observed_principal != expected_projection:
                errors.append(
                    "implementation principal receipt disagrees with candidate binding"
                )
        except (FidelityError, KeyError, TypeError) as exc:
            errors.append(str(exc))
    if errors:
        raise FidelityError(
            "invalid implementation candidate:\n- " + "\n- ".join(errors)
        )
    return candidate, path, sha_file(path)


def data_home() -> Path:
    base = os.environ.get("UIOS_DATA_HOME")
    return (
        Path(base).expanduser().resolve()
        if base
        else (Path.home() / ".codex" / "ui-quality-os").resolve()
    )


def hmac_key() -> bytes:
    path = data_home() / "attestation" / "local-fidelity-v1.key"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.is_symlink() or not path.is_file():
            raise FidelityError(f"local fidelity attestation key is unsafe: {path}")
        key = path.read_bytes()
        if len(key) != 32:
            raise FidelityError("local fidelity attestation key has invalid length")
        return key
    key = secrets.token_bytes(32)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(key)
        handle.flush()
        os.fsync(handle.fileno())
    return key


def with_attestation(payload: dict[str, Any], purpose: str) -> dict[str, Any]:
    key = hmac_key()
    body = canonical_bytes({"purpose": purpose, "payload": payload})
    result = dict(payload)
    result["attestation"] = {
        "scheme": "hmac-sha256/local-fidelity-v1",
        "key_id": sha_bytes(key)[:16],
        "mac": hmac.new(key, body, hashlib.sha256).hexdigest(),
    }
    return result


def verify_attestation(value: Any, purpose: str) -> str | None:
    if not isinstance(value, dict):
        return "attested object must be a JSON object"
    attestation = value.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {
        "scheme",
        "key_id",
        "mac",
    }:
        return "missing or malformed local HMAC attestation"
    if attestation.get("scheme") != "hmac-sha256/local-fidelity-v1":
        return "unknown local HMAC attestation scheme"
    key = hmac_key()
    if attestation.get("key_id") != sha_bytes(key)[:16]:
        return "local HMAC attestation key id does not match this machine"
    unsigned = dict(value)
    del unsigned["attestation"]
    expected = hmac.new(
        key, canonical_bytes({"purpose": purpose, "payload": unsigned}), hashlib.sha256
    ).hexdigest()
    if not isinstance(attestation.get("mac"), str) or not hmac.compare_digest(
        attestation["mac"], expected
    ):
        return "local HMAC attestation is invalid or tampered"
    return None


def read_external_key(path: Path, label: str) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise FidelityError(
            f"{label} key is not pre-provisioned as a regular file: {path}"
        )
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise FidelityError(f"{label} key permissions must be owner-only")
    key = path.read_bytes()
    if len(key) != 32:
        raise FidelityError(f"{label} key must contain exactly 32 bytes")
    return key


def external_role_key(role: str, identity: str) -> bytes:
    subject = identity_subject(identity)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", subject):
        raise FidelityError(f"{role} identity subject is invalid")
    return read_external_key(data_home() / "attestation" / role / subject / "key", role)


def verify_external_attestation(
    value: Any, purpose: str, scheme: str, key: bytes
) -> str | None:
    if not isinstance(value, dict):
        return "external attestation must be a JSON object"
    attestation = value.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {
        "scheme",
        "key_id",
        "mac",
    }:
        return "missing or malformed external HMAC attestation"
    if attestation.get("scheme") != scheme:
        return f"external HMAC attestation scheme must be {scheme}"
    if attestation.get("key_id") != sha_bytes(key)[:16]:
        return "external HMAC attestation key id is stale"
    unsigned = dict(value)
    del unsigned["attestation"]
    expected = hmac.new(
        key, canonical_bytes({"purpose": purpose, "payload": unsigned}), hashlib.sha256
    ).hexdigest()
    if not isinstance(attestation.get("mac"), str) or not hmac.compare_digest(
        attestation["mac"], expected
    ):
        return "external HMAC attestation is invalid or tampered"
    return None


def rsa_verify_pkcs1_v15_sha256(
    message: bytes, signature_hex: Any, modulus_hex: Any, exponent: Any
) -> bool:
    if (
        not isinstance(signature_hex, str)
        or not isinstance(modulus_hex, str)
        or type(exponent) is not int
        or exponent < 3
    ):
        return False
    try:
        modulus = int(modulus_hex, 16)
        signature = int(signature_hex, 16)
    except ValueError:
        return False
    size = (modulus.bit_length() + 7) // 8
    if size < 256 or signature >= modulus:
        return False
    encoded = pow(signature, exponent, modulus).to_bytes(size, "big")
    digest_info = (
        bytes.fromhex("3031300d060960864801650304020105000420")
        + hashlib.sha256(message).digest()
    )
    padding_size = size - len(digest_info) - 3
    if padding_size < 8:
        return False
    expected = b"\x00\x01" + b"\xff" * padding_size + b"\x00" + digest_info
    return hmac.compare_digest(encoded, expected)


def test_mode_enabled() -> bool:
    default = (Path.home() / ".codex" / "ui-quality-os").resolve()
    return os.environ.get("UIOS_TEST_MODE") == "1" and data_home() != default


def pinned_trust_root(expected_sha256: Any) -> tuple[dict[str, Any], Path]:
    if not isinstance(expected_sha256, str) or not HASH_RE.fullmatch(expected_sha256):
        raise FidelityError(
            "fidelity contract does not pin a valid attestation trust-root sha256"
        )
    if test_mode_enabled():
        path = assert_regular(
            data_home() / "attestation" / "trust-root.json",
            label="isolated test attestation trust root",
        )
    else:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            raise FidelityError(
                "production release trust cannot run as uid 0 without an external user-presence broker"
            )
        if sys.platform == "win32":
            spec = importlib.util.spec_from_file_location("uios_system_trust", PLUGIN_ROOT / "scripts/trust_store.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            try:
                return module.read_root(expected_sha256)
            except (OSError, ValueError) as exc:
                raise FidelityError(str(exc)) from exc
        if sys.platform == "darwin":
            configured = Path(
                "/Library/Application Support/UI Quality OS/trust-root.json"
            )
        elif sys.platform.startswith("linux"):
            configured = Path("/etc/ui-quality-os/trust-root.json")
        else:
            raise FidelityError(
                "this platform has no implemented system/user-presence UIOS trust anchor"
            )
        cursor = Path(configured.anchor)
        for part in configured.parts[1:]:
            cursor /= part
            try:
                metadata = cursor.lstat()
            except FileNotFoundError as exc:
                raise FidelityError(
                    f"system UIOS trust-root path is not provisioned: {cursor}"
                ) from exc
            if stat.S_ISLNK(metadata.st_mode):
                raise FidelityError(
                    f"system UIOS trust-root path contains a symlink: {cursor}"
                )
            if metadata.st_uid != 0 or stat.S_IMODE(metadata.st_mode) & 0o022:
                raise FidelityError(
                    f"system trust-root path is not root-owned and write-protected: {cursor}"
                )
        path = assert_regular(configured, label="system UIOS attestation trust root")
    if sha_file(path) != expected_sha256:
        raise FidelityError(
            "UIOS attestation trust root does not match the active fidelity contract pin"
        )
    return read_json(path, label="UIOS attestation trust root"), path


def adapter_enrollment(
    repo: Path, adapter_id: str, trust_root_sha256: Any
) -> tuple[dict[str, Any], Path, dict[str, Any]]:
    if not ID_RE.fullmatch(adapter_id):
        raise FidelityError("candidate adapter id must be a safe enrolled id")
    directory = data_home() / "attestation" / "adapters" / adapter_id
    enrollment = read_json(
        directory / "enrollment.json", label=f"adapter {adapter_id} enrollment"
    )
    base_keys = {
        "schema_version",
        "adapter",
        "version",
        "argv",
        "timeout_seconds",
        "executable_sha256",
        "process_policy",
        "product_executable_relative_path",
        "trust_level",
        "verification",
    }
    allowed_keys = base_keys | {"trust_attestation"}
    if (
        frozenset(enrollment) not in {frozenset(base_keys), frozenset(allowed_keys)}
        or enrollment.get("schema_version") != "uios.adapter-enrollment/v0.5"
        or enrollment.get("adapter") != adapter_id
    ):
        raise FidelityError(f"adapter {adapter_id} enrollment is malformed")
    if (
        not isinstance(enrollment.get("version"), str)
        or not enrollment["version"].strip()
    ):
        raise FidelityError(f"adapter {adapter_id} enrollment version is invalid")
    argv = enrollment.get("argv")
    if (
        not isinstance(argv, list)
        or not argv
        or any(not isinstance(item, str) or not item for item in argv)
    ):
        raise FidelityError(f"adapter {adapter_id} enrollment argv template is invalid")
    if (
        type(enrollment.get("timeout_seconds")) is not int
        or not 1 <= enrollment["timeout_seconds"] <= 120
    ):
        raise FidelityError(f"adapter {adapter_id} timeout is invalid")
    if enrollment.get("process_policy") not in {
        "macos-executable-within-build",
        "root-attested-runtime",
    }:
        raise FidelityError(f"adapter {adapter_id} process policy is unknown")
    relative_executable = enrollment.get("product_executable_relative_path")
    if enrollment.get("process_policy") == "macos-executable-within-build":
        if (
            not isinstance(relative_executable, str)
            or not relative_executable
            or PurePosixPath(relative_executable).is_absolute()
            or ".." in PurePosixPath(relative_executable).parts
        ):
            raise FidelityError(
                f"adapter {adapter_id} macOS product executable relative path is unsafe"
            )
    elif relative_executable is not None:
        raise FidelityError(
            f"adapter {adapter_id} generic runtime policy cannot claim a product executable relative path"
        )
    executable_value = argv[0]
    digest = enrollment.get("executable_sha256")
    if (
        not isinstance(executable_value, str)
        or not isinstance(digest, str)
        or not HASH_RE.fullmatch(digest)
    ):
        raise FidelityError(f"adapter {adapter_id} enrollment path/hash is invalid")
    executable = assert_regular(
        Path(executable_value).expanduser(), label=f"adapter {adapter_id} executable"
    )
    if not os.access(executable, os.X_OK):
        raise FidelityError(f"adapter {adapter_id} executable is not executable")
    for forbidden_root, label in (
        (repo.resolve(), "product repository"),
        (PLUGIN_ROOT.resolve(), "UIOS plugin"),
    ):
        try:
            executable.relative_to(forbidden_root)
        except ValueError:
            pass
        else:
            raise FidelityError(
                f"adapter executable must be independently installed outside the {label}"
            )
    if sha_file(executable) != digest:
        raise FidelityError(f"adapter {adapter_id} executable hash is stale")
    verification = enrollment.get("verification")
    if not isinstance(verification, dict):
        raise FidelityError(f"adapter {adapter_id} verification descriptor is invalid")
    trust_level = enrollment.get("trust_level")
    root, _root_path = pinned_trust_root(trust_root_sha256)
    if trust_level == "test_only":
        if not test_mode_enabled():
            raise FidelityError(
                "test-only adapter enrollment is forbidden outside UIOS_TEST_MODE with an isolated data root"
            )
        if (
            set(verification) != {"scheme", "key_path"}
            or verification.get("scheme") != "hmac-sha256/uios-adapter-v1"
        ):
            raise FidelityError("test-only adapter verification descriptor is invalid")
        key_path = Path(str(verification.get("key_path"))).expanduser()
        key = read_external_key(key_path, f"adapter {adapter_id}")
        verifier = {
            "scheme": verification["scheme"],
            "key": key,
            "trust_level": trust_level,
        }
    elif trust_level == "root_attested":
        if (
            set(verification) != {"scheme", "key_id", "modulus_hex", "exponent"}
            or verification.get("scheme") != "rsa-pkcs1v15-sha256"
        ):
            raise FidelityError(
                "production adapter must publish a root-attested RSA verification key"
            )
        if (
            set(root)
            != {"schema_version", "key_id", "algorithm", "modulus_hex", "exponent"}
            or root.get("schema_version") != "uios.trust-root/v0.5"
            or root.get("algorithm") != "rsa-pkcs1v15-sha256"
        ):
            raise FidelityError("UIOS trust root is malformed")
        trust = enrollment.get("trust_attestation")
        if (
            not isinstance(trust, dict)
            or set(trust) != {"scheme", "key_id", "signature"}
            or trust.get("scheme") != "rsa-pkcs1v15-sha256"
            or trust.get("key_id") != root.get("key_id")
        ):
            raise FidelityError(
                "adapter enrollment lacks a valid trust-root attestation envelope"
            )
        unsigned = dict(enrollment)
        del unsigned["trust_attestation"]
        if not rsa_verify_pkcs1_v15_sha256(
            canonical_bytes({"purpose": "adapter-enrollment", "payload": unsigned}),
            trust.get("signature"),
            root.get("modulus_hex"),
            root.get("exponent"),
        ):
            raise FidelityError("adapter enrollment trust-root signature is invalid")
        verifier = {**verification, "trust_level": trust_level}
    else:
        raise FidelityError(
            "adapter enrollment must be root_attested; generic/untrusted adapters cannot produce release evidence"
        )
    return enrollment, executable, verifier


def verify_adapter_attestation(
    bundle: dict[str, Any], verifier: dict[str, Any]
) -> str | None:
    scheme = verifier.get("scheme")
    if scheme == "hmac-sha256/uios-adapter-v1":
        return verify_external_attestation(
            bundle, "adapter-capture", scheme, verifier["key"]
        )
    attestation = bundle.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {
        "scheme",
        "key_id",
        "signature",
    }:
        return "adapter capture is missing its production signature"
    if attestation.get("scheme") != "rsa-pkcs1v15-sha256" or attestation.get(
        "key_id"
    ) != verifier.get("key_id"):
        return "adapter capture production signature key/scheme is stale"
    unsigned = dict(bundle)
    del unsigned["attestation"]
    if not rsa_verify_pkcs1_v15_sha256(
        canonical_bytes({"purpose": "adapter-capture", "payload": unsigned}),
        attestation.get("signature"),
        verifier.get("modulus_hex"),
        verifier.get("exponent"),
    ):
        return "adapter capture production signature is invalid"
    return None


def identity_enrollment(
    identity: str, role: str, trust_root_sha256: Any
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load a reviewer/human identity provisioned outside the implementation run."""
    subject = identity_subject(identity)
    if role not in {"implementers", "reviewers", "humans"} or not re.fullmatch(
        r"[A-Za-z0-9._-]+", subject
    ):
        raise FidelityError("approval identity enrollment path is invalid")
    enrollment = read_json(
        data_home() / "attestation" / role / subject / "enrollment.json",
        label=f"{role[:-1]} {identity} enrollment",
    )
    base = {"schema_version", "identity", "role", "trust_level", "verification"}
    if frozenset(enrollment) not in {
        frozenset(base),
        frozenset(base | {"trust_attestation"}),
    }:
        raise FidelityError(
            f"{role[:-1]} identity enrollment has missing or unknown keys"
        )
    expected_role = {
        "implementers": "implementer",
        "reviewers": "reviewer",
        "humans": "human",
    }[role]
    if (
        enrollment.get("schema_version") != "uios.identity-enrollment/v0.5"
        or enrollment.get("identity") != identity
        or enrollment.get("role") != expected_role
    ):
        raise FidelityError(f"{role[:-1]} identity enrollment binding is invalid")
    verification = enrollment.get("verification")
    if not isinstance(verification, dict):
        raise FidelityError("identity verification descriptor is invalid")
    trust_level = enrollment.get("trust_level")
    root, _root_path = pinned_trust_root(trust_root_sha256)
    if trust_level == "test_only":
        if not test_mode_enabled():
            raise FidelityError(
                "test-only approval identity is forbidden outside UIOS_TEST_MODE with an isolated data root"
            )
        if (
            set(verification) != {"scheme", "key_path"}
            or verification.get("scheme") != "hmac-sha256/uios-approval-v1"
        ):
            raise FidelityError(
                "test-only approval identity verification descriptor is invalid"
            )
        verifier = {
            "scheme": verification["scheme"],
            "key": read_external_key(
                Path(str(verification["key_path"])).expanduser(),
                f"{role[:-1]} {identity}",
            ),
            "trust_level": trust_level,
        }
    elif trust_level == "root_attested":
        if (
            set(verification) != {"scheme", "key_id", "modulus_hex", "exponent"}
            or verification.get("scheme") != "rsa-pkcs1v15-sha256"
        ):
            raise FidelityError(
                "production approval identity must publish a root-attested RSA verification key"
            )
        if (
            set(root)
            != {"schema_version", "key_id", "algorithm", "modulus_hex", "exponent"}
            or root.get("schema_version") != "uios.trust-root/v0.5"
            or root.get("algorithm") != "rsa-pkcs1v15-sha256"
        ):
            raise FidelityError("UIOS trust root is malformed")
        trust = enrollment.get("trust_attestation")
        if (
            not isinstance(trust, dict)
            or set(trust) != {"scheme", "key_id", "signature"}
            or trust.get("scheme") != "rsa-pkcs1v15-sha256"
            or trust.get("key_id") != root.get("key_id")
        ):
            raise FidelityError(
                "approval identity lacks a valid trust-root attestation envelope"
            )
        unsigned = dict(enrollment)
        del unsigned["trust_attestation"]
        message = canonical_bytes(
            {"purpose": "identity-enrollment", "payload": unsigned}
        )
        if not rsa_verify_pkcs1_v15_sha256(
            message,
            trust.get("signature"),
            root.get("modulus_hex"),
            root.get("exponent"),
        ):
            raise FidelityError("approval identity trust-root signature is invalid")
        verifier = {**verification, "trust_level": trust_level}
    else:
        raise FidelityError(
            "approval identity must be root_attested; untrusted identities cannot approve release"
        )
    return enrollment, verifier


def verify_identity_attestation(
    value: dict[str, Any], purpose: str, verifier: dict[str, Any]
) -> str | None:
    if verifier.get("scheme") == "hmac-sha256/uios-approval-v1":
        return verify_external_attestation(
            value, purpose, verifier["scheme"], verifier["key"]
        )
    attestation = value.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {
        "scheme",
        "key_id",
        "signature",
    }:
        return "approval receipt is missing its production signature"
    if attestation.get("scheme") != "rsa-pkcs1v15-sha256" or attestation.get(
        "key_id"
    ) != verifier.get("key_id"):
        return "approval receipt production signature key/scheme is stale"
    unsigned = dict(value)
    del unsigned["attestation"]
    message = canonical_bytes({"purpose": purpose, "payload": unsigned})
    if not rsa_verify_pkcs1_v15_sha256(
        message,
        attestation.get("signature"),
        verifier.get("modulus_hex"),
        verifier.get("exponent"),
    ):
        return "approval receipt production signature is invalid"
    return None


def png_paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def decode_png(
    path_or_bytes: Path | bytes,
) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    data = (
        path_or_bytes.read_bytes() if isinstance(path_or_bytes, Path) else path_or_bytes
    )
    if not data.startswith(PNG_SIGNATURE):
        raise FidelityError("visual PNG has an invalid signature")
    offset = len(PNG_SIGNATURE)
    width = height = bit_depth = color_type = interlace = None
    compressed = bytearray()
    saw_iend = False
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset : offset + 4], "big")
        kind = data[offset + 4 : offset + 8]
        payload_start, payload_end = offset + 8, offset + 8 + length
        if payload_end + 4 > len(data):
            raise FidelityError("visual PNG chunk is truncated")
        payload = data[payload_start:payload_end]
        expected_crc = int.from_bytes(data[payload_end : payload_end + 4], "big")
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != expected_crc:
            raise FidelityError("visual PNG chunk CRC is invalid")
        if kind == b"IHDR":
            if length != 13 or width is not None:
                raise FidelityError("visual PNG IHDR is malformed")
            width, height = (
                int.from_bytes(payload[:4], "big"),
                int.from_bytes(payload[4:8], "big"),
            )
            bit_depth, color_type, compression, filtering, interlace = payload[8:13]
            if width < 1 or height < 1:
                raise FidelityError("visual PNG dimensions are invalid")
            if (
                bit_depth != 8
                or color_type not in {0, 2, 6}
                or compression != 0
                or filtering != 0
                or interlace != 0
            ):
                raise FidelityError(
                    "visual PNG format is unsupported; require non-interlaced 8-bit grayscale/RGB/RGBA"
                )
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            saw_iend = True
            break
        offset = payload_end + 4
    if width is None or height is None or not compressed or not saw_iend:
        raise FidelityError("visual PNG is missing IHDR, IDAT, or IEND")
    channels = {0: 1, 2: 3, 6: 4}[color_type]
    stride = width * channels
    try:
        raw = zlib.decompress(bytes(compressed))
    except zlib.error as exc:
        raise FidelityError(f"visual PNG IDAT cannot be decompressed: {exc}") from exc
    if len(raw) != height * (stride + 1):
        raise FidelityError("visual PNG decoded byte count is invalid")
    rows: list[bytes] = []
    cursor = 0
    previous = bytes(stride)
    for _y in range(height):
        filter_type = raw[cursor]
        cursor += 1
        encoded = raw[cursor : cursor + stride]
        cursor += stride
        if filter_type not in {0, 1, 2, 3, 4}:
            raise FidelityError(f"visual PNG uses unknown filter type {filter_type}")
        row = bytearray(stride)
        for index, byte in enumerate(encoded):
            left = row[index - channels] if index >= channels else 0
            up = previous[index]
            upper_left = previous[index - channels] if index >= channels else 0
            predictor = 0
            if filter_type == 1:
                predictor = left
            elif filter_type == 2:
                predictor = up
            elif filter_type == 3:
                predictor = (left + up) // 2
            elif filter_type == 4:
                predictor = png_paeth(left, up, upper_left)
            row[index] = (byte + predictor) & 0xFF
        rows.append(bytes(row))
        previous = bytes(row)
    pixels: list[tuple[int, int, int, int]] = []
    for row in rows:
        for x in range(width):
            start = x * channels
            if color_type == 0:
                gray = row[start]
                pixels.append((gray, gray, gray, 255))
            elif color_type == 2:
                pixels.append((row[start], row[start + 1], row[start + 2], 255))
            else:
                pixels.append(
                    (row[start], row[start + 1], row[start + 2], row[start + 3])
                )
    return width, height, pixels


def masked(
    x: int, y: int, width: int, height: int, masks: list[dict[str, Any]]
) -> bool:
    for mask in masks:
        bounds = mask["bounds"]
        left, top = bounds["x"] * width, bounds["y"] * height
        right, bottom = (
            (bounds["x"] + bounds["width"]) * width,
            (bounds["y"] + bounds["height"]) * height,
        )
        if left <= x + 0.5 < right and top <= y + 0.5 < bottom:
            return True
    return False


def compare_png(
    reference: bytes,
    observed: bytes,
    policy: dict[str, Any],
    environment: dict[str, Any],
) -> tuple[bool, dict[str, Any]]:
    ref_width, ref_height, ref_pixels = decode_png(reference)
    obs_width, obs_height, obs_pixels = decode_png(observed)
    details: dict[str, Any] = {
        "reference_size": [ref_width, ref_height],
        "observed_size": [obs_width, obs_height],
        "mode": policy.get("mode"),
        "environment_sha256": sha_json(environment),
        "reference_sha256": sha_bytes(reference),
        "observed_sha256": sha_bytes(observed),
    }
    if (ref_width, ref_height) != (obs_width, obs_height):
        details["reason"] = "dimension_mismatch"
        return False, details
    viewport = environment.get("viewport")
    scale = environment.get("scale")
    if (
        isinstance(viewport, dict)
        and isinstance(scale, (int, float))
        and not isinstance(scale, bool)
    ):
        expected_size = (
            round(viewport["width"] * scale),
            round(viewport["height"] * scale),
        )
        details["contract_physical_size"] = list(expected_size)
        if (ref_width, ref_height) != expected_size:
            details["reason"] = (
                "png_dimensions_do_not_match_contract_viewport_times_scale"
            )
            return False, details
    masks = policy.get("masks", [])
    thresholds = policy["thresholds"]
    threshold = thresholds["max_channel_delta"]
    differing = 0
    max_delta = 0
    compared = 0
    changed_bounds: list[int] | None = None
    for index, (ref, obs) in enumerate(zip(ref_pixels, obs_pixels)):
        x, y = index % ref_width, index // ref_width
        if masked(x, y, ref_width, ref_height, masks):
            continue
        compared += 1
        delta = max(abs(a - b) for a, b in zip(ref, obs))
        max_delta = max(max_delta, delta)
        if delta > 0:
            differing += 1
            if changed_bounds is None:
                changed_bounds = [x, y, x, y]
            else:
                changed_bounds = [
                    min(changed_bounds[0], x),
                    min(changed_bounds[1], y),
                    max(changed_bounds[2], x),
                    max(changed_bounds[3], y),
                ]
    details.update(
        {
            "compared_pixels": compared,
            "different_pixels": differing,
            "max_channel_delta_observed": max_delta,
            "masked_pixels": ref_width * ref_height - compared,
            "changed_bounds_inclusive_px": changed_bounds,
        }
    )
    changed_ratio = differing / compared if compared else 0.0
    details["changed_pixel_ratio"] = changed_ratio
    return changed_ratio <= thresholds[
        "changed_pixel_ratio"
    ] and max_delta <= threshold, details


def expected_lane(cell: dict[str, Any], lane: str) -> Any:
    assertions = cell["assertions"]
    nodes = assertions["semantic_nodes"]
    if lane == "geometry":
        return [{"id": node["id"], "bounds": node["bounds"]} for node in nodes]
    if lane == "semantic":
        return [
            {key: value for key, value in node.items() if key != "bounds"}
            for node in nodes
        ]
    return {
        "tokens": assertions["tokens"],
        "content": assertions["content"],
        "assets": assertions["assets"],
        "focus": assertions["focus_order"],
        "interaction": assertions["interactions"],
        "motion": assertions["motion"],
        "accessibility": assertions["accessibility"],
    }[lane]


def observed_value(value: Any) -> Any:
    if isinstance(value, dict) and set(value) == {"observed"}:
        return value["observed"]
    return value


def value_differences(
    expected: Any, observed: Any, *, limit: int = 64
) -> dict[str, Any]:
    """Bounded JSON Pointer diagnostics, not a second comparator or a waiver."""
    differences: list[dict[str, Any]] = []
    truncated = False

    def walk(
        left: Any,
        right: Any,
        pointer: str,
        left_present: bool = True,
        right_present: bool = True,
    ) -> None:
        nonlocal truncated
        if (
            left_present
            and right_present
            and canonical_bytes(left) == canonical_bytes(right)
        ):
            return
        if len(differences) >= limit:
            truncated = True
            return
        if (
            left_present
            and right_present
            and isinstance(left, dict)
            and isinstance(right, dict)
        ):
            for key in sorted(set(left) | set(right)):
                token = key.replace("~", "~0").replace("/", "~1")
                walk(
                    left.get(key),
                    right.get(key),
                    f"{pointer}/{token}",
                    key in left,
                    key in right,
                )
        elif (
            left_present
            and right_present
            and isinstance(left, list)
            and isinstance(right, list)
        ):
            for index in range(max(len(left), len(right))):
                walk(
                    left[index] if index < len(left) else None,
                    right[index] if index < len(right) else None,
                    f"{pointer}/{index}",
                    index < len(left),
                    index < len(right),
                )
        else:
            differences.append(
                {
                    "pointer": pointer,
                    "expected_present": left_present,
                    "observed_present": right_present,
                    "expected": left,
                    "observed": right,
                }
            )

    walk(expected, observed, "")
    return {"differences": differences, "differences_truncated": truncated}


def lane_result(passed: bool, status: str, details: Any) -> dict[str, Any]:
    return {"pass": bool(passed), "status": status, "details": details}


def structured_delta_equal(expected: Any, actual: Any, tolerance: float) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(expected) is type(actual) and expected == actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(float(expected) - float(actual)) <= tolerance
    if type(expected) is not type(actual):
        return False
    if isinstance(expected, list):
        return len(expected) == len(actual) and all(
            structured_delta_equal(a, b, tolerance) for a, b in zip(expected, actual)
        )
    if isinstance(expected, dict):
        return set(expected) == set(actual) and all(
            structured_delta_equal(expected[key], actual[key], tolerance)
            for key in expected
        )
    return expected == actual


def motion_delta_equal(
    expected: Any,
    actual: Any,
    duration_tolerance: float,
    frame_tolerance: float,
    key: str | None = None,
) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(expected) is type(actual) and expected == actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if key == "duration_ms":
            tolerance = duration_tolerance
        elif key in {"frame", "frames", "frame_count", "duration_frames"}:
            tolerance = frame_tolerance
        else:
            tolerance = 0
        return abs(float(expected) - float(actual)) <= tolerance
    if type(expected) is not type(actual):
        return False
    if isinstance(expected, list):
        return len(expected) == len(actual) and all(
            motion_delta_equal(a, b, duration_tolerance, frame_tolerance)
            for a, b in zip(expected, actual)
        )
    if isinstance(expected, dict):
        return set(expected) == set(actual) and all(
            motion_delta_equal(
                expected[name], actual[name], duration_tolerance, frame_tolerance, name
            )
            for name in expected
        )
    return expected == actual


def exact_lane(
    lane: str, expected: Any, actual: Any, policy: dict[str, Any]
) -> dict[str, Any]:
    actual = observed_value(actual)
    if isinstance(actual, dict) and actual.get("status") in {
        "missing",
        "unsupported",
        "unknown",
        "stale",
    }:
        return lane_result(
            False,
            actual["status"],
            {"reason": "adapter reported a non-observation state"},
        )
    if lane == "interaction" and (
        not isinstance(expected, (dict, list))
        or not expected
        or not isinstance(actual, (dict, list))
        or not actual
    ):
        return lane_result(
            False, "missing", {"reason": "interaction evidence must be non-empty"}
        )
    if lane == "motion":
        if (
            not isinstance(expected, list)
            or not expected
            or any(
                not isinstance(item, dict) or not item.get("reduced_motion")
                for item in expected
            )
        ):
            return lane_result(
                False,
                "unknown",
                {
                    "reason": "motion assertion must freeze reduced_motion for every motion"
                },
            )
        if (
            not isinstance(actual, list)
            or not actual
            or any(
                not isinstance(item, dict) or not item.get("reduced_motion")
                for item in actual
            )
        ):
            return lane_result(
                False,
                "missing",
                {
                    "reason": "motion capture must observe reduced_motion for every motion"
                },
            )
    expected_bytes, actual_bytes = canonical_bytes(expected), canonical_bytes(actual)
    thresholds = policy["thresholds"]
    if lane == "geometry":
        passed = structured_delta_equal(
            expected, actual, thresholds["geometry_delta_logical_units"]
        )
    elif lane == "motion":
        passed = motion_delta_equal(
            expected,
            actual,
            thresholds["motion_duration_delta_ms"],
            thresholds["motion_frame_delta"],
        )
    else:
        passed = hmac.compare_digest(expected_bytes, actual_bytes)
    return lane_result(
        passed,
        "pass" if passed else "fail",
        {
            "expected_sha256": sha_bytes(expected_bytes),
            "observed_sha256": sha_bytes(actual_bytes),
            "policy_id": policy["id"],
            **(value_differences(expected, actual) if not passed else {}),
        },
    )


def cmd_init(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    contract, raw, artifact, _design_run, _artifacts = contract_artifact(repo)
    run = run_path(repo, args.run_id)
    run.mkdir(parents=True, exist_ok=True)
    ensure_no_symlink_path(repo, run)
    contract_path = run / "contract.json"
    if contract_path.exists():
        existing = assert_regular(
            contract_path, label="existing fidelity contract snapshot", anchor=repo
        ).read_bytes()
        if existing != raw:
            raise FidelityError(
                "fidelity run already exists with a different contract snapshot"
            )
    else:
        write_once(contract_path, raw, anchor=repo)
    plan, plan_sha = ensure_implementation_plan(repo, args.run_id)
    result = {
        "run_id": args.run_id,
        "design_run_id": contract["design_run_id"],
        "contract_sha256": sha_file(contract_path),
        "source_artifact_sha256": artifact["sha256"],
        "path": str(contract_path),
        "implementation_plan_sha256": plan_sha,
        "design_asset_root_sha256": plan["bindings"]["design_asset_root_sha256"],
    }
    print(json.dumps(result, indent=2))
    return 0


def cmd_verify_contract(args: argparse.Namespace) -> int:
    design_only = getattr(args, "design_only", False)
    try:
        repo = repo_path(args.repo)
        contract, raw, _artifact, _design_run, _artifacts = contract_artifact(
            repo, require_runtime_trust=not design_only
        )
    except FidelityError as exc:
        result = {
            "valid": False,
            "design_run_id": None,
            "contract_sha256": None,
            "states": [],
            "targets": [],
            "require_human_acceptance": None,
            "errors": [str(exc)],
        }
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(f"Fidelity contract verification failed: {exc}")
        return 1
    cells = contract["cells"]
    stage = design_capability_stage(repo, _design_run)
    trust_issue = None
    if design_only:
        try:
            pinned_trust_root(contract["release_policy"]["attestation_trust_root_sha256"])
        except FidelityError as exc:
            trust_issue = str(exc)
    result = {
        "valid": True,
        "design_run_id": contract["design_run_id"],
        "contract_sha256": sha_bytes(raw),
        "states": sorted({cell["state"] for cell in cells}),
        "targets": sorted({cell["target"] for cell in cells}),
        "require_human_acceptance": bool(
            contract["release_policy"]["require_human_acceptance"]
        ),
        "errors": [],
        "implementation_scope": "implementation_only" if stage else "design_handoff",
        "capability_release_blockers": stage["runtime_obligations"] if stage else [],
        "verification_scope": "design_handoff" if design_only else "runtime_contract",
        "runtime_trust_root_available": trust_issue is None,
        "runtime_trust_issue": trust_issue,
        "release_authoritative": False,
    }
    print(
        json.dumps(result, indent=2)
        if args.json
        else f"Fidelity contract verified: {result['contract_sha256']}"
    )
    return 0


def cmd_register_candidate(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run, contract, contract_sha, _artifacts, _design_run = load_contract_snapshot(
        repo, args.run
    )
    ensure_no_symlink_path(repo, run / "candidate.json")
    if (run / "candidate.json").exists():
        raise FidelityError(
            "implementation candidate is immutable; preserve captures and receipts, use a new run id for each revised build"
        )
    plan, plan_sha = ensure_implementation_plan(repo, args.run, check_only=True)
    builds, app_ids, adapters = (
        mapping(args.build, "--build"),
        mapping(args.app_id, "--app-id"),
        mapping(args.adapter, "--adapter"),
    )
    expected_targets = {cell["target"] for cell in contract["cells"]}
    if (
        set(builds) != expected_targets
        or set(app_ids) != expected_targets
        or set(adapters) != expected_targets
    ):
        raise FidelityError(
            f"--build, --app-id, and --adapter target sets must each equal {sorted(expected_targets)}"
        )
    if not IMPLEMENTER_RE.fullmatch(args.implementer):
        raise FidelityError("--implementer must use implementation-agent:<id>")
    source = source_state(repo)
    targets: list[dict[str, Any]] = []
    for target in sorted(expected_targets):
        build_path = Path(builds[target]).expanduser()
        if not build_path.is_absolute():
            build_path = (repo / build_path).resolve()
        digest, size, kind = hash_tree(build_path)
        targets.append(
            {
                "target": target,
                "build": {
                    "path": str(build_path),
                    "sha256": digest,
                    "size_bytes": size,
                    "kind": kind,
                },
                "app_id": app_ids[target],
                "adapter": adapters[target],
                "process_nonce": secrets.token_hex(32),
            }
        )
    receipt = read_json(
        Path(args.implementer_attestation).expanduser(),
        label="externally signed implementer principal receipt",
    )
    receipt_errors, principal = validate_implementer_receipt(
        repo,
        args.run,
        contract,
        contract_sha,
        args.implementer,
        source,
        targets,
        receipt,
    )
    if receipt_errors:
        raise FidelityError(
            "implementation principal attestation is invalid:\n- "
            + "\n- ".join(receipt_errors)
        )
    receipt_path, receipt_sha = store_receipt(repo, run, receipt, "implementer")
    principal["receipt_sha256"] = receipt_sha
    principal["receipt_path"] = relative_to_fidelity(repo, receipt_path)
    candidate = {
        "schema_version": "uios.implementation-candidate/v0.5.1",
        "run_id": args.run,
        "contract_sha256": contract_sha,
        "implementer": args.implementer,
        "registered_at": now_iso(),
        "implementer_principal": principal,
        "source": source,
        "targets": targets,
        "implementation_plan_sha256": plan_sha,
        "design_asset_root_sha256": plan["bindings"]["design_asset_root_sha256"],
    }
    errors = validate_candidate(candidate, args.run, contract_sha, contract)
    if errors:
        raise FidelityError(
            "generated implementation candidate is invalid:\n- " + "\n- ".join(errors)
        )
    path = run / "candidate.json"
    write_once(path, pretty_bytes(candidate), anchor=repo)
    print(
        json.dumps(
            {
                "path": str(path),
                "candidate_sha256": sha_file(path),
                "implementation_plan_sha256": plan_sha,
                "design_asset_root_sha256": plan["bindings"][
                    "design_asset_root_sha256"
                ],
                "source": source,
                "targets": targets,
            },
            indent=2,
        )
    )
    return 0


def validate_implementer_receipt(
    repo: Path,
    run_id: str,
    contract: dict[str, Any],
    contract_sha: str,
    implementer: str,
    source: dict[str, Any],
    targets: list[dict[str, Any]],
    receipt: dict[str, Any],
) -> tuple[list[str], dict[str, Any]]:
    errors: list[str] = []
    required = {
        "schema_version",
        "run_id",
        "implementer",
        "challenge",
        "contract_sha256",
        "source_tree_sha256",
        "targets",
        "issued_at",
        "attestation",
    }
    if set(receipt) != required:
        errors.append("implementer principal receipt has missing or unknown keys")
    if (
        receipt.get("schema_version") != "uios.implementation-principal/v0.5"
        or receipt.get("run_id") != run_id
        or receipt.get("implementer") != implementer
    ):
        errors.append(
            "implementer principal receipt schema/run/identity binding is invalid"
        )
    if not isinstance(receipt.get("challenge"), str) or not HASH_RE.fullmatch(
        receipt["challenge"]
    ):
        errors.append(
            "implementer principal challenge must be a 64-character random hex value"
        )
    if receipt.get("contract_sha256") != contract_sha or receipt.get(
        "source_tree_sha256"
    ) != source.get("tree_sha256"):
        errors.append("implementer principal contract/source roots are stale")
    projection = [
        {
            "target": item["target"],
            "build_sha256": item["build"]["sha256"],
            "app_id": item["app_id"],
            "adapter": item["adapter"],
        }
        for item in sorted(targets, key=lambda value: value["target"])
    ]
    if receipt.get("targets") != projection:
        errors.append(
            "implementer principal target/build/product/adapter roots are stale"
        )
    if not is_timestamp(receipt.get("issued_at")):
        errors.append("implementer principal issued_at is invalid")
    verifier: dict[str, Any] | None = None
    enrollment: dict[str, Any] | None = None
    try:
        enrollment, verifier = identity_enrollment(
            implementer,
            "implementers",
            contract["release_policy"]["attestation_trust_root_sha256"],
        )
    except FidelityError as exc:
        errors.append(str(exc))
    if verifier is not None:
        attestation_error = verify_identity_attestation(
            receipt, "implementation-principal", verifier
        )
        if attestation_error:
            errors.append(attestation_error)
    attestation = receipt.get("attestation")
    key_id = attestation.get("key_id") if isinstance(attestation, dict) else None
    if not isinstance(key_id, str) or not key_id:
        errors.append("implementer principal signer key_id is missing")
        key_id = ""
    principal = {
        "identity": implementer,
        "key_id": key_id,
        "trust_level": enrollment.get("trust_level")
        if isinstance(enrollment, dict)
        else "unknown",
        "challenge": receipt.get("challenge")
        if isinstance(receipt.get("challenge"), str)
        else "",
    }
    return errors, principal


def process_is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def cell_components(
    contract: dict[str, Any], cell: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return only component mappings asserted by this concrete state/cell."""
    nodes = cell.get("assertions", {}).get("semantic_nodes", [])
    semantic_ids: list[str] = []
    for node in nodes if isinstance(nodes, list) else []:
        if not isinstance(node, dict):
            continue
        value = node.get("component_id", node.get("id"))
        if isinstance(value, str) and value not in semantic_ids:
            semantic_ids.append(value)
    mappings = [
        component
        for component in contract.get("components", [])
        if isinstance(component, dict)
        and component.get("target") == cell.get("target")
        and component.get("semantic_id") in semantic_ids
    ]
    if len(mappings) != len(semantic_ids):
        missing = sorted(
            set(semantic_ids) - {str(item.get("semantic_id")) for item in mappings}
        )
        raise FidelityError(
            f"cell semantic component mappings are incomplete: {', '.join(missing)}"
        )
    return sorted(mappings, key=lambda item: str(item["semantic_id"]))


def macos_pid_executable(pid: int) -> Path:
    """Ask the macOS kernel for the executable image backing a PID."""
    if sys.platform != "darwin":
        raise FidelityError(
            "macos-executable-within-build process policy is unsupported on this host"
        )
    try:
        import ctypes

        libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        buffer = ctypes.create_string_buffer(4096)
        count = libproc.proc_pidpath(pid, buffer, len(buffer))
    except (OSError, AttributeError) as exc:
        raise FidelityError(f"macOS proc_pidpath is unavailable: {exc}") from exc
    if count <= 0:
        raise FidelityError("macOS proc_pidpath could not resolve the observed PID")
    try:
        return assert_regular(
            Path(os.fsdecode(buffer.value)), label="macOS observed process executable"
        )
    except (UnicodeDecodeError, ValueError) as exc:
        raise FidelityError(f"macOS observed process path is invalid: {exc}") from exc


def verify_process_observation(
    process: Any,
    target: dict[str, Any],
    enrollment: dict[str, Any],
    *,
    require_live: bool,
) -> list[str]:
    """Bind process identity without conflating package/tree and host executable hashes."""
    errors: list[str] = []
    required = {"app_id", "pid", "launch_nonce", "executable_sha256"}
    if not isinstance(process, dict) or set(process) != required:
        return [
            "process observation must contain exactly app_id/pid/launch_nonce/executable_sha256"
        ]
    if process.get("app_id") != target.get("app_id"):
        errors.append("process app_id does not match the candidate product identity")
    if process.get("launch_nonce") != target.get("process_nonce"):
        errors.append("process launch_nonce does not match the core-injected challenge")
    if not isinstance(process.get("executable_sha256"), str) or not HASH_RE.fullmatch(
        process["executable_sha256"]
    ):
        errors.append("process executable_sha256 is not a lowercase sha256")
    pid = process.get("pid")
    if type(pid) is not int or pid <= 0:
        errors.append("process pid is invalid")
        return errors
    if require_live and not process_is_alive(pid):
        errors.append("process pid is not live during capture")
    policy = enrollment.get("process_policy")
    if policy == "macos-executable-within-build" and not errors:
        if str(target.get("target", "")).lower() not in {"macos", "darwin"}:
            errors.append(
                "macOS process provenance policy cannot authorize a non-macOS target"
            )
            return errors
        try:
            observed = macos_pid_executable(pid)
            build = (
                assert_regular(
                    Path(target["build"]["path"]), label="candidate product executable"
                )
                if target["build"]["kind"] == "file"
                else Path(target["build"]["path"]).resolve()
            )
            if target["build"]["kind"] == "file":
                expected_executable = (
                    build
                    if enrollment.get("product_executable_relative_path") == "."
                    else Path("/__invalid_product_executable__")
                )
            else:
                expected_executable = (
                    build
                    / PurePosixPath(enrollment["product_executable_relative_path"])
                ).resolve()
            if observed != expected_executable:
                errors.append(
                    f"kernel-observed macOS executable is not the exact enrolled product-relative executable: observed {observed}, expected {expected_executable}"
                )
            observed_hash = sha_file(observed)
            if observed_hash != process.get("executable_sha256"):
                errors.append(
                    f"kernel-observed macOS executable hash differs from adapter observation: observed {observed_hash}, reported {process.get('executable_sha256')}"
                )
        except (FidelityError, KeyError, TypeError) as exc:
            errors.append(str(exc))
    elif policy != "root-attested-runtime":
        errors.append("adapter process policy is unknown or untrusted")
    return errors


def cmd_capture(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run, contract, contract_sha, artifacts, design_run = load_contract_snapshot(
        repo, args.run
    )
    candidate, _candidate_path, candidate_sha = load_candidate(
        repo, args.run, contract, contract_sha
    )
    request_path = Path(args.bundle).expanduser().resolve()
    request = read_json(request_path, label="adapter invocation request")
    request_keys = {"schema_version", "cell_id"}
    errors: list[str] = []
    exact_keys(request, request_keys, set(), "adapter invocation request", errors)
    if request.get("schema_version") != "uios.adapter-invocation/v0.5":
        errors.append(
            "--bundle must be an adapter invocation request, not a caller-authored capture bundle"
        )
    cells = {contract_cell_id(cell): cell for cell in contract["cells"]}
    cell = cells.get(request.get("cell_id"))
    if cell is None:
        errors.append("adapter invocation cell_id is not in the contract")
    targets = {target["target"]: target for target in candidate["targets"]}
    target = targets.get(cell.get("target")) if cell else None
    if target is None:
        errors.append("contract cell target is not registered in the candidate")
    enrollment = executable = verifier = None
    if target is not None:
        try:
            enrollment, executable, verifier = adapter_enrollment(
                repo,
                target["adapter"],
                contract["release_policy"]["attestation_trust_root_sha256"],
            )
        except FidelityError as exc:
            errors.append(str(exc))
    if errors:
        raise FidelityError(
            "capture rejected before adapter execution:\n- " + "\n- ".join(errors)
        )
    assert (
        cell is not None
        and target is not None
        and enrollment is not None
        and isinstance(executable, Path)
        and isinstance(verifier, dict)
    )
    command = list(enrollment["argv"])
    timeout = enrollment["timeout_seconds"]
    environment = next(
        env for env in contract["environments"] if env["id"] == cell["environment_id"]
    )
    adapter_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", ""),
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "UIOS_FIDELITY_RUN_ID": args.run,
        "UIOS_FIDELITY_CELL_ID": contract_cell_id(cell),
        "UIOS_FIDELITY_TARGET": cell["target"],
        "UIOS_FIDELITY_SURFACE": cell["surface"],
        "UIOS_FIDELITY_STATE": cell["state"],
        "UIOS_FIDELITY_ENVIRONMENT_ID": cell["environment_id"],
        "UIOS_FIDELITY_ENVIRONMENT_JSON": canonical_bytes(environment)
        .decode("utf-8")
        .strip(),
        "UIOS_FIDELITY_BUILD_SHA256": target["build"]["sha256"],
        "UIOS_FIDELITY_BUILD_PATH": target["build"]["path"],
        "UIOS_FIDELITY_APP_ID": target["app_id"],
        "UIOS_FIDELITY_PROCESS_NONCE": target["process_nonce"],
    }
    try:
        completed = subprocess.run(
            command,
            cwd=repo,
            env=adapter_env,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FidelityError(f"enrolled adapter execution failed: {exc}") from exc
    if completed.returncode != 0:
        raise FidelityError(
            f"enrolled adapter exited {completed.returncode}; stderr_sha256={sha_bytes(completed.stderr)}"
        )
    if len(completed.stdout) > 16 * 1024 * 1024:
        raise FidelityError("enrolled adapter stdout exceeds the 16 MiB capture limit")
    try:
        bundle = json.loads(completed.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FidelityError(
            f"enrolled adapter stdout is not one JSON capture bundle: {exc}"
        ) from exc
    if not isinstance(bundle, dict):
        raise FidelityError("enrolled adapter stdout capture bundle must be an object")
    bundle_keys = {
        "schema_version",
        "run_id",
        "cell_id",
        "target",
        "surface",
        "state",
        "environment_id",
        "build_sha256",
        "process",
        "adapter",
        "environment_observed",
        "locator_hits",
        "symbol_receipts",
        "screenshot_path",
        "screenshot_sha256",
        "lanes",
        "attestation",
    }
    errors = []
    exact_keys(bundle, bundle_keys, set(), "adapter capture bundle", errors)
    if bundle.get("schema_version") != "uios.adapter-capture/v0.5":
        errors.append("adapter capture schema_version is invalid")
    for field, expected in {
        "run_id": args.run,
        "cell_id": contract_cell_id(cell),
        "target": cell["target"],
        "surface": cell["surface"],
        "state": cell["state"],
        "environment_id": cell["environment_id"],
        "build_sha256": target["build"]["sha256"],
    }.items():
        if bundle.get(field) != expected:
            errors.append(
                f"adapter capture {field} does not match the core-injected candidate/contract binding"
            )
    adapter_value = bundle.get("adapter")
    if not isinstance(adapter_value, dict) or set(adapter_value) != {
        "id",
        "version",
        "capabilities",
    }:
        errors.append(
            "adapter capture adapter must contain exactly id/version/capabilities"
        )
        capabilities: list[str] = []
    else:
        if (
            adapter_value.get("id") != target["adapter"]
            or adapter_value.get("version") != enrollment["version"]
        ):
            errors.append(
                "adapter capture id/version does not match independent enrollment"
            )
        capabilities = unique_strings(
            adapter_value.get("capabilities"), "adapter capture capabilities", errors
        )
    process = bundle.get("process")
    errors.extend(
        verify_process_observation(process, target, enrollment, require_live=True)
    )
    if bundle.get("environment_observed") != environment:
        errors.append(
            "adapter-observed renderer/font/theme/locale/text/input/viewport/scale differs from the contract environment"
        )
    locator_hits = bundle.get("locator_hits")
    if not isinstance(locator_hits, dict) or any(
        not isinstance(key, str)
        or not isinstance(value, list)
        or any(not isinstance(item, str) for item in value)
        for key, value in locator_hits.items()
    ):
        errors.append(
            "adapter capture locator_hits must map runtime locators to semantic id arrays"
        )
    else:
        try:
            expected_components = cell_components(contract, cell)
        except FidelityError as exc:
            errors.append(str(exc))
            expected_components = []
        expected_locators = {item["runtime_locator"] for item in expected_components}
        if set(locator_hits) != expected_locators:
            errors.append(
                "adapter capture locator_hits must cover exactly the current cell component locators"
            )
        for component in expected_components:
            if locator_hits.get(component["runtime_locator"]) != [
                component["semantic_id"]
            ]:
                errors.append(
                    f"runtime locator must uniquely hit semantic id {component['semantic_id']}"
                )
    symbol_receipts = bundle.get("symbol_receipts")
    symbol_keys = {
        "component_id",
        "expected_code_symbol",
        "indexer",
        "artifact_sha256",
        "matches",
    }
    if not isinstance(symbol_receipts, list) or any(
        not isinstance(item, dict) or set(item) != symbol_keys
        for item in symbol_receipts
    ):
        errors.append(
            "adapter capture symbol_receipts must contain the canonical signed index receipts"
        )
        symbol_receipts = []
    else:
        observed_symbols = {item.get("component_id"): item for item in symbol_receipts}
        if len(observed_symbols) != len(symbol_receipts) or set(observed_symbols) != {
            item["semantic_id"] for item in expected_components
        }:
            errors.append(
                "adapter symbol receipts must cover exactly the current cell components"
            )
        for component in expected_components:
            receipt = observed_symbols.get(component["semantic_id"])
            if not isinstance(receipt, dict):
                continue
            if (
                receipt.get("expected_code_symbol") != component["expected_code_symbol"]
                or receipt.get("artifact_sha256") != target["build"]["sha256"]
            ):
                errors.append(f"symbol receipt is stale for {component['semantic_id']}")
            if (
                not isinstance(receipt.get("indexer"), str)
                or not receipt["indexer"].strip()
                or receipt.get("matches") != 1
            ):
                errors.append(
                    f"symbol receipt must uniquely prove compiled/indexed symbol for {component['semantic_id']}"
                )
    lanes = bundle.get("lanes")
    if not isinstance(lanes, dict):
        errors.append("adapter capture lanes must be an object")
        lanes = {}
    screenshot_value = bundle.get("screenshot_path")
    screenshot_path: Path | None = None
    if not isinstance(screenshot_value, str) or not screenshot_value:
        errors.append("adapter capture screenshot_path must be non-empty")
    else:
        screenshot_path = Path(screenshot_value).expanduser()
        if not screenshot_path.is_absolute():
            screenshot_path = (repo / screenshot_path).resolve()
        try:
            assert_regular(screenshot_path, label="adapter runtime screenshot")
        except FidelityError as exc:
            errors.append(str(exc))
    if screenshot_path is not None:
        screenshot_sha = bundle.get("screenshot_sha256")
        if (
            not isinstance(screenshot_sha, str)
            or not HASH_RE.fullmatch(screenshot_sha)
            or sha_file(screenshot_path) != screenshot_sha
        ):
            errors.append(
                "adapter-signed screenshot_sha256 does not match the captured runtime PNG bytes"
            )
    attestation_error = verify_adapter_attestation(bundle, verifier)
    if attestation_error:
        errors.append(attestation_error)
    if errors:
        raise FidelityError("adapter capture rejected:\n- " + "\n- ".join(errors))
    assert (
        screenshot_path is not None
        and isinstance(process, dict)
        and isinstance(adapter_value, dict)
        and isinstance(locator_hits, dict)
        and isinstance(symbol_receipts, list)
    )
    root = fidelity_root(repo)
    invocation_ref = cas_put(root, request_path.read_bytes(), "application/json")
    stdout_ref = cas_put(root, completed.stdout, "application/json")
    stderr_ref = cas_put(root, completed.stderr or b"\n", "text/plain")
    screenshot_ref = cas_put(root, screenshot_path.read_bytes(), "image/png")
    payload = {
        "schema_version": "uios.capture-record/v0.5",
        "run_id": args.run,
        "cell_id": contract_cell_id(cell),
        "target": cell["target"],
        "surface": cell["surface"],
        "state": cell["state"],
        "environment_id": cell["environment_id"],
        "roots": {
            "contract_sha256": contract_sha,
            "candidate_sha256": candidate_sha,
            "source_tree_sha256": candidate["source"]["tree_sha256"],
            "build_sha256": target["build"]["sha256"],
            "environment_sha256": sha_json(environment),
        },
        "process": process,
        "adapter": {
            "id": target["adapter"],
            "version": enrollment["version"],
            "capabilities": capabilities,
            "argv": command,
            "executable_sha256": enrollment["executable_sha256"],
            "exit_code": completed.returncode,
            "stdout_artifact": stdout_ref,
            "stderr_artifact": stderr_ref,
            "trust_level": enrollment["trust_level"],
            "process_policy": enrollment["process_policy"],
        },
        "captured_at": now_iso(),
        "invocation_ref": invocation_ref,
        "environment_observed": environment,
        "locator_hits": locator_hits,
        "symbol_receipts": symbol_receipts,
        "screenshot_ref": screenshot_ref,
        "lanes": lanes,
    }
    record = with_attestation(payload, "capture-record")
    record_ref = cas_put(root, canonical_bytes(record), "application/json")
    index = {"schema_version": "uios.capture-index/v0.5", "record_ref": record_ref}
    capture_path = run / "captures" / f"{contract_cell_id(cell)}.json"
    write_json(capture_path, index, anchor=repo)
    print(
        json.dumps(
            {
                "cell_id": contract_cell_id(cell),
                "capture_index": str(capture_path),
                "capture_sha256": record_ref["sha256"],
                "screenshot_sha256": screenshot_ref["sha256"],
                "adapter_executable_sha256": enrollment["executable_sha256"],
                "attested": True,
            },
            indent=2,
        )
    )
    return 0


def read_capture(repo: Path, run: Path, cell_id: str) -> tuple[dict[str, Any], str]:
    index_path = run / "captures" / f"{cell_id}.json"
    index = read_json(index_path, label=f"capture index {cell_id}", anchor=repo)
    if (
        set(index) != {"schema_version", "record_ref"}
        or index.get("schema_version") != "uios.capture-index/v0.5"
    ):
        raise FidelityError(f"capture index {cell_id} has unknown format or keys")
    raw = cas_read(
        fidelity_root(repo), index.get("record_ref"), f"capture record {cell_id}"
    )
    try:
        record = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FidelityError(
            f"capture record {cell_id} is not valid JSON: {exc}"
        ) from exc
    if not isinstance(record, dict):
        raise FidelityError(f"capture record {cell_id} must be an object")
    if canonical_bytes(record) != raw:
        raise FidelityError(f"capture record {cell_id} is not canonical CAS JSON")
    attestation_error = verify_attestation(record, "capture-record")
    if attestation_error:
        raise FidelityError(f"capture record {cell_id}: {attestation_error}")
    return record, index["record_ref"]["sha256"]


def current_candidate_integrity(repo: Path, candidate: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    try:
        current_source = source_state(repo)
        if current_source != candidate["source"]:
            errors.append(
                f"source tree/revision/dirty binding is stale: expected {candidate['source']}, observed {current_source}"
            )
    except FidelityError as exc:
        errors.append(str(exc))
    for target in candidate.get("targets", []):
        try:
            digest, size, kind = hash_tree(Path(target["build"]["path"]))
            observed = {"sha256": digest, "size_bytes": size, "kind": kind}
            expected = {key: target["build"][key] for key in observed}
            if observed != expected:
                errors.append(
                    f"candidate build is stale for target {target['target']}: expected {expected}, observed {observed}"
                )
        except (FidelityError, KeyError, TypeError) as exc:
            errors.append(
                f"candidate build cannot be rehashed for target {target.get('target')}: {exc}"
            )
    return errors


def compute_verification(repo: Path, run_id: str) -> tuple[dict[str, Any], str]:
    errors: list[str] = []
    try:
        run, contract, contract_sha, artifacts, design_run = load_contract_snapshot(
            repo, run_id
        )
        candidate, _candidate_path, candidate_sha = load_candidate(
            repo, run_id, contract, contract_sha
        )
    except FidelityError as exc:
        minimal = {
            "schema_version": "uios.fidelity-evidence/v0.5",
            "run_id": run_id,
            "contract_sha256": "0" * 64,
            "candidate_sha256": "0" * 64,
            "source": {"tree_sha256": "0" * 64, "revision": None, "dirty": True},
            "expected_cell_ids": [],
            "observed_cell_ids": [],
            "missing_cell_ids": [],
            "unexpected_cell_ids": [],
            "cells": [],
            "comparison_passed": False,
            "release_authoritative": False,
            "machine_parity_passed": False,
            "unapproved_deviations": [],
            "comparison_deviations_evaluated": False,
            "errors": [str(exc)],
        }
        run = run_path(repo, run_id)
        run.mkdir(parents=True, exist_ok=True)
        path = run / "evidence.json"
        write_json(path, minimal, anchor=repo)
        return minimal, sha_file(path)

    errors.extend(current_candidate_integrity(repo, candidate))
    expected_cells = {contract_cell_id(cell): cell for cell in contract["cells"]}
    expected_ids = sorted(expected_cells)
    capture_dir = run / "captures"
    observed_ids: list[str] = []
    if capture_dir.exists():
        if capture_dir.is_symlink() or not capture_dir.is_dir():
            errors.append("capture directory is missing, unsupported, or a symlink")
        else:
            for item in sorted(capture_dir.iterdir()):
                if (
                    item.is_symlink()
                    or not item.is_file()
                    or item.suffix != ".json"
                    or not ID_RE.fullmatch(item.stem)
                ):
                    errors.append(
                        f"unknown or unsupported capture index entry: {item.name}"
                    )
                    continue
                observed_ids.append(item.stem)
    missing = sorted(set(expected_ids) - set(observed_ids))
    unexpected = sorted(set(observed_ids) - set(expected_ids))
    if missing:
        errors.append(f"missing expected cells: {', '.join(missing)}")
    if unexpected:
        errors.append(f"unexpected observed cells: {', '.join(unexpected)}")
    targets = {target["target"]: target for target in candidate["targets"]}
    environments = {env["id"]: env for env in contract["environments"]}
    policies = {policy["id"]: policy for policy in contract["comparison_policies"]}
    cell_results: list[dict[str, Any]] = []
    root = fidelity_root(repo)
    for cell_id in expected_ids:
        cell = expected_cells[cell_id]
        result = {
            "id": cell_id,
            "target": cell["target"],
            "surface": cell["surface"],
            "state": cell["state"],
            "environment_id": cell["environment_id"],
            "capture_sha256": None,
            "lanes": {},
            "pass": False,
        }
        if cell_id not in observed_ids:
            for lane in cell["required_lanes"]:
                result["lanes"][lane] = lane_result(
                    False, "missing", {"reason": "cell capture is missing"}
                )
            cell_results.append(result)
            continue
        try:
            record, capture_sha = read_capture(repo, run, cell_id)
            result["capture_sha256"] = capture_sha
        except FidelityError as exc:
            errors.append(str(exc))
            for lane in cell["required_lanes"]:
                result["lanes"][lane] = lane_result(
                    False, "stale", {"reason": str(exc)}
                )
            cell_results.append(result)
            continue
        target = targets[cell["target"]]
        environment = environments[cell["environment_id"]]
        binding_errors: list[str] = []
        record_keys = {
            "schema_version",
            "run_id",
            "cell_id",
            "target",
            "surface",
            "state",
            "environment_id",
            "roots",
            "process",
            "adapter",
            "captured_at",
            "invocation_ref",
            "environment_observed",
            "locator_hits",
            "symbol_receipts",
            "screenshot_ref",
            "lanes",
            "attestation",
        }
        if set(record) != record_keys:
            binding_errors.append("capture record has missing or unknown fields")
        if (
            record.get("schema_version") != "uios.capture-record/v0.5"
            or record.get("run_id") != run_id
            or record.get("cell_id") != cell_id
        ):
            binding_errors.append("capture schema/run/cell binding is stale")
        if not is_timestamp(record.get("captured_at")):
            binding_errors.append("capture timestamp is unknown")
        for field in ("target", "surface", "state", "environment_id"):
            if record.get(field) != cell[field]:
                binding_errors.append(f"capture {field} binding is stale")
        roots = record.get("roots")
        expected_roots = {
            "contract_sha256": contract_sha,
            "candidate_sha256": candidate_sha,
            "source_tree_sha256": candidate["source"]["tree_sha256"],
            "build_sha256": target["build"]["sha256"],
            "environment_sha256": sha_json(environment),
        }
        if roots != expected_roots:
            binding_errors.append(
                "capture contract/candidate/source/build/environment roots are stale"
            )
        process = record.get("process")
        adapter = record.get("adapter")
        adapter_keys = {
            "id",
            "version",
            "capabilities",
            "argv",
            "executable_sha256",
            "exit_code",
            "stdout_artifact",
            "stderr_artifact",
            "trust_level",
            "process_policy",
        }
        if not isinstance(adapter, dict) or set(adapter) != adapter_keys:
            binding_errors.append("capture adapter execution record is unknown")
            capabilities: list[str] = []
            enrollment = executable = verifier = None
        else:
            capabilities_value = adapter.get("capabilities")
            if (
                not isinstance(capabilities_value, list)
                or any(not isinstance(item, str) for item in capabilities_value)
                or len(capabilities_value) != len(set(capabilities_value))
            ):
                binding_errors.append("capture adapter capabilities are unknown")
                capabilities = []
            else:
                capabilities = capabilities_value
            try:
                enrollment, executable, verifier = adapter_enrollment(
                    repo,
                    target["adapter"],
                    contract["release_policy"]["attestation_trust_root_sha256"],
                )
                if (
                    adapter.get("id") != target["adapter"]
                    or adapter.get("version") != enrollment["version"]
                ):
                    binding_errors.append("capture adapter id/version is stale")
                if adapter.get("executable_sha256") != enrollment["executable_sha256"]:
                    binding_errors.append("capture adapter executable root is stale")
                if (
                    adapter.get("trust_level") != enrollment["trust_level"]
                    or adapter.get("process_policy") != enrollment["process_policy"]
                ):
                    binding_errors.append(
                        "capture adapter trust/process policy is stale"
                    )
                argv = adapter.get("argv")
                if argv != enrollment["argv"]:
                    binding_errors.append(
                        "capture adapter argv differs from the fixed enrollment template"
                    )
                elif (
                    assert_regular(
                        Path(argv[0]).expanduser(), label="captured adapter executable"
                    )
                    != executable
                ):
                    binding_errors.append(
                        "capture adapter argv executable differs from enrollment"
                    )
                if adapter.get("exit_code") != 0:
                    binding_errors.append("capture adapter exit_code is not successful")
            except FidelityError as exc:
                binding_errors.append(str(exc))
                enrollment = executable = verifier = None
        if isinstance(enrollment, dict):
            binding_errors.extend(
                verify_process_observation(
                    process, target, enrollment, require_live=False
                )
            )
        else:
            binding_errors.append(
                "capture process cannot be verified without the enrolled adapter policy"
            )
        unknown_capabilities = sorted(set(capabilities) - KNOWN_LANES)
        if unknown_capabilities:
            binding_errors.append(
                f"capture has unknown adapter capabilities: {', '.join(unknown_capabilities)}"
            )
        lane_data = record.get("lanes")
        if not isinstance(lane_data, dict):
            binding_errors.append("capture lane observations are unknown")
            lane_data = {}
        unknown_observations = sorted(set(lane_data) - NON_VISUAL_LANES)
        if unknown_observations:
            binding_errors.append(
                f"capture has unknown lane observations: {', '.join(unknown_observations)}"
            )
        if record.get("environment_observed") != environment:
            binding_errors.append(
                "capture renderer/font/theme/locale/text/input/viewport/scale observation is stale"
            )
        locator_hits = record.get("locator_hits")
        try:
            components = cell_components(contract, cell)
        except FidelityError as exc:
            binding_errors.append(str(exc))
            components = []
        if not isinstance(locator_hits, dict) or set(locator_hits) != {
            item["runtime_locator"] for item in components
        }:
            binding_errors.append(
                "capture runtime locator set is unknown or incomplete"
            )
        else:
            for component in components:
                if locator_hits.get(component["runtime_locator"]) != [
                    component["semantic_id"]
                ]:
                    binding_errors.append(
                        f"runtime locator does not uniquely hit {component['semantic_id']}"
                    )
        symbol_receipts = record.get("symbol_receipts")
        symbol_keys = {
            "component_id",
            "expected_code_symbol",
            "indexer",
            "artifact_sha256",
            "matches",
        }
        if not isinstance(symbol_receipts, list) or any(
            not isinstance(item, dict) or set(item) != symbol_keys
            for item in symbol_receipts
        ):
            binding_errors.append("capture symbol receipts are unknown")
        else:
            by_component = {item.get("component_id"): item for item in symbol_receipts}
            if len(by_component) != len(symbol_receipts) or set(by_component) != {
                item["semantic_id"] for item in components
            }:
                binding_errors.append(
                    "capture symbol receipt set is stale for this cell"
                )
            for component in components:
                item = by_component.get(component["semantic_id"])
                if not isinstance(item, dict):
                    continue
                if (
                    item.get("expected_code_symbol")
                    != component["expected_code_symbol"]
                    or item.get("artifact_sha256") != target["build"]["sha256"]
                ):
                    binding_errors.append(
                        f"compiled/indexed symbol receipt root is stale for {component['semantic_id']}"
                    )
                if (
                    not isinstance(item.get("indexer"), str)
                    or not item["indexer"].strip()
                    or item.get("matches") != 1
                ):
                    binding_errors.append(
                        f"compiled/indexed symbol is not uniquely proven for {component['semantic_id']}"
                    )
        try:
            invocation_bytes = cas_read(
                root, record.get("invocation_ref"), f"adapter invocation {cell_id}"
            )
            invocation = json.loads(invocation_bytes.decode("utf-8"))
            if (
                not isinstance(invocation, dict)
                or set(invocation) != {"schema_version", "cell_id"}
                or invocation.get("schema_version") != "uios.adapter-invocation/v0.5"
                or invocation.get("cell_id") != cell_id
            ):
                raise FidelityError(
                    "adapter invocation CAS object disagrees with capture record"
                )
        except (FidelityError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            binding_errors.append(str(exc))
        try:
            if not isinstance(adapter, dict):
                raise FidelityError("adapter execution record is missing")
            source_bundle_bytes = cas_read(
                root,
                adapter.get("stdout_artifact"),
                f"adapter stdout capture bundle {cell_id}",
            )
            if (
                adapter.get("stdout_artifact", {}).get("media_type")
                != "application/json"
            ):
                raise FidelityError("adapter stdout capture media type is unsupported")
            source_bundle = json.loads(source_bundle_bytes.decode("utf-8"))
            if not isinstance(source_bundle, dict):
                raise FidelityError(
                    "adapter stdout capture bundle is not a JSON object"
                )
            if verifier is None:
                raise FidelityError("adapter attestation verifier is unavailable")
            attestation_error = verify_adapter_attestation(source_bundle, verifier)
            if attestation_error:
                raise FidelityError(attestation_error)
            projection = {
                "run_id": record.get("run_id"),
                "cell_id": record.get("cell_id"),
                "target": record.get("target"),
                "surface": record.get("surface"),
                "state": record.get("state"),
                "environment_id": record.get("environment_id"),
                "build_sha256": expected_roots["build_sha256"],
                "process": record.get("process"),
                "adapter": {
                    "id": adapter.get("id"),
                    "version": adapter.get("version"),
                    "capabilities": adapter.get("capabilities"),
                },
                "environment_observed": record.get("environment_observed"),
                "locator_hits": record.get("locator_hits"),
                "symbol_receipts": record.get("symbol_receipts"),
                "screenshot_sha256": record.get("screenshot_ref", {}).get("sha256"),
                "lanes": record.get("lanes"),
            }
            source_projection = {key: source_bundle.get(key) for key in projection}
            if canonical_bytes(source_projection) != canonical_bytes(projection):
                raise FidelityError(
                    "adapter stdout bundle and attested capture record disagree"
                )
            cas_read(root, adapter.get("stderr_artifact"), f"adapter stderr {cell_id}")
        except (
            FidelityError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            AttributeError,
        ) as exc:
            binding_errors.append(str(exc))
        if binding_errors:
            errors.extend(f"{cell_id}: {message}" for message in binding_errors)
        for lane in cell["required_lanes"]:
            if lane not in KNOWN_LANES:
                result["lanes"][lane] = lane_result(
                    False, "unknown", {"reason": "contract lane is unknown"}
                )
                continue
            if lane not in capabilities:
                result["lanes"][lane] = lane_result(
                    False,
                    "unsupported",
                    {"reason": "adapter did not attest this capability"},
                )
                continue
            if binding_errors:
                result["lanes"][lane] = lane_result(
                    False, "stale", {"reason": "; ".join(binding_errors)}
                )
                continue
            if lane == "visual":
                try:
                    reference_artifact = artifacts[cell["reference_artifact_id"]]
                    if reference_artifact.get("media_type") != "image/png":
                        raise FidelityError("visual reference is not PNG")
                    reference_bytes = design_artifact_path(
                        design_run, reference_artifact, f"visual reference {cell_id}"
                    ).read_bytes()
                    screenshot_bytes = cas_read(
                        root,
                        record.get("screenshot_ref"),
                        f"runtime screenshot {cell_id}",
                    )
                    if (
                        record.get("screenshot_ref", {}).get("media_type")
                        != "image/png"
                    ):
                        raise FidelityError(
                            "runtime screenshot media type is unsupported"
                        )
                    passed, details = compare_png(
                        reference_bytes,
                        screenshot_bytes,
                        policies[cell["comparison_policy_id"]],
                        environment,
                    )
                    result["lanes"][lane] = lane_result(
                        passed, "pass" if passed else "fail", details
                    )
                except (FidelityError, KeyError, TypeError) as exc:
                    result["lanes"][lane] = lane_result(
                        False, "unsupported", {"reason": str(exc)}
                    )
            elif lane not in lane_data:
                result["lanes"][lane] = lane_result(
                    False, "missing", {"reason": "required lane observation is missing"}
                )
            else:
                expected = expected_lane(cell, lane)
                result["lanes"][lane] = exact_lane(
                    lane,
                    expected,
                    lane_data[lane],
                    policies[cell["comparison_policy_id"]],
                )
        result["pass"] = (
            not binding_errors
            and set(result["lanes"]) == set(cell["required_lanes"])
            and all(item["pass"] for item in result["lanes"].values())
        )
        cell_results.append(result)
    stage = design_capability_stage(repo, design_run)
    if stage is not None:
        errors.extend(apply_capability_blocks(cell_results, stage["runtime_obligations"]))
    comparison_passed = (
        not errors
        and not missing
        and not unexpected
        and len(cell_results) == len(expected_ids)
        and all(item["pass"] for item in cell_results)
    )
    # These are measured departures in comparator inputs, not invented waivers.
    # An empty list with incomplete observations must never mean "no drift".
    unapproved_deviations = [
        f"{cell['id']}:{lane}"
        for cell in cell_results
        for lane, result in cell["lanes"].items()
        if result["status"] == "fail"
    ]
    comparison_deviations_evaluated = bool(
        not errors
        and not missing
        and not unexpected
        and len(cell_results) == len(expected_ids)
        and all(
            result["status"] in {"pass", "fail"}
            for cell in cell_results
            for result in cell["lanes"].values()
        )
    )
    release_authoritative = False
    errors.append(
        "release-authoritative OS capture broker receipt is unavailable; adapter-selected screenshots are provisional"
    )
    machine_passed = comparison_passed and release_authoritative
    evidence = {
        "schema_version": "uios.fidelity-evidence/v0.5",
        "run_id": run_id,
        "contract_sha256": contract_sha,
        "candidate_sha256": candidate_sha,
        "source": candidate["source"],
        "expected_cell_ids": expected_ids,
        "observed_cell_ids": sorted(observed_ids),
        "missing_cell_ids": missing,
        "unexpected_cell_ids": unexpected,
        "cells": cell_results,
        "comparison_passed": comparison_passed,
        "release_authoritative": release_authoritative,
        "machine_parity_passed": machine_passed,
        "unapproved_deviations": unapproved_deviations,
        "comparison_deviations_evaluated": comparison_deviations_evaluated,
        "errors": sorted(set(errors)),
    }
    evidence_path = run / "evidence.json"
    write_json(evidence_path, evidence, anchor=repo)
    return evidence, sha_file(evidence_path)


def verification_output(evidence: dict[str, Any], evidence_sha: str) -> dict[str, Any]:
    return {
        "valid": bool(evidence.get("machine_parity_passed")),
        **evidence,
        "evidence_sha256": evidence_sha,
        "failed_cells": [
            {
                "cell_id": cell["id"],
                "target": cell["target"],
                "surface": cell["surface"],
                "state": cell["state"],
                "lane": lane,
                "status": result["status"],
                "details": result["details"],
            }
            for cell in evidence.get("cells", [])
            for lane, result in cell.get("lanes", {}).items()
            if not result["pass"]
        ],
    }


def cmd_verify(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    evidence, evidence_sha = compute_verification(repo, args.run)
    result = verification_output(evidence, evidence_sha)
    if args.json:
        print(json.dumps(result, indent=2))
    elif result["valid"]:
        print(f"Implementation fidelity verified: {evidence_sha}")
    else:
        print("Implementation fidelity verification failed:")
        for error in evidence["errors"]:
            print(f"- {error}")
        for cell in evidence["cells"]:
            for lane, lane_value in cell["lanes"].items():
                if not lane_value["pass"]:
                    print(
                        f"- {cell['id']}:{lane}: {lane_value['status']} {lane_value['details']}"
                    )
    return 0 if result["valid"] else 1


def cmd_drift_report(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    evidence, evidence_sha = compute_verification(repo, args.run)
    spec = importlib.util.spec_from_file_location(
        "uios_fidelity_report", PLUGIN_ROOT / "scripts/fidelity_report.py"
    )
    if spec is None or spec.loader is None:
        raise FidelityError("fidelity diagnostic renderer is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.render_report(
        types.SimpleNamespace(**globals()), repo, args.run, evidence, evidence_sha
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"UIOS design/runtime diagnostics (NOT delivery): {result['report_path']}"
        )
        for item in result["failed_cells"]:
            print(
                f"- {item['cell_id']}:{item['lane']}: {item['status']} {item['details']}"
            )
        for error in result["errors"]:
            print(f"- {error}")
    return 0 if result["valid"] else 1


def receipt_roots(evidence: dict[str, Any], evidence_sha: str) -> dict[str, str]:
    return {
        "contract_sha256": evidence["contract_sha256"],
        "candidate_sha256": evidence["candidate_sha256"],
        "evidence_sha256": evidence_sha,
    }


def identity_subject(identity: str) -> str:
    return identity.split(":", 1)[1] if ":" in identity else identity


def store_receipt(
    repo: Path, run: Path, receipt: dict[str, Any], directory: str
) -> tuple[Path, str]:
    data = canonical_bytes(receipt)
    digest = sha_bytes(data)
    path = run / directory / f"{digest}.json"
    write_bytes(path, data, anchor=repo)
    return path, digest


def cmd_review_receipt(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run, contract, contract_sha, _artifacts, _design_run = load_contract_snapshot(
        repo, args.run
    )
    candidate, _candidate_path, _candidate_sha = load_candidate(
        repo, args.run, contract, contract_sha
    )
    if not REVIEWER_RE.fullmatch(args.reviewer):
        raise FidelityError(
            "--reviewer must use independent-agent:<id> or human-designer:<id>"
        )
    if identity_subject(args.reviewer) == identity_subject(candidate["implementer"]):
        raise FidelityError(
            "implementer and independent reviewer must be different subjects"
        )
    receipt = read_json(
        Path(args.attestation).expanduser(),
        label="externally signed fidelity review receipt",
    )
    if (
        receipt.get("reviewer") != args.reviewer
        or receipt.get("verdict") != args.verdict
    ):
        raise FidelityError(
            "external review receipt does not match --reviewer/--verdict"
        )
    if args.finding is not None and receipt.get("findings") != args.finding:
        raise FidelityError(
            "external review receipt findings do not match --finding arguments"
        )
    review_errors = validate_review_receipt(repo, args.run, receipt, require_pass=False)
    if review_errors:
        raise FidelityError(
            "external fidelity review receipt is invalid:\n- "
            + "\n- ".join(review_errors)
        )
    path, digest = store_receipt(repo, run, receipt, "reviews")
    result = {"path": str(path), "sha256": digest, "verdict": args.verdict}
    print(
        json.dumps(result, indent=2)
        if args.json
        else f"Fidelity review receipt: {path} ({digest})"
    )
    return 0


def validate_review_receipt(
    repo: Path, run_id: str, receipt: dict[str, Any], require_pass: bool
) -> list[str]:
    errors: list[str] = []
    _run, contract, contract_sha, _artifacts, _design_run = load_contract_snapshot(
        repo, run_id
    )
    candidate, _candidate_path, _candidate_sha = load_candidate(
        repo, run_id, contract, contract_sha
    )
    evidence, evidence_sha = compute_verification(repo, run_id)
    required_keys = {
        "schema_version",
        "run_id",
        "reviewer",
        "implementer",
        "verdict",
        "issued_at",
        "roots",
        "expected_cell_ids",
        "observed_cell_ids",
        "findings",
        "attestation",
    }
    if set(receipt) != required_keys:
        errors.append("fidelity review receipt has missing or unknown keys")
    if (
        receipt.get("schema_version") != "uios.fidelity-review/v0.5"
        or receipt.get("run_id") != run_id
    ):
        errors.append("fidelity review receipt schema/run binding is invalid")
    if not is_timestamp(receipt.get("issued_at")):
        errors.append("fidelity review receipt issued_at is invalid")
    reviewer = receipt.get("reviewer")
    verifier: dict[str, Any] | None = None
    if not isinstance(reviewer, str) or not REVIEWER_RE.fullmatch(reviewer):
        errors.append("fidelity review receipt reviewer identity is invalid")
    else:
        if identity_subject(reviewer) == identity_subject(candidate["implementer"]):
            errors.append("implementer cannot review its own implementation")
        try:
            _enrollment, verifier = identity_enrollment(
                reviewer,
                "reviewers",
                contract["release_policy"]["attestation_trust_root_sha256"],
            )
        except FidelityError as exc:
            errors.append(str(exc))
    if verifier is not None:
        attestation_error = verify_identity_attestation(
            receipt, "fidelity-review", verifier
        )
        if attestation_error:
            errors.append(attestation_error)
    signer_key_id = (
        receipt.get("attestation", {}).get("key_id")
        if isinstance(receipt.get("attestation"), dict)
        else None
    )
    implementer_key_id = (
        candidate.get("implementer_principal", {}).get("key_id")
        if isinstance(candidate.get("implementer_principal"), dict)
        else None
    )
    if (
        not isinstance(signer_key_id, str)
        or not signer_key_id
        or signer_key_id == implementer_key_id
    ):
        errors.append(
            "reviewer signer key must be present and physically distinct from the implementer signer key"
        )
    if receipt.get("implementer") != candidate["implementer"]:
        errors.append("fidelity review receipt implementer binding is stale")
    if receipt.get("roots") != receipt_roots(evidence, evidence_sha):
        errors.append(
            "fidelity review receipt roots do not match current contract/candidate/evidence"
        )
    if (
        receipt.get("expected_cell_ids") != evidence["expected_cell_ids"]
        or receipt.get("observed_cell_ids") != evidence["observed_cell_ids"]
    ):
        errors.append("fidelity review receipt cell set is stale")
    findings = receipt.get("findings")
    if not isinstance(findings, list) or any(
        not isinstance(item, str) or not item.strip() for item in findings
    ):
        errors.append(
            "fidelity review receipt findings must be an array of non-empty strings"
        )
    if receipt.get("verdict") not in {"pass", "changes_required", "unverified"}:
        errors.append("fidelity review receipt verdict is unknown")
    if receipt.get("verdict") == "pass" and not evidence["machine_parity_passed"]:
        errors.append("passing review cannot override failed machine fidelity evidence")
    if require_pass and receipt.get("verdict") != "pass":
        errors.append("a passing fidelity review receipt is required")
    return errors


def resolve_receipt(
    repo: Path, run: Path, value: str, directory: str, label: str
) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        candidate = run / directory / path
        path = candidate if candidate.exists() else run / path
    resolved = assert_regular(path, label=label, anchor=run)
    expected_parent = (run / directory).resolve()
    try:
        resolved.relative_to(expected_parent)
    except ValueError as exc:
        raise FidelityError(f"{label} must be stored below {expected_parent}") from exc
    return resolved


def verify_review(
    repo: Path, run_id: str, receipt_value: str, require_pass: bool
) -> tuple[dict[str, Any], Path, str, list[str]]:
    run = run_path(repo, run_id)
    path = resolve_receipt(
        repo, run, receipt_value, "reviews", "fidelity review receipt"
    )
    receipt = read_json(path, label="fidelity review receipt", anchor=run)
    digest = sha_file(path)
    errors = validate_review_receipt(repo, run_id, receipt, require_pass)
    if not HASH_RE.fullmatch(path.stem) or path.stem != digest:
        errors.append("fidelity review receipt filename/root is stale")
    return receipt, path, digest, errors


def cmd_verify_review(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    receipt, path, digest, errors = verify_review(
        repo, args.run, args.receipt, args.require_pass
    )
    result = {
        "valid": not errors,
        "path": str(path),
        "sha256": digest,
        "verdict": receipt.get("verdict"),
        "errors": errors,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    elif errors:
        print("Fidelity review receipt verification failed:\n- " + "\n- ".join(errors))
    else:
        print(f"Fidelity review receipt verified: {digest}")
    return 1 if errors else 0


def human_required(contract: dict[str, Any]) -> bool:
    policy = contract.get("release_policy", {})
    return bool(policy.get("require_human_acceptance"))


def cmd_human_receipt(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    run, contract, _contract_sha, _artifacts, _design_run = load_contract_snapshot(
        repo, args.run
    )
    if not HUMAN_RE.fullmatch(args.reviewer):
        raise FidelityError("--reviewer must use human-user:<id>")
    if len(args.note.strip()) < 20:
        raise FidelityError(
            "human fidelity receipt note must contain at least 20 characters"
        )
    receipt = read_json(
        Path(args.attestation).expanduser(),
        label="externally signed human fidelity receipt",
    )
    if (
        receipt.get("reviewer") != args.reviewer
        or receipt.get("note") != args.note.strip()
    ):
        raise FidelityError("external human receipt does not match --reviewer/--note")
    human_errors = validate_human_receipt(repo, args.run, receipt, require_pass=False)
    if human_errors:
        raise FidelityError(
            "external human fidelity receipt is invalid:\n- "
            + "\n- ".join(human_errors)
        )
    path, digest = store_receipt(repo, run, receipt, "human-reviews")
    result = {
        "path": str(path),
        "sha256": digest,
        "verdict": "pass",
        "required": human_required(contract),
    }
    print(
        json.dumps(result, indent=2)
        if args.json
        else f"Human fidelity receipt: {path} ({digest})"
    )
    return 0


def validate_human_receipt(
    repo: Path, run_id: str, receipt: dict[str, Any], require_pass: bool
) -> list[str]:
    errors: list[str] = []
    _run, _contract, _contract_sha, _artifacts, _design_run = load_contract_snapshot(
        repo, run_id
    )
    evidence, evidence_sha = compute_verification(repo, run_id)
    required_keys = {
        "schema_version",
        "run_id",
        "reviewer",
        "verdict",
        "issued_at",
        "note",
        "user_presence",
        "roots",
        "expected_cell_ids",
        "observed_cell_ids",
        "attestation",
    }
    if set(receipt) != required_keys:
        errors.append("human fidelity receipt has missing or unknown keys")
    reviewer = receipt.get("reviewer")
    verifier: dict[str, Any] | None = None
    if (
        receipt.get("schema_version") != "uios.fidelity-human/v0.5"
        or receipt.get("run_id") != run_id
        or not isinstance(reviewer, str)
        or not HUMAN_RE.fullmatch(reviewer)
    ):
        errors.append("human fidelity receipt schema/run/reviewer binding is invalid")
    else:
        try:
            _enrollment, verifier = identity_enrollment(
                reviewer,
                "humans",
                _contract["release_policy"]["attestation_trust_root_sha256"],
            )
        except FidelityError as exc:
            errors.append(str(exc))
    if verifier is not None:
        attestation_error = verify_identity_attestation(
            receipt, "fidelity-human", verifier
        )
        if attestation_error:
            errors.append(attestation_error)
    try:
        _candidate, _candidate_path, _candidate_sha = load_candidate(
            repo, run_id, _contract, _contract_sha
        )
        implementer_key_id = _candidate["implementer_principal"]["key_id"]
    except (FidelityError, KeyError, TypeError) as exc:
        errors.append(str(exc))
        implementer_key_id = None
    signer_key_id = (
        receipt.get("attestation", {}).get("key_id")
        if isinstance(receipt.get("attestation"), dict)
        else None
    )
    if (
        not isinstance(signer_key_id, str)
        or not signer_key_id
        or signer_key_id == implementer_key_id
    ):
        errors.append(
            "human signer key must be present and physically distinct from the implementer signer key"
        )
    if not is_timestamp(receipt.get("issued_at")):
        errors.append("human fidelity receipt issued_at is invalid")
    if not isinstance(receipt.get("note"), str) or len(receipt["note"].strip()) < 20:
        errors.append("human fidelity receipt note is insufficient")
    presence = receipt.get("user_presence")
    if not isinstance(presence, dict) or set(presence) != {
        "method",
        "challenge",
        "verified",
    }:
        errors.append(
            "human fidelity receipt must contain an exact user_presence attestation"
        )
    elif (
        not isinstance(presence.get("method"), str)
        or not presence["method"].strip()
        or not isinstance(presence.get("challenge"), str)
        or not HASH_RE.fullmatch(presence["challenge"])
        or presence.get("verified") is not True
    ):
        errors.append(
            "human user_presence method/challenge/verified evidence is invalid"
        )
    if receipt.get("roots") != receipt_roots(evidence, evidence_sha):
        errors.append(
            "human fidelity receipt roots do not match current contract/candidate/evidence"
        )
    if (
        receipt.get("expected_cell_ids") != evidence["expected_cell_ids"]
        or receipt.get("observed_cell_ids") != evidence["observed_cell_ids"]
    ):
        errors.append("human fidelity receipt cell set is stale")
    if receipt.get("verdict") != "pass" or not evidence["machine_parity_passed"]:
        errors.append("human pass cannot override failed machine fidelity evidence")
    if require_pass and receipt.get("verdict") != "pass":
        errors.append("a passing human fidelity receipt is required")
    return errors


def verify_human(
    repo: Path, run_id: str, receipt_value: str, require_pass: bool
) -> tuple[dict[str, Any], Path, str, list[str]]:
    run = run_path(repo, run_id)
    path = resolve_receipt(
        repo, run, receipt_value, "human-reviews", "human fidelity receipt"
    )
    receipt = read_json(path, label="human fidelity receipt", anchor=run)
    digest = sha_file(path)
    errors = validate_human_receipt(repo, run_id, receipt, require_pass)
    if not HASH_RE.fullmatch(path.stem) or path.stem != digest:
        errors.append("human fidelity receipt filename/root is stale")
    return receipt, path, digest, errors


def cmd_verify_human(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    receipt, path, digest, errors = verify_human(
        repo, args.run, args.receipt, args.require_pass
    )
    result = {
        "valid": not errors,
        "path": str(path),
        "sha256": digest,
        "verdict": receipt.get("verdict"),
        "errors": errors,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    elif errors:
        print("Human fidelity receipt verification failed:\n- " + "\n- ".join(errors))
    else:
        print(f"Human fidelity receipt verified: {digest}")
    return 1 if errors else 0


def relative_to_fidelity(repo: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(fidelity_root(repo).resolve()).as_posix()
    except ValueError as exc:
        raise FidelityError(
            f"active fidelity path escapes fidelity root: {path}"
        ) from exc


def transactional_write(repo: Path, changes: list[tuple[Path, bytes]]) -> None:
    """Stage every file, then replace with rollback if any replacement fails."""
    staged: list[tuple[Path, Path]] = []
    originals: dict[Path, bytes | None] = {}
    replaced: list[Path] = []
    try:
        for path, data in changes:
            ensure_no_symlink_path(repo, path)
            path.parent.mkdir(parents=True, exist_ok=True)
            ensure_no_symlink_path(repo, path.parent)
            originals[path] = path.read_bytes() if path.exists() else None
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{path.name}.fidelity-stage.", dir=path.parent
            )
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            staged.append((path, Path(tmp_name)))
        for path, temporary in staged:
            os.replace(temporary, path)
            replaced.append(path)
        for directory in {path.parent for path, _data in changes}:
            descriptor = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    except Exception:
        for path in reversed(replaced):
            original = originals[path]
            if original is None:
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
            else:
                write_bytes(path, original, anchor=repo)
        raise
    finally:
        for _path, temporary in staged:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass


def validate_main_evidence_inputs(repo: Path, manifest: dict[str, Any]) -> None:
    inputs = manifest.get("inputs")
    if not isinstance(inputs, dict):
        raise FidelityError("main UIOS evidence inputs must be an object")
    expected_paths = {
        "contract_sha256": repo / ".ui-os" / "project.json",
        "flows_sha256": repo / ".ui-os" / "flows.json",
        "tokens_sha256": repo / ".ui-os" / "tokens.json",
    }
    errors: list[str] = []
    for name, path in expected_paths.items():
        try:
            observed = sha_file(
                assert_regular(path, label=f"main UIOS {name} input", anchor=repo)
            )
        except FidelityError as exc:
            errors.append(str(exc))
            continue
        if inputs.get(name) != observed:
            errors.append(
                f"main UIOS evidence {name} is stale: expected {observed}, got {inputs.get(name)!r}"
            )
    if errors:
        raise FidelityError(
            "cannot activate against stale main UIOS evidence:\n- "
            + "\n- ".join(errors)
        )


def validate_current_uios_project(repo: Path) -> None:
    """Reuse the canonical UIOS schema/hash validator before any activation write."""
    module_path = PLUGIN_ROOT / "scripts" / "ui_os.py"
    spec = importlib.util.spec_from_file_location(
        "uios_project_validator_for_fidelity", module_path
    )
    if spec is None or spec.loader is None:
        raise FidelityError("canonical UIOS project validator cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        errors, _summary = module.validate_project(repo)
    except Exception as exc:
        raise FidelityError(f"canonical UIOS project validation failed: {exc}") from exc
    if errors:
        raise FidelityError(
            "cannot activate an invalid UIOS project:\n- " + "\n- ".join(errors)
        )


def enforce_release_trust(
    repo: Path,
    run: Path,
    contract: dict[str, Any],
    candidate: dict[str, Any],
    evidence: dict[str, Any],
    review: dict[str, Any],
    human: dict[str, Any] | None,
) -> None:
    errors: list[str] = []
    _active, design_run, _package, _artifacts = load_active_design(repo)
    stage = design_capability_stage(repo, design_run)
    if stage is not None:
        errors.append("implementation-only capability stage cannot authorize release; resolve obligations in a newly reviewed design")
    if test_mode_enabled():
        errors.append(
            "test-mode attestations can verify fixtures but can never authorize activation"
        )
    principal = candidate.get("implementer_principal", {})
    if (
        not isinstance(principal, dict)
        or principal.get("trust_level") != "root_attested"
    ):
        errors.append("implementation principal is not root_attested")
    identities: list[tuple[str, str | None, str | None]] = [
        (
            str(candidate.get("implementer")),
            principal.get("key_id") if isinstance(principal, dict) else None,
            principal.get("trust_level") if isinstance(principal, dict) else None,
        )
    ]
    for receipt, role in ((review, "reviewers"), (human, "humans")):
        if receipt is None:
            continue
        identity = receipt.get("reviewer")
        key_id = (
            receipt.get("attestation", {}).get("key_id")
            if isinstance(receipt.get("attestation"), dict)
            else None
        )
        try:
            enrollment, _verifier = identity_enrollment(
                str(identity),
                role,
                contract["release_policy"]["attestation_trust_root_sha256"],
            )
            trust_level = enrollment.get("trust_level")
            if trust_level != "root_attested":
                errors.append(f"{role[:-1]} identity is not root_attested")
        except FidelityError as exc:
            errors.append(str(exc))
            trust_level = None
        identities.append(
            (
                str(identity),
                key_id if isinstance(key_id, str) else None,
                trust_level if isinstance(trust_level, str) else None,
            )
        )
    subjects = [identity_subject(identity) for identity, _key, _trust in identities]
    keys = [key for _identity, key, _trust in identities]
    if len(subjects) != len(set(subjects)):
        errors.append(
            "implementer, reviewer, and human must be distinct identity subjects"
        )
    if any(not key for key in keys) or len(keys) != len(set(keys)):
        errors.append(
            "implementer, reviewer, and human must use distinct non-empty signer key ids"
        )
    for cell_id in evidence.get("expected_cell_ids", []):
        try:
            record, _capture_sha = read_capture(repo, run, cell_id)
            adapter = record.get("adapter", {})
            if (
                not isinstance(adapter, dict)
                or adapter.get("trust_level") != "root_attested"
            ):
                errors.append(f"{cell_id}: capture adapter is not root_attested")
            errors.append(
                f"{cell_id}: adapter-selected screenshot paths are provisional; no independent OS capture broker receipt "
                f"is implemented for target {record.get('target')!r}"
            )
        except FidelityError as exc:
            errors.append(str(exc))
    if errors:
        raise FidelityError(
            "release trust boundary is not satisfied:\n- "
            + "\n- ".join(sorted(set(errors)))
        )


def cmd_activate(args: argparse.Namespace) -> int:
    repo = repo_path(args.repo)
    validate_current_uios_project(repo)
    run, contract, _contract_sha, _artifacts, _design_run = load_contract_snapshot(
        repo, args.run
    )
    evidence, evidence_sha = compute_verification(repo, args.run)
    if not evidence["machine_parity_passed"]:
        raise FidelityError("cannot activate fidelity: machine parity has not passed")
    review, review_path, review_sha, review_errors = verify_review(
        repo, args.run, args.review_receipt, True
    )
    if review_errors:
        raise FidelityError(
            "cannot activate with invalid review receipt:\n- "
            + "\n- ".join(review_errors)
        )
    human_path: Path | None = None
    human_sha: str | None = None
    human: dict[str, Any] | None = None
    if args.human_receipt:
        human, human_path, human_sha, human_errors = verify_human(
            repo, args.run, args.human_receipt, True
        )
        if human_errors:
            raise FidelityError(
                "cannot activate with invalid human receipt:\n- "
                + "\n- ".join(human_errors)
            )
    elif human_required(contract):
        raise FidelityError("release policy requires a passing human fidelity receipt")
    candidate, _candidate_file, _candidate_sha = load_candidate(
        repo, args.run, contract, evidence["contract_sha256"]
    )
    enforce_release_trust(repo, run, contract, candidate, evidence, review, human)
    contract_path = run / "contract.json"
    candidate_path = run / "candidate.json"
    evidence_path = run / "evidence.json"
    active = {
        "schema_version": "uios.fidelity-active/v0.5",
        "run_id": args.run,
        "contract_sha256": sha_file(contract_path),
        "candidate_sha256": sha_file(candidate_path),
        "evidence_sha256": evidence_sha,
        "review_sha256": review_sha,
        "human_receipt_sha256": human_sha,
        "paths": {
            "run": relative_to_fidelity(repo, run),
            "contract": relative_to_fidelity(repo, contract_path),
            "candidate": relative_to_fidelity(repo, candidate_path),
            "evidence": relative_to_fidelity(repo, evidence_path),
            "review_receipt": relative_to_fidelity(repo, review_path),
            **(
                {"human_receipt": relative_to_fidelity(repo, human_path)}
                if human_path
                else {}
            ),
        },
    }
    root = fidelity_root(repo)
    main_evidence_path = repo / ".ui-os" / "evidence" / "manifest.json"
    main_evidence = read_json(
        main_evidence_path, label="main UIOS evidence manifest", anchor=repo
    )
    validate_main_evidence_inputs(repo, main_evidence)
    main_evidence["schema_version"] = "uios.evidence/v0.3"
    inputs = main_evidence.setdefault("inputs", {})
    if not isinstance(inputs, dict):
        raise FidelityError("main UIOS evidence inputs must be an object")
    inputs.update(
        {
            "fidelity_contract_sha256": active["contract_sha256"],
            "implementation_candidate_sha256": active["candidate_sha256"],
            "fidelity_evidence_sha256": active["evidence_sha256"],
            "fidelity_review_sha256": active["review_sha256"],
        }
    )
    if human_sha:
        inputs["fidelity_human_sha256"] = human_sha
    else:
        inputs.pop("fidelity_human_sha256", None)
    verdicts = main_evidence.get("verdicts")
    if isinstance(verdicts, dict):
        verdicts.update(
            {
                "machine": "pending",
                "independent_ai": "pending",
                "human": "pending",
                "release": "blocked",
            }
        )
    else:
        main_evidence["verdicts"] = {
            "machine": "pending",
            "independent_ai": "pending",
            "human": "pending",
            "release": "blocked",
        }
    transactional_write(
        repo,
        [
            (main_evidence_path, pretty_bytes(main_evidence)),
            (root / "active.json", pretty_bytes(active)),
        ],
    )
    print(json.dumps({"active": str(root / "active.json"), **active}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser(
        "init", help="snapshot the active design package's fidelity contract"
    )
    init.add_argument("repo")
    init.add_argument("--run-id", required=True)
    init.set_defaults(func=cmd_init)

    plan_parser = sub.add_parser(
        "implementation-plan",
        help="derive or check immutable per-cell work orders from the approved design",
    )
    plan_parser.add_argument("repo")
    plan_parser.add_argument("--run", required=True)
    plan_parser.add_argument(
        "--check",
        action="store_true",
        help="check the existing plan without creating or updating it",
    )
    plan_parser.add_argument("--json", action="store_true")
    plan_parser.set_defaults(func=cmd_implementation_plan)

    verify_contract_parser = sub.add_parser(
        "verify-contract",
        help="validate the active design fidelity contract without creating a run",
    )
    verify_contract_parser.add_argument("repo")
    verify_contract_parser.add_argument("--json", action="store_true")
    verify_contract_parser.set_defaults(func=cmd_verify_contract)

    design_contract_parser = sub.add_parser(
        "verify-design-contract", help="verify frozen design authorization independently of runtime trust; never release"
    )
    design_contract_parser.add_argument("repo")
    design_contract_parser.add_argument("--json", action="store_true")
    design_contract_parser.set_defaults(func=cmd_verify_contract, design_only=True)

    register = sub.add_parser(
        "register-candidate", help="bind implementation source and target builds"
    )
    register.add_argument("repo")
    register.add_argument("--run", required=True)
    register.add_argument("--implementer", required=True)
    register.add_argument(
        "--implementer-attestation",
        required=True,
        help="path to a root-attested implementation principal receipt",
    )
    register.add_argument("--build", action="append", required=True)
    register.add_argument("--app-id", action="append", required=True)
    register.add_argument("--adapter", action="append", required=True)
    register.set_defaults(func=cmd_register_candidate)

    capture = sub.add_parser(
        "capture", help="invoke one independently enrolled adapter for a contract cell"
    )
    capture.add_argument("repo")
    capture.add_argument("--run", required=True)
    capture.add_argument(
        "--bundle",
        required=True,
        help="invocation JSON containing only schema_version and contract cell_id",
    )
    capture.set_defaults(func=cmd_capture)

    verify = sub.add_parser(
        "verify", help="recompute every fidelity lane and evidence root"
    )
    verify.add_argument("repo")
    verify.add_argument("--run", required=True)
    verify.add_argument("--json", action="store_true")
    verify.set_defaults(func=cmd_verify)

    drift = sub.add_parser(
        "drift-report",
        help="recompute evidence and export approved/captured/difference image pairs; never approve release",
    )
    drift.add_argument("repo")
    drift.add_argument("--run", required=True)
    drift.add_argument("--json", action="store_true")
    drift.set_defaults(func=cmd_drift_report)

    review = sub.add_parser(
        "review-receipt",
        help="import an externally signed independent fidelity review receipt",
    )
    review.add_argument("repo")
    review.add_argument("--run", required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument(
        "--verdict", required=True, choices=["pass", "changes_required", "unverified"]
    )
    review.add_argument("--finding", action="append")
    review.add_argument(
        "--attestation",
        required=True,
        help="path to the independently signed full receipt JSON",
    )
    review.add_argument("--json", action="store_true")
    review.set_defaults(func=cmd_review_receipt)

    verify_review_parser = sub.add_parser(
        "verify-review", help="verify a current independent receipt"
    )
    verify_review_parser.add_argument("repo")
    verify_review_parser.add_argument("--run", required=True)
    verify_review_parser.add_argument("--receipt", required=True)
    verify_review_parser.add_argument("--require-pass", action="store_true")
    verify_review_parser.add_argument("--json", action="store_true")
    verify_review_parser.set_defaults(func=cmd_verify_review)

    human = sub.add_parser(
        "human-receipt", help="import an externally signed human runtime-parity receipt"
    )
    human.add_argument("repo")
    human.add_argument("--run", required=True)
    human.add_argument("--reviewer", required=True)
    human.add_argument("--note", required=True)
    human.add_argument(
        "--attestation",
        required=True,
        help="path to the independently signed full receipt JSON",
    )
    human.add_argument("--json", action="store_true")
    human.set_defaults(func=cmd_human_receipt)

    verify_human_parser = sub.add_parser(
        "verify-human", help="verify a current human fidelity receipt"
    )
    verify_human_parser.add_argument("repo")
    verify_human_parser.add_argument("--run", required=True)
    verify_human_parser.add_argument("--receipt", required=True)
    verify_human_parser.add_argument("--require-pass", action="store_true")
    verify_human_parser.add_argument("--json", action="store_true")
    verify_human_parser.set_defaults(func=cmd_verify_human)

    activate = sub.add_parser(
        "activate", help="activate only an exact, independently reviewed implementation"
    )
    activate.add_argument("repo")
    activate.add_argument("--run", required=True)
    activate.add_argument("--review-receipt", required=True)
    activate.add_argument("--human-receipt")
    activate.set_defaults(func=cmd_activate)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except FidelityError as exc:
        if getattr(args, "json", False):
            print(json.dumps({"valid": False, "errors": [str(exc)]}, indent=2))
        else:
            print(f"fidelity error: {exc}", file=sys.stderr)
        return 2
    except (OSError, KeyError, TypeError, ValueError) as exc:
        if getattr(args, "json", False):
            print(
                json.dumps(
                    {"valid": False, "errors": [f"unexpected fidelity failure: {exc}"]},
                    indent=2,
                )
            )
        else:
            print(f"unexpected fidelity failure: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
