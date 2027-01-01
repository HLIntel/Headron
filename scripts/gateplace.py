"""Where one gate runs for one file, and whether running it there proves anything.

ONE RESOLVER for `gate`, `verify` in a consumer, the landing and the commit hook. `placement` answers {"argv", "home"}
when the gate runs, or {"why"} when no run of it here proves anything: no project above a per-project verb,
a crate member handed to bare `rustc`, a formatter the repository never adopted, or a tool that cannot
read this file's dialect. MEASURED AT 3.62.0 on 8 public repositories (docs/BENCHMARK-POLYGLOT.md).
`gate_record` is the whole answer `headron gate` prints, and `pasteable` the one way it is printed: both live
here, below the CLI, so a reader of gate records (obligations, verify, the port) never imports the CLI module.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

from agentpolicy import gate_resolution, required_gates
from atlascore import ROOT, atlas, headron_home, parse_jsonc, route_with_evidence, shebang_dialect, text_of


def shebang_gate_argv(path_value: str, gate: str) -> list[str] | None:
    """The argv the shebang's dialect declares for one gate, or None to keep the route's own tool."""
    argv = (shebang_dialect(path_value)[1].get("gates") or {}).get(gate)
    return [str(a) for a in argv] if isinstance(argv, list) and argv else None


# A test file's own name, per runner family: the pattern enforce's per-file step and placement both read.
TEST_NAME = r"(^test_.*\.py$|_test\.py$|\.test\.[jt]sx?$|\.spec\.[jt]sx?$|\.bats$)"


def own_test(path_value: str) -> str | None:
    """The one test file that answers for `path_value`: itself when it is a test, else a sibling named for it.

    THE SMALL-CHANGE STEP. A per-file runner given no operand ran the WHOLE suite, so `verify --changed`
    dropped the row as a full-verify job and a one-line edit got no unit test at all. Naming the sibling
    (stem_test, test_stem, stem.test, stem.spec beside it) runs the file's own proof in seconds;
    the whole suite stays the full verify's. No sibling, no narrowing: None.
    """
    path = Path(path_value)
    if re.search(TEST_NAME, path.name):
        return path_value
    stem, ext = path.stem, path.suffix
    names = [f"{stem}_test{ext}", f"test_{stem}{ext}", f"{stem}.test{ext}", f"{stem}.spec{ext}"]
    sibling = next(
        (n for n in names if re.search(TEST_NAME, n) and (_anchored(str(path.with_name(n)))).is_file()), None
    )
    return str(path.with_name(sibling)) if sibling else None


def is_pack_document(path_value: str) -> bool:
    path = (ROOT / path_value).resolve()
    return path.name == "README.md" and path.parent.parent == ROOT / "languages"


def operating_card_ref(route: str) -> str:
    return f"languages/{route}/README.md#operating-card"


def project_home(path: Path, marker: str) -> Path | None:
    """The nearest directory above `path`, up to its repository's top, holding `marker`.

    GLOBBED, not compared: `*.?sproj` can never be an exact filename, and a literal name globs to itself.
    BOUNDED BY THE REPOSITORY: a stray Cargo.toml in a parent of the clone is not this file's project."""
    for folder in path.resolve().parents:
        if next(folder.glob(marker), None):
            return folder
        if (folder / ".git").exists():
            return None
    return None


def _repository_folders(path: Path) -> list[Path] | None:
    """The folders from `path`'s own up to its repository's top, or None outside any repository."""
    folders: list[Path] = []
    for folder in path.resolve().parents:
        folders.append(folder)
        if (folder / ".git").exists():
            return folders
    return None


def _names(file: Path, spelling: str) -> bool:
    """Whether a build, hook or CI file spells the tool. text_of holds the read against the file's stat, so a
    file a case writes after an earlier lookup is read fresh, and each file is read once per check."""
    try:
        return re.search(spelling, text_of(file, errors="replace")) is not None
    except OSError:
        return False


