#!/usr/bin/env python3
"""Append, query, verify, and triage a local cross-project UIOS experience ledger."""

from __future__ import annotations

import argparse
import contextlib
import hmac
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SCHEMA = PLUGIN_ROOT / "schemas" / "experience-event.schema.json"
TEMPLATE = PLUGIN_ROOT / "assets" / "experience-event-template.json"
HEX64 = re.compile(r"^[a-f0-9]{64}$")
EVENT_ID = re.compile(r"^uxe_[a-f0-9]{20}$")
CATEGORIES = {
    "hierarchy", "density", "motion", "discoverability", "copy", "recovery",
    "onboarding", "iconography", "accessibility", "performance",
    "platform_fidelity", "visual_style", "process", "other",
}
KINDS = {"user_feedback", "verifier_finding", "runtime_observation", "occurrence", "outcome", "correction"}
SCOPES = {"project", "product_class", "target_profile", "personal_preference", "cross_product_candidate"}
GRADES = {"raw", "supported", "independently_validated", "repeated_candidate", "promoted_policy"}
MAX_ARTIFACT_BYTES = 50 * 1024 * 1024


class ExperienceError(Exception):
    pass


@contextlib.contextmanager
def store_lock(root: Path, timeout_seconds: float = 10.0):
    """Serialize ledger reads/writes so a query never sees a partial append."""
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    lock_path = root / ".write.lock"
    handle = lock_path.open("a+b")
    deadline = time.monotonic() + timeout_seconds
    try:
        if os.name == "nt":
            import msvcrt  # type: ignore

            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise ExperienceError(f"experience store lock timed out: {lock_path}")
                    time.sleep(0.05)
        else:
            import fcntl

            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise ExperienceError(f"experience store lock timed out: {lock_path}")
                    time.sleep(0.05)
        yield
    finally:
        if os.name == "nt":
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[name-defined]
            except OSError:
                pass
        else:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)  # type: ignore[name-defined]
            except OSError:
                pass
        handle.close()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ExperienceError(f"missing file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ExperienceError(f"invalid JSON in {path}: {exc}") from exc


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def data_root(args: argparse.Namespace) -> Path:
    if getattr(args, "store", None):
        return Path(args.store).expanduser().resolve()
    base = os.environ.get("UIOS_DATA_HOME")
    if base:
        return Path(base).expanduser().resolve() / "experience"
    codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
    return codex_home.resolve() / "ui-quality-os" / "experience"


def safe_relative(value: str) -> bool:
    path = PurePosixPath(value)
    return bool(value) and not path.is_absolute() and ".." not in path.parts


def event_files(root: Path) -> list[Path]:
    events = root / "events"
    if events.is_symlink():
        raise ExperienceError(f"events directory must not be a symlink: {events}")
    if not events.is_dir():
        return []
    result: list[Path] = []
    for year in sorted(events.iterdir()):
        if year.is_symlink():
            raise ExperienceError(f"event year directory must not be a symlink: {year}")
        if not year.is_dir():
            continue
        for month in sorted(year.iterdir()):
            if month.is_symlink():
                raise ExperienceError(f"event month directory must not be a symlink: {month}")
            if not month.is_dir():
                continue
            for path in sorted(month.iterdir()):
                if path.suffix != ".json":
                    continue
                ensure_under(root, path, label="experience event")
                if path.is_symlink() or not path.is_file():
                    raise ExperienceError(f"event file must be a regular file, not a symlink: {path}")
                result.append(path)
    return result


def recover_pending(root: Path) -> None:
    pending = journal_path(root)
    if not pending.exists():
        return
    record = read_json(pending)
    if not isinstance(record, dict) or set(record) != {"schema_version", "event_id", "event_path", "event_sha256"} or record.get("schema_version") != "uios.experience-pending/v0.3":
        raise ExperienceError(f"invalid pending append journal: {pending}")
    rel = record["event_path"]
    if not isinstance(rel, str) or not safe_relative(rel):
        raise ExperienceError(f"unsafe pending event path: {rel}")
    event_path = root / rel
    ensure_under(root, event_path, label="pending experience event")
    if event_path.exists():
        if sha256_file(event_path) != record.get("event_sha256"):
            raise ExperienceError("pending experience event hash mismatch")
        try:
            update_index(root, event_path, str(record["event_id"]))
        except ExperienceError as exc:
            if "already contains" not in str(exc):
                raise
    pending.unlink(missing_ok=True)


def atomic_write(path: Path, content: bytes, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        if path.exists() or path.is_symlink():
            raise ExperienceError(f"event already exists: {path}")
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        if exclusive:
            try:
                os.link(temporary, path)
            except FileExistsError as exc:
                raise ExperienceError(f"event already exists: {path}") from exc
            os.unlink(temporary)
        else:
            os.replace(temporary, path)
        try:
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            pass
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def ensure_under(root: Path, path: Path, *, label: str) -> None:
    root_resolved = root.resolve()
    try:
        path.resolve().relative_to(root_resolved)
    except ValueError as exc:
        raise ExperienceError(f"{label} escapes its root: {path}") from exc
    current = path.parent
    while current != root and current != current.parent:
        if current.is_symlink():
            raise ExperienceError(f"{label} parent must not be a symlink: {current}")
        current = current.parent


def event_digest(event: dict[str, Any]) -> str:
    """Hash semantic event content; storage id/time do not affect idempotency."""
    return sha256_bytes(canonical_bytes({key: value for key, value in event.items() if key not in {"id", "recorded_at"}}))


def object_rel(digest: str) -> str:
    return f"objects/{digest[:2]}/{digest}"


def index_path(root: Path) -> Path:
    return root / "integrity" / "event-index.json"


def integrity_key_path(root: Path) -> Path:
    return root / "integrity" / "local.key"


def journal_path(root: Path) -> Path:
    return root / "integrity" / "pending-event.json"


def local_integrity_key(root: Path, *, create: bool) -> bytes | None:
    path = integrity_key_path(root)
    if path.exists():
        if path.is_symlink() or not path.is_file():
            raise ExperienceError(f"invalid local integrity key: {path}")
        return path.read_bytes()
    if not create:
        return None
    key = os.urandom(32)
    ensure_under(root, path, label="local integrity key")
    atomic_write(path, key, exclusive=True)
    return key


def sign_index(value: dict[str, Any], key: bytes) -> str:
    unsigned = {item: content for item, content in value.items() if item != "hmac_sha256"}
    return hmac.new(key, canonical_bytes(unsigned), hashlib.sha256).hexdigest()


def index_payload(events: dict[str, str], key: bytes) -> dict[str, Any]:
    value: dict[str, Any] = {"schema_version": "uios.experience-index/v0.3", "events": dict(sorted(events.items()))}
    value["hmac_sha256"] = sign_index(value, key)
    return value


def load_index(root: Path) -> tuple[dict[str, Any], bool]:
    path = index_path(root)
    if not path.exists():
        if event_files(root):
            raise ExperienceError("experience integrity index is missing for a non-empty store")
        return {"schema_version": "uios.experience-index/v0.3", "events": {}}, False
    value = read_json(path)
    if not isinstance(value, dict) or set(value) != {"schema_version", "events", "hmac_sha256"} or value.get("schema_version") != "uios.experience-index/v0.3" or not isinstance(value.get("events"), dict):
        raise ExperienceError(f"invalid experience integrity index: {path}")
    key = local_integrity_key(root, create=False)
    if key is None:
        raise ExperienceError("local integrity key is missing for an indexed store")
    if not hmac.compare_digest(str(value.get("hmac_sha256")), sign_index(value, key)):
        raise ExperienceError("experience integrity index signature mismatch")
    return value, True


def update_index(root: Path, event_path: Path, event_id: str) -> None:
    if index_path(root).exists():
        value, _present = load_index(root)
    else:
        existing_events = [path for path in event_files(root) if path != event_path]
        if existing_events:
            raise ExperienceError("experience integrity index is missing for a non-empty store")
        value = {"schema_version": "uios.experience-index/v0.3", "events": {}}
    events = dict(value["events"])
    if event_id in events:
        raise ExperienceError(f"experience integrity index already contains {event_id}")
    events[event_id] = sha256_file(event_path)
    key = local_integrity_key(root, create=True)
    assert key is not None
    value = index_payload(events, key)
    path = index_path(root)
    ensure_under(root, path, label="experience integrity index")
    atomic_write(path, canonical_bytes(value))


def legacy_event_id_for(event: dict[str, Any]) -> str:
    preimage = {key: event[key] for key in sorted(event) if key not in {"id", "recorded_at"}}
    return "uxe_" + sha256_bytes(canonical_bytes({"recorded_at": event.get("recorded_at"), "event": preimage}))[:20]


def event_id_for(event: dict[str, Any]) -> str:
    return "uxe_" + event_digest(event)[:20]


def fallback_errors(event: Any) -> list[str]:
    if not isinstance(event, dict):
        return ["event must be an object"]
    errors: list[str] = []
    required = {"schema_version", "id", "recorded_at", "kind", "actor", "scope", "context", "observation", "assessment", "evidence", "links", "privacy"}
    missing = required - set(event)
    if missing:
        errors.append(f"missing fields: {', '.join(sorted(missing))}")
    if event.get("schema_version") != "uios.experience/v0.3":
        errors.append("invalid schema_version")
    try:
        recorded_at = datetime.fromisoformat(str(event.get("recorded_at", "")).replace("Z", "+00:00"))
        if recorded_at.tzinfo is None:
            errors.append("recorded_at must include a timezone")
    except ValueError:
        errors.append("invalid recorded_at date-time")
    allowed_root = {"schema_version", "id", "recorded_at", "kind", "actor", "scope", "context", "observation", "assessment", "evidence", "links", "privacy"}
    unknown = set(event) - allowed_root
    if unknown:
        errors.append(f"unknown fields: {', '.join(sorted(unknown))}")
    if not isinstance(event.get("id"), str) or not EVENT_ID.fullmatch(event["id"]):
        errors.append("invalid event id")
    if event.get("kind") not in KINDS or event.get("scope") not in SCOPES:
        errors.append("invalid kind or scope")
    actor = event.get("actor")
    if not isinstance(actor, dict) or set(actor) != {"type", "role"} or actor.get("type") not in {"user", "independent_verifier", "runtime", "curator"} or not isinstance(actor.get("role"), str) or not actor.get("role"):
        errors.append("invalid actor")
    context = event.get("context")
    context_arrays = {"targets", "frameworks", "form_factors", "input_modes", "flows", "states", "semantic_ids"}
    allowed_context = {"product_id", "product_class", "project_revision"} | context_arrays
    if not isinstance(context, dict) or set(context) != allowed_context:
        errors.append("invalid context")
    else:
        for key in context_arrays:
            value = context.get(key)
            if not isinstance(value, list) or any(not isinstance(item, str) for item in value) or len(value) != len(set(value)):
                errors.append(f"context.{key} must contain unique strings")
        for key in ("product_id", "product_class", "project_revision"):
            value = context.get(key)
            if value is not None and not isinstance(value, str):
                errors.append(f"context.{key} must be a string or null")
    observation = event.get("observation")
    if not isinstance(observation, dict) or set(observation) != {"raw_statement", "normalized", "category", "polarity"} or observation.get("category") not in CATEGORIES or observation.get("polarity") not in {"problem", "preference", "positive", "mixed"}:
        errors.append("invalid observation")
    elif not isinstance(observation.get("raw_statement"), str) or not isinstance(observation.get("normalized"), str) or not observation.get("raw_statement") or not observation.get("normalized"):
        errors.append("observation text must be non-empty")
    assessment = event.get("assessment")
    if not isinstance(assessment, dict) or set(assessment) != {"severity", "confidence", "status", "evidence_grade", "generalization"} or assessment.get("evidence_grade") not in GRADES:
        errors.append("invalid assessment")
    else:
        if assessment.get("severity") not in {"critical", "high", "medium", "low", "note"}:
            errors.append("invalid severity")
        if assessment.get("status") not in {"open", "fixed", "rejected", "superseded"}:
            errors.append("invalid status")
        if assessment.get("generalization") not in {"none", "personal_only", "context_limited", "candidate"}:
            errors.append("invalid generalization")
        confidence = assessment.get("confidence")
        if type(confidence) not in {int, float} or isinstance(confidence, bool) or not 0 <= confidence <= 1:
            errors.append("confidence must be between 0 and 1")
    for index, evidence in enumerate(event.get("evidence", [])):
        if not isinstance(evidence, dict):
            errors.append(f"evidence.{index} must be an object")
            continue
        if set(evidence) != {"kind", "sha256", "object_path", "source_ref", "reproduction"}:
            errors.append(f"evidence.{index} has invalid fields")
            continue
        if evidence.get("kind") not in {"screenshot", "semantic_tree", "interaction_trace", "motion_trace", "accessibility_report", "task_result", "verifier_report", "user_statement", "log", "other"}:
            errors.append(f"evidence.{index}.kind is invalid")
        digest, object_path = evidence.get("sha256"), evidence.get("object_path")
        if digest is not None and (not isinstance(digest, str) or not HEX64.fullmatch(digest)):
            errors.append(f"evidence.{index}.sha256 is invalid")
        if object_path is not None and (not isinstance(object_path, str) or not safe_relative(object_path)):
            errors.append(f"evidence.{index}.object_path is unsafe")
        if object_path is not None and digest is None:
            errors.append(f"evidence.{index} object requires sha256")
        if digest is not None and object_path is None:
            errors.append(f"evidence.{index} sha256 requires object_path")
        if digest is None and object_path is None and not evidence.get("reproduction"):
            errors.append(f"evidence.{index} must bind a stored object or reproduction")
        source_ref = evidence.get("source_ref")
        if source_ref is not None and not isinstance(source_ref, str):
            errors.append(f"evidence.{index}.source_ref must be a string or null")
        elif isinstance(source_ref, str) and source_ref and not safe_relative(source_ref):
            errors.append(f"evidence.{index}.source_ref must be a portable relative reference")
        reproduction = evidence.get("reproduction")
        if reproduction is not None and not isinstance(reproduction, str):
            errors.append(f"evidence.{index}.reproduction must be a string or null")
    links = event.get("links")
    if not isinstance(links, dict) or set(links) != {"caused_by", "resolves", "supersedes", "related"}:
        errors.append("invalid links")
    else:
        for key in ("caused_by", "resolves", "supersedes", "related"):
            value = links.get(key)
            if not isinstance(value, list) or any(not isinstance(item, str) or not EVENT_ID.fullmatch(item) for item in value) or len(value) != len(set(value)):
                errors.append(f"links.{key} is invalid")
    privacy = event.get("privacy")
    if not isinstance(privacy, dict) or set(privacy) != {"classification", "redacted", "contains_raw_artifact"} or privacy.get("classification") not in {"local", "sensitive_local"} or type(privacy.get("redacted")) is not bool or type(privacy.get("contains_raw_artifact")) is not bool:
        errors.append("invalid privacy")
    if event.get("kind") == "user_feedback" and assessment and assessment.get("evidence_grade") not in {"raw", "supported"}:
        errors.append("user feedback alone cannot claim independent validation or policy promotion")
    if event.get("kind") in {"verifier_finding", "runtime_observation", "occurrence", "outcome", "correction"} and assessment and assessment.get("evidence_grade") in {"independently_validated", "repeated_candidate"} and not event.get("evidence"):
        errors.append("independently validated findings require evidence")
    actor_type = actor.get("type") if isinstance(actor, dict) else None
    if event.get("kind") == "verifier_finding" and actor_type != "independent_verifier":
        errors.append("verifier_finding requires actor.type independent_verifier")
    if event.get("kind") == "runtime_observation" and actor_type != "runtime":
        errors.append("runtime_observation requires actor.type runtime")
    if event.get("kind") == "outcome" and assessment and assessment.get("evidence_grade") in {"independently_validated", "repeated_candidate"} and actor_type != "independent_verifier":
        errors.append("independently validated outcome requires actor.type independent_verifier")
    if assessment and assessment.get("evidence_grade") in {"independently_validated", "repeated_candidate"}:
        if not any(item.get("sha256") and item.get("object_path") for item in event.get("evidence", []) if isinstance(item, dict)):
            errors.append("independent/repeated claims require content-addressed evidence, not reproduction text alone")
    if event.get("kind") == "outcome" and not event.get("links", {}).get("resolves"):
        errors.append("outcome events must resolve at least one earlier observation")
    if event.get("kind") == "correction" and not event.get("links", {}).get("supersedes"):
        errors.append("correction events must supersede at least one earlier event")
    if event.get("kind") == "occurrence" and not event.get("links", {}).get("caused_by"):
        errors.append("occurrence events must link to an earlier observation via caused_by")
    if assessment and assessment.get("evidence_grade") == "promoted_policy":
        errors.append("experience capture cannot create promoted_policy; promotion belongs to reviewed refresh")
    return errors


def schema_errors(event: Any) -> list[str]:
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return fallback_errors(event)
    validator = jsonschema.Draft202012Validator(read_json(SCHEMA), format_checker=jsonschema.FormatChecker())
    errors = []
    for error in sorted(validator.iter_errors(event), key=lambda item: list(item.path)):
        location = ".".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{location}: {error.message}")
    errors.extend(fallback_errors(event))
    return sorted(set(errors))


def load_events(root: Path, *, verify_objects: bool = True) -> tuple[list[dict[str, Any]], list[str]]:
    events, errors = [], []
    try:
        integrity, index_present = load_index(root)
    except ExperienceError as exc:
        return [], [str(exc)]
    indexed = integrity["events"]
    ids: set[str] = set()
    for path in event_files(root):
        try:
            event = read_json(path)
        except ExperienceError as exc:
            errors.append(str(exc))
            continue
        current = schema_errors(event)
        errors.extend(f"{path}: {item}" for item in current)
        event_id = event.get("id") if isinstance(event, dict) else None
        if event_id in ids:
            errors.append(f"duplicate event id: {event_id}")
        elif isinstance(event_id, str):
            ids.add(event_id)
        if isinstance(event, dict):
            if event_id not in {event_id_for(event), legacy_event_id_for(event)}:
                errors.append(f"event id/content hash mismatch: {path}")
            expected_rel = f"events/{event.get('recorded_at', '')[:4]}/{event.get('recorded_at', '')[5:7]}/{event_id}.json"
            try:
                actual_rel = str(path.relative_to(root))
            except ValueError:
                actual_rel = ""
            if actual_rel != expected_rel:
                errors.append(f"event path mismatch: {path}")
            if index_present:
                if indexed.get(str(event_id)) != sha256_file(path):
                    errors.append(f"event differs from append-only integrity index: {path}")
            if verify_objects:
                for evidence in event.get("evidence", []):
                    rel = evidence.get("object_path")
                    if not rel:
                        continue
                    if rel != object_rel(str(evidence.get("sha256", ""))):
                        errors.append(f"object path is not canonical for its hash: {rel}")
                        continue
                    raw_target = root / rel
                    if raw_target.is_symlink():
                        errors.append(f"object must not be a symlink: {rel}")
                        continue
                    target = raw_target.resolve()
                    try:
                        target.relative_to(root.resolve())
                    except ValueError:
                        errors.append(f"object escapes store: {rel}")
                        continue
                    if not target.is_file() or sha256_file(target) != evidence.get("sha256"):
                        errors.append(f"object hash mismatch or missing: {rel}")
            events.append(event)
    missing_indexed = sorted(set(indexed) - ids)
    for event_id in missing_indexed:
        errors.append(f"integrity index references missing event: {event_id}")
    if index_present:
        unindexed = sorted(ids - set(indexed))
        for event_id in unindexed:
            errors.append(f"event missing from integrity index: {event_id}")
    known = {item.get("id") for item in events}
    by_id = {item.get("id"): item for item in events}
    for event in events:
        for relation, values in event.get("links", {}).items():
            for linked in values:
                if linked not in known:
                    errors.append(f"{event.get('id')} links unknown event {linked} via {relation}")
                    continue
                target = by_id[linked]
                if event.get("kind") == "outcome" and relation == "resolves" and target.get("kind") not in {"user_feedback", "verifier_finding", "runtime_observation", "occurrence"}:
                    errors.append(f"{event.get('id')} outcome resolves invalid target kind {target.get('kind')}")
                if event.get("kind") == "occurrence" and relation == "caused_by" and target.get("kind") not in {"user_feedback", "verifier_finding", "runtime_observation", "occurrence"}:
                    errors.append(f"{event.get('id')} occurrence caused_by invalid target kind {target.get('kind')}")
    return events, errors


def redact_text(value: str) -> str:
    value = re.sub(r"(?i)(api[_-]?key|token|password|secret)\s*[:=]\s*\S+", r"\1=[REDACTED]", value)
    value = re.sub(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]+", r"\1 [REDACTED]", value)
    value = re.sub(r"(?<![\w.-])/(?:Users|Volumes|home|app)/[^\s'\"`]+", "[LOCAL_PATH]", value)
    value = re.sub(r"(?i)(?<![\w])(?:[A-Z]:\\|\\\\)[^\s'\"`]+", "[LOCAL_PATH]", value)
    value = re.sub(r"\b(?:ghp|github_pat|sk|xox[baprs])-[-A-Za-z0-9_]{10,}\b", "[TOKEN_REDACTED]", value)
    value = re.sub(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", "[EMAIL_REDACTED]", value)
    value = re.sub(r"\b[A-Fa-f0-9]{32,}\b", "[LONG_HEX_REDACTED]", value)
    return value


def normalized_key(event: dict[str, Any]) -> str:
    observation = event["observation"]
    context = event["context"]
    payload = {
        "kind": event["kind"], "scope": event["scope"],
        "category": observation["category"],
        "normalized": re.sub(r"\s+", " ", observation["normalized"].strip().lower()),
        "product_id": context.get("product_id"), "targets": sorted(context.get("targets", [])),
        "flows": sorted(context.get("flows", [])), "states": sorted(context.get("states", [])),
    }
    if event["kind"] in {"verifier_finding", "runtime_observation", "occurrence", "outcome", "correction"}:
        payload["evidence"] = sorted(item.get("sha256") or item.get("reproduction") or "" for item in event.get("evidence", []))
        payload["links"] = event.get("links", {})
    return sha256_bytes(canonical_bytes(payload))


def project_receipt(repo: Path, event: dict[str, Any], event_path: Path, object_hashes: list[str]) -> None:
    if not (repo / ".ui-os").is_dir():
        raise ExperienceError(f"project receipt requires an initialized .ui-os directory: {repo}")
    recorded_objects = sorted(item["sha256"] for item in event["evidence"] if item.get("object_path"))
    receipt = {
        "schema_version": "uios.experience-receipt/v0.3",
        "event_id": event["id"],
        "event_sha256": sha256_file(event_path),
        "object_sha256s": recorded_objects,
        "recorded_at": event["recorded_at"],
    }
    path = repo / ".ui-os" / "feedback" / "receipts" / f"{event['id']}.json"
    ensure_under(repo, path, label="project receipt")
    atomic_write(path, canonical_bytes(receipt), exclusive=True)


def capture_locked(args: argparse.Namespace, root: Path) -> int:
    draft = read_json(Path(args.event).expanduser().resolve())
    if not isinstance(draft, dict):
        raise ExperienceError("event draft must be an object")
    event = dict(draft)
    event.pop("id", None)
    event.pop("recorded_at", None)
    event["schema_version"] = "uios.experience/v0.3"
    event["recorded_at"] = now_iso()
    if not isinstance(event.get("observation"), dict):
        raise ExperienceError("event.observation must be an object")
    if not isinstance(event.get("privacy"), dict):
        raise ExperienceError("event.privacy must be an object")
    if not isinstance(event.get("context"), dict):
        raise ExperienceError("event.context must be an object")
    if not isinstance(event.get("evidence", []), list):
        raise ExperienceError("event.evidence must be an array")
    event["observation"] = dict(event["observation"])
    for key in ("raw_statement", "normalized"):
        if isinstance(event["observation"].get(key), str):
            event["observation"][key] = redact_text(event["observation"][key])
    event["privacy"] = dict(event["privacy"])
    event["privacy"]["redacted"] = True
    event["context"] = dict(event["context"])
    for key in ("product_id", "product_class", "project_revision"):
        if isinstance(event["context"].get(key), str):
            event["context"][key] = redact_text(event["context"][key])
    for key in ("targets", "frameworks", "form_factors", "input_modes", "flows", "states", "semantic_ids"):
        if isinstance(event["context"].get(key), list):
            event["context"][key] = [redact_text(item) if isinstance(item, str) else item for item in event["context"][key]]
    existing, existing_errors = load_events(root)
    if existing_errors:
        raise ExperienceError("store integrity failed before capture:\n- " + "\n- ".join(existing_errors))
    evidence = list(event.get("evidence", []))
    for item in evidence:
        if not isinstance(item, dict):
            continue
        rel = item.get("object_path")
        digest = item.get("sha256")
        for field in ("source_ref", "reproduction"):
            if isinstance(item.get(field), str):
                item[field] = redact_text(item[field])
        if rel:
            if not digest or rel != object_rel(str(digest)):
                raise ExperienceError("predeclared evidence object path/hash is not canonical")
            raw_target = root / rel
            if raw_target.is_symlink() or not raw_target.is_file() or sha256_file(raw_target) != digest:
                raise ExperienceError(f"predeclared evidence object is missing or invalid: {rel}; use --artifact to ingest bytes")
    object_hashes: list[str] = []
    pending_objects: list[tuple[Path, Path, bytes, str]] = []
    for artifact_value in args.artifact or []:
        unresolved = Path(artifact_value).expanduser()
        if unresolved.is_symlink():
            raise ExperienceError(f"artifact symlinks are not accepted: {unresolved}")
        source = unresolved.resolve(strict=True)
        if not source.is_file():
            raise ExperienceError(f"artifact is missing or unsafe: {source}")
        if source.stat().st_size > MAX_ARTIFACT_BYTES:
            raise ExperienceError(f"artifact exceeds {MAX_ARTIFACT_BYTES} bytes: {source}")
        if args.repo and not args.allow_external_artifact:
            repo = Path(args.repo).expanduser().resolve()
            try:
                source.relative_to(repo)
            except ValueError as exc:
                raise ExperienceError("external artifacts require --allow-external-artifact") from exc
        content = source.read_bytes()
        digest = sha256_bytes(content)
        rel = object_rel(digest)
        destination = root / rel
        ensure_under(root, destination, label="experience object")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_symlink():
            raise ExperienceError(f"experience object must not be a symlink: {destination}")
        if destination.exists() and sha256_file(destination) != digest:
            raise ExperienceError(f"object collision: {destination}")
        pending_objects.append((source, destination, content, digest))
        source_ref = None
        if args.repo:
            repo = Path(args.repo).expanduser().resolve()
            try:
                source_ref = source.relative_to(repo).as_posix()
            except ValueError:
                source_ref = None
        evidence.append({"kind": "other", "sha256": digest, "object_path": rel, "source_ref": source_ref, "reproduction": None})
        object_hashes.append(digest)
    event["evidence"] = evidence
    semantic_digest = event_digest(event)
    duplicate_key = normalized_key(event)
    for prior in existing:
        if event_digest(prior) == semantic_digest:
            print(json.dumps({"status": "existing", "event_id": prior["id"], "event_path": str(next(path for path in event_files(root) if path.stem == prior["id"]))}, indent=2))
            return 0
        if normalized_key(prior) == duplicate_key:
            print(json.dumps({"status": "duplicate", "event_id": prior["id"], "event_path": str(next(path for path in event_files(root) if path.stem == prior["id"]))}, indent=2))
            return 3
    event["id"] = event_id_for(event)
    errors = schema_errors(event)
    if errors:
        raise ExperienceError("event validation failed:\n- " + "\n- ".join(errors))
    known_ids = {item["id"] for item in existing}
    by_id = {item["id"]: item for item in existing}
    for relation, linked_ids in event["links"].items():
        missing = sorted(set(linked_ids) - known_ids)
        if missing:
            raise ExperienceError(f"links.{relation} contains unknown event(s): {', '.join(missing)}")
        for linked_id in linked_ids:
            target_kind = by_id[linked_id]["kind"]
            if event["kind"] == "outcome" and relation == "resolves" and target_kind not in {"user_feedback", "verifier_finding", "runtime_observation", "occurrence"}:
                raise ExperienceError(f"outcome cannot resolve event kind {target_kind}")
            if event["kind"] == "occurrence" and relation == "caused_by" and target_kind not in {"user_feedback", "verifier_finding", "runtime_observation", "occurrence"}:
                raise ExperienceError(f"occurrence cannot be caused by event kind {target_kind}")
    for _source, destination, content, _digest in pending_objects:
        if not destination.exists():
            atomic_write(destination, content, exclusive=True)
    recorded = datetime.fromisoformat(event["recorded_at"].replace("Z", "+00:00"))
    event_path = root / "events" / f"{recorded:%Y}" / f"{recorded:%m}" / f"{event['id']}.json"
    ensure_under(root, event_path, label="experience event")
    pending = journal_path(root)
    ensure_under(root, pending, label="experience append journal")
    atomic_write(pending, canonical_bytes({
        "schema_version": "uios.experience-pending/v0.3",
        "event_id": event["id"],
        "event_path": str(event_path.relative_to(root)),
        "event_sha256": sha256_bytes(canonical_bytes(event)),
    }), exclusive=True)
    atomic_write(event_path, canonical_bytes(event), exclusive=True)
    if args.repo:
        try:
            project_receipt(Path(args.repo).expanduser().resolve(), event, event_path, object_hashes)
        except ExperienceError:
            try:
                event_path.unlink()
            finally:
                raise
    try:
        update_index(root, event_path, event["id"])
    except ExperienceError:
        event_path.unlink(missing_ok=True)
        pending.unlink(missing_ok=True)
        raise
    pending.unlink(missing_ok=True)
    print(json.dumps({"status": "recorded", "event_id": event["id"], "event_path": str(event_path), "event_sha256": sha256_file(event_path)}, indent=2))
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    root = data_root(args)
    with store_lock(root, args.lock_timeout):
        recover_pending(root)
        return capture_locked(args, root)


def query_match(event: dict[str, Any], args: argparse.Namespace) -> bool:
    context, observation, assessment = event["context"], event["observation"], event["assessment"]
    if args.product_id and context.get("product_id") != args.product_id:
        return False
    if args.product_class and context.get("product_class") != args.product_class:
        return False
    if args.target and args.target not in context.get("targets", []):
        return False
    if args.category and observation.get("category") != args.category:
        return False
    if args.status and assessment.get("status") != args.status:
        return False
    if args.scope and event.get("scope") != args.scope:
        return False
    return True


def compact_event(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": event["id"], "recorded_at": event["recorded_at"], "kind": event["kind"],
        "scope": event["scope"], "product_id": event["context"].get("product_id"),
        "product_class": event["context"].get("product_class"), "targets": event["context"].get("targets", []),
        "category": event["observation"]["category"], "normalized": event["observation"]["normalized"],
        "polarity": event["observation"]["polarity"], "status": event["assessment"]["status"],
        "evidence_grade": event["assessment"]["evidence_grade"], "generalization": event["assessment"]["generalization"],
        "resolves": event["links"]["resolves"],
    }


def cmd_query(args: argparse.Namespace) -> int:
    root = data_root(args)
    with store_lock(root, args.lock_timeout):
        recover_pending(root)
        events, errors = load_events(root)
        if errors:
            raise ExperienceError("store integrity failed:\n- " + "\n- ".join(errors))
        selected = [compact_event(event) for event in events if query_match(event, args)]
    selected.sort(key=lambda item: item["recorded_at"], reverse=True)
    selected = selected[:args.limit]
    if args.json:
        print(json.dumps({"heading": "Historical Local Experience — NOT current research", "count": len(selected), "events": selected}, ensure_ascii=False, indent=2))
    else:
        print("Historical Local Experience — NOT current research")
        if not selected:
            print("No matching local experience.")
        for item in selected:
            print(f"- {item['id']} [{item['evidence_grade']}/{item['status']}] {item['category']}: {item['normalized']}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    root = data_root(args)
    with store_lock(root, args.lock_timeout):
        recover_pending(root)
        events, errors = load_events(root)
        if args.repo:
            repo = Path(args.repo).expanduser().resolve()
            receipts = repo / ".ui-os" / "feedback" / "receipts"
            by_id = {event["id"]: event for event in events}
            for path in sorted(receipts.glob("*.json")) if receipts.is_dir() else []:
                try:
                    receipt = read_json(path)
                except ExperienceError as exc:
                    errors.append(str(exc))
                    continue
                event = by_id.get(receipt.get("event_id")) if isinstance(receipt, dict) else None
                if not event:
                    errors.append(f"receipt references missing event: {path}")
                    continue
                event_path = next((item for item in event_files(root) if item.stem == event["id"]), None)
                if event_path is None or receipt.get("event_sha256") != sha256_file(event_path):
                    errors.append(f"receipt event hash mismatch: {path}")
                actual_objects = sorted(item["sha256"] for item in event["evidence"] if item.get("object_path"))
                if receipt.get("object_sha256s") != actual_objects:
                    errors.append(f"receipt object hashes mismatch: {path}")
    if args.json:
        print(json.dumps({"store": str(root), "valid": not errors, "events": len(events), "errors": errors}, ensure_ascii=False, indent=2))
    elif errors:
        print(f"Experience store validation failed ({len(errors)} issue(s)):")
        for error in errors:
            print(f"- {error}")
    else:
        print(f"Experience store valid: {root} | events: {len(events)}")
    return 1 if errors else 0


def cluster_key(event: dict[str, Any]) -> str:
    observation, context = event["observation"], event["context"]
    normalized = re.sub(r"\s+", " ", observation["normalized"].strip().lower())
    tokens = re.findall(r"[a-z0-9\u4e00-\u9fff]+", normalized)
    fingerprint = " ".join(tokens[:24])
    target_scope = sorted(context.get("targets", [])) if event["scope"] == "target_profile" else []
    return sha256_bytes(canonical_bytes({"category": observation["category"], "fingerprint": fingerprint, "targets": target_scope}))[:16]


def build_triage(events: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    superseded_ids = {linked for event in events if event["kind"] == "correction" for linked in event["links"]["supersedes"]}
    for event in events:
        if event["assessment"]["status"] == "superseded" or event["id"] in superseded_ids:
            continue
        grouped[cluster_key(event)].append(event)
    clusters, queue = [], []
    for key, items in sorted(grouped.items()):
        observations = [item for item in items if item["kind"] in {"user_feedback", "verifier_finding", "runtime_observation", "occurrence"}]
        outcomes_list = [item for item in items if item["kind"] == "outcome"]
        products = sorted({item["context"].get("product_id") for item in observations if item["context"].get("product_id")})
        independent = sum(item["assessment"]["evidence_grade"] in {"independently_validated", "repeated_candidate"} for item in observations)
        outcomes = len(outcomes_list)
        personal_only = all(item["scope"] == "personal_preference" or item["assessment"]["generalization"] == "personal_only" for item in items)
        cross_product = len(products) >= 2 and independent >= 2 and outcomes >= 1
        repeated_local = len(products) == 1 and len(observations) >= 3 and independent >= 1 and outcomes >= 1
        eligible = not personal_only and (cross_product or repeated_local)
        candidate_kind = "preference_profile_candidate" if personal_only else "policy_review_candidate"
        record = {
            "cluster_id": f"uxc_{key}", "category": items[0]["observation"]["category"],
            "normalized": items[0]["observation"]["normalized"], "event_ids": [item["id"] for item in items],
            "products": products, "occurrences": len(observations), "independently_validated": independent,
            "outcomes": outcomes, "eligible_for_refresh_review": eligible,
            "candidate_kind": candidate_kind,
        }
        clusters.append(record)
        if eligible:
            queue.append({**record, "status": "awaiting_live_research_and_human_review", "automatic_promotion": False})
    return {
        "schema_version": "uios.experience-triage/v0.3", "generated_at": now_iso(),
        "event_count": len(events), "clusters": clusters, "refresh_queue": queue,
        "notice": "Qualification proposes review only. Live research and explicit human approval are required before policy promotion.",
    }


def cmd_triage(args: argparse.Namespace) -> int:
    root = data_root(args)
    with store_lock(root, args.lock_timeout):
        recover_pending(root)
        events, errors = load_events(root)
        if errors:
            raise ExperienceError("store integrity failed:\n- " + "\n- ".join(errors))
        result = build_triage(events)
        derived = root / "derived"
        triage_path = derived / "triage.json"
        ensure_under(root, triage_path, label="experience triage")
        atomic_write(triage_path, canonical_bytes(result))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Triage rebuilt: events {len(events)} | clusters {len(result['clusters'])} | refresh candidates {len(result['refresh_queue'])}")
        print("No policy was changed; every candidate awaits live research and human approval.")
    return 0


def cmd_init_draft(args: argparse.Namespace) -> int:
    destination = Path(args.output).expanduser().resolve()
    if destination.exists() and not args.force:
        raise ExperienceError(f"draft exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TEMPLATE, destination)
    print(destination)
    return 0


def cmd_record_feedback(args: argparse.Namespace) -> int:
    """Convenience wrapper for the common explicit-user-feedback path."""
    targets = sorted(set(args.target or []))
    frameworks = sorted(set(args.framework or []))
    event = {
        "kind": "user_feedback",
        "actor": {"type": "user", "role": args.actor_role},
        "scope": args.scope,
        "context": {
            "product_id": args.product_id,
            "product_class": args.product_class,
            "project_revision": args.project_revision,
            "targets": targets,
            "frameworks": frameworks,
            "form_factors": sorted(set(args.form_factor or [])),
            "input_modes": sorted(set(args.input_mode or [])),
            "flows": sorted(set(args.flow or [])),
            "states": sorted(set(args.state or [])),
            "semantic_ids": sorted(set(args.semantic_id or [])),
        },
        "observation": {
            "raw_statement": args.statement,
            "normalized": args.normalized,
            "category": args.category,
            "polarity": args.polarity,
        },
        "assessment": {
            "severity": args.severity,
            "confidence": 1.0,
            "status": "open",
            "evidence_grade": "supported" if args.artifact else "raw",
            "generalization": "personal_only" if args.scope == "personal_preference" else "context_limited",
        },
        "evidence": [],
        "links": {"caused_by": [], "resolves": [], "supersedes": [], "related": []},
        "privacy": {"classification": "local", "redacted": False, "contains_raw_artifact": bool(args.artifact)},
    }
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", encoding="utf-8", delete=False) as handle:
        json.dump(event, handle, ensure_ascii=False)
        event_file = handle.name
    try:
        forwarded = argparse.Namespace(**vars(args), event=event_file)
        return cmd_capture(forwarded)
    finally:
        Path(event_file).unlink(missing_ok=True)


def cmd_store_info(args: argparse.Namespace) -> int:
    root = data_root(args)
    print(json.dumps({
        "store": str(root),
        "exists": root.is_dir(),
        "local_only": True,
        "inside_plugin": False,
        "telemetry": False,
    }, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="uios-experience", description=__doc__)
    parser.add_argument("--store", help="override the local experience store root")
    parser.add_argument("--lock-timeout", type=float, default=10.0, help="seconds to wait for the local ledger lock")
    sub = parser.add_subparsers(dest="command", required=True)
    info = sub.add_parser("store-info", help="print the resolved private local ledger path without creating it")
    info.set_defaults(func=cmd_store_info)
    draft = sub.add_parser("init-draft", help="copy a valid experience event draft template")
    draft.add_argument("--output", required=True)
    draft.add_argument("--force", action="store_true")
    draft.set_defaults(func=cmd_init_draft)
    feedback = sub.add_parser("record-feedback", help="append explicit user feedback without hand-editing the event schema")
    feedback.add_argument("--statement", required=True, help="the user's exact statement")
    feedback.add_argument("--normalized", required=True, help="a conservative evidence-preserving summary")
    feedback.add_argument("--category", required=True, choices=sorted(CATEGORIES))
    feedback.add_argument("--polarity", choices=["problem", "preference", "positive", "mixed"], default="preference")
    feedback.add_argument("--severity", choices=["critical", "high", "medium", "low", "note"], default="note")
    feedback.add_argument("--scope", choices=["project", "product_class", "target_profile", "personal_preference"], default="personal_preference")
    feedback.add_argument("--actor-role", default="product-owner")
    feedback.add_argument("--product-id")
    feedback.add_argument("--product-class")
    feedback.add_argument("--project-revision")
    feedback.add_argument("--target", action="append")
    feedback.add_argument("--framework", action="append")
    feedback.add_argument("--form-factor", action="append")
    feedback.add_argument("--input-mode", action="append")
    feedback.add_argument("--flow", action="append")
    feedback.add_argument("--state", action="append")
    feedback.add_argument("--semantic-id", action="append")
    feedback.add_argument("--artifact", action="append")
    feedback.add_argument("--repo", help="optionally write a project-local receipt")
    feedback.add_argument("--allow-external-artifact", action="store_true")
    feedback.set_defaults(func=cmd_record_feedback)
    capture = sub.add_parser("capture", help="validate and atomically append one immutable event")
    capture.add_argument("--event", required=True)
    capture.add_argument("--artifact", action="append")
    capture.add_argument("--repo", help="optionally write a project-local receipt")
    capture.add_argument("--allow-external-artifact", action="store_true", help="allow artifact bytes from outside --repo; absolute paths are never persisted")
    capture.set_defaults(func=cmd_capture)
    query = sub.add_parser("query", help="recall historical local experience without freshness claims")
    query.add_argument("--product-id")
    query.add_argument("--product-class")
    query.add_argument("--target")
    query.add_argument("--category", choices=sorted(CATEGORIES))
    query.add_argument("--status", choices=["open", "fixed", "rejected", "superseded"])
    query.add_argument("--scope", choices=sorted(SCOPES))
    query.add_argument("--limit", type=int, default=20)
    query.add_argument("--json", action="store_true")
    query.set_defaults(func=cmd_query)
    verify = sub.add_parser("verify", help="validate every event, relation, and content-addressed object")
    verify.add_argument("--repo", help="also verify project-local receipt bindings")
    verify.add_argument("--json", action="store_true")
    verify.set_defaults(func=cmd_verify)
    triage = sub.add_parser("triage", help="rebuild derived clusters and the human review queue")
    triage.add_argument("--json", action="store_true")
    triage.set_defaults(func=cmd_triage)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if not math.isfinite(args.lock_timeout) or args.lock_timeout < 0:
            raise ExperienceError("--lock-timeout must be a finite non-negative number")
        return int(args.func(args))
    except (ExperienceError, TypeError, ValueError, FileNotFoundError, OSError) as exc:
        print(f"UIOS experience error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
