#!/usr/bin/env python3
"""Write the build input of `headron`, the short name on the package index, from the root pyproject.toml.

`headron-software` holds the code. `headron` holds none: it requires that package at the same version and names its
two commands itself, because `uv tool install` installs only the commands the named package declares. The code
cannot move to the short name instead: `pip install -U headron-software` would install the new owner of
`atlas_cli.py` and then delete that same file with the old one.

  python scripts/frontpackage.py OUT       # writes OUT/pyproject.toml; `python -m build OUT` does the rest
  python scripts/frontpackage.py --check   # writes nothing; exit 1 when pyproject.toml lacks a field it copies

does_not_prove: that the index holds the version it requires. release.yml uploads that one first.
"""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "headron"
COMMANDS = ("headron", "headron-mcp")
SHARED = ("description", "license", "requires-python", "keywords", "classifiers")
README = """# Headron

The short name for [headron-software](https://pypi.org/project/headron-software/), which holds the code. This package
installs that one at the same version.

```sh
uv tool install headron
headron doctor
```

`pip uninstall headron` also removes the two commands from a `headron-software` you installed yourself, because both
packages declare them. To put them back:

```sh
pip install --force-reinstall --no-deps headron-software
```

[Documentation](https://headron.tech/docs.html)
"""


def front(root: Path = ROOT) -> str:
    """The front package's pyproject.toml. A field the root stops declaring is a KeyError, never a blank."""
    source = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    project = source["project"]
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    tables = {
        "project": {
            "name": NAME,
            "version": version,
            **{key: project[key] for key in SHARED},
            "dependencies": [f"{project['name']}=={version}"],
        },
        "project.readme": {"content-type": "text/markdown", "text": README},
        "project.urls": project["urls"],
        "project.scripts": {name: project["scripts"][name] for name in COMMANDS},
        "build-system": source["build-system"],
        "tool.setuptools": {"packages": []},
    }
    # A JSON string or list of strings is also TOML, and every value here is one.
    return "\n".join(
        f"[{table}]\n" + "".join(f"{json.dumps(k)} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in rows.items())
        for table, rows in tables.items()
    )


def main(argv: list[str]) -> int:
    if {"-h", "--help"} & set(argv):  # a script with no parser would RUN on --help
        print(__doc__)
        return 0
    if len(argv) != 1 or (argv[0].startswith("-") and argv != ["--check"]):
        print("usage: python scripts/frontpackage.py OUT | --check", file=sys.stderr)
        return 2
    if argv == ["--check"]:
        try:
            made = tomllib.loads(front())["project"]
        except KeyError as exc:
            print(f"FAIL  front package: pyproject.toml no longer declares {exc}")
            return 1
        print(
            f"front package: {made['name']} requires {made['dependencies'][0]} and names {', '.join(made['scripts'])}"
        )
        return 0
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    (out / "pyproject.toml").write_text(front(), encoding="utf-8")
    print(f"wrote {out / 'pyproject.toml'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