def unadopted(path: Path, tool: str, spec: dict) -> str | None:
    """None when the repository holding `path` adopts `tool`, else why its formatter gate proves nothing.

    A STYLE IS THE REPOSITORY'S CHOICE (3.63.0). Measured on 8 public repositories: 31 of 58 FAIL rows were
    prettier, shfmt, taplo or ruff checking files in repositories that configure none of them, so a FAIL
    reported the default style, not a defect. ADOPTED means the tool's config file sits between the file
    and its repository's top, or a build, hook or CI file there names it. An `.editorconfig` adopts only the
    tool it names or whose own key it sets (shfmt's switch_case_indent): indent_style alone is read by every
    formatter and chooses none. A toolchain's own formatter (rustfmt,
    gleam format) has no entry here and always runs: its style is the language's, not the repository's."""
    configs = (spec.get("adopted_by") or {}).get(tool)
    if configs is None:
        return None
    folders = _repository_folders(path)
    if folders is None:
        return f"{tool} checks a repository's chosen style and this file is in no repository"
    spelling = (spec.get("named_as") or {}).get(tool)
    for folder in folders:
        if any(next(folder.glob(c), None) for c in configs):
            return None
        if spelling and any(_names(f, spelling) for g in spec.get("named_in") or [] for f in folder.glob(g)):
            return None
    said = " or ".join(configs) if configs else "config file it reads"
    return f"the repository does not adopt {tool}: no {said} above this file, and no build, hook or CI file names it"


def _json_with_comments(text: str) -> bool:
    """Strict JSON refuses it and the JSONC reader takes it: a comment, not a defect, is all jq would fail on.
    A file broken in BOTH readers is not this dialect, so jq still runs and its FAIL stands."""
    try:
        json.loads(text)
        return False
    except ValueError:
        pass
    try:
        parse_jsonc(text)
        return True
    except ValueError:
        return False


# A BuildKit heredoc on an instruction: `RUN <<EOF`, `COPY <<-"END" /x`; a `<<<` here-string is not one.
_HEREDOC = re.compile(r"(?mi)^\s*(?:RUN|COPY|ADD)\b[^\n]*(?<!<)<<(?!<)-?\s*[\"']?[A-Za-z_]\w*")

_IMPORTS = r"""(?m)^[^/*\n]*(?:\bfrom\s*|\bimport\s*|\brequire\s*\(\s*)["']%s["']"""


def _node_test(text: str) -> bool:
    """A file written for `node --test`: it imports node:test and not vitest, so vitest finds no suite in it."""
    return bool(re.search(_IMPORTS % "node:test", text)) and not re.search(_IMPORTS % "vitest", text)


DIALECTS = {
    "json_with_comments": _json_with_comments,
    "dockerfile_heredoc": lambda t: bool(_HEREDOC.search(t)),
    "node_test": _node_test,
}


def misread(path: Path, tool: str, spec: dict) -> str | None:
    """Why `tool` cannot read this file's dialect, or None when it can (or the file cannot be read at all)."""
    entry = (spec.get("cannot_read") or {}).get(tool)
    if not entry:
        return None
    try:
        text = text_of(path, errors="replace")
    except OSError:
        return None
    return f"{tool} cannot read {entry['why']}" if DIALECTS[entry["dialect"]](text) else None


def _anchored(path_value: str) -> Path:
    """The file a relative path names: from the working directory, else from the atlas, as shebang_dialect reads it.

    MEASURED: `headron check` run from outside the tree (the install case) resolved `scripts/doctor.py`
    against the working directory, found no repository and called ruff unadopted, so the README's live
    `gate` example drifted only off-tree."""
    path = Path(path_value)
    try:  # exists() raises on a name too long to stat
        return ROOT / path if not path.is_absolute() and not path.exists() else path
    except (OSError, ValueError):
        return path


def javascript_test(path: Path) -> dict | None:
    """Use a JavaScript project's declared test script when it has one, in that project's directory."""
    home = project_home(path, "package.json")
    if not home:
        return None
    try:
        package = json.loads(text_of(home / "package.json"))
    except (OSError, ValueError, RecursionError):
        return {"why": "package.json could not be read as JSON; its test script is unknown"}
    if not isinstance(package, dict) or not isinstance(scripts := package.get("scripts", {}), dict):
        return {"why": "package.json, or its scripts, is not a JSON object; its test script is unknown"}
    if "test" not in scripts:
        return None
    if not isinstance(scripts["test"], str) or not scripts["test"].strip():
        return {"why": "package.json declares an invalid test script"}
    return {
        "argv": ["npm", "run", "test"],
        "home": home,
        "cwd": os.path.relpath(home),
        "basis": "the project's package.json declares its test script",
    }


