# Active Usage Telemetry, Cross-Project Harvesting & Consolidated Vault

UI Quality OS is only as effective as its real-world usage across downstream projects. Rather than waiting passively for rare manual policy promotions, UIOS maintains a privacy-preserving, local closed-loop telemetry and harvesting pipeline outside plugin source/cache under `${UIOS_DATA_HOME:-~/.codex/ui-quality-os}/`.

```text
${UIOS_DATA_HOME:-~/.codex/ui-quality-os}/
  experience/           # Immutable user feedback, verifier findings, outcomes (experience.py)
  telemetry/YYYY/MM/    # Structured usage, catalog_miss, workflow_friction & gate_block logs
  vault/
    projects/<id>.json  # Read-only per-project harvested design inventory & friction signals
    index.json          # Consolidated project index sorted by recency weight
    backlog.json        # Recency-weighted UIOS evolution gap backlog
    audit-report.md     # Human-readable retrospective audit report
```

## 1. Active Usage Telemetry (`telemetry_harvester.py log-usage` / MCP `uios_log_usage`)

Every downstream project planning, designing, implementing, or verifying with UIOS should log concise structured events whenever:
- a planning route (`express` / `micro` / `standard` / `deep`) and style/effect/library stack is chosen (`planning_decision`);
- a needed visual style, effect, icon/asset source, or open-source framework was missing from UIOS catalogs (`catalog_miss`);
- a UIOS workflow step caused friction, unexpected failure, or excessive ceremony (`workflow_friction` / `gate_block`);
- a project bypassed the heavyweight contract flow to deliver ad-hoc `.ui-os/DESIGN.md` artifacts (`fallback_bypass`);
- a polished UI shipped with reusable tokens, effects, or prototypes (`design_shipped`).

In addition, `scripts/ui_os.py` (`validate`, `report`, `release-check`, `fidelity-check`) automatically emits lightweight fail-open telemetry for real project repos (disabled automatically in temp-dir unit tests or when `UIOS_DISABLE_TELEMETRY=1`).

All telemetry automatically redacts local absolute paths (`/Users/...`, `/Volumes/...`), API tokens, and long hex hashes before writing mode `0600` JSON files.

## 2. Recency-Weighted Project Harvesting (`telemetry_harvester.py harvest` / MCP `uios_harvest_projects`)

UIOS actively scans consumer workspaces strictly **read-only** to discover what projects actually built and where UIOS fell short:

- **Recency Weighting**: `weight = exp(-age_days / half_life_days)` (default `half_life_days = 30`). Recent projects (last 1–2 weeks) carry the highest weight (~0.65–1.0), medium-recent projects carry moderate weight (~0.20–0.50), and older archived projects preserve historical context without drowning out current needs.
- **Consolidated Design Inventory**: Extracts shipped `DESIGN.md` presence, DTCG/CSS color token samples, detected visual effects (glass/vibrancy, mesh gradients, Ghost Rail scrollbars, DWM chrome, 3-mode theme follow, reduced-motion guards, CJK font stacks), referenced StylePacks, and HTML prototype titles into `vault/projects/<id>.json`.
- **Friction & Bloat Detection**: Flags `adhoc_uios_bypass`, `stalled_unfrozen_design_runs`, `artifact_bloat` (>= 1,000 files in `.ui-os/`), `missing_fidelity_closure`, and `no_feedback_receipts`.
- **Unified Semantic Backlog (`vault/backlog.json`)**: Merges harvested project friction + all global experience ledger events + usage telemetry logs into a single prioritized, recency-weighted evolution backlog so UIOS maintainers immediately see what to improve next.

## 3. Cross-Harness MCP Integration (`.mcp.json` / `scripts/uios_mcp_server.py`)

UI Quality OS exposes a zero-dependency Python stdio MCP server (`scripts/uios_mcp_server.py`) compatible with Codex, Claude Code, Antigravity, T3 Code, Cursor, Windsurf, and OpenCode:

```json
{
  "mcpServers": {
    "ui-quality-os": {
      "command": "python3",
      "args": ["/path/to/UI OS PLUGIN/scripts/uios_mcp_server.py"]
    }
  }
}
```

Available MCP tools:
- `uios_recommend_kit` — Domain-fit StylePacks, ExperienceTemplates, 2026 OSS libraries, icons/CJK fonts, effects, guardrails, and recent vault gaps.
- `uios_search_catalog` — Search across styles, ecosystem, assets, effects, and harvested local vault.
- `uios_log_usage` — Emit structured usage/friction/`catalog_miss` telemetry back to UIOS.
- `uios_harvest_projects` — Run read-only recency-weighted harvesting across local workspaces.
- `uios_recall_experience` — Query historical local experience + recency-weighted digest (`Historical Local Experience — NOT current research`).
- `uios_record_feedback` — Record verbatim user UI/UX feedback into the immutable experience ledger.
- `uios_validate_catalogs` — Deterministically validate all packaged UIOS catalogs.

## 4. Truthfulness Boundary

Harvested vault entries and usage telemetry guide starter-kit recommendations, catalog expansion, and `$uios-refresh` reviews. They NEVER alter frozen consumer contracts, forge runtime verification, waive accessibility/fidelity gates, or silently mutate stable policy without review.
