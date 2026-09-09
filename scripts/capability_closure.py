#!/usr/bin/env python3
"""Non-destructive staged-design successor and independently signed debt closure.

This never modifies an existing frozen design, changes its pin, or promotes a
runtime receipt. A successor still needs normal selection/review/freeze/capture.
"""

from __future__ import annotations
import argparse
import importlib.util
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(
        "uios_closure_" + name, ROOT / "scripts" / (name + ".py")
    )
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def contract(d, repo, run, package):
    items = [i for i in package["artifacts"] if i["kind"] == "fidelity_contract"]
    if len(items) != 1:
        raise ValueError("closure requires exactly one fidelity contract")
    item = items[0]
    path = run / item["path"]
    if path.is_symlink() or d.sha_file(path) != item["sha256"]:
        raise ValueError("fidelity contract artifact is stale")
    return json.loads(path.read_text()), item["sha256"]


def parent_docs(d, repo, revision, stack=()):
    errors, summary, docs = d.validate_run(
        repo, revision["parent_run_id"], require_frozen=True, _validation_stack=stack
    )
    if errors or not summary["frozen"]:
        raise ValueError(
            "closure parent is not a valid frozen design: " + "; ".join(errors)
        )
    run, _project, _taxonomy, context, _catalog, fit, package = docs
    stage = fit.get("capability_stage")
    if not stage or not stage.get("runtime_obligations"):
        raise ValueError("closure parent has no staged obligations")
    expected = {
        "parent_lock_sha256": d.sha_file(run / "direction-lock.json"),
        "parent_package_sha256": d.sha_json(package),
        "parent_stage_sha256": d.sha_json(stage),
    }
    if any(revision.get(k) != v for k, v in expected.items()):
        raise ValueError("frozen parent roots changed")
    return run, context, fit, package


def expected_receipt(d, repo, run, context, fit, package, stack=()):
    revision = package["capability_closure"]
    keys = {
        "schema_version",
        "parent_run_id",
        "initiator",
        "parent_lock_sha256",
        "parent_package_sha256",
        "parent_stage_sha256",
        "resolutions",
        "resolution_receipt_ref",
    }
    if (
        set(revision) != keys
        or revision["schema_version"] != "uios.capability-closure/v0.9"
    ):
        raise ValueError("invalid capability closure descriptor")
    parent, parent_context, old_fit, old_package = parent_docs(d, repo, revision, stack)
    old_stage = old_fit["capability_stage"]
    if context["targets"] != parent_context["targets"]:
        raise ValueError("capability closure cannot drop/reorder product targets")
    if (
        context.get("mode") != parent_context.get("mode")
        or context.get("mode") == "mechanical"
    ):
        raise ValueError("capability closure cannot reduce material design mode")
    if (
        fit.get("capability_stage") is not None
        or fit.get("schema_version") != "uios.style-fit/v0.4"
    ):
        raise ValueError("successor still contains implementation_only obligations")
    gates = {v["id"]: v["status"] for v in fit["hard_gates"]}
    if any(gates.get(o["gate"]) != "pass" for o in old_stage["runtime_obligations"]):
        raise ValueError(
            "previously unresolved gates must be actually resolved, not not_applicable"
        )
    new_contract, new_hash = contract(d, repo, run, package)
    old_contract, _ = contract(d, repo, parent, old_package)
    f = module("fidelity")
    old_cells = {f.contract_cell_id(c): c for c in old_contract["cells"]}
    new_cells = {f.contract_cell_id(c): c for c in new_contract["cells"]}
    if not set(old_cells) <= set(new_cells):
        raise ValueError(
            "capability closure cannot drop a parent target/surface/state/environment cell"
        )
    if new_contract["comparison_policies"] != old_contract["comparison_policies"]:
        raise ValueError(
            "capability closure cannot change frozen masks/tolerances/comparison policies"
        )
    for cell_id, old in old_cells.items():
        if set(new_cells[cell_id]["required_lanes"]) != set(old["required_lanes"]):
            raise ValueError("capability closure cannot weaken required lanes")
        if new_cells[cell_id].get("comparison_policy_id") != old.get(
            "comparison_policy_id"
        ):
            raise ValueError(
                "capability closure cannot switch a cell to another comparison policy"
            )
    obligations = {o["id"]: o for o in old_stage["runtime_obligations"]}
    resolutions = revision["resolutions"]
    if (
        not isinstance(resolutions, list)
        or len(resolutions) != len(obligations)
        or {r.get("obligation_id") for r in resolutions} != set(obligations)
    ):
        raise ValueError(
            "exactly one resolution is required for every original obligation"
        )
    artifacts = {a["id"]: a for a in package["artifacts"]}
    for r in resolutions:
        if set(r) != {
            "obligation_id",
            "target",
            "evidence_artifact_ids",
            "verification_note",
        }:
            raise ValueError("resolution has unknown/missing keys")
        o = obligations[r["obligation_id"]]
        if r["target"] != o["target"] or len(r["verification_note"].strip()) < 20:
            raise ValueError("resolution target/note is invalid")
        ids = r["evidence_artifact_ids"]
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("distinct actual target-scoped artifacts are required")
        for artifact_id in ids:
            a = artifacts.get(artifact_id)
            if (
                not a
                or r["target"] not in a["targets"]
                or a["kind"] == "fidelity_contract"
            ):
                raise ValueError(
                    "resolution proof must be an actual target-scoped non-contract artifact"
                )
            p = run / a["path"]
            f.design_artifact_path(run, a, "closure evidence")
            if p.stat().st_size == 0:
                raise ValueError("empty closure evidence")
    return {
        "schema_version": "uios.capability-resolution/v0.9",
        "parent_run_id": revision["parent_run_id"],
        "successor_run_id": run.name,
        "parent_stage_sha256": revision["parent_stage_sha256"],
        "successor_contract_sha256": new_hash,
        "successor_context_sha256": d.sha_json(context),
        "successor_style_fit_sha256": d.sha_json(fit),
        "resolutions": resolutions,
    }, new_contract


