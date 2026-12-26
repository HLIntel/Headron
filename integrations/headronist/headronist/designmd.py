"""Export foundations/tokens.css to machine-readable token formats.

tokens.css is the one source. This writes two derived views of it:

- DESIGN.md front matter (google-labs-code/design.md format, version "alpha"):
  only the YAML block between the leading `---` fences is generated; the
  prose below it is hand-written and kept as is.
- foundations/tokens.dtcg.json (W3C Design Tokens Community Group format).

`--check` exits 1 when either view drifts from tokens.css; quality_gate runs it.
"""

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKENS = "foundations/tokens.css"
DESIGN_MD = "DESIGN.md"
DTCG = "foundations/tokens.dtcg.json"

_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_DECL = re.compile(r"(--hd-[a-z0-9-]+)\s*:\s*([^;]+);")
_RGB = re.compile(r"rgb\(\s*(\d+)\s+(\d+)\s+(\d+)\s*(?:/\s*([0-9.]+))?\s*\)")
_DIM = re.compile(r"^(-?[0-9]*\.?[0-9]+)(rem|px|em)$")

# Type roles map the CSS type scale onto named DESIGN.md typography tokens.
TYPE_ROLES = (
    ("display", "display", "type-9", 700, "1.12"),
    ("headline", "display", "type-7", 700, "1.12"),
    ("title", "display", "type-6", 700, "1.2"),
    ("body", "ui", "type-4", 400, "line-body"),
    ("label", "ui", "type-2", 600, "1.3"),
    ("code", "mono", "type-3", 400, "1.5"),
)
COMPONENTS = {
    "button-primary": {
        "backgroundColor": "{colors.accent}",
        "textColor": "{colors.accent-ink}",
        "rounded": "{rounded.md}",
        "padding": "{spacing.3}",
    },
    "button-secondary": {
        "backgroundColor": "{colors.surface-raised}",
        "textColor": "{colors.text}",
        "rounded": "{rounded.md}",
        "padding": "{spacing.3}",
    },
    "card": {
        "backgroundColor": "{colors.surface}",
        "textColor": "{colors.text}",
        "rounded": "{rounded.lg}",
        "padding": "{spacing.6}",
    },
    "chip": {
        "backgroundColor": "{colors.accent-tint}",
        "textColor": "{colors.accent-strong}",
        "rounded": "{rounded.pill}",
        "padding": "{spacing.1}",
    },
    "header": {"backgroundColor": "{colors.ink}", "textColor": "{colors.text}", "height": "{spacing.header}"},
}


def _block(css, selector):
    start = css.find(selector + " {")
    if start < 0:
        raise ValueError("tokens.css has no block for " + selector)
    body_start = css.index("{", start) + 1
    return {k[5:]: v.strip() for k, v in _DECL.findall(css[body_start : css.index("}", body_start)])}


def load(root=ROOT):
    css = _COMMENT.sub("", (root / TOKENS).read_text(encoding="utf-8"))
    return {"dark": _block(css, ":root"), "light": _block(css, ':root[data-hd-theme="light"]')}


def _group(tokens, prefix):
    return {k[len(prefix) :]: v for k, v in tokens.items() if k.startswith(prefix)}


def _resolve(tokens, value):
    match = re.fullmatch(r"var\(--hd-([a-z0-9-]+)\)", value)
    return _resolve(tokens, tokens[match.group(1)]) if match else value


def _family_list(stack):
    return [part.strip().strip('"') for part in stack.split(",")]


def _typography(tokens):
    out = {}
    for name, family, size, weight, line in TYPE_ROLES:
        out[name] = {
            "fontFamily": _family_list(_resolve(tokens, tokens["font-" + family]))[0],
            "fontSize": tokens[size],
            "fontWeight": weight,
            "lineHeight": float(tokens.get(line, line)),
        }
        if name in ("display", "headline", "title"):
            out[name]["letterSpacing"] = tokens["tracking-heading"]
    return out


def design_tokens(themes):
    dark, light = themes["dark"], themes["light"]
    colors = _group(dark, "color-")
    colors["light"] = _group(light, "color-")
    spacing = _group(dark, "space-")
    spacing["header"] = dark["header-height"]
    return {
        "version": "alpha",
        "name": "Headronist",
        "description": "Navy-default design tokens for agent-built interfaces; light theme under colors.light. Source: foundations/tokens.css.",
        "colors": colors,
        "typography": _typography(dark),
        "rounded": _group(dark, "radius-"),
        "spacing": spacing,
        "components": COMPONENTS,
    }