def placement(path_value: str, gate: str, argv: list[str] | None) -> dict:
    """Where one gate runs for one file: {"argv", "home"}, or {"why"} when no run of it here proves anything.

    MEASURED AT 3.62.0: `verify` ran per-project verbs from the tree root with no project there, so `tsc`
    printed its help, `go vet ./...` found no module and bare `bats` read no test, each reported FAIL against
    a change that broke nothing — 29 of 82 FAIL rows were the atlas's own invocation.
    """
    spec = (atlas().get("gate_tools") or {}).get(gate) or {}
    verb = " ".join(argv or [])
    if not argv:
        return {"argv": argv, "home": None}
    path = _anchored(path_value)
    if why := unadopted(path, argv[0], spec):
        return {"why": why}
    own = gate in ("unit_tests", "focused_tests")
    if own and argv == ["vitest", "run"] and (declared := javascript_test(path)):
        return declared
    if why := misread(path, argv[0], spec):  # after the project's own script, which picks its own runner
        return {"why": why}
    if marker := (spec.get("per_directory") or {}).get(verb):
        home = project_home(path, str(marker))
        if not home:
            return {"why": f"{verb} runs per project and no {marker} is above this file"}
        if why := uninstalled(home, argv[0], spec):
            return {"why": why}
        return {"argv": argv, "home": home, "cwd": os.path.relpath(home)}
    owner = (spec.get("project_owned") or {}).get(verb)
    if owner and project_home(path, str(owner)):
        return {
            "why": f"a member of the {owner} project above it, which its project build compiles; "
            f"`{verb}` alone cannot resolve its crate imports"
        }
    if why := built_by(path, argv[0], spec) or unbuilt(path, argv[0], spec):
        return {"why": why}
    operand = spec.get("needs_operand") or {}
    if verb in operand:
        if not operand[verb] or not re.search(str(operand[verb]), path.name):
            return {"why": f"{verb} runs one test file and this file is not one it reads"}
        return {"argv": [*argv, path_value], "home": None}
    per_file = own and len(argv) == 1 and argv[0] in (spec.get("per_file_runners") or [])
    if per_file and (target := own_test(path_value)):
        # A CHECK MUST NOT WRITE, and only -v says which tests skipped every subtest
        no_cache = ["-v", "-p", "no:cacheprovider"] if argv[0] == "pytest" else []
        return {
            "argv": [*argv, *no_cache, target],
            "home": None,
            "basis": f"{argv[0]} runs {Path(target).name}, this file's own test; the whole suite is the full verify's",
        }
    out = (spec.get("writes_output") or {}).get(argv[0])
    flags = [*out, gate_output()] if out else []
    return {"argv": [*argv, *flags, path_value] if spec.get("takes_path") else argv, "home": None}


def gate_record(path_value: str, gate: str) -> dict:
    """Return one gate record for one path."""
    language, _, _ = route_with_evidence(path_value)
    gate_language = "markdown" if is_pack_document(path_value) else language
    verdict = (
        gate_resolution(gate_language, gate)
        if gate_language
        else {"state": "undeclared", "argv": None, "why": "no route resolves this path"}
    )
    if gate_language != language:
        verdict["why"] = f"pack document uses markdown gates; {verdict['why']}"
    dialect_argv = shebang_gate_argv(path_value, gate) if language else None
    if dialect_argv:
        verdict = {
            "state": "runnable",
            "argv": dialect_argv,
            "why": f"#!{shebang_dialect(path_value)[0]} chooses it (atlas.yaml/routing_policy/shebang_dialects)",
        }
    placed = placement(path_value, gate, verdict.get("argv"))  # no argv (absent, undeclared): nothing to place
    state, why = (verdict["state"], verdict["why"]) if "why" not in placed else ("unplaced", placed["why"])
    why = placed.get("basis", why)
    return {
        "schema": 1,
        "command": "gate",
        "atlas_version": str(atlas().get("version")),
        "path": path_value,
        "route": language,
        "gate": gate,
        "state": state,
        "argv": placed.get("argv"),
        "cwd": placed.get("cwd", "."),
        "why": why,
    }


def pasteable(record: dict) -> str:
    """The command as a shell runs it: a -c program keeps its quotes, a per-project verb its directory."""
    cmd = shlex.join(record["argv"])
    return cmd if record.get("cwd", ".") == "." else f"cd {shlex.quote(record['cwd'])} && {cmd}"


