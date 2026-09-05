# UI Quality OS local experience loop v0.3

The experience ledger is a local, cross-project learning layer. It records what actually felt confusing, weak, excessive, inaccessible, or effective after UI OS work. It is not model memory, current-pattern research, a release verdict, or an authority that may rewrite the stable kernel.

## Trust layers

1. **Observation (cold)** — immutable user feedback, independent-verifier finding, runtime observation, occurrence, correction, or outcome. Preserve the user's exact statement separately from its normalized summary.
2. **Triage (warm)** — deterministic clusters and refresh-readiness suggestions rebuilt from the immutable events. Derived files may be deleted and rebuilt; they are never the source of truth.
3. **Stable policy (hot)** — kernel, workflow, profile, validator, or skill rules. Only `$uios-refresh` may propose a change, and only after live primary-source research, counterevidence review, regression evidence, and explicit human approval. No ledger command edits stable policy.

The automated part of “self-iteration” is capture, privacy redaction, bounded recall, integrity checking, clustering, contradiction retention, and candidate readiness. Promotion is deliberately not automatic.

## Local storage and privacy

The default store is `${CODEX_HOME:-~/.codex}/ui-quality-os/experience/`; setting `UIOS_DATA_HOME` changes the base and stores data in `$UIOS_DATA_HOME/experience/`. `--store` is available for tests and explicit isolation. The store is outside plugin source/cache and product repositories, so cachebuster installs do not erase it.

```text
experience/
  .write.lock
  events/YYYY/MM/uxe_<hash>.json
  objects/aa/<sha256>
  derived/triage.json
```

Events are append-only and mode 0600; the store is mode 0700. Artifacts are content addressed. A project may receive a small `.ui-os/feedback/receipts/` binding only when `capture --repo` is explicitly used. No telemetry or upload is performed.

Never ingest secrets, personal data, customer payloads, absolute local paths, or raw production data. The CLI redacts common secret/path patterns, stores external artifact bytes only with an explicit opt-in, and never persists an external absolute source path. Evidence is local-private unless separately reviewed for export.

## Capture policy

Capture immediately when:

- the user gives explicit product/UI feedback, including a preference such as “too sparse” or “motion feels absent”;
- an isolated verifier returns a reproducible P0/P1/P2 finding with artifact hashes;
- runtime/task evidence reveals an interaction or accessibility failure;
- independently verified before/after evidence establishes an outcome;
- a correction must supersede a bad classification without mutating history.

Do not promote an implementing agent's aesthetic self-opinion into the global ledger. Do not record mechanical typos, transient build/network failures, unselected design directions, duplicate text without a new occurrence/evidence link, or platform-specific exceptions as universal rules.

Evidence grades are monotonic claims, not scores:

`raw → supported → independently_validated → repeated_candidate → promoted_policy`

User feedback alone is `raw` or `supported`. It can form a personal preference profile but cannot claim independent validation. An outcome is appended through `links.resolves`; the original observation remains immutable. A correction uses `links.supersedes`. A repeated occurrence links through `links.caused_by`.

## Commands

```bash
python3 scripts/experience.py store-info
python3 scripts/experience.py record-feedback --statement "<exact user words>" --normalized "<conservative summary>" --category motion --product-id my-app --target windows
python3 scripts/experience.py init-draft --output /tmp/uios-event.json
python3 scripts/experience.py capture --event /tmp/uios-event.json [--artifact FILE] [--repo REPO]
python3 scripts/experience.py query --product-class desktop-utility --target windows
python3 scripts/experience.py verify [--repo REPO]
python3 scripts/experience.py triage --json
```

Query output is always headed **Historical Local Experience — NOT current research**. Historical entries can generate questions, risks, preference constraints, and acceptance checks. They cannot satisfy a “current/latest/platform convention” claim, freshness gate, accessibility authority, machine release gate, or human-task verdict.

For art-direction work, derive only a bounded, rebuildable projection conforming to `schemas/preference-profile.schema.json`. Current explicit requests and current project approval outrank the projection; independently verified outcomes outrank repeated raw statements; counterevidence and superseded facets remain visible. Never infer aesthetic preference from demographic labels.

If recall is unavailable, ordinary UI work fails open and reports `memory_unavailable`; no verification claim changes. Store-integrity failure and policy promotion fail closed.

## Refresh qualification

Triage may queue a review candidate only when supported by multiple independent contexts and at least one outcome. Personal-preference clusters remain `preference_profile_candidate`, never stable policy. A queued item still requires:

1. current primary-source research for the affected targets;
2. supporting and contradicting experience IDs, without deleting counterevidence;
3. a scoped candidate diff (kernel only for truly cross-target semantics; otherwise profile/workflow/skill/validator);
4. a regression and rollback plan with before/after hashes;
5. independent verification and explicit human approval;
6. a versioned plugin update and post-release monitoring.

The plugin source is not assumed to be a Git repository. A future promotion system must preserve content-addressed before files, candidate patch, regression report, installed version, and inverse/rollback plan instead of relying on a surviving plugin cache.

## Role boundaries

- **Orchestrator:** bounded recall after discovery; capture eligible user/verifier/runtime evidence after the relevant step; never promote.
- **Experience Curator (`$uios-feedback`):** redact, classify, deduplicate, append, link, verify, and triage; cannot edit product code, verdicts, baselines, contracts, research, or stable policy.
- **Verifier:** remains read-only and emits manifest-bound findings; never writes or closes ledger events.
- **Implementer:** may reference experience IDs and submit a fix; cannot claim its own outcome as independently validated.
- **Standards Curator (`$uios-refresh`):** consumes qualified clusters as leads, does live research, and proposes a candidate; cannot approve or apply it.
- **Human:** approves promotion or rollback after reviewing exact evidence and regression scope.