def _leading_zero(value):
    """DESIGN.md dimensions want `0.5rem`, not the CSS shorthand `.5rem`."""
    return re.sub(r"(^|[\s(-])\.(\d)", r"\g<1>0.\2", value)


def _yaml(value, indent=0):
    pad = "  " * indent
    lines = []
    for key, item in value.items():
        if isinstance(item, dict):
            lines.append("%s%s:" % (pad, key))
            lines.extend(_yaml(item, indent + 1))
        elif isinstance(item, (int, float)):
            lines.append("%s%s: %s" % (pad, key, item))
        else:
            lines.append("%s%s: %s" % (pad, key, json.dumps(_leading_zero(item), ensure_ascii=False)))
    return lines


def front_matter(themes):
    return "---\n" + "\n".join(_yaml(design_tokens(themes))) + "\n---\n"


def render_design_md(themes, current):
    if not current.startswith("---\n"):
        raise ValueError("DESIGN.md must start with a --- front matter fence")
    end = current.index("\n---\n", 3) + len("\n---\n")
    return front_matter(themes) + current[end:]


def _color(value):
    if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        components = [round(int(value[i : i + 2], 16) / 255, 4) for i in (1, 3, 5)]
        return {"colorSpace": "srgb", "components": components, "hex": value.lower()}
    match = _RGB.fullmatch(value)
    if not match:
        raise ValueError("Unsupported color value: " + value)
    r, g, b, a = match.groups()
    out = {
        "colorSpace": "srgb",
        "components": [round(int(c) / 255, 4) for c in (r, g, b)],
        "hex": "#%02x%02x%02x" % (int(r), int(g), int(b)),
    }
    if a is not None:
        out["alpha"] = float(a)
    return out


def _dimension(value):
    match = _DIM.fullmatch(value)
    if not match:
        raise ValueError("Unsupported dimension: " + value)
    number = float(match.group(1))
    return {"value": int(number) if number.is_integer() else number, "unit": match.group(2)}


def dtcg(themes):
    dark, light = themes["dark"], themes["light"]

    def colors(tokens):
        return {k: {"$type": "color", "$value": _color(v)} for k, v in _group(tokens, "color-").items()}

    def dims(prefix):
        return {k: {"$type": "dimension", "$value": _dimension(v)} for k, v in _group(dark, prefix).items()}

    fonts = {}
    for key, stack in _group(dark, "font-").items():
        ref = re.fullmatch(r"var\(--hd-font-([a-z0-9-]+)\)", stack)
        fonts[key] = {"$type": "fontFamily", "$value": "{font.%s}" % ref.group(1) if ref else _family_list(stack)}
    typography = {}
    for name, family, size, weight, line in TYPE_ROLES:
        line_value = dark.get(line, line)
        typography[name] = {
            "$type": "typography",
            "$value": {
                "fontFamily": "{font.%s}" % family,
                "fontSize": "{type.%s}" % size[5:],
                "fontWeight": weight,
                "letterSpacing": _dimension(dark["tracking-heading"])
                if name in ("display", "headline", "title")
                else {"value": 0, "unit": "px"},
                "lineHeight": float(line_value),
            },
        }
    return {
        "$description": "Headronist design tokens, generated from foundations/tokens.css by `python -m headronist.designmd --write`. Do not edit by hand.",
        "color": dict(colors(dark), light=colors(light)),
        "font": fonts,
        "type": {
            k: {"$type": "dimension", "$value": _dimension(v)}
            for k, v in _group(dark, "type-").items()
            if k != "body-fluid"
        },
        "space": dims("space-"),
        "radius": dims("radius-"),
        "typography": typography,
    }


def outputs(root=ROOT):
    themes = load(root)
    design_path = root / DESIGN_MD
    return {
        DESIGN_MD: render_design_md(themes, design_path.read_text(encoding="utf-8")),
        DTCG: json.dumps(dtcg(themes), indent=2, ensure_ascii=False) + "\n",
    }


def check(root=ROOT):
    drift = []
    for rel, text in outputs(root).items():
        path = root / rel
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            drift.append(rel + " drifted from " + TOKENS + "; run python -m headronist.designmd --write")
    return drift


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.write:
        for rel, text in outputs().items():
            (ROOT / rel).write_text(text, encoding="utf-8")
            print("wrote " + rel)
        return 0
    drift = check()
    print(json.dumps({"ok": not drift, "errors": drift}, separators=(",", ":")))
    return 1 if drift else 0


if __name__ == "__main__":
    raise SystemExit(main())
