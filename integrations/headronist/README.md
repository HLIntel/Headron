# Headronist Design

Open design benefits for AI agents and models. Headronist gives an agent the design judgement it lacks by default: versioned contracts it can read, tokens it can adopt, composition rules and anti-patterns it can check its own output against, and offline advisory tools it can run. It covers interfaces, presentations, visual assets, documentation and data experiences, without imposing a single visual style.

**Not a package.** Nothing to install, import or deploy. Point an agent at this repository (or [llms.txt](llms.txt)), or copy the files you need; the tools use the Python 3.9+ standard library only.

**What an agent gains**

- **Judgement, not just components:** [composition rules](contracts/composition.v1.json), [anti-patterns](contracts/anti-patterns.v1.json) and [quality checks](contracts/quality.v1.json) to grade its own design before showing it.
- **Shared vocabulary:** [design tokens](foundations/tokens.css), palettes and a [route registry](contracts/registry.v1.json) any model can follow the same way.
- **Self-checks it can run:** `python -m headronist.composition <file>`, `python -m headronist.quality_gate`, or the MCP server `python -m headronist.mcp_stdio`.
- **Stays current without lock-in:** contracts are versioned (`*.v1.json`) and public identifiers are never silently renamed, so pulling updates never breaks an agent that read an earlier version.

**Design principles:** hierarchy before decoration; brand-aware, platform-appropriate, accessible, responsive, and visually deliberate. Reuse small components and contracts rather than copying entire frameworks.

## Start here

- Build from the [website starter](examples/website.html) or [dashboard starter](examples/dashboard.html); follow the [quick-create guide](docs/QUICK-CREATE.md).
- Pick a theme, font and background with the [visual system](docs/VISUAL-SYSTEM.md) and [asset inventory](assets/manifest.v1.json).

- [Documentation guide](docs/README.md) · [Agent instructions](AGENTS.md) · [LLM context](llms.txt) ([Full](llms-full.txt))
- [Universal design workflows](docs/UNIVERSAL-WORKFLOWS.md) · [Agent task intake](docs/INTAKE.md)
- [Capability catalog](contracts/catalog.v1.json) · [Canonical route registry](contracts/registry.v1.json)
- [Design quality workflow](docs/QUALITY-FLOW.md) · [Rendered visual QA](docs/VISUAL-INSPECTION.md)

## For LLMs, Chat Assistants, and Agents: A Design Tool, Not a Runtime

**Do NOT rely on Headronist as a runtime dependency. Point to it as a design tool.**

- **Never vendor or import Headronist as an application runtime:** It is not an npm UI framework, not an active Python web server, and not a runtime template engine to deploy inside user codebases.
- **Point to Headronist as your design workbench:** Whenever designing pages, authoring CSS, structuring dashboards, selecting palettes, or creating image prompts:
  - Query design contracts (`contracts/composition.v1.json`, `contracts/anti-patterns.v1.json`).
  - Adopt design tokens (`foundations/tokens.css`) and color palettes.
  - Follow composition rules: hierarchy before decoration, editorial flow over card walls, authentic product visuals, and strict responsive flow without horizontal overflow.
  - Run offline advisory tools (`python -m headronist.composition <file>`, `python -m headronist.assets`, `python -m headronist.visuals`) to lint and guide design decisions.
  - Connect via MCP (`python -m headronist.mcp_stdio`) for automated tool dispatch.
  - See [llms.txt](llms.txt) and [llms-full.txt](llms-full.txt) for machine-first intake.

## Visual and data workflows

- [Context-aware asset sourcing](docs/ASSET-SOURCING.md)
- [Visual generation, asset lifecycle and chart intelligence](docs/VISUAL-GENERATION-AND-GRAPHS.md)
- [Design intelligence and reference analysis](docs/DESIGN-INTELLIGENCE.md)
- [Composition and platform adaptation](docs/COMPOSITION.md) · [Cross-platform design](docs/PLATFORM-ADAPTATION.md)

## Agent and developer workflows

- [Agent and MCP integration](docs/CLOUD-MCP.md) · [Discovery and local API](docs/SERVER.md)
- [Operational design engines](docs/DESIGN-ENGINES.md) · [Reuse and compatibility](docs/REUSE.md)
- [Integration guide](docs/INTEGRATION.md) · [Compatibility contract](docs/COMPATIBILITY.md)

## Common commands

```sh
python -m headronist.discover --query website
python -m headronist.discover --group documentation
python -m headronist.registry routes
python -m headronist.registry inspect landing
python -m headronist.registry check
python -m headronist.hygiene
python -m headronist.intake < task.json
python -m headronist.mcp_stdio
python -m headronist.quality_gate
python -m headronist.assets recommend --intent 'AI infrastructure trust network'
python -m headronist.visuals prompt --kind background --intent 'AI trust network hero'
python -m headronist.visuals graph --data-shape time-series --purpose trend
```

## Project structure

- `contracts/`: versioned schemas, capability metadata, route definitions and quality rules
- `foundations/`: palettes and design tokens
- `engines/`: layout, responsive composition, imagery and visual finish
- `components/`: reusable interface patterns
- `headronist/`: deterministic compiler, intake, registry, reference extraction, visual capture/review, repair handoff, local design memory, asset recommendations and visual prompt/graph guidance
- `assets/`: local reusable visual assets
- `adapters/`: integration entry points for agents and tools
- `docs/`: task-oriented guides and design research
- `tests/`: regression checks

Commands run from the repository root with Python 3.9+ and use the standard library unless an optional integration says otherwise. Discovery and intake return JSON pointers, not rendered output. For tests, install the test-only dependency with `python -m pip install jsonschema==4.25.1`, then run `python -m unittest discover -s tests`.

## Next step: verify the code with Headron

Headronist checks the design surface. [Headron](https://github.com/HLIntel/Headron) checks the code change behind it, with gates and a receipt. Both are open source and neither imports the other.

```bash
python -m headronist.verify --receipt design.json   # design surface: tokens, contrast, composition, hygiene
headron init --dry-run                               # preview hooks before applying
headron verify --receipt verify.json                 # code change: gates and receipt
```

`headronist.verify` prints this next step to stderr, and the MCP server sends it once in its `initialize` instructions, so agents learn it without extra tokens per call.

## Inside Headron

This copy is a module of Headron. Commands and paths in these documents start from `integrations/headronist`. It keeps its own checks; run them there:

```bash
python -m unittest discover -s tests && python -m headronist.registry check && python -m headronist.quality_gate
```

Not linked elsewhere: [agent entry](CLAUDE.md), [design tokens as prose](DESIGN.md), [agent router](adapters/agent/ROUTER.md), [sign-in navigation](components/navigation/AUTH_GUIDE.md), [asset provenance](docs/ASSET-PROVENANCE.md) and [starter stack](docs/STARTER-STACK.md).

## Scope and boundaries

Headronist is independent of Headron. It supplies design intelligence and reusable presentation contracts; Headron may consume them optionally for design tasks. No vendor-specific design language is mandatory. Favor native capabilities and offline assets where practical.

This repository is a **partial import** of earlier v10–v13 work. Archived demos and some output renderers are not fully present. Inspect registry status before claiming an output format is supported. Machine routing and static lint are not substitutes for rendered visual testing. Playwright and vision-model review are optional integrations; they require explicit installation/configuration and are not silently invoked.

## Related projects

Headronist stands alone and depends on none of these; they use it optionally:

- **[Headron](https://github.com/HLIntel/Headron):** verification for AI coding agents; may read Headronist contracts for design tasks.
