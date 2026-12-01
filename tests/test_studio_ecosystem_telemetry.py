"""Tests for UIOS 2026 catalogs, starter-kit recommender, usage telemetry, recency harvester, and MCP server."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import catalog_query  # noqa: E402
import telemetry_harvester  # noqa: E402


class CatalogAndEcosystemTests(unittest.TestCase):
    def test_all_catalogs_validate_cleanly(self) -> None:
        res = catalog_query.validate_all_catalogs()
        self.assertTrue(res["valid"], json.dumps(res["errors"], indent=2))
        self.assertEqual(res["error_count"], 0)
        self.assertGreaterEqual(res["counts"]["style_packs"], 16)
        self.assertGreaterEqual(res["counts"]["experience_templates"], 14)
        self.assertGreaterEqual(res["counts"]["ecosystem_entries"], 30)
        self.assertGreaterEqual(res["counts"]["icon_families"], 8)
        self.assertGreaterEqual(res["counts"]["effect_recipes"], 12)

    def test_bilingual_search_and_recommendation_for_futuristic_ai_tool(self) -> None:
        kit = catalog_query.recommend_starter_kit(
            product_summary="AI Harness 会话迁移工具",
            targets=["macos", "windows"],
            mood="未来科技",
        )
        pack_ids = [p["id"] for p in kit["recommended_style_packs"]]
        self.assertIn("neural-console", pack_ids)
        tpl_ids = [t["id"] for t in kit["recommended_experience_templates"]]
        self.assertIn("wizard-migration", tpl_ids)
        eff_ids = [e["id"] for e in kit["recommended_effects"]]
        self.assertIn("windows-dwm-mica-rounded-chrome", eff_ids)
        self.assertIn("three-mode-system-appearance-engine", eff_ids)
        self.assertGreaterEqual(len(kit["studio_guardrails"]), 5)

    def test_search_effects_and_assets_for_scrollbars_and_glass(self) -> None:
        res_scroll = catalog_query.search_catalogs(query="滚动条", domain="effects", include_vault=False)
        eff_ids = [e["id"] for e in res_scroll["results"]["effects"]]
        self.assertIn("ghost-rail-transient-scrollbar", eff_ids)

        res_glass = catalog_query.search_catalogs(query="液态玻璃", domain="styles", include_vault=False)
        style_ids = [p["id"] for p in res_glass["results"]["style_packs"]]
        self.assertIn("liquid-glass", style_ids)

        res_icons = catalog_query.search_catalogs(query="Simple Icons", domain="assets", include_vault=False)
        icon_ids = [i["id"] for i in res_icons["results"]["icon_families"]]
        self.assertIn("simple-icons", icon_ids)


class TelemetryAndHarvesterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="uios-telemetry-test-"))
        self.store = self.tmp / "data-home"
        self.store.mkdir()

    def test_log_usage_redacts_secrets_and_paths_and_writes_receipt(self) -> None:
        repo = self.tmp / "sample-app"
        (repo / ".ui-os").mkdir(parents=True)
        res = telemetry_harvester.log_usage_event(
            event_type="catalog_miss",
            project_id="Sample App",
            summary="Missing shader at /Users/alice/secret-proj with key sk-1234567890abcdefghij",
            details="Also checked /Volumes/ChatGPT/private",
            targets=["macos", "windows"],
            frameworks=["tauri"],
            route="express",
            stage="design",
            severity="medium",
            missing_capabilities=[{"domain": "effect", "need": "Refractive border shader"}],
            catalog_refs={"style_packs": ["neural-console"], "effects": ["ghost-rail-transient-scrollbar"]},
            store_home=self.store,
            repo=repo,
        )
        ev = res["event"]
        self.assertTrue(ev["privacy"]["redacted"])
        self.assertNotIn("/Users/alice", ev["summary"])
        self.assertNotIn("sk-1234567890", ev["summary"])
        self.assertNotIn("/Volumes/ChatGPT", ev["details"])
        self.assertTrue(Path(res["path"]).is_file())
        self.assertTrue(Path(res["receipt_path"]).is_file())

        listed = telemetry_harvester.list_usage_logs(store_home=self.store, event_type="catalog_miss")
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["id"], ev["id"])

    def test_harvest_weights_recent_projects_higher_and_detects_bypasses(self) -> None:
        now = datetime.now(timezone.utc)
        old_ts = (now - timedelta(days=90)).timestamp()
        new_ts = (now - timedelta(days=1)).timestamp()

        # Recent project that bypassed heavy contract with ad-hoc DESIGN.md
        recent = self.tmp / "recent-ai-tool"
        (recent / ".ui-os" / "prototypes").mkdir(parents=True)
        design_md = recent / ".ui-os" / "DESIGN.md"
        design_md.write_text("# Recent Tool\nTargets: macOS, Windows\nStyle: neural-console\n", encoding="utf-8")
        proto = recent / ".ui-os" / "prototypes" / "preview.html"
        proto.write_text(
            "<html><head><title>Neural Console Preview</title>"
            "<style>:root{--bg:#0B0E14;--accent:#38BDF8;} .glass{backdrop-filter:blur(20px);} "
            "@media (prefers-reduced-motion: reduce){}</style></head><body></body></html>",
            encoding="utf-8",
        )
        os.utime(design_md, (new_ts, new_ts))
        os.utime(proto, (new_ts, new_ts))
        os.utime(recent / ".ui-os", (new_ts, new_ts))

        # Older project with stalled runs
        older = self.tmp / "older-tool"
        (older / ".ui-os" / "design" / "runs" / "r1").mkdir(parents=True)
        pj = older / ".ui-os" / "project.json"
        pj.write_text(json.dumps({"id": "older-tool", "targets": ["windows"]}), encoding="utf-8")
        os.utime(pj, (old_ts, old_ts))
        os.utime(older / ".ui-os" / "design" / "runs" / "r1", (old_ts, old_ts))
        os.utime(older / ".ui-os", (old_ts, old_ts))

        res = telemetry_harvester.run_harvest(
            repos=[older, recent],
            scan_roots=[],
            store_home=self.store,
        )
        self.assertEqual(res["project_count"], 2)
        self.assertEqual(res["projects"][0]["project_id"], "recent-ai-tool")
        self.assertGreater(res["projects"][0]["recency_weight"], res["projects"][1]["recency_weight"] * 5)
        self.assertEqual(res["projects"][0]["workflow_profile"], "adhoc_design_only")
        self.assertIn("backdrop_glass", res["projects"][0]["design_inventory"]["detected_effects"])
        self.assertIn("neural-console", res["projects"][0]["design_inventory"]["detected_style_packs"])
        self.assertEqual(res["projects"][0]["design_inventory"]["extracted_color_tokens"].get("--bg"), "#0B0E14")
        self.assertTrue(Path(res["index_path"]).is_file())
        self.assertTrue(Path(res["backlog_path"]).is_file())
        self.assertTrue(Path(res["report_path"]).is_file())

        # Older project should flag stalled_unfrozen_design_runs
        older_codes = {s["code"] for s in res["projects"][1]["friction_signals"]}
        self.assertIn("stalled_unfrozen_design_runs", older_codes)

    def test_ui_os_cli_emits_telemetry_when_data_home_set(self) -> None:
        repo = self.tmp / "cli-proj"
        repo.mkdir()
        env = dict(os.environ, UIOS_DATA_HOME=str(self.store))
        init_proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "ui_os.py"), "init", str(repo), "--targets", "macos", "--product-id", "cli-proj"],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(init_proc.returncode, 0, init_proc.stderr)

        rc_proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "ui_os.py"), "release-check", str(repo)],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(rc_proc.returncode, 1)
        logs = telemetry_harvester.list_usage_logs(store_home=self.store, event_type="gate_block")
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["project_id"], "cli-proj")


class McpServerTests(unittest.TestCase):
    def _run_mcp_jsonl(self, requests: list[dict], env_extra: dict[str, str] | None = None) -> list[dict]:
        env = dict(os.environ)
        if env_extra:
            env.update(env_extra)
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPTS / "uios_mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        payload = "".join(json.dumps(r) + "\n" for r in requests).encode("utf-8")
        out, err = proc.communicate(payload, timeout=15)
        self.assertEqual(proc.returncode, 0, err.decode("utf-8", errors="ignore"))
        return [json.loads(line) for line in out.decode("utf-8").splitlines() if line.strip()]

    def test_mcp_stdio_jsonl_tools_workflow(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="uios-mcp-test-"))
        resps = self._run_mcp_jsonl(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "uios_recommend_kit",
                        "arguments": {"product": "Desktop clipboard shelf", "targets": ["macos", "windows"], "mood": "liquid glass"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "uios_log_usage",
                        "arguments": {
                            "event_type": "planning_decision",
                            "project_id": "mcp-demo",
                            "summary": "Selected liquid-glass and quick-recall-shelf",
                            "route": "express",
                            "stage": "design",
                            "style_packs": ["liquid-glass"],
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "uios_recall_experience", "arguments": {"target": "macos"}},
                },
            ],
            env_extra={"UIOS_DATA_HOME": str(tmp)},
        )
        self.assertEqual(len(resps), 5)
        tool_names = {t["name"] for t in resps[1]["result"]["tools"]}
        self.assertTrue(
            {
                "uios_recommend_kit",
                "uios_search_catalog",
                "uios_log_usage",
                "uios_harvest_projects",
                "uios_recall_experience",
                "uios_record_feedback",
                "uios_validate_catalogs",
            }.issubset(tool_names)
        )
        kit = json.loads(resps[2]["result"]["content"][0]["text"])
        self.assertIn("liquid-glass", [p["id"] for p in kit["recommended_style_packs"]])
        logged = json.loads(resps[3]["result"]["content"][0]["text"])
        self.assertEqual(logged["event"]["project_id"], "mcp-demo")
        recalled = json.loads(resps[4]["result"]["content"][0]["text"])
        self.assertEqual(recalled["heading"], "Historical Local Experience — NOT current research")
        self.assertEqual(recalled["recency_weighted_digest"]["telemetry_log_count"], 1)

    def test_mcp_stdio_content_length_framing(self) -> None:
        req = json.dumps({"jsonrpc": "2.0", "id": 99, "method": "ping"}).encode("utf-8")
        framed = f"Content-Length: {len(req)}\r\n\r\n".encode("ascii") + req
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPTS / "uios_mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        out, err = proc.communicate(framed, timeout=10)
        self.assertEqual(proc.returncode, 0, err.decode("utf-8", errors="ignore"))
        self.assertTrue(out.startswith(b"Content-Length:"))
        body = out.split(b"\r\n\r\n", 1)[1]
        self.assertEqual(json.loads(body.decode("utf-8"))["id"], 99)

    def test_mcp_manifest_and_studio_skill_exist(self) -> None:
        mcp_json = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))
        self.assertIn("ui-quality-os", mcp_json["mcpServers"])
        self.assertTrue((ROOT / "skills" / "uios-studio" / "SKILL.md").is_file())
        self.assertTrue((ROOT / "skills" / "uios-studio" / "agents" / "openai.yaml").is_file())


if __name__ == "__main__":
    unittest.main()
