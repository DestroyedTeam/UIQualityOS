---
name: uios-feedback
description: Curate UI Quality OS local cross-project experience by safely recording explicit user feedback, evidence-bound verifier/runtime findings, immutable outcomes and corrections, recalling relevant historical lessons, checking ledger integrity, and triaging human-reviewed improvement candidates. Use when a user comments on a delivered UI, after independent verification, or when historical local experience should inform—not replace—current research.
---

# Curate UI OS experience

Read `../../references/experience-loop.md` and `../../schemas/experience-event.schema.json`.

1. Preserve the exact user statement and write a separate conservative normalized observation.
2. Classify the narrow product/target/flow/state scope; do not generalize a project preference into policy.
3. Bind verifier/runtime claims to evidence hashes and reproduction. User feedback may remain raw without an artifact.
4. Prefer `python3 ../../scripts/experience.py record-feedback ...` for direct user feedback. Use `init-draft` + `capture` for evidence-bound findings, outcomes, corrections, and repeated occurrences; every lifecycle change is a new linked event, never an edit.
5. Use `query` for bounded recall and label it historical, not current research. Use `verify` before trusting the store and `triage` only to propose review readiness.
6. When a design task needs preference fit, return scoped facet inputs—trait, polarity, confidence, supporting IDs, counterevidence, and staleness—compatible with `../../schemas/preference-profile.schema.json`. Keep this projection rebuildable from immutable events; never overwrite contradictory history or invent a global preference from one project.

Do not edit product code, `.ui-os` contracts, evidence verdicts, baselines, research manifests, kernel/profile/workflow rules, or plugin policy. Do not call a raw observation verified, universal, current, or promoted. Never automatically approve/apply a refresh candidate.