def validate(d, repo, run, context, fit, package, stack=()):
    """Called by the canonical design validator; never trusts saved pass flags."""
    try:
        expected, c = expected_receipt(d, repo, run, context, fit, package, stack)
        ref = package["capability_closure"]["resolution_receipt_ref"]
        if not ref:
            raise ValueError(
                "independently signed capability resolution receipt is missing"
            )
        f = module("fidelity")
        raw = f.cas_read(run, ref, "capability resolution receipt")
        receipt = json.loads(raw)
        if set(receipt) != set(expected) | {
            "reviewer",
            "issued_at",
            "findings",
            "attestation",
        } or any(receipt.get(k) != v for k, v in expected.items()):
            raise ValueError(
                "capability resolution receipt roots/obligation evidence are stale"
            )
        reviewer = receipt["reviewer"]
        subjects = [
            package["capability_closure"]["initiator"],
            fit.get("selection", {}).get("selected_by", ""),
        ]
        if not f.REVIEWER_RE.fullmatch(reviewer) or any(
            f.identity_subject(reviewer) == f.identity_subject(s) for s in subjects
        ):
            raise ValueError(
                "capability reviewer must be independent of the initiator and human selector"
            )
        if (
            not f.is_timestamp(receipt["issued_at"])
            or not receipt["findings"]
            or any(
                not isinstance(s, str) or len(s.strip()) < 20
                for s in receipt["findings"]
            )
        ):
            raise ValueError("actual independent findings and timestamp are required")
        _enrollment, verifier = f.identity_enrollment(
            reviewer, "reviewers", c["release_policy"]["attestation_trust_root_sha256"]
        )
        error = f.verify_identity_attestation(
            receipt, "capability-resolution", verifier
        )
        if error:
            raise ValueError(error)
        return []
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return ["capability closure: " + str(exc)]
    except Exception as exc:
        # Canonical modules use their own exception types; fail closed on both.
        return ["capability closure: " + str(exc)]


def begin(args):
    d = module("design_delivery")
    repo = d.repo_path(args.repo)
    errors, summary, docs = d.validate_run(repo, args.from_run, require_frozen=True)
    if errors or not summary["frozen"]:
        raise ValueError("parent must be a valid frozen design: " + "; ".join(errors))
    source, _project, taxonomy, context, catalog, fit, package = docs
    if not fit.get("capability_stage"):
        raise ValueError("parent is not an implementation_only stage")
    destination = d.run_path(repo, args.new_run)
    if destination.exists() or destination.is_symlink():
        raise ValueError("successor already exists; never overwrite it")
    before = d.tree_sha256(source, allow_authoring_links=True)
    if not module("fidelity").IMPLEMENTER_RE.fullmatch(args.initiator):
        raise ValueError("initiator must be implementation-agent:<id>")
    revision = {
        "schema_version": "uios.capability-closure/v0.9",
        "parent_run_id": args.from_run,
        "initiator": args.initiator,
        "parent_lock_sha256": d.sha_file(source / "direction-lock.json"),
        "parent_package_sha256": d.sha_json(package),
        "parent_stage_sha256": d.sha_json(fit["capability_stage"]),
        "resolutions": [],
        "resolution_receipt_ref": None,
    }
    try:
        shutil.copytree(source, destination, symlinks=True)
        (destination / "direction-lock.json").unlink()
        shutil.rmtree(destination / "receipts")
        (destination / "receipts").mkdir()
        for doc, name in (
            (context, "context.json"),
            (catalog, "catalog.json"),
            (fit, "style-fit.json"),
            (package, "package.json"),
        ):
            doc["run_id"] = args.new_run
        fit["selection"] = {
            "status": "pending",
            "selected_candidate_id": None,
            "selected_by": None,
            "selected_at": None,
            "approval_note": None,
        }
        package["status"] = "draft"
        package["schema_version"] = "uios.design-package/v0.9"
        package["capability_closure"] = revision
        d.write_json(destination / "context.json", context, anchor=repo)
        d.sync_bindings(repo, destination, taxonomy, context, catalog, fit, package)
        if d.tree_sha256(source, allow_authoring_links=True) != before:
            raise ValueError("parent changed while preparing successor")
    except Exception:
        if destination.exists():
            shutil.rmtree(destination)
        raise
    return {
        "new_run": str(destination),
        "parent_preserved": True,
        "parent_tree_sha256": before,
        "implementation_authorized": False,
        "release_eligible": False,
        "next": "Resolve every preserved obligation with actual target evidence, rebind authored run IDs and real public root in NEW artifacts, reselect, prepare independent closure review, then normal design review/freeze/new implementation candidate.",
    }


