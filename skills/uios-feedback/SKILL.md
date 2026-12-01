---
name: uios-feedback
description: Curate UI Quality OS local cross-project experience by safely recording explicit user feedback, evidence-bound verifier/runtime findings, immutable outcomes and corrections, recalling relevant historical lessons, checking ledger integrity, and triaging human-reviewed improvement candidates. Use when a user comments on a delivered UI, after independent verification, or when historical local experience should inform—not replace—current research.
---

# Curate UI OS experience

Read `../../references/experience-loop.md`, `../../references/telemetry-and-vault.md`, `../../schemas/experience-event.schema.json`, and `../../schemas/usage-log.schema.json`.

1. Preserve the exact user statement and write a separate conservative normalized observation.
2. Classify the narrow product/target/flow/state scope; do not generalize a project preference into policy.
3. Bind verifier/runtime claims to evidence hashes and reproduction. User feedback may remain raw without an artifact.
4. Prefer `python3 ../../scripts/experience.py record-feedback ...` (or MCP `uios_record_feedback`) for direct user feedback. Use `init-draft` + `capture` for evidence-bound findings, outcomes, corrections, and repeated occurrences; every lifecycle change is a new linked event, never an edit.
5. Record active UIOS planning logs, `catalog_miss` gaps (missing styles, effects, icons, fonts, or frameworks), workflow friction, bypasses, and shipped UI tokens via `python3 ../../scripts/telemetry_harvester.py log-usage ...` (or MCP `uios_log_usage`).
6. Periodically—or when auditing cross-project UIOS adoption—run read-only recency-weighted harvesting via `python3 ../../scripts/telemetry_harvester.py harvest --scan-root <root>` (or MCP `uios_harvest_projects`) and inspect `digest` so recent consumer projects continuously feed shipped tokens, effects, and workflow gaps back into the local consolidated vault and backlog.
7. Use `query` (or MCP `uios_recall_experience`) for bounded recall and label it `Historical Local Experience — NOT current research`. Use `verify` before trusting the store and `triage` / `digest` only to propose review readiness.
8. When a design task needs preference fit, return scoped facet inputs—trait, polarity, confidence, supporting IDs, counterevidence, and staleness—compatible with `../../schemas/preference-profile.schema.json`. Keep this projection rebuildable from immutable events; never overwrite contradictory history or invent a global preference from one project.

Do not edit product code, `.ui-os` contracts, evidence verdicts, baselines, research manifests, kernel/profile/workflow rules, or plugin policy. Do not call a raw observation verified, universal, current, or promoted. Never automatically approve/apply a refresh candidate.
