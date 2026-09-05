---
name: uios-research-review
description: Independently review a task-time UI Pattern Intelligence run before design uses it. Use after uios-research for material motion, style, layout, component, onboarding, iconography, or interaction decisions; verify the original orchestrator handoff hashes, opened source artifacts, live provenance, source diversity, target-native adaptations, accessibility fallbacks, copying risk, rejection quality, and brief without editing the run, product, plugin, rubric, or verdict inputs.
---

# Review UI Pattern Research

Operate in an isolated agent/context. Receive the manifest path and the two hashes emitted by the orchestrator before research began. Do not receive or trust the researcher's intended verdict as evidence.

1. Read `../../references/pattern-intelligence.md` and the run's task context, source artifacts, candidates, rejections, limitations, and brief.
2. Run:
   `python3 ../../scripts/pattern_intelligence.py validate <manifest> --require-grounded --expected-context-sha256 <original-context-sha256> --expected-protected-snapshot-sha256 <original-protected-snapshot-sha256>`.
3. Open a representative source artifact from every influential lane. Independently reopen each influential canonical URL (or query the named authenticated tool) and compare publisher, substance, and claims with the stored artifact. Reject snippets, fabricated summaries, inaccessible evidence, or a cross-publisher redirect. The bundled HTTP retriever is the only machine-recognized live lane; its local receipt is still role-bound evidence, not a remote cryptographic attestation. Tool exports remain supporting evidence.
4. Confirm that candidates adapt principles rather than copy expressions/assets and map every active target and accessibility requirement. For a material style run, inspect the Style Catalog's actual rendered visual evidence, stable vectors, layout clusters, diversity budget, license/copy boundaries, freshness, and separation between observed evidence and product recommendation.
5. After the checks, emit a bound receipt with `python3 ../../scripts/pattern_intelligence.py review-receipt <manifest> --expected-context-sha256 <original-context-sha256> --expected-protected-snapshot-sha256 <original-protected-snapshot-sha256> --verdict pass|changes_required|unverified --reviewer <identity> --note <finding> --output <review.json>`. Return its path plus exact source/candidate IDs and artifact paths. The receipt binds the manifest hash, both handoff hashes, review time, reviewer, and verdict.

Remain read-only. Never edit the manifest, hashes, task context, source artifacts, product contract, kernel, tests, or code to obtain a pass. Validation success proves a research proposal is grounded enough for design exploration; it does not verify usability, aesthetics, implementation, or release readiness.

The handoff hashes detect drift across the orchestrator/research/reviewer boundary. They are not a hostile-process security primitive: release-grade tamper resistance belongs in CI or human-signed evidence, outside task-time pattern research.