def prepare(args):
    d = module("design_delivery")
    repo = d.repo_path(args.repo)
    run, _project, taxonomy, context, catalog, fit, package = d.load_documents(
        repo, args.run
    )
    if (run / "direction-lock.json").exists():
        raise ValueError("frozen successor cannot be edited")
    package["capability_closure"]["resolutions"] = json.loads(
        Path(args.resolutions).read_text()
    )
    package["capability_closure"]["resolution_receipt_ref"] = None
    expected, _ = expected_receipt(d, repo, run, context, fit, package, (args.run,))
    if not module("fidelity").REVIEWER_RE.fullmatch(args.reviewer):
        raise ValueError("independent reviewer identity required")
    payload = {
        **expected,
        "reviewer": args.reviewer,
        "issued_at": d.now_iso(),
        "findings": args.finding,
    }
    request = {
        "schema_version": "uios.signing-request/v0.9",
        "purpose": "capability-resolution",
        "payload": payload,
        "payload_sha256": d.sha_json(payload),
    }
    out = Path(args.output).absolute()
    with out.open("xb") as handle:
        handle.write(module("fidelity").canonical_bytes(request))
    d.sync_bindings(repo, run, taxonomy, context, catalog, fit, package)
    return {"request": str(out), "signed": False, "release_eligible": False}


def attach(args):
    d = module("design_delivery")
    repo = d.repo_path(args.repo)
    run, _project, taxonomy, context, catalog, fit, package = d.load_documents(
        repo, args.run
    )
    if (run / "direction-lock.json").exists():
        raise ValueError("frozen successor cannot be edited")
    f = module("fidelity")
    receipt = f.read_json(Path(args.receipt), label="signed capability resolution")
    raw = f.canonical_bytes(receipt)
    digest = f.sha_bytes(raw)
    rel = f"objects/{digest[:2]}/{digest}"
    ref = {
        "path": rel,
        "sha256": digest,
        "size_bytes": len(raw),
        "media_type": "application/json",
    }
    # CAS import is immutable, not a verdict. A rejected receipt never enters the package.
    f.write_once(run / rel, raw, anchor=repo) if not (
        run / rel
    ).exists() else f.cas_read(run, ref, "existing closure receipt")
    package["capability_closure"]["resolution_receipt_ref"] = ref
    errors = validate(d, repo, run, context, fit, package, (args.run,))
    if errors:
        raise ValueError("; ".join(errors))
    d.sync_bindings(repo, run, taxonomy, context, catalog, fit, package)
    return {
        "receipt_ref": ref,
        "capability_resolution_verified": True,
        "design_review_still_required": True,
        "release_eligible": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser("begin")
    b.add_argument("repo")
    b.add_argument("--from-run", required=True)
    b.add_argument("--new-run", required=True)
    b.add_argument("--initiator", required=True)
    r = sub.add_parser("prepare-review")
    r.add_argument("repo")
    r.add_argument("--run", required=True)
    r.add_argument("--resolutions", required=True)
    r.add_argument("--reviewer", required=True)
    r.add_argument("--finding", action="append", required=True)
    r.add_argument("--output", required=True)
    a = sub.add_parser("attach-receipt")
    a.add_argument("repo")
    a.add_argument("--run", required=True)
    a.add_argument("--receipt", required=True)
    args = p.parse_args()
    try:
        print(
            json.dumps(
                {"begin": begin, "prepare-review": prepare, "attach-receipt": attach}[
                    args.command
                ](args),
                indent=2,
            )
        )
        return 0
    except Exception as exc:
        print(
            json.dumps({"valid": False, "error": str(exc), "release_eligible": False})
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
