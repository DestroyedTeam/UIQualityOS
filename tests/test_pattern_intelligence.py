from __future__ import annotations

import hashlib
import http.server
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "pattern_intelligence.py"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["python3", str(CLI), *args], capture_output=True, text=True)


class PatternIntelligenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "product"
        self.repo.mkdir()
        self.handoff_hashes: dict[Path, tuple[str, str]] = {}
        self.context = self.root / "task.json"
        self.context.write_text(json.dumps({
            "schema_version": "uios.research-task/v0.2",
            "task_id": "improve-task-feedback",
            "summary": "Improve task feedback without moving the primary action.",
            "product": {
                "id": "sample-product",
                "class": "desktop-utility",
                "primary_users": ["first-time-user"],
                "critical_job": "finish-safely"
            },
            "research_kinds": ["motion", "style", "interaction-pattern"],
            "targets": [{
                "id": "macos-swiftui-desktop",
                "platform": "macos",
                "framework": "swiftui",
                "form_factor": "desktop",
                "input_modes": ["pointer", "keyboard"]
            }],
            "states": ["ready", "loading", "success", "error"],
            "accessibility_requirements": ["reduced-motion", "text-scaling"],
            "constraints": {"brand": [], "existing_system": [], "forbidden": []},
            "freshness_claim": "current"
        }, indent=2) + "\n")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def init(self, *, mode: str = "micro", run_id: str = "run-one") -> Path:
        result = run("init", str(self.repo), "--task-context", str(self.context), "--mode", mode, "--run-id", run_id)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertGreaterEqual(len(lines), 3, result.stdout)
        path = Path(lines[0])
        context_sha256 = lines[1].removeprefix("context_sha256=")
        protected_snapshot_sha256 = lines[2].removeprefix("protected_snapshot_sha256=")
        self.assertEqual(len(context_sha256), 64, result.stdout)
        self.assertEqual(len(protected_snapshot_sha256), 64, result.stdout)
        self.handoff_hashes[path] = (context_sha256, protected_snapshot_sha256)
        return path

    def validate_grounded(
        self,
        path: Path,
        *,
        include_handoff: bool = True,
        context_sha256: str | None = None,
        protected_snapshot_sha256: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        args = ["validate", str(path), "--require-grounded"]
        if include_handoff:
            saved_context, saved_protected = self.handoff_hashes[path]
            args.extend([
                "--expected-context-sha256", context_sha256 or saved_context,
                "--expected-protected-snapshot-sha256", protected_snapshot_sha256 or saved_protected,
            ])
        return run(*args)

    def grounded(self, path: Path) -> dict:
        manifest = json.loads(path.read_text())
        stamp = manifest["started_at"]
        target = "macos-swiftui-desktop"
        objects = path.parent / "objects"
        objects.mkdir()
        source_specs = [
            ("apple", "q-platform", "apple", "primary-authority", "platform-convention"),
            ("w3c", "q-a11y", "w3c", "accessibility-authority", "normative"),
            ("mobbin", "q-flow", "mobbin", "shipped-product", "inspiration"),
            ("github", "q-craft", "primer.style", "implementation", "recommendation"),
        ]
        sources = []
        for source_id, query_id, publisher, tier, classification in source_specs:
            artifact = objects / f"{source_id}.txt"
            artifact.write_text(f"Captured opened source evidence for {source_id}.\n")
            sources.append(self.source(
                source_id, query_id, publisher, tier, classification, target, stamp,
                f"objects/{source_id}.txt", hashlib.sha256(artifact.read_bytes()).hexdigest(), artifact.stat().st_size,
            ))
        brief = path.parent / "pattern-intelligence-brief.md"
        brief.write_text(
            "# Pattern Intelligence Brief\n\n"
            "Use stable local feedback for asynchronous actions, preserve geometry and focus, "
            "and replace nonessential motion under Reduce Motion. Reject looping celebration.\n"
        )
        manifest.update({
            "completed_at": stamp,
            "network_mode": "live",
            "queries": [
                {"id": "q-platform", "text": "official macOS motion guidance", "research_kind": "motion", "target_ids": [target], "executed_at": stamp},
                {"id": "q-a11y", "text": "official reduced motion guidance", "research_kind": "motion", "target_ids": [target], "executed_at": stamp},
                {"id": "q-flow", "text": "shipped desktop task feedback flows", "research_kind": "interaction-pattern", "target_ids": [target], "executed_at": stamp}
                ,{"id": "q-craft", "text": "implemented desktop task feedback patterns", "research_kind": "interaction-pattern", "target_ids": [target], "executed_at": stamp}
            ],
            "sources": sources,
            "candidates": [self.candidate("stable-feedback", ["apple", "w3c", "mobbin", "github"], target)],
            "rejections": [{"id": "reject-confetti", "idea": "Looping celebration", "reason": "Distracts from an operational task and fails motion restraint.", "source_ids": ["apple", "w3c"]}],
            "limitations": [],
            "brief": {"path": brief.name, "sha256": hashlib.sha256(brief.read_bytes()).hexdigest(), "bytes": brief.stat().st_size},
            "verdict": "grounded_proposal"
        })
        path.write_text(json.dumps(manifest, indent=2) + "\n")
        return manifest

    @staticmethod
    def source(
        source_id: str, query_id: str, publisher: str, tier: str, classification: str,
        target: str, stamp: str, artifact_path: str, artifact_sha256: str, artifact_bytes: int,
    ) -> dict:
        hosts = {"apple": "developer.apple.com", "w3c": "www.w3.org", "mobbin": "mobbin.com", "github": "primer.style"}
        canonical_url = f"https://{hosts[source_id]}/{source_id}"
        return {
            "id": source_id,
            "query_id": query_id,
            "title": f"Source {source_id}",
            "canonical_url": canonical_url,
            "publisher_id": publisher,
            "tier": tier,
            "classification": classification,
            "retrieval_mode": "live",
            "retrieved_at": stamp,
            "opened_full_page": True,
            "content_sha256": artifact_sha256,
            "artifact_path": artifact_path,
            "artifact_sha256": artifact_sha256,
            "artifact_bytes": artifact_bytes,
            "retriever": {
                "mode": "bundled-http",
                "tool": "pattern-intelligence-http",
                "final_url": canonical_url,
            },
            "live_receipt": {"status": 200, "checked_at": stamp, "etag": None, "last_modified": None},
            "source_revision_date": None,
            "license_status": "linked-reference-only",
            "affected_targets": [target],
            "claims": ["A paraphrased observation used by this run."]
        }

    @staticmethod
    def candidate(candidate_id: str, source_ids: list[str], target: str) -> dict:
        return {
            "id": candidate_id,
            "title": "Stable local feedback",
            "user_problem": "The user needs immediate feedback without layout movement.",
            "reusable_principle": "Keep the action geometry stable while its semantic state changes.",
            "source_ids": source_ids,
            "decision": "adapt",
            "source_expression": "Several products replace a label and add a progress affordance.",
            "product_expression": "This product keeps one action frame and changes its native status label plus non-motion cue.",
            "target_adaptations": [{
                "target_id": target,
                "native_components": "Use the existing native button and progress/status primitives.",
                "navigation": "Do not animate top-level navigation.",
                "density": "Preserve the current desktop control density.",
                "icons": "Use the platform symbol family with a text label.",
                "motion": "Use a short state/content transition in the native framework.",
                "input_behavior": "Keep pointer and keyboard activation immediate."
            }],
            "accessibility": {
                "reduced_motion": "Replace translation or scale with a short opacity-only change.",
                "non_motion_equivalence": "Expose the changed label and status text.",
                "contrast": "Retain the approved semantic contrast roles.",
                "non_color": "Pair color with text and an icon.",
                "text_scaling": "Keep the label reflowable without clipping.",
                "focus_input": "Preserve focus and keyboard activation throughout the state change.",
                "assistive_tech": "Announce the state through native accessibility semantics."
            },
            "motion": {
                "purpose": "feedback",
                "frequency": "occasional",
                "trigger": "The user starts an asynchronous task.",
                "timing_intent": "Immediate feedback followed by a short native content transition.",
                "interruptible": True,
                "looping": "none",
                "stop_condition": "",
                "reduced_motion_variant": "Static status icon and short opacity-only label change.",
                "performance_risk": "Avoid layout animation and preserve stable geometry."
            },
            "contraindications": ["Do not apply to every navigation click."],
            "copied_assets": [],
            "confidence": 0.85
        }

    def write(self, path: Path, manifest: dict) -> None:
        path.write_text(json.dumps(manifest, indent=2) + "\n")

    def test_current_grounded_manifest_passes(self) -> None:
        path = self.init()
        self.grounded(path)
        result = self.validate_grounded(path)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_init_rejects_untraceable_deep_audience_context(self) -> None:
        context = json.loads(self.context.read_text())
        context["context_depth"] = {
            "facts": [],
            "hypotheses": [],
            "audience_segments": [{"id": "players", "priority": "primary"}],
            "unknowns": [],
        }
        self.context.write_text(json.dumps(context, indent=2) + "\n")
        result = run(
            "init", str(self.repo), "--task-context", str(self.context),
            "--mode", "standard", "--run-id", "bad-context",
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("evidence_refs and unknowns", result.stderr)

    def test_latest_rejects_cache_without_live_revalidation(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["sources"][0]["retrieval_mode"] = "cache-only"
        manifest["sources"][0]["live_receipt"] = None
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("LIVE_PROVENANCE_MISSING", result.stdout)

    def test_search_snippet_is_not_a_source(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["sources"][2]["retrieval_mode"] = "search-snippet"
        manifest["sources"][2]["opened_full_page"] = False
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("SNIPPET_ONLY", result.stdout)

    def test_multiple_sources_same_publisher_are_not_diverse(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["sources"] = [manifest["sources"][0], json.loads(json.dumps(manifest["sources"][0]))]
        manifest["sources"][1]["id"] = "apple-two"
        manifest["sources"][1]["query_id"] = "q-a11y"
        manifest["candidates"][0]["source_ids"] = ["apple", "apple-two"]
        manifest["rejections"][0]["source_ids"] = ["apple", "apple-two"]
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("SOURCE_DIVERSITY", result.stdout)

    def test_inspiration_cannot_be_normative(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["sources"][2]["classification"] = "normative"
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("TREND_AS_RULE", result.stdout)

    def test_task_context_scope_cannot_be_downgraded(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["freshness_claim"] = "historical"
        manifest["network_mode"] = "offline"
        manifest["accessibility_requirements"] = []
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("TASK_STALE", result.stdout)

    def test_protected_snapshot_entry_cannot_be_deleted(self) -> None:
        path = self.init()
        manifest = json.loads(path.read_text())
        manifest["protected_files"] = manifest["protected_files"][1:]
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("PROTECTED_MUTATION", result.stdout)

    def test_opened_full_page_must_be_boolean(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["sources"][0]["opened_full_page"] = "false"
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("SCHEMA_INVALID", result.stdout)

    def test_source_requires_hashed_local_proof(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        (path.parent / manifest["sources"][0]["artifact_path"]).write_text("tampered\n")
        result = run("validate", str(path))
        self.assertIn("SOURCE_PROOF_MISSING", result.stdout)

    def test_short_near_copy_is_rejected(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["candidates"][0]["source_expression"] = "stable button status feedback without layout movement"
        manifest["candidates"][0]["product_expression"] = "stable button status feedback without layout movement today"
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("DIRECT_COPY", result.stdout)

    def test_inspiration_only_candidate_is_rejected(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        for source in manifest["sources"]:
            source["classification"] = "inspiration"
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("TREND_AS_RULE", result.stdout)

    def test_direct_copy_is_rejected(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["candidates"][0]["product_expression"] = manifest["candidates"][0]["source_expression"]
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("DIRECT_COPY", result.stdout)

    def test_missing_target_adaptation_is_rejected(self) -> None:
        context = json.loads(self.context.read_text())
        context["targets"].append({
            "id": "android-compose-phone", "platform": "android", "framework": "compose",
            "form_factor": "phone", "input_modes": ["touch"]
        })
        self.context.write_text(json.dumps(context) + "\n")
        path = self.init()
        manifest = self.grounded(path)
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("TARGET_ADAPTATION_MISSING", result.stdout)

    def test_motion_without_contract_is_rejected(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["candidates"][0]["motion"] = None
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertIn("A11Y_ADAPTATION_MISSING", result.stdout)

    def test_product_contract_mutation_is_rejected(self) -> None:
        (self.repo / ".ui-os").mkdir()
        protected = self.repo / ".ui-os" / "project.json"
        protected.write_text("{}\n")
        path = self.init()
        protected.write_text('{"changed": true}\n')
        result = run("validate", str(path))
        self.assertIn("PROTECTED_MUTATION", result.stdout)

    def test_honest_offline_result_is_valid_but_not_grounded(self) -> None:
        path = self.init()
        manifest = json.loads(path.read_text())
        manifest["verdict"] = "offline"
        manifest["limitations"] = ["Network retrieval failed; no freshness claim is supported."]
        self.write(path, manifest)
        valid = run("validate", str(path))
        self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)
        grounded = self.validate_grounded(path)
        self.assertEqual(grounded.returncode, 1)
        self.assertIn("PROPOSAL_INSUFFICIENT", grounded.stdout)

    def test_close_command_records_honest_offline_result(self) -> None:
        path = self.init()
        closed = run("close", str(path), "--verdict", "offline", "--limitation", "Network unavailable during this task.")
        self.assertEqual(closed.returncode, 0, closed.stderr)
        manifest = json.loads(path.read_text())
        self.assertEqual(manifest["verdict"], "offline")
        self.assertIsNotNone(manifest["completed_at"])
        validated = run("validate", str(path))
        self.assertEqual(validated.returncode, 0, validated.stdout + validated.stderr)

    def test_capture_source_derives_publisher_and_hashes_artifact(self) -> None:
        path = self.init()
        manifest = json.loads(path.read_text())
        stamp = manifest["started_at"]
        manifest["queries"] = [{
            "id": "q-apple", "text": "Apple motion guidance", "research_kind": "motion",
            "target_ids": ["macos-swiftui-desktop"], "executed_at": stamp
        }]
        self.write(path, manifest)
        page = self.root / "apple-motion.html"
        page.write_text("<html><body>Opened official motion guidance.</body></html>\n")
        result = run(
            "capture-source", str(path), "--source-id", "apple-motion", "--query-id", "q-apple",
            "--source-file", str(page), "--title", "Apple Motion", "--url",
            "https://developer.apple.com/design/human-interface-guidelines/motion",
            "--tier", "primary-authority", "--classification", "platform-convention",
            "--tool", "test-browser-export",
            "--license-status", "linked-reference-only", "--target", "macos-swiftui-desktop",
            "--claim", "Motion should be purposeful."
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(path.read_text())
        source = manifest["sources"][0]
        self.assertEqual(source["publisher_id"], "apple")
        artifact = path.parent / source["artifact_path"]
        self.assertTrue(artifact.is_file())
        self.assertEqual(hashlib.sha256(artifact.read_bytes()).hexdigest(), source["artifact_sha256"])

    def test_fetch_source_records_actual_http_response(self) -> None:
        path = self.init()
        manifest = json.loads(path.read_text())
        stamp = manifest["started_at"]
        manifest["queries"] = [{
            "id": "q-live", "text": "live motion guidance", "research_kind": "motion",
            "target_ids": ["macos-swiftui-desktop"], "executed_at": stamp,
        }]
        self.write(path, manifest)

        payload = b"<html><body>Substantive live motion guidance for this test.</body></html>\n"

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("ETag", '"test-etag"')
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, _format: str, *_args: object) -> None:
                return

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = run(
                "fetch-source", str(path), "--source-id", "live-page", "--query-id", "q-live",
                "--title", "Live Page", "--url", f"http://127.0.0.1:{server.server_port}/motion",
                "--tier", "craft", "--classification", "recommendation",
                "--license-status", "linked-reference-only", "--target", "macos-swiftui-desktop",
                "--claim", "The live response contains task-fit motion guidance.",
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        source = json.loads(path.read_text())["sources"][0]
        artifact = path.parent / source["artifact_path"]
        self.assertEqual(artifact.read_bytes(), payload)
        self.assertEqual(source["live_receipt"]["status"], 200)
        self.assertEqual(source["live_receipt"]["etag"], '"test-etag"')
        self.assertEqual(source["retriever"]["mode"], "bundled-http")
        self.assertEqual(source["content_sha256"], hashlib.sha256(payload).hexdigest())

    def test_finalize_is_atomic_and_produces_grounded_proposal(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["completed_at"] = None
        manifest["network_mode"] = "offline"
        manifest["verdict"] = "draft"
        self.write(path, manifest)
        result = run("finalize", str(path), "--network-mode", "live")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        finalized = json.loads(path.read_text())
        self.assertEqual(finalized["verdict"], "grounded_proposal")
        self.assertEqual(finalized["network_mode"], "live")
        self.assertIsNotNone(finalized["completed_at"])
        reviewed = self.validate_grounded(path)
        self.assertEqual(reviewed.returncode, 0, reviewed.stdout + reviewed.stderr)

    def test_failed_finalize_leaves_draft_unchanged(self) -> None:
        path = self.init()
        before = path.read_bytes()
        result = run("finalize", str(path), "--network-mode", "live")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(path.read_bytes(), before)

    def test_review_receipt_binds_manifest_and_handoff_hashes(self) -> None:
        path = self.init()
        self.grounded(path)
        context_hash, protected_hash = self.handoff_hashes[path]
        receipt = self.root / "review.json"
        issued = run(
            "review-receipt", str(path), "--expected-context-sha256", context_hash,
            "--expected-protected-snapshot-sha256", protected_hash,
            "--verdict", "pass", "--reviewer", "isolated-reviewer", "--output", str(receipt),
        )
        self.assertEqual(issued.returncode, 0, issued.stdout + issued.stderr)
        verified = run(
            "verify-review", str(receipt), "--manifest", str(path),
            "--expected-context-sha256", context_hash,
            "--expected-protected-snapshot-sha256", protected_hash,
        )
        self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)

        manifest = json.loads(path.read_text())
        manifest["limitations"] = ["Mutated after review."]
        self.write(path, manifest)
        stale = run(
            "verify-review", str(receipt), "--manifest", str(path),
            "--expected-context-sha256", context_hash,
            "--expected-protected-snapshot-sha256", protected_hash,
        )
        self.assertEqual(stale.returncode, 1)
        self.assertIn("REVIEW_STALE", stale.stdout)

    def test_nonpassing_review_receipt_cannot_feed_design(self) -> None:
        path = self.init()
        self.grounded(path)
        context_hash, protected_hash = self.handoff_hashes[path]
        receipt = self.root / "review.json"
        issued = run(
            "review-receipt", str(path), "--expected-context-sha256", context_hash,
            "--expected-protected-snapshot-sha256", protected_hash,
            "--verdict", "changes_required", "--reviewer", "isolated-reviewer", "--output", str(receipt),
        )
        self.assertEqual(issued.returncode, 0, issued.stdout + issued.stderr)
        verified = run(
            "verify-review", str(receipt), "--manifest", str(path),
            "--expected-context-sha256", context_hash,
            "--expected-protected-snapshot-sha256", protected_hash,
        )
        self.assertEqual(verified.returncode, 1)
        self.assertIn("REVIEW_INVALID", verified.stdout)

    def test_review_becomes_stale_when_source_artifact_changes(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        context_hash, protected_hash = self.handoff_hashes[path]
        receipt = self.root / "review.json"
        issued = run(
            "review-receipt", str(path), "--expected-context-sha256", context_hash,
            "--expected-protected-snapshot-sha256", protected_hash,
            "--verdict", "pass", "--reviewer", "isolated-reviewer", "--output", str(receipt),
        )
        self.assertEqual(issued.returncode, 0, issued.stdout + issued.stderr)
        (path.parent / manifest["sources"][0]["artifact_path"]).write_text("tampered after review\n")
        verified = run(
            "verify-review", str(receipt), "--manifest", str(path),
            "--expected-context-sha256", context_hash,
            "--expected-protected-snapshot-sha256", protected_hash,
        )
        self.assertEqual(verified.returncode, 1)
        self.assertIn("SOURCE_PROOF_MISSING", verified.stdout)

    def test_empty_rejection_cannot_satisfy_grounded_gate(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        manifest["rejections"] = [{}]
        self.write(path, manifest)
        result = run("validate", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("SCHEMA_INVALID", result.stdout)

    def test_grounded_proposal_requires_hashed_brief(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        (path.parent / manifest["brief"]["path"]).unlink()
        result = self.validate_grounded(path)
        self.assertIn("BRIEF_MISSING", result.stdout)

    def test_grounded_review_requires_external_handoff_hashes(self) -> None:
        path = self.init()
        self.grounded(path)
        result = self.validate_grounded(path, include_handoff=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("INDEPENDENT_HANDOFF_MISSING", result.stdout)

    def test_synchronized_task_context_rebase_rejects_original_handoff_hash(self) -> None:
        path = self.init()
        manifest = self.grounded(path)
        copied_context = path.parent / manifest["task"]["context_path"]
        context = json.loads(copied_context.read_text())
        context["task_id"] = "rebased-task-id"
        copied_context.write_text(json.dumps(context, indent=2) + "\n")
        manifest["task"]["id"] = context["task_id"]
        manifest["task"]["context_sha256"] = hashlib.sha256(copied_context.read_bytes()).hexdigest()
        self.write(path, manifest)

        result = self.validate_grounded(path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("TASK_STALE: context hash differs from the orchestrator handoff", result.stdout)

    def test_synchronized_protected_rebase_rejects_original_handoff_hash(self) -> None:
        protected = self.repo / ".ui-os" / "project.json"
        protected.parent.mkdir()
        protected.write_text("{}\n")
        path = self.init()
        manifest = self.grounded(path)
        protected.write_text('{"rebased": true}\n')
        for item in manifest["protected_files"]:
            if item["scope"] == "product" and item["path"] == ".ui-os/project.json":
                item["sha256"] = hashlib.sha256(protected.read_bytes()).hexdigest()
                break
        else:
            self.fail("product project contract was not captured as protected")
        manifest["task"]["protected_snapshot_sha256"] = hashlib.sha256(
            json.dumps(
                manifest["protected_files"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        self.write(path, manifest)

        result = self.validate_grounded(path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("PROTECTED_MUTATION: protected snapshot hash differs from the orchestrator handoff", result.stdout)

    def test_attach_brief_hashes_substantive_markdown(self) -> None:
        path = self.init()
        source = self.root / "brief.md"
        source.write_text("# Brief\n\n" + "Grounded task-fit direction and rejection evidence. " * 4 + "\n")
        result = run("attach-brief", str(path), "--brief-file", str(source))
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(path.read_text())
        destination = path.parent / manifest["brief"]["path"]
        self.assertEqual(hashlib.sha256(destination.read_bytes()).hexdigest(), manifest["brief"]["sha256"])

    def test_only_orchestrator_is_implicit_and_prompts_name_skills(self) -> None:
        for folder in sorted((ROOT / "skills").iterdir()):
            if not folder.is_dir():
                continue
            text = (folder / "agents" / "openai.yaml").read_text()
            expected = folder.name == "uios-orchestrate"
            self.assertIn(f"allow_implicit_invocation: {str(expected).lower()}", text)
            self.assertIn(f"${folder.name}", text)

    def test_orchestrator_routes_task_time_research(self) -> None:
        text = (ROOT / "skills" / "uios-orchestrate" / "SKILL.md").read_text()
        self.assertIn("$uios-research", text)
        self.assertIn("task time", text)
        self.assertIn("scheduled snapshot", text)
        self.assertIn("mechanical repair", text)
        self.assertIn("skip research", text)


if __name__ == "__main__":
    unittest.main()
