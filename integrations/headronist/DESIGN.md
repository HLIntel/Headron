---
version: "alpha"
name: "Headronist"
description: "Navy-default design tokens for agent-built interfaces; light theme under colors.light. Source: foundations/tokens.css."
colors:
  ink: "#08111f"
  ink-soft: "#101d31"
  surface: "#0c1626"
  surface-raised: "#13233a"
  line: "rgb(157 187 228 / 0.18)"
  line-strong: "rgb(157 187 228 / 0.34)"
  text: "#f5f8ff"
  text-muted: "#aebdd2"
  text-subtle: "#8093ad"
  accent: "#a9c9ff"
  accent-strong: "#d7e6ff"
  accent-ink: "#071321"
  accent-tint: "rgb(169 201 255 / 0.14)"
  ok: "#3ecf7a"
  ok-tint: "rgb(62 207 122 / 0.14)"
  warn: "#f5b83d"
  warn-tint: "rgb(245 184 61 / 0.14)"
  danger: "#f08a78"
  danger-tint: "rgb(240 138 120 / 0.14)"
  light:
    ink: "#ffffff"
    ink-soft: "#f4f5f7"
    surface: "#ffffff"
    surface-raised: "#f4f5f7"
    line: "#d6dce5"
    line-strong: "#858d9b"
    text: "#0b1220"
    text-muted: "#3b4454"
    text-subtle: "#5c6575"
    accent: "#1d4ed8"
    accent-strong: "#1a43b8"
    accent-ink: "#ffffff"
    accent-tint: "#e6edfc"
    ok: "#0f7b3f"
    ok-tint: "#e8f7ee"
    warn: "#8a5a00"
    warn-tint: "#fdf4e3"
    danger: "#c22a2a"
    danger-tint: "#fbeaea"
typography:
  display:
    fontFamily: "system-ui"
    fontSize: "3.25rem"
    fontWeight: 700
    lineHeight: 1.12
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "system-ui"
    fontSize: "2rem"
    fontWeight: 700
    lineHeight: 1.12
    letterSpacing: "-0.025em"
  title:
    fontFamily: "system-ui"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  body:
    fontFamily: "system-ui"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "system-ui"
    fontSize: "0.8125rem"
    fontWeight: 600
    lineHeight: 1.3
  code:
    fontFamily: "ui-monospace"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  sm: "0.5rem"
  md: "0.75rem"
  lg: "1.25rem"
  pill: "9999px"
spacing:
  1: "0.25rem"
  2: "0.5rem"
  3: "0.75rem"
  4: "1rem"
  5: "1.25rem"
  6: "1.5rem"
  7: "2rem"
  8: "3rem"
  9: "4rem"
  10: "6rem"
  header: "4.5rem"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.accent-ink}"
    rounded: "{rounded.md}"
    padding: "{spacing.3}"
  button-secondary:
    backgroundColor: "{colors.surface-raised}"
    textColor: "{colors.text}"
    rounded: "{rounded.md}"
    padding: "{spacing.3}"
  card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.lg}"
    padding: "{spacing.6}"
  chip:
    backgroundColor: "{colors.accent-tint}"
    textColor: "{colors.accent-strong}"
    rounded: "{rounded.pill}"
    padding: "{spacing.1}"
  header:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.text}"
    height: "{spacing.header}"
---

<!-- The front matter above is generated from foundations/tokens.css by
     `python -m headronist.designmd --write`. Edit the CSS, never the YAML.
     The prose below is hand-written. -->

## Overview

Headronist is a calm, technical, evidence-first visual identity for interfaces that agents build: product sites, documentation, dashboards and workbenches. It reads as an instrument rather than an advertisement. Navy ink is the default ground, with one cool accent and plain status colors. A light theme and accent swaps (`data-hd-theme`, `data-hd-palette`, `data-hd-accent`) change values, never token names.

Hierarchy comes before decoration. Typography, spacing and real product content carry the page. Gradients, glow and ornament are opt-in, and rarely right.

## Colors

- **ink / ink-soft:** page ground and the slightly lifted band behind grouped content.
- **surface / surface-raised:** panels and the controls that sit on them. Raise with one step, not with shadow.
- **line / line-strong:** hairlines and dividers. Strong lines are for inputs and focus-adjacent edges only.
- **text / text-muted / text-subtle:** primary copy, secondary copy, metadata. Never put body copy in subtle.
- **accent / accent-strong / accent-ink / accent-tint:** one action color. Accent-ink is the text color on an accent fill. Tint marks selection.
- **ok / warn / danger (+ tint):** state only, never decoration. Always pair color with a word or icon.

Text and accent pairs meet WCAG AA in both themes. Check any new pair with `python -m headronist.quality_gate` or the `design_quality_check` contrast input.

## Typography

System faces only, so nothing is fetched and every OS renders a well-hinted face. Roles: `ui` (system sans), `display` (defaults to ui), `editorial` and `readable` (transitional serifs for long-form), `humanist`, `geometric`, `mono`/`code`. Opt-in pairings on `<html data-hd-type="editorial|humanist|geometric|technical">` swap display and UI together.

Headings use tight tracking and balanced wrapping. Body copy uses a fluid size between 15 and 17px with 1.55 line height and pretty wrapping. Use numerals in mono with tabular figures for data.

## Layout

The spacing scale uses a 4px base with ten steps (`spacing.1` to `spacing.10`). Primitives use only scale steps for gap, padding and margin. Content is set at a readable measure (headlines about 17ch, body 60–75ch). Layouts flow from one column on narrow screens without horizontal overflow, and survive 200% zoom and long text. The sticky header is `spacing.header` tall.

## Elevation & Depth

The interface is flat by default. Depth comes from surface steps and hairlines. Shadows (`--hd-shadow-xs`, `--hd-shadow-md`) are reserved for overlays that float above content: menus, dialogs and popovers. Shadow blobs and glow are not used.

## Shapes

Corners: `rounded.sm` for inputs and small controls, `rounded.md` for buttons and panels, `rounded.lg` for feature surfaces, `rounded.pill` for chips and tags. Keep one radius per nesting level, with the inner radius at or below the outer.

## Motion & Micro-interaction

Motion is off by default (`contracts/motion.v1.json`). Subtle mode allows 120–400ms transitions for hover, reveal and crossfade. Meaning never depends on motion. `prefers-reduced-motion` disables smooth scroll and reveals. There is no autoplay audio and no continuous motion.

## Voice & Content Strategy

Plain, specific and verifiable. Lead with what the reader gains, then the evidence. Use one idea per heading, short sentences and real product names and numbers. Avoid hype adjectives, emoji, redundant badges and filler such as "seamless" or "revolutionary".

## Components

Reusable patterns live in `components/` and bind only to these tokens: navigation, header and tabs (`components/navigation/`), hero, blocks, dashboard and multi-view workbench (`components/primitives/`). Starters: `examples/website.html`, `examples/dashboard.html`, `examples/workspace.html`. The YAML above names the base button, card, chip and header roles.

## Do's and Don'ts

- **Do** lead with direct content and an authentic product visual. **Don't** open with a generic hero over a stock gradient.
- **Do** group related items in editorial flow. **Don't** build a wall of identical cards.
- **Do** use one accent for action. **Don't** color decoration with status colors.
- **Do** test narrow screens, 200% zoom, keyboard focus and reduced motion. **Don't** claim visual correctness from static lint alone.
- **Do** run `python -m headronist.composition <file>` and `python -m headronist.quality_gate` before showing work. **Don't** treat their advice as screenshot or accessibility proof.
