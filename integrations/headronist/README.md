# Headronist

**Check an interface for measurable mistakes before you call it finished.** Headronist is the design module of
[Headron](https://github.com/HLIntel/Headron). It measures a page's contrast, tap targets, line height and small-screen width,
and gives a coding agent design rules, tokens and starter pages to build from. It is open source, runs offline
and needs no API key.

## Check a page

Install the command with the [Headron quickstart](https://github.com/HLIntel/Headron#quickstart), then pass the colors, HTML and CSS:

```console
$ headron design quality_check --args '{"foreground":"#9aa0a6","background":"#ffffff","html":"<button>Pay</button>","css":"button{width:900px}"}'
"ok": false
"errors": [
  "input.html: fixed width 900px exceeds smallest required viewport 320px",
  "input.html: missing responsive viewport meta tag",
  "contrast 2.641:1 is below WCAG AA 4.5:1 for normal text; it also fails the large-text floor"
]
```

The output above is shortened. Read `ok`, not the exit code: the command exits `0` whenever the check itself ran.
On first use outside a checkout, the command downloads the matching Headron release and verifies it.

| Command | What it tells you |
| :--- | :--- |
| `headron design quality_check` | measured problems in the colors, HTML and CSS you pass |
| `headron design composition_check` | advice on repeated cards, labels and effects; never a pass |
| `headron design inspect --args '{"route":"landing"}'` | the files and rules for one kind of page |
| `headron design` | every design tool and the arguments it takes |
| `headron design --verify` | whether Headronist itself is intact, not whether your page is good |

## What these checks cannot prove

- They read source text. They do not open a browser, so layout, focus order and motion need a [rendered review](docs/VISUAL-INSPECTION.md) and a person.
- `headron design --verify` reports its own browser check as `NOT RUN`. A check that never ran is never shown as a pass.
- A clean result means none of the listed mistakes was found. It does not mean the page is accessible or good.
- Image prompts and chart advice are text. Headronist does not call an image model or draw the chart.
- Some older demos and output formats are not included. The [route registry](contracts/registry.v1.json) gives the status of each.

## Then check the code

A page can measure well and still break the build. Headron checks the code change and writes a receipt:

```bash
headron verify --receipt ../verify.json
```

## Build with it

- **Start from a page:** [website](examples/website.html) · [dashboard](examples/dashboard.html) · [quick-create guide](docs/QUICK-CREATE.md)
- **Choose a look:** [visual system](docs/VISUAL-SYSTEM.md) · [tokens](foundations/tokens.css) · [assets](assets/manifest.v1.json) · [asset sourcing](docs/ASSET-SOURCING.md)
- **Follow the rules:** [composition](contracts/composition.v1.json) · [anti-patterns](contracts/anti-patterns.v1.json) · [quality](contracts/quality.v1.json) · [quality workflow](docs/QUALITY-FLOW.md)
- **Plan the work:** [task intake](docs/INTAKE.md) · [workflows](docs/UNIVERSAL-WORKFLOWS.md) · [images and charts](docs/VISUAL-GENERATION-AND-GRAPHS.md) · [other platforms](docs/PLATFORM-ADAPTATION.md)

Copy the tokens and patterns you need into your project. Headronist is a design tool, not a runtime dependency or a UI framework.

## Connect an agent

Point it at [llms.txt](llms.txt) ([full version](llms-full.txt)), or use the [MCP and hosting guide](docs/CLOUD-MCP.md).
Agents working in this folder start with [AGENTS.md](AGENTS.md).

## Work on Headronist

This folder is part of Headron. Its Python tools use only the standard library unless a guide says otherwise. From `integrations/headronist`:

```bash
python -m headronist.discover --query website
python -m pip install jsonschema==4.25.1   # needed by the tests only
python -m unittest discover -s tests && python -m headronist.registry check && python -m headronist.quality_gate
```

`contracts/` holds versioned rules, `headronist/` the tools, `components/` and `engines/` reusable patterns, and `tests/` the checks.
Headron runs these tools through `headron design`; Headronist does not import Headron.

[Documentation](docs/README.md) · [Capabilities](contracts/catalog.v1.json) · [Integration](docs/INTEGRATION.md) · [Compatibility](docs/COMPATIBILITY.md) · [Design engines](docs/DESIGN-ENGINES.md) · [Design rules](docs/DESIGN-INTELLIGENCE.md) · [Composition guide](docs/COMPOSITION.md) · [Local API](docs/SERVER.md) · [Reuse](docs/REUSE.md)

Not linked elsewhere: [agent entry](CLAUDE.md), [design tokens as prose](DESIGN.md), [agent router](adapters/agent/ROUTER.md), [sign-in navigation](components/navigation/AUTH_GUIDE.md), [asset provenance](docs/ASSET-PROVENANCE.md) and [starter stack](docs/STARTER-STACK.md).
