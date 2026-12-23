#!/usr/bin/env python3
"""doctor — can THIS machine run each instrument, and what does it cost when one cannot?

WHY THIS EXISTS (v1.3.1). Every other instrument here answers a question about the repository.
None answered the question asked first by anyone — human, agent or CI runner — arriving in a fresh
checkout: *what can I actually run?* Without it the failure mode is the worst kind: a missing
optional dependency makes an instrument do nothing, and doing nothing looks exactly like finding
nothing. `ghaudit` with no `gh` on PATH refuses loudly by design; the point of this file is that
you learn it in one call, before you plan around the answer.

REQUIRED versus OPTIONAL is a real distinction and it is printed, not implied:
  REQUIRED  the contract cannot run without it — the exit code is non-zero.
  OPTIONAL  something narrower cannot run. The exit code stays 0 and the LINE NAMES what is lost,
            because a warning that does not say what it costs gets read as noise.

  python scripts/doctor.py           # a table, and an exit code
  python scripts/doctor.py --json    # the same as a record

BLIND SPOT, AND ITS OWNER: this proves a tool RESOLVES and answers a version flag. It does not
prove the version is new enough for a given pack, and it says nothing about the 29 language
toolchains — that is `packprobe.py --mode smoke`, which runs them pack by pack.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from atlascore import strict_yaml, text_of

ROOT = Path(__file__).resolve().parents[1]
PROBE_TIMEOUT = 10


def _run(argv: list[str]) -> tuple[bool, str]:
    try:
        done = subprocess.run(
            argv, capture_output=True, encoding="utf-8", errors="replace", timeout=PROBE_TIMEOUT, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, exc.__class__.__name__
    said = (done.stdout or done.stderr).strip().splitlines()
    return done.returncode == 0, (said[0][:58] if said else "exited 0 and said nothing")


def _required_python() -> str:
    match = re.search(r'requires-python\s*=\s*">=([\d.]+)"', text_of(ROOT / "pyproject.toml"))
    return match.group(1) if match else "3.11"


def installed_cli() -> tuple[list[str], str, str]:
    """(launchers on PATH, the contract the installed CLI reports, the tool root an uninstall must remove).

    MEASURED 3.37.0: the installed launcher reported contract 3.35.0 against a 3.37.0 checkout — two
    versions of silent drift, an installed command answering questions about rules it does not have.
    `install_footprint` has bounded the wheel's SIZE since 3.7.0 and nothing bounded its LIFECYCLE.

    IT SPAWNS ONE SUBPROCESS, AND ONLY HERE. `findings()` is reached by the `doctor` command, never
    by `atlas.py check` — a probe on the check path would run once per planted case, 205 times a
    suite, which is how a diagnostic becomes the cost it was measuring.
    """
    launchers = []
    for directory in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(directory) / "headron"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            launchers.append(str(candidate))
    if not launchers:
        return [], "", ""
    reported, root = "", ""
    try:
        done = subprocess.run([launchers[0], "commands", "--json"], capture_output=True, timeout=60, check=False)
        reported = str(json.loads(done.stdout.decode() or "{}").get("version") or "")
    except (OSError, ValueError, subprocess.SubprocessError):
        reported = ""
    # The interpreter in the launcher's shebang names the environment an uninstall must remove; a
    # launcher whose environment cannot be named is an uninstall that leaves an orphan behind.
    try:
        first = text_of(Path(launchers[0]), errors="replace").splitlines()[0]
        if first.startswith("#!"):
            interpreter = Path(first[2:].strip().split()[0])
            root = str(interpreter.parent.parent) if interpreter.name.startswith("python") else ""
    except (OSError, IndexError):
        root = ""
    return launchers, reported, root


def installed_drift(launcher: str) -> list[str]:
    """What the installed CLI's CONTRACT differs from this checkout on, read through agreement.lock.

    WHY (3.49.0). The version string is a rendering: an editable install pointed at another checkout
    reported this VERSION while answering from different rules, and a version bump with no rule
    change forced a reinstall for nothing. The lock is the identity; a lock that cannot be read is
    one finding, never an empty — clean-looking — diff."""
    from agreement import lock_drift

    try:
        done = subprocess.run([launcher, "agreement", "--lock"], capture_output=True, timeout=120, check=False)
        return lock_drift(json.loads(done.stdout.decode() or "{}"))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return [f"installed lock NOT READ: {error}"]


def refresh_install(trees: list[str], version: str) -> None:
    """Re-point the installed CLI at the default branch IN PLACE: one environment, overwritten, never a second.

    DRIFT FOLLOWS EVERY UPDATE (3.37.0 measured an install two versions stale). An editable install tracks the
    checkout's code, but not new entry points or dependencies, so a VERSION mismatch reinstalls with --force.
    """

    launchers, reported, _root = installed_cli()
    if not launchers or not trees:
        print("  ok  no installed headron to keep current" if not launchers else "  note no default-branch worktree")
        return
    if len(launchers) > 1:
        print(f"  FAIL {len(launchers)} headron launchers on PATH ({', '.join(launchers)}) — remove all but one")
    drift = installed_drift(launchers[0])
    if reported == version and not drift:
        print(f"  ok  installed headron reports {version}, contract lock identical")
        return
    done = subprocess.run(
        [shutil.which("uv") or "uv", "tool", "install", "--force", "--editable", trees[0]],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=600,
    )
    print(
        f"  {'ok ' if done.returncode == 0 else 'FAIL'} reinstalled headron in place: {reported or 'unknown'} -> {version}"
    )


def _cwd_row(cwd: str, home: str | None = None) -> dict:
    """The directory an agent would be handed from here: a tree-sized one is charged on every turn."""
    from agentpolicy import dispatch_cwd

    refused = dispatch_cwd(cwd, home)
    return {
        "capability": "working directory",
        "required": False,
        "ok": not refused,
        "measured": refused[0] if refused else f"{cwd} is one project, not a container of trees",
        "costs_if_absent": "an agent dispatched here snapshots the whole tree on every turn — pass a project directory",
    }


def _hooks_row(cwd: str) -> dict | None:
    """A repository that ships .githooks refuses nothing in a clone whose core.hooksPath does not point at them."""
    top = subprocess.run(
        ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=PROBE_TIMEOUT,
    )
    if top.returncode != 0 or not (Path(top.stdout.strip()) / ".githooks").is_dir():
        return None
    got = subprocess.run(
        ["git", "-C", cwd, "config", "core.hooksPath"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=PROBE_TIMEOUT,
    )
    hooks = got.stdout.strip()
    if hooks == ".githooks":
        measured = "core.hooksPath is .githooks"
    elif not hooks:
        measured = "core.hooksPath is unset: run `git config core.hooksPath .githooks`"
    else:
        measured = f"core.hooksPath is {hooks}, not .githooks"
    return {
        "capability": "git hooks",
        "required": True,
        "ok": hooks == ".githooks",
        "measured": measured,
        "costs_if_absent": "a red commit or landing is accepted here: .githooks never runs in this clone",
    }


def _bytes(root: Path) -> int:
    if not root.is_dir():
        return 0
    return sum(path.lstat().st_size for path in root.rglob("*") if path.is_file() and not path.is_symlink())


def _state_row(budgets: dict) -> dict:
    """Every store headron writes outside a checkout, in bytes, against atlas.yaml/state_budgets.

    WHY (3.59.0). Each writer bounds itself — the field ledger by month and byte cap, the release cache by
    count, the App's done heads by age — but nothing summed them, and no writer sees a file it did not
    write: at 3.59.0, 26.9 MB of the 30 MB under ~/.headron was another tool's sqlite in field/. This row
    is the alarm that a bound failed, never a purge; a store with no declared budget is refused, not passed.
    """
    from atlascore import headron_home
    from githubapp import state_root

    # Same cache root as atlas_cli.release_cache(), computed directly so doctor never imports the CLI launcher.
    cache_dir = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache", "headron")
    stores = {"headron_home": headron_home(), "release_cache": cache_dir, "github_app": state_root()}
    sizes = {name: _bytes(path) for name, path in stores.items()}
    over = [n for n, size in sizes.items() if n not in budgets or size > int(budgets[n])]
    field = headron_home() / "field"
    owned = re.compile(r"\d{4}-\d{2}\.jsonl|archive|headline\.json")  # headline.json: agents.headline_mark()
    foreign = sorted(p.name for p in field.iterdir() if not owned.fullmatch(p.name)) if field.is_dir() else []
    shown = ", ".join(f"{n} {sizes[n] / 1e6:.1f}/{int(budgets.get(n, 0)) / 1e6:.0f} MB" for n in stores)
    return {
        "capability": "state footprint",
        "required": False,
        "ok": not over and not foreign,
        "measured": shown + (f"; foreign in {field}: {', '.join(foreign)}" if foreign else ""),
        "costs_if_absent": f"over or without a budget: {', '.join(over) or 'none'}; a foreign file is no headron "
        "writer's, so no headron bound ever removes it — move it to the tool that wrote it",
    }


def findings() -> list[dict]:
    """One row per capability: name, whether it is required, what was measured, what is lost."""
    rows: list[dict] = [_cwd_row(os.getcwd())]
    hooks = _hooks_row(os.getcwd())
    if hooks is not None:
        rows.append(hooks)

    want = _required_python()
    have = platform.python_version()
    rows.append(
        {
            "capability": "python",
            "required": True,
            "ok": tuple(int(p) for p in have.split(".")[:2]) >= tuple(int(p) for p in want.split(".")[:2]),
            "measured": f"{have} (pyproject requires >={want})",
            "costs_if_absent": "nothing here runs",
        }
    )

    try:
        import yaml  # noqa: F401

        yaml_ok, yaml_said = True, f"PyYAML {getattr(yaml, '__version__', 'unknown')}"
    except ImportError:
        yaml_ok, yaml_said = False, "not importable — pip install -r scripts/requirements.txt"
    rows.append(
        {
            "capability": "pyyaml",
            "required": True,
            "ok": yaml_ok,
            "measured": yaml_said,
            "costs_if_absent": "atlas.py, packprobe and every manifest reader refuse",
        }
    )

    git_ok, git_said = _run(["git", "--version"]) if shutil.which("git") else (False, "not on PATH")
    rows.append(
        {
            "capability": "git",
            "required": True,
            "ok": git_ok,
            "measured": git_said,
            "costs_if_absent": "the contract falls back to walking the tree, so ignored files enter its roster",
        }
    )

    gh_ok, gh_said = _run(["gh", "--version"]) if shutil.which("gh") else (False, "not on PATH")
    if gh_ok:
        authed, _ = _run(["gh", "auth", "status"])
        gh_said += " (authenticated)" if authed else " (NOT authenticated — gh auth login)"
        gh_ok = authed
    rows.append(
        {
            "capability": "gh",
            "required": False,
            "ok": gh_ok,
            "measured": gh_said,
            "costs_if_absent": "ghaudit.py cannot compare the live GitHub controls; it refuses rather than reporting",
        }
    )

    ruff_ok, ruff_said = _run(["ruff", "--version"]) if shutil.which("ruff") else (False, "not on PATH")
    rows.append(
        {
            "capability": "ruff",
            "required": False,
            "ok": ruff_ok,
            "measured": ruff_said,
            "costs_if_absent": "direct ruff commands cannot run; the done-set uses its pinned linter via uvx",
        }
    )

    try:
        import importlib.metadata

        import jsonschema  # noqa: F401

        try:
            js_ver = importlib.metadata.version("jsonschema")
        except Exception:
            js_ver = getattr(jsonschema, "__version__", "unknown")
        js_ok, js_said = True, f"jsonschema {js_ver}"
    except ImportError:
        js_ok, js_said = False, "not importable"
    rows.append(
        {
            "capability": "jsonschema",
            "required": False,
            "ok": js_ok,
            "measured": js_said,
            "costs_if_absent": "atlas_test.py skips the independent cross-check of this repo's own validator, "
            "by name, and says so",
        }
    )

    # The instrument roster is READ from atlas.yaml, never listed here: a second copy would narrow
    # the moment an instrument is added beside it.
    if yaml_ok:
        atlas = strict_yaml(text_of(ROOT / "atlas.yaml"), "atlas.yaml") or {}
        declared = atlas.get("instruments") or {}
        missing = [name for name, spec in declared.items() if not (ROOT / str(spec.get("script"))).exists()]
        rows.append(
            {
                "capability": "instrument files",
                "required": True,
                "ok": not missing,
                "measured": f"{len(declared) - len(missing)}/{len(declared)} present",
                "costs_if_absent": f"declared but absent: {', '.join(missing)}" if missing else "—",
            }
        )
        rows.append(_state_row(atlas.get("state_budgets") or {}))
    # THE INSTALL LIFECYCLE. Two rows, because "is it installed" and "can it be removed cleanly" are
    # different questions and only one of them is usually asked.
    launchers, reported, tool_root = installed_cli()
    here = text_of(ROOT / "VERSION").strip()
    if launchers:
        drift = installed_drift(launchers[0])
        agrees = bool(reported) and reported == here and not drift
        rows.append(
            {
                "capability": "installed headron",
                "required": False,
                "ok": len(launchers) == 1 and agrees,
                "measured": (
                    f"{len(launchers)} launcher(s) on PATH; installed reports "
                    f"{reported or 'NOT MEASURED'}, this checkout is {here}"
                    + (f"; contract differs on {len(drift)}: {', '.join(drift[:6])}" if drift else "")
                ),
                "costs_if_absent": (
                    "an installed command answering from a STALE atlas — its verdicts "
                    "describe a contract this checkout no longer has, and nothing in "
                    "either one says so"
                    if not agrees
                    else "more than one launcher on PATH — which atlas answers depends on "
                    "PATH order, which is not a declaration"
                ),
            }
        )
        rows.append(
            {
                "capability": "uninstall footprint",
                "required": False,
                "ok": bool(tool_root),
                "measured": f"launcher {launchers[0]}"
                + (f", environment {tool_root}" if tool_root else ", environment NOT RESOLVED"),
                "costs_if_absent": (
                    "the launcher can be deleted and its environment cannot be named, "
                    "so an uninstall leaves an orphan that still answers on PATH"
                ),
            }
        )
    else:
        rows.append(
            {
                "capability": "installed headron",
                "required": False,
                "ok": True,
                "measured": "not installed — this checkout is the only atlas here",
                "costs_if_absent": "nothing; an absent install cannot drift",
            }
        )
    return rows


def companion_lines() -> list[str]:
    """What the install pairs with, from `atlas.yaml/companions`; an unrestricted one carries no qualifier."""
    declared = (strict_yaml(text_of(ROOT / "atlas.yaml"), "atlas.yaml") or {}).get("companions")
    lines = []
    for name, row in (declared or {}).items():
        scope = "" if row["available_to"] == "everyone" else f" ({row['available_to']} only for now)"
        lines.append(f"pair  {name}: {row['what']} — {row['where']}{scope}")
    return lines


def main(argv: list[str]) -> int:
    rows = findings()
    broken = [r for r in rows if r["required"] and not r["ok"]]
    degraded = [r for r in rows if not r["required"] and not r["ok"]]
    if "--json" in argv:
        print(
            json.dumps(
                {
                    "schema": 1,
                    "command": "doctor",
                    "platform": platform.platform(),
                    "rows": rows,
                    "required_missing": len(broken),
                    "optional_missing": len(degraded),
                },
                indent=2,
            )
        )
        return 1 if broken else 0

    print(f"doctor — {platform.platform()}\n")
    width = max(len(r["capability"]) for r in rows)
    for row in rows:
        mark = "ok  " if row["ok"] else ("FAIL" if row["required"] else "note")
        print(f"{mark} {row['capability'].ljust(width)}  {row['measured']}")
        if not row["ok"]:
            print(f"     {' ' * width}  costs: {row['costs_if_absent']}")
    print(
        f"\n{len(rows) - len(broken) - len(degraded)}/{len(rows)} capabilities present, "
        f"{len(broken)} required missing, {len(degraded)} optional missing"
    )
    if not broken:
        own = (Path.cwd() / "atlas.yaml").is_file() and (Path.cwd() / "scripts" / "atlas.py").is_file()
        # A NEWCOMER HAS NO scripts/atlas.py (3.57.0): timed in three clean clones, this line sent them to it.
        print(
            "The contract can run here: `python scripts/atlas.py check`."
            if own
            else "Headron can run here. Next, in your repository: `headron init`."
        )
        for line in companion_lines():  # inside: atlas.yaml parses only when nothing required is missing
            print(line)
    print("SCOPE: this proves a tool resolves and answers a version flag. Whether the language")
    print("       toolchains exist is `python scripts/packprobe.py --mode smoke`.")
    return 1 if broken else 0


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):  # a script with no parser would RUN on --help
        print((__doc__ or sys.argv[0]).strip())
        sys.exit(0)
    sys.exit(main(sys.argv[1:]))
