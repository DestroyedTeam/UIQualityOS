---
name: uios-research
description: Research current motion, animation, visual style, layout, iconography, onboarding, component, and interaction patterns for an exact product task and target platforms. Use before UI Quality OS design work, when a UI feels generic or too sparse, when adding or reviewing motion, when the user asks for current/latest patterns, or when a visual direction must be grounded in recent official guidance, shipped products, and high-quality community craft rather than model memory.
---

# Research with UI Quality OS

Read `../../references/pattern-intelligence.md` and only the relevant motion/style sections it links.

## Run task-time research

1. Inspect the real product, user job, affected states, component system, targets, form factors, and inputs. Never start from a style label alone.
2. Consume the run manifest already initialized by the orchestrator; do not recreate its task context or handoff hashes. When this skill is used standalone, the caller must first create a task context from `../../assets/research-task-template.json`, run `python3 ../../scripts/pattern_intelligence.py init <repo> --task-context <file> --mode <mode>`, and retain both emitted hashes outside this research context.
3. Browse now. Expand queries by task, product class, target, state, and research kind. Search snippets are discovery only. For public HTTP(S) authority pages, use `python3 ../../scripts/pattern_intelligence.py fetch-source ...`; it performs the request and stores the actual response bytes, status, final URL, selected cache headers, and hashes. For a browser, MCP, paid database, authenticated product, or design-tool export, save the opened artifact and use `capture-source ... --tool <producer>`; tool exports are supporting evidence and do not independently prove `current`/`latest`.
4. Use distinct lanes: each target's primary authority, shipped-product/flow evidence, implementation or craft evidence, and an accessibility authority. Optional Figma, Stitch, Mobbin, Page Flows, Storybook, or registry tools may accelerate retrieval but never become the sole authority.
5. Synthesize reusable principles, not pixels. Record adapted and rejected candidates, contradictions, target-native mappings, accessibility fallbacks, provenance, dates, and license/copy constraints in the run manifest. When the task changes style, layout, iconography, imagery, material, or motion language, also build the run-scoped Style Catalog defined in `../../references/style-intelligence.md`: stable trait vectors, structural archetypes, suitability/contraindications, rendered visual evidence, freshness and license. Keep observations separate from the project's later Style Fit.
6. Write the short Pattern Intelligence Brief, attach it with `python3 ../../scripts/pattern_intelligence.py attach-brief <manifest> --brief-file <file>`, then run `python3 ../../scripts/pattern_intelligence.py finalize <manifest> --network-mode live`. Finalize is atomic: an invalid proposal remains a draft. `$uios-research-review` must then run the independent `--require-grounded` check with the orchestrator's original handoff hashes before `$uios-design` uses it.

## Integrity

- A cache without a new live fetch cannot support `current` or `latest`.
- Never hand-edit a source into `retrieval_mode=live`; only `fetch-source` creates the bundled HTTP receipt. `capture-source` records `tool-export`, `cache-only`, or `offline` evidence.
- If the network or a required paid source is unavailable, use other live sources or return `offline`/`insufficient`; never fabricate freshness.
- Never copy another product's brand assets, copy, exact composition, or physical tokens.
- Never mutate the stable kernel, profiles, approved product contract, tokens, baseline, tests, or source code during research.
- Research can propose `grounded_proposal`, never independently approve or verify it. Design, implementation, and runtime verification remain separate.

Return the research manifest path, the short Pattern Intelligence Brief, the Style Catalog path when required, mode-appropriate observed clusters, a rejection list, unresolved conflicts, and freshness limitations. Do not pick the project's winning direction; `$uios-design` resolves fit after independent review.

If live research cannot continue, close the draft deterministically with `python3 ../../scripts/pattern_intelligence.py close <manifest> --verdict offline|insufficient --limitation "<exact missing evidence>"`, then validate without `--require-grounded`.