def gate_output() -> str:
    """The one directory a compiling gate writes into: outside every checkout, and the same on every call, so a
    record's argv stays one (argv, cwd) and a dedupe still runs it once. Under Headron's own home, never the shared
    temp dir, where another user's file of that name would block every run. Made here: scalac -d needs it."""
    out = headron_home() / "gate-out"
    out.mkdir(parents=True, exist_ok=True)
    return str(out)


def built_by(path: Path, tool: str, spec: dict) -> str | None:
    """Why `tool` alone proves nothing here: a build file at or above `path`, inside its repository, names it.

    MEASURED (polyglot benchmark): per-file clang and swiftc FAILED 5 files on missing include paths and sibling
    symbols, each one compiled by a Makefile that names it with the flags the bare compile lacked. A build file
    that does not name the file (a task runner) leaves the per-file gate running."""
    names = (spec.get("built_by") or {}).get(tool) or []
    spelling = rf"(?<![\w-]){re.escape(path.name)}(?![\w.-])"
    for folder in path.resolve().parents:
        for name in names:
            if (folder / name).is_file() and _names(folder / name, spelling):
                return f"{name} in {folder.name or folder} names {path.name}, so its build carries the flags `{tool}` alone lacks"
        if (folder / ".git").exists():
            return None
    return None


def unbuilt(path: Path, tool: str, spec: dict) -> str | None:
    """Why `tool` cannot judge this config yet: the entry file it names is a build output nobody has built here.

    Both halves are required: the entry is missing AND git ignores it. A mistyped entry is missing but not
    ignored, so the tool still runs and its FAIL stands."""
    key = (spec.get("needs_built") or {}).get(tool)
    if not key:
        return None
    try:
        config = parse_jsonc(text_of(path, errors="replace"))
        entry = config.get(key) if isinstance(config, dict) else None
        if not isinstance(entry, str) or not entry or (path.parent / entry).exists():
            return None
        asked = ["git", "check-ignore", "-q", "--", entry]
        done = subprocess.run(asked, cwd=path.resolve().parent, timeout=60, capture_output=True, check=False)  # noqa: S603
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired):
        return None
    return f"{key} {entry} is a git-ignored build output not built here" if done.returncode == 0 else None


def uninstalled(home: Path, tool: str, spec: dict) -> str | None:
    """Why `tool` cannot judge this project yet: its own manifest declares packages and none are installed here.

    Any node_modules from the project up to its repository root counts as installed (a workspace hoists there), so
    one package missing from an installed tree still runs and still FAILs."""
    manifest = (spec.get("needs_installed") or {}).get(tool)
    if not manifest or not (home / manifest).is_file():
        return None
    try:
        package = json.loads(text_of(home / manifest))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(package, dict) or not (package.get("dependencies") or package.get("devDependencies")):
        return None
    for folder in (home.resolve(), *home.resolve().parents):
        if (folder / "node_modules").is_dir():
            return None
        if (folder / ".git").exists():
            break
    return f"{manifest} declares packages that are not installed here, so {tool} cannot resolve their types"


def plan_record(path_value: str, language: str, task: str, change: str | None, modifiers: list[str] | None) -> dict:
    """The plan as DATA — one producer, so tools/atlas-output.schema.json can be asserted over it."""
    profiles = atlas().get("task_profiles") or {}
    gates = (atlas().get("verification_policy") or {}).get("profiles") or {}
    tiers = (atlas().get("verification_policy") or {}).get("tiers") or {}
    return {
        "schema": 1,
        "command": "plan",
        "path": path_value,
        "route": language,
        "task": task,
        "tools": list((profiles[task] or {}).get("tools") or []),
        "change_class": change,
        "risk_modifiers": list(modifiers or []),
        # A MODIFIER ONLY EVER ADDS. The class stays the floor, so selecting one can never buy a
        # cheaper run — which is the only property that makes a modifier safe to offer at all.
        "required_gates": required_gates(
            {"change_class": change, "risk_modifiers": modifiers or [], "task_profile": task}
        )
        if change
        else None,
        "risk_modifier_catalog": {
            name: str((spec or {}).get("applies_to")) for name, spec in (atlas().get("risk_modifiers") or {}).items()
        },
        "change_classes": list(gates),
        "verification_tiers": list(tiers),
        "guide": f"languages/{language}/README.md",
        "operating_card": operating_card_ref(language),
        "tool_manifest": f"languages/{language}/tools.yaml",
        "verification": "docs/VERIFY.md",
        "branch_policy": "docs/wiki/BRANCH-WORKTREES.md",
    }
