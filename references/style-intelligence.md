# Style Intelligence v0.5

UI Quality OS resolves art direction from evidence; it does not select a named trend and repaint every product. Read `../assets/style-taxonomy.json` for stable axes, original baseline StylePacks, and task-topology ExperienceTemplates.

## Four inputs, kept separate

1. **ContextProfile** — current conversation, product facts, jobs, audience capability and environment, risk, content shape, brand evidence, existing components, targets, inputs, locales, accessibility, constraints, hypotheses, and unknowns.
2. **ExperienceTemplate** — IA, flow, screen/state topology, first-run/expert paths, recovery, and adaptive behavior. It has no palette or brand skin.
3. **StylePack** — visual, motion, imagery, icon, type, geometry, material, and interaction grammar. It has no product semantics.
4. **PlatformProfile** — the native dialect for controls, navigation, density, command placement, focus/input, materials, accessibility, and motion.

Resolve one dominant StylePack, no more than two compatible influences, one shared product kernel, and one native profile per target. Never blend style names into an untraceable buffet.

## Stable axes, volatile labels

Express directions as numeric vectors over stable axes: density, expressiveness, warmth, playfulness, formality, novelty, ornament, material depth, type contrast, motion energy, content focus, and platform fidelity. Labels such as “bento,” “editorial,” or a year-specific material name are discovery aliases, not stable enum values or proof of quality.

The packaged taxonomy contains original abstract recipes, not copied layouts or assets. A task-time Style Catalog records currently observed visual languages, layout archetypes, interaction compositions, motion languages, and asset languages with provenance, freshness, license, suitability, and contraindications. It observes; it does not pick the winner.

## Evidence-driven fit

Build the ContextProfile before searching for a style. Separate facts from hypotheses and attach evidence or explicit unknowns. Describe audience through task-relevant traits—domain skill, product familiarity, task frequency, urgency, emotional context, environment, device/input, language, and accessibility—not demographic stereotypes.

Resolve preferences in this order:

1. the user's explicit current request;
2. the current project direction approved by the user;
3. independently verified project outcomes;
4. repeated cross-project preference evidence;
5. old or raw local feedback;
6. external trend signals.

Historical experience remains separately labeled and never satisfies freshness or authority. A contradiction overrides this direction without deleting the old event.

When enough ledger evidence exists, derive a rebuildable `uios.preference-profile/v0.4` projection using `schemas/preference-profile.schema.json`. It stores facet polarity, strength, confidence, scope, support, counterevidence, time, decay, and status. It is a bounded input to Style Fit, never a replacement for raw events, current context, live research, or human selection.

For each candidate record `why_fit`, `why_not`, hard gates, trade-offs, unknowns, target mappings, source IDs, experience IDs, and rejected influences. Hard gates include accessibility, safety, native feasibility, performance, and license. Soft judgments include task clarity, audience, brand, content, and differentiation. Do not auto-select by one total score.

## Diversity and stopping

For material exploration, require structural diversity rather than palette swaps:

- **Micro:** three catalog entries across at least two vector clusters; one adapted proposal.
- **Standard:** six entries, three clusters, two layout archetypes, and two rendered directions.
- **Deep:** ten entries, five clusters, three layout archetypes, and three rendered directions.

Prose alone never narrows this budget. The only reduced material path is a verified `approved_direction_extension`: a new `uios.design-context/v0.5` must bind a fully valid frozen parent DirectionLock and its human selection, exact parent hashes and direction signature, content-addressed current human approval for the named delta, an unchanged-artifact reuse map, affected flows/cells, current delivery targets, and explicit deferred targets. When the delta declares no new visual language or layout archetype and every authored candidate preserves the parent direction signature, the fixed repeat-exploration budget is one current catalog entry, one cluster, one layout archetype, and one rendered direction. This reduction removes redundant A/C invention only; current research and review, new/changed state designs, executable interaction, fidelity, accessibility, native feasibility, license, safety, and performance gates remain unchanged.

Any missing/stale parent, hash, approval, reuse mapping, target matrix, or direction signature fails closed to the ordinary mode budget and full target coverage. A declared or detected visual-language/layout-direction change uses the full mode budget. Never downgrade the mode to obtain a smaller budget. Stop after two query rounds add no material cluster. Mechanical repair does not enter this path.

## Freshness without blind cron updates

Refresh volatile intelligence at material `on_use`, when the user requests current/latest, when a source hash/version changes, after a major platform/framework/design-tool update, when a selected source is superseded, or when verified outcomes contradict a pack. A TTL is only a backstop.

The pipeline is `live retrieval → receipt/hash → semantic diff → authority classification → abstract traits → run-scoped catalog → license/anti-copy checks → review`. Current run evidence may shape and freeze the project direction immediately. It must not silently rewrite the packaged taxonomy, stable kernel, tokens, or approved baseline. Durable catalog promotion remains a `$uios-refresh` candidate with live evidence, regression, user approval, and rollback.

## Anti-pastiche and asset rules

- Extract principles, then create a different product expression.
- Never transfer third-party brand assets, copy, exact composition, proprietary component geometry, or physical tokens.
- Reusable packs store abstract traits, URLs, receipts, minimal quotations, and license status—not third-party screenshots or paywalled visual libraries.
- Use native/system icons or the product's licensed vector family for controls. Custom imagery must carry brand, explanation, onboarding, or empty-state meaning.
- Image generation may create mood or original illustrations; it may not become routine controls, rasterized text, or the design handoff source.
- Sanitize secrets, PII, customer payloads, and private paths before calling external design tools.

## Cross-platform expression

Keep shared product meaning, brand intent, priority, states, action identity, and semantic tokens. Resolve layout topology, navigation containers, concrete density, control provider, icon source, input/focus treatment, materials, and motion through each target profile. Coherence is shared intent plus native mapping—not pixel identity.
