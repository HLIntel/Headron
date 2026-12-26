# Cross-Platform Design Adaptation

*Design foundations · Tags: mobile, tablet, desktop, adaptive layouts · [Documentation index](README.md)*

Headronist is not a Google, Apple, or GitHub skin. Translate the most useful interaction principles to the target medium while preserving the user's brand.

Google Material Design: use adaptive layouts, explicit states, token semantics, and responsive component behavior where appropriate.

Apple Human Interface Guidelines: use content-first hierarchy, safe areas, readable dynamic type, native platform behavior, and motion accessibility.

GitHub Primer: use compact information architecture, readable technical content, semantic colors, accessible focus and controls, and maintainable design documentation.

Choose based on the output: web landing pages prioritize editorial composition; applications prioritize interaction semantics; presentations prioritize narrative pacing; technical documentation prioritizes scanability and code readability. Do not force one visual style across all mediums.

## Agent workflow

1. Receive a bounded machine-readable task.
2. Determine medium, audience, platform, content density and brand.
3. Select composition and target-specific conventions.
4. Resolve reusable tokens and components through the registry.
5. Produce native artifacts using available tools.
6. Validate responsiveness, text hierarchy, accessibility and actual output.
7. Report only executed checks; distinguish guidance from renderers.

## Web and phone checks

Design Intake returns these check ids for `web`, `website` and `mobile` tasks, and for any task with `"viewport": "mobile"`. They are work to do, not results.

| Check id | Do this | How to see it fail |
|---|---|---|
| `whole-page-swap` | Let a new page replace the old one in one frame. Do not turn on cross-document `@view-transition` for whole pages: the browser draws the old page over the new one while it fades. | Tap between pages quickly, then on a slow connection. Any text showing through is ghosting. |
| `keyboard-open-and-close` | Keep the input visible while the keyboard is open. When it closes, return the frame to full height as soon as `innerHeight` is back. Paint the page background on `html`. | Open the keyboard, tap away, and repeat. Record the screen: the gap lasts well under a second. |
| `safe-area-insets` | Add `viewport-fit=cover` to the viewport meta, then pad fixed bars with `env(safe-area-inset-*)`. Without `viewport-fit=cover` iOS keeps the page inside the safe area and the insets do nothing useful. | Check a notched phone upright and on its side. |
| `touch-targets` | Give each control a 44px target. `.hd-touch` sets it. | Measure the rendered box, not the icon. |
| `input-focus-zoom` | Give inputs, selects and textareas a font size of at least 16px. iOS Safari zooms the page when a smaller one takes focus. Do not block zoom to hide it. | Focus each field on an iPhone or iOS Simulator. |

### The keyboard gap

iOS Safari can restore `innerHeight` and the scroll position before `visualViewport` reports the change. A fixed frame that follows `visualViewport` alone then stays short or shifted, and the bare page shows behind it. In one iOS Simulator run the delay was about half a second; treat that as an observation, not a constant.

- While an input has focus, follow `visualViewport`.
- After focus leaves, compare `innerHeight` with the tallest value seen at this width. Once it is back, use full height and zero offset, whatever `visualViewport` still says.
- Re-check on each animation frame for about a second after focus leaves, because the page can return without an event.
- Leave the layout alone while the user is pinch-zoomed.

Chrome's phone emulation has no software keyboard and did not show this gap. Test on an iPhone, or on the iOS Simulator with the software keyboard turned on.

### Check the source

`python -m headronist.composition page.html` flags three of these from text: `viewport-follow-gap`, `page-crossfade-ghosting` and `safe-area-without-cover`. It accepts a CSS or JavaScript file too, and does not fetch linked files. Each warning carries its remedy from `contracts/anti-patterns.v1.json`. A clean result does not replace the device check.

No remote SDK or vendor assets required. Reference systems are design research, not dependencies or licenses to reuse protected material.

Sources:
- https://m3.material.io/
- https://developer.apple.com/design/human-interface-guidelines/
- https://primer.style/
