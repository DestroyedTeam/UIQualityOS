# Task-time Pattern Intelligence v0.2

## Why this layer exists

The stable UI kernel protects product meaning, safety, accessibility, and evidence integrity. Motion techniques, component ecosystems, visual styles, shipped patterns, and agent design tools change much faster. Keep those volatile inputs in a task-bound research run instead of hard-coding them into the kernel or waiting for a scheduled refresh.

## Trigger

Run `$uios-research` before material or uncertain decisions about motion, visual style, layout, interaction, onboarding, empty/error/success states, iconography, illustration, component selection, or a request for current/latest practice. Re-run when the user task, product class, target, framework, form factor, major state, or selected direction materially changes.

Do not run it for a copy-only typo, known alignment/clipping fix, token correction, or mechanical implementation of an already frozen contract unless the user asks for current evidence or a relevant dependency/platform convention may have changed.

## Research packet

1. Describe the exact user problem and product class. When style/fit is in scope, include the evidence-backed `context_depth` block from the task template: facts, hypotheses, audience task traits, risk, brand/content, technical constraints, current explicit preferences, historical experience IDs, and unknowns.
2. Enumerate targets as platform + framework + form factor + inputs. Do not use `mobile` or `desktop` as a substitute for a platform.
3. Select research kinds: `motion`, `style`, `layout`, `interaction-pattern`, `onboarding`, `iconography`, `component`, or `visual-asset`.
4. Record affected states and accessibility requirements.
5. Initialize a run from `assets/research-task-template.json`.
6. Execute query families, open primary pages or returned visual artifacts, and record provenance in the manifest.
7. Produce observed/adapted candidates plus at least one explicit rejection. For material style/layout/iconography/visual-asset/motion-language work, also produce the run-scoped Style Catalog defined in `style-intelligence.md`; attach real rendered visual evidence and keep observed patterns separate from later product fit. An honest `insufficient` result is better than a forced trend.
8. Attach the brief and use `finalize --network-mode live`; it promotes the draft only when the complete run validates. Only `grounded_proposal` may enter design exploration.

Use `fetch-source` for public HTTP(S) authority pages. It performs the request and copies the actual response, final URL, status, selected cache headers, and content hash into the run. Use `capture-source --tool <producer>` only for opened browser/MCP/authenticated-tool exports; those artifacts can support product/craft observations but cannot by themselves prove `current` or `latest`. A URL, search snippet, or handwritten hash without local evidence cannot ground a proposal.

Before delegating research, the orchestrator retains the emitted task-context and protected-snapshot hashes. A separate `$uios-research-review` receives those original values, reruns the grounded validator, opens representative artifacts, and independently reopens influential URLs/tools. This catches same-run rebasing across the role boundary. No hash stored on the same writable filesystem is a hostile-process trust root; release evidence needs CI/human attestation.

## Effort modes

- **Micro:** a local polish decision inside a frozen design language. Inspect the real UI first. When research/exploration is actually triggered, use one adapted proposal plus one rejected alternative; otherwise reuse the approved contract and do a focused regression.
- **Standard:** a new page, material redesign, new motion behavior, or style improvement. Use 2 directions and normally 4–8 opened sources across the required lanes.
- **Deep:** new product/visual language, major IA, high-cost rollout, or novel cross-platform interaction. Use 3 directions, broader shipped-flow comparison, and explicit contradiction analysis.

Upgrade Micro to Standard when the decision adds a state/action/motion/component structure, changes semantic tokens, affects more than one component or surface, spans target profiles, or invalidates the frozen reference. A one-property correction with an already-known expected value is Mechanical and does not enter research.

Stop when two consecutive query passes add no new actionable decision. Research is a fast decision input, not an open-ended calendar phase.

For material Style Catalog diversity, use the budgets in `style-intelligence.md`. Count stable vector and structural-archetype clusters, not marketing names or colorways.

## Query expansion

Create separate queries instead of one vague “best UI” search:

```text
<user job> <product class> <state> <platform> shipped app flow
<interaction or motion purpose> <platform/framework> official guidance
<component or layout problem> <platform> accessibility keyboard screen reader
<visual direction vector> <product class> recent case study implementation
<framework> <effect name> performance reduced motion current docs
```

Search by purpose before technique. “Confirm an asynchronous action without moving the CTA” is more useful than “cool button animation.” Search adjacent states and complete flows, not only hero shots.

## Required source lanes

- **Platform authority:** current official guidance/API for every target.
- **Accessibility authority:** platform or standards guidance for motion, scaling, contrast, focus/input, and assistive technology.
- **Shipped flow:** a real product flow/screen database or directly observable production product. At least one `shipped-product` source is required for a grounded material proposal.
- **Implementation/craft:** current framework docs, component registry, engineering case study, or high-quality community demonstration. At least one `implementation` or `craft` source is required; community inspiration alone does not satisfy this lane.

Use at least two independent publishers for every adopted candidate. Multiple domains owned by the same publisher count once. Search result snippets, generated summaries, and gallery thumbnails are discovery aids, not opened sources.

## Freshness

- `current` or `latest` requires a live retrieval in this run. Cache-only evidence never qualifies.
- Only the bundled HTTP fetcher creates machine-recognized live receipts. Browser/MCP/tool exports remain `tool-export` even when captured today; the independent reviewer must reopen them.
- Model memory, a scheduled snapshot, an old research run, and cache-only retrieval never prove freshness.
- Record both retrieval time and the source's published/revised time when available. Do not invent a revision date.
- When live retrieval fails, mark the run `offline` or `insufficient` and list what could not be checked.

## Synthesis

Translate sources into:

1. the user problem;
2. a reusable principle;
3. the observed source expression;
4. a distinct product expression;
5. target-native mappings;
6. accessibility and reduced-motion behavior;
7. contraindications and performance cost;
8. why it should be adapted or rejected.

Never copy brand assets, UI copy, exact composition, generated raster controls, or another system's physical tokens. Do not blend Apple, Material, Fluent, GNOME, and KDE into a visual buffet. Share product semantics and brand intent; map controls, density, icons, navigation, and motion through each active profile.

## Boundaries

Research may write only its run directory. It may not update the stable kernel, profiles, product contract, flows, tokens, approved baseline, hard gates, tests, or product source. Durable policy changes go through `$uios-refresh` as a separate human-reviewed proposal. Research status is never a usability or release verdict.

Current task evidence may be pinned by a project DirectionLock without becoming a stable global StylePack. This is how UIOS stays current on use without allowing research agents or timed jobs to rewrite the operating system silently.

Read `motion-intelligence.md` when motion is in scope, `style-intelligence.md` when visual direction is in scope, and `source-registry.md` to route sources and optional tools.
