#!/usr/bin/env python3
"""`headron init` from a clean room: three fresh repositories (Python, TypeScript, Go), a fresh HOME, a clock.

It fails when the first run is over budget, prints a word of Headron's own the user was never told, leaves an
agent unwired, or changes a byte on a second run. `--public <out.json>` runs the same path against pinned
public repositories after a fresh `uv tool install` of this tree, and records the minutes each one took.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path
from types import ModuleType

import onboard
from consumer_test import _git

ROOT = Path(__file__).resolve().parent.parent
BUDGET = 300  # seconds from a clean clone to a first run: the promise is "under five minutes"
# HEADRON'S OWN WORDS: a newcomer was never told any of them. A line that needs one must define it first.
INTERNAL = (
    "atlas",
    "contract",
    "instrument",
    "done_set",
    "done set",
    "invariant",
    "lane",
    "scripts/atlas.py",
    "pack",
    "route",
    "tier",
    "ledger",
    "checkpoint",
    "⠟",
)
TOLD = {"NOT RUN": "NOT RUN: "}  # a term the output may use only together with its definition
FIXTURES = {
    "python": {
        "pyproject.toml": '[project]\nname = "demo"\nversion = "0"\n',
        "demo/core.py": "def add(a, b):\n    return a + b\n",
        "tests/test_core.py": "from demo.core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    },
    "typescript": {
        "package.json": '{"name": "demo", "version": "0.0.0"}\n',
        "src/index.ts": "export const add = (a: number, b: number): number => a + b;\n",
    },
    "go": {
        "go.mod": "module demo\n\ngo 1.21\n",
        "add.go": "package demo\n\nfunc Add(a, b int) int { return a + b }\n",
        "add_test.go": 'package demo\n\nimport "testing"\n\nfunc TestAdd(t *testing.T) {\n\tif Add(1, 2) != 3 {\n\t\tt.Fatal("add")\n\t}\n}\n',
    },
}
PUBLIC = (  # pinned: a moved default branch must not move the measurement
    ("python", "https://github.com/pallets/itsdangerous", "2.2.0"),
    ("typescript", "https://github.com/sindresorhus/ky", "v1.7.2"),
    ("go", "https://github.com/spf13/pflag", "v1.0.5"),
)
WIRED = ("AGENTS.md", "CLAUDE.md", ".mcp.json", ".codex/config.toml", ".cursor/mcp.json")
# HOW CURSOR FINDS THE PROJECT: its launch directory is undocumented, so the entry names the project with Cursor's
# own variable. HEADRON_ROOT names an atlas, which the user's project is not: set to the project, every call refuses.
CURSOR_ENV = {"HEADRON_CLIENT_DIR": "${workspaceFolder}"}


def _strings(node: object) -> list[str]:
    if isinstance(node, dict):
        return [s for v in node.values() for s in _strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return [node] if isinstance(node, str) else []


def absolute_paths(repo: Path, env: dict) -> list[str]:
    """Every path in a wiring file that only exists on this machine: a committed copy breaks in the next clone."""
    here = {str(repo), str(repo.resolve()), env.get("HOME", ""), str(ROOT), sys.executable} - {""}
    bad = []
    for rel in WIRED:
        text = (repo / rel).read_text(encoding="utf-8")
        bad += [f"{rel} holds {path}" for path in sorted(here) if path in text]
        parsed = json.loads(text) if rel.endswith(".json") else tomllib.loads(text) if rel.endswith(".toml") else {}
        bad += [
            f"{rel} holds {value!r}"
            for value in _strings(parsed)
            if os.path.isabs(value) or value.startswith("~") or re.match(r"[A-Za-z]:[\\/]", value)
        ]
    return bad


def jargon(out: str) -> list[str]:
    """Every word of Headron's own the output used without telling the user what it means."""
    bad = [t for t in INTERNAL if re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", out, re.IGNORECASE)]
    return bad + [t for t, said in TOLD.items() if t in out and said not in out]


def init(repo: Path, env: dict, headron: list[str]) -> tuple[int, str, float]:
    start = time.monotonic()
    done = subprocess.run(
        [*headron, "init"], cwd=repo, env=env, capture_output=True, text=True, check=False, timeout=BUDGET * 2
    )
    return done.returncode, done.stdout + done.stderr, time.monotonic() - start


def judge(name: str, repo: Path, env: dict, headron: list[str]) -> dict:
    """One repository's first run, held to the budget, the vocabulary and the wiring; then a second run."""
    code, out, took = init(repo, env, headron)
    assert code == 0, f"{name}: headron init exited {code}:\n{out[-800:]}"
    assert took < BUDGET, f"{name}: first run took {took:.0f}s, over the {BUDGET}s budget"
    assert not jargon(out), f"{name}: printed {jargon(out)} without saying what it means:\n{out}"
    for step in (
        "1. This machine",
        "2. This repository",
        "3. What a change must pass",
        "4. Agents",
        "5. Git hooks",
        "6. First run",
    ):
        assert step in out, f"{name}: no {step!r} step:\n{out}"
    missing = [w for w in WIRED if not (repo / w).is_file()]
    assert not missing, f"{name}: agents left unwired: {missing}"
    assert json.loads((repo / ".mcp.json").read_text())["mcpServers"]["headron"]["command"] == "headron-mcp"
    cursor = json.loads((repo / ".cursor/mcp.json").read_text())["mcpServers"]["headron"]
    assert cursor.get("env") == CURSOR_ENV, f"{name}: Cursor's entry does not name the project portably: {cursor}"
    assert not absolute_paths(repo, env), f"{name}: wiring holds this machine's paths: {absolute_paths(repo, env)}"
    before = {w: (repo / w).read_bytes() for w in WIRED}
    again, out2, _ = init(repo, env, headron)
    assert again == 0 and all((repo / w).read_bytes() == before[w] for w in WIRED), (
        f"{name}: a second run rewrote wiring"
    )
    assert out2.count("unchanged") >= len(WIRED), f"{name}: a second run did not say the wiring was unchanged:\n{out2}"
    return {"repository": name, "seconds": round(took, 1), "minutes": round(took / 60, 2)}


def commit_refused(repo: Path, env: dict, name: str, body: str) -> bool:
    """Stage one file and commit it through the installed hook; True when the hook stopped the commit."""
    (repo / name).write_text(body, encoding="utf-8")
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.test"]
    codes = [
        subprocess.run(
            ["git", *args], cwd=repo, env=env, capture_output=True, text=True, check=False, timeout=BUDGET
        ).returncode
        for args in (["add", name], [*identity, "commit", "-qm", name], ["reset", "-q", "--hard", "HEAD"])
    ]
    (repo / name).unlink(missing_ok=True)
    return codes[1] != 0


def commit_hook_cases(top: Path, env: dict, headron: list[str]) -> None:
    """What the docs promise of `headron init`: a broken file is refused at commit, a good one commits, nothing lost."""
    repo = top / "hooked"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    hook = repo / ".git" / "hooks" / "pre-commit"
    theirs = "#!/bin/sh\nexit 0\n"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(theirs, encoding="utf-8")
    hook.chmod(0o755)
    code, out, _ = init(repo, env, headron)
    assert code == 0 and "installed" in out, f"init did not install the commit hook: rc={code} {out[-800:]}"
    legacy = hook.with_name("pre-commit.legacy")
    assert legacy.read_text(encoding="utf-8") == theirs, "init lost the hook the repository already had"
    assert commit_refused(repo, env, "broken.py", "def broken(:\n"), "init's hook let a syntax error commit"
    assert not commit_refused(repo, env, "good.py", "y = 2\n"), "init's hook refused a correct file"
    before = hook.read_bytes()
    code, out, _ = init(repo, env, headron)
    assert code == 0 and hook.read_bytes() == before and "already installed" in out, f"a second init: {out[-800:]}"
    legacy.write_text("#!/bin/sh\nexit 7\n", encoding="utf-8")
    assert commit_refused(repo, env, "good2.py", "z = 3\n"), "the repository's own failing hook stopped blocking"
    legacy.write_text(theirs, encoding="utf-8")
    path_only = env | {"PATH": "/usr/bin:/bin"}
    hook.write_text(
        hook.read_text(encoding="utf-8").replace(str(ROOT / "scripts" / "enforce.py"), "/gone/enforce.py"),
        encoding="utf-8",
    )
    assert commit_refused(repo, path_only, "good3.py", "w = 4\n"), "a hook that could not run its check let a commit in"
    shim = top / "shim"
    shim.mkdir()
    launcher = shim / "headron"
    launcher.write_text('#!/bin/sh\n[ "$1 $2 $3" = "enforce check --staged" ]\n', encoding="utf-8")
    launcher.chmod(0o755)
    on_path = env | {"PATH": f"{shim}:/usr/bin:/bin"}
    assert not commit_refused(repo, on_path, "good4.py", "v = 5\n"), "a hook did not run the headron on PATH"
    skipped = top / "not-wired"
    skipped.mkdir()
    _git(skipped, "init", "-q")
    _git(skipped, "commit", "-q", "--allow-empty", "-m", "base")
    done = subprocess.run(
        [*headron, "init", "--no-wiring", "--no-run"],
        cwd=skipped,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=BUDGET,
    )
    assert done.returncode == 0 and not (skipped / ".git/hooks/pre-commit").exists(), "--no-wiring wrote a hook"
    framework = top / "framework"
    framework.mkdir()
    (framework / ".pre-commit-config.yaml").write_text("repos: []\n", encoding="utf-8")
    _git(framework, "init", "-q")
    _git(framework, "add", "-A")
    _git(framework, "commit", "-qm", "base")
    done = subprocess.run(
        [*headron, "init", "--json", "--no-run"],
        cwd=framework,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=BUDGET,
    )
    told = json.loads(done.stdout)["hooks"]  # the framework's entry must not break the one JSON record
    assert "headron enforce check" in told and not (framework / ".git/hooks/pre-commit").exists(), told
    dry = top / "dry-run"
    dry.mkdir()
    _git(dry, "init", "-q")
    _git(dry, "commit", "-q", "--allow-empty", "-m", "base")
    (dry / "main.py").write_text("x = 1\n", encoding="utf-8")
    _git(dry, "add", "-A")
    _git(dry, "commit", "-qm", "add main.py")
    done = subprocess.run(
        [*headron, "init", "--dry-run", "--json"],
        cwd=dry,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=BUDGET,
    )
    assert done.returncode == 0, "--dry-run exited non-zero"
    assert not (dry / ".git/hooks/pre-commit").exists(), "--dry-run wrote a hook"
    assert not (dry / "AGENTS.md").exists(), "--dry-run wrote AGENTS.md"
    assert not (dry / "CLAUDE.md").exists(), "--dry-run wrote CLAUDE.md"
    assert not (dry / ".mcp.json").exists(), "--dry-run wrote .mcp.json"


def proof_case(repo: Path, env: dict, headron: list[str]) -> None:
    """The README's next step, `headron proof <file> --verify`, judges the file in the caller's repository."""
    done = subprocess.run(
        [*headron, "proof", "a.py", "--verify", "--json"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=BUDGET,
    )
    rows = {row["id"]: row for row in json.loads(done.stdout)["verification"]["rows"]}
    assert rows["compiler_or_typechecker"]["verdict"] == "PASS", f"proof ran somewhere else: {rows}"


def _clean_env(home: Path) -> dict:
    # How this machine reaches the network. Dropped, uv trusted no proxy certificate, and the README case passed
    # only while uv's index cache was minutes old: a verdict that moved with the clock, not with the tree.
    network = (
        "HTTPS_PROXY",
        "https_proxy",
        "NO_PROXY",
        "no_proxy",
        "SSL_CERT_FILE",
        "UV_NATIVE_TLS",
        "UV_SYSTEM_CERTS",
    )
    keep = ("PATH", "LANG", "TMPDIR", "SYSTEMROOT", *network)
    # MEASURED at 3.69.0: without the bytecode setting, init wrote scripts/__pycache__ in a fresh checkout while
    # own_enforcement checked bridge_test.py beside it, and that check was blamed for the files.
    fixed = {"HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    return {k: os.environ[k] for k in keep if k in os.environ} | fixed


def codex_config_cases() -> None:
    assert tuple(onboard.WIRING) == tuple(onboard.INIT_FILES.values())
    original = "# example: [mcp_servers.headron]\n[features]\nfeature = true\n"
    updated = onboard._codex(original)
    assert tomllib.loads(updated)["mcp_servers"]["headron"]["command"] == "headron-mcp"
    assert onboard._codex(updated) == updated
    owned = '[mcp_servers.headron]\ncommand = "custom"\n'
    assert onboard._codex(owned) == owned
    with tempfile.TemporaryDirectory() as directory:
        tree = Path(directory)
        config = tree / ".codex" / "config.toml"
        config.parent.mkdir()
        for text in ("mcp_servers = {}\n", "[broken\n"):
            config.write_text(text)
            result = next(row for row in onboard.wire(tree, True) if row["file"] == ".codex/config.toml")
            assert result["result"] == "skipped" and config.read_text() == text
    with tempfile.TemporaryDirectory() as directory:
        readme_tree = Path(directory)
        readme = readme_tree / "README.md"
        readme.write_text("# Demo\n\nBody.\n", encoding="utf-8")
        first = {r["file"]: r["result"] for r in onboard.wire(readme_tree, True)}
        assert first[".github/workflows/headron.yml"] == "written" and first["README.md"] == "updated"
        assert "gated-by-headron.svg" in readme.read_text(encoding="utf-8")
        second = {r["file"]: r["result"] for r in onboard.wire(readme_tree, True)}
        assert second[".github/workflows/headron.yml"] == "unchanged" and second["README.md"] == "unchanged"
    print("  ok    Codex config: comments, existing server, invalid and conflicting TOML")


def isolated_settings_cases() -> None:
    with tempfile.TemporaryDirectory() as directory:
        tree = Path(directory)
        guide = tree / "AGENTS.md"
        config = tree / ".mcp.json"
        config.write_bytes(b"\xff")
        for marks in (
            (onboard.END,),
            (onboard.BEGIN,),
            (onboard.END, onboard.BEGIN),
            (onboard.BEGIN, onboard.BEGIN, onboard.END),
        ):
            original = "\nkeep this\n".join(marks).encode()
            guide.write_bytes(original)
            rows = {r["file"]: r["result"] for r in onboard.wire(tree, True)}
            assert rows["AGENTS.md"] == rows[".mcp.json"] == "skipped"
            assert guide.read_bytes() == original and config.read_bytes() == b"\xff"
            assert rows[".cursor/mcp.json"] in {"written", "unchanged"}
        guide.write_bytes(b"mine\r\n")
        config.write_text('{"mcpServers": []}')
        onboard.wire(tree, True)
        assert config.read_text() == '{"mcpServers": []}'
        assert guide.read_bytes().startswith(b"mine\r\n")
        before = guide.read_bytes()
        try:
            onboard._publish(guide, b"outdated", "replacement")
        except ValueError:
            pass
        assert guide.read_bytes() == before
    print("  ok    malformed or changed settings are preserved independently")


README_SAMPLE = {
    "src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n",
    "tests/test_calc.py": "from src.calc import add\n\n\ndef test_add() -> None:\n    assert add(2, 3) == 5\n",
    "pyproject.toml": '[project]\nname = "demo"\nversion = "0.1.0"\n\n[tool.pytest.ini_options]\npythonpath = ["."]\n\n'
    "[tool.ruff]\nline-length = 100\n",
}
README_TOOLS = {"pytest": "pytest==8.3.5", "ruff": "ruff==0.17.3"}


def readme_parts(text: str) -> tuple[list[str], list[str]]:
    """The commands the quickstart prints for a repository, and the output the page shows for a planted bug."""
    quickstart = text.split("\n## Quickstart\n", 1)[1].split("\n## ", 1)[0]
    block = re.search(r"```bash\n# In your repository\n(.*?)```", quickstart, re.S)
    shown = re.search(r"```console\n\$ headron verify [^\n]*\n(.*?)```", text, re.S)
    assert block and shown, "README lost its quickstart commands or its sample output"
    return block[1].splitlines(), shown[1].splitlines()


def readme_case(top: Path, env: dict, headron: list[str]) -> None:
    """The printed quickstart, run line by line on a clone with a planted bug, prints what the page shows."""
    tools, repo = top / "tools", top / "readme"
    tools.mkdir()
    uvx = shutil.which("uvx")
    assert uvx, "the README quickstart needs uv, and uvx is not on PATH"
    shims = {name: [uvx, "--from", pin, name] for name, pin in README_TOOLS.items()} | {"headron": headron}
    for name, argv in shims.items():
        (tools / name).write_text(f'#!/bin/sh\nexec {shlex.join(argv)} "$@"\n', encoding="utf-8")
        (tools / name).chmod(0o755)
    # uvx runs the uv beside it, so ask that one: a host may link only uvx onto PATH.
    uv = str(Path(uvx).resolve().with_name("uv"))
    cache = subprocess.run([uv, "cache", "dir"], capture_output=True, text=True, check=True, timeout=60)
    env = env | {"PATH": f"{tools}{os.pathsep}{env['PATH']}", "UV_CACHE_DIR": cache.stdout.strip()}
    env |= {f"GIT_{who}_{key}": "t@example.com" for who in ("AUTHOR", "COMMITTER") for key in ("NAME", "EMAIL")}
    for rel, body in README_SAMPLE.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(body, encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    _git(top, "clone", "-q", "--bare", str(repo), "readme.git")
    _git(repo, "remote", "add", "origin", str(top / "readme.git"))
    _git(repo, "fetch", "-q")
    _git(repo, "remote", "set-head", "origin", "main")

    def sh(line: str) -> tuple[int, str]:
        done = subprocess.run(line, shell=True, cwd=repo, env=env, capture_output=True, text=True, timeout=600)
        return done.returncode, re.sub(r"(?m)[ \t]+\d+\.\d+s(?=\s)", "", done.stdout + done.stderr)

    commands, shown = readme_parts((ROOT / "README.md").read_text(encoding="utf-8"))
    edit = next(i for i, line in enumerate(commands) if line.startswith("# Change a file"))
    for line in commands[:edit]:
        code, out = sh(line)
        assert code == 0, f"README quickstart: `{line}` exited {code}: {out[-600:]}"
    _git(repo, "push", "-q", "origin", "main")
    source = repo / "src/calc.py"
    source.write_text(README_SAMPLE["src/calc.py"].replace("a + b", "a - b"), encoding="utf-8")
    verify, check = commands[edit + 1 :]
    code, out = sh(verify)
    lines = [line.rstrip() for line in out.splitlines()]
    missing = [line for line in shown if line not in lines]
    assert code == 1 and not missing, f"README sample output drifted (exit {code}): {missing} not in {out}"
    code, out = sh(check)
    assert code == 0 and "verdict FAIL" in out, f"README: `{check}` exited {code}: {out}"
    source.write_text('"""Sums."""\n\n\n' + README_SAMPLE["src/calc.py"], encoding="utf-8")
    code, out = sh(verify)
    assert code == 0 and "VERIFIED" in out, f"README: a good change exited {code}: {out}"
    print("onboard: the README's printed quickstart runs, and its sample output is what verify prints")


def fixture_cases() -> None:
    codex_config_cases()
    isolated_settings_cases()
    top = Path(tempfile.mkdtemp(prefix="headron-onboard-"))
    try:
        env = _clean_env(top / "home") | {"HEADRON_ROOT": str(ROOT), "PYTHONPATH": str(ROOT / "scripts")}
        (top / "home").mkdir()
        headron = [sys.executable, str(ROOT / "scripts" / "atlas.py")]
        writes = [sys.executable, "-c", "import sys; sys.exit(not sys.dont_write_bytecode)"]
        assert subprocess.run(writes, env=env, check=False, timeout=BUDGET).returncode == 0, (
            "init would write bytecode into the checkout other gates are reading"
        )
        for name, files in FIXTURES.items():
            repo = top / name
            for rel, body in files.items():
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (repo / rel).write_text(body, encoding="utf-8")
            (repo / "AGENTS.md").write_text("# Mine\n\nKeep this line.\n", encoding="utf-8")  # the user's own text
            _git(repo, "init", "-q")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-qm", "base")
            judge(name, repo, env, headron)
            assert "Keep this line." in (repo / "AGENTS.md").read_text(), f"{name}: init dropped the user's AGENTS.md"
        commit_hook_cases(top, env, headron)
        proof_case(top / "hooked", env, headron)
        readme_case(top, env, headron)
        bare = top / "not-a-repo"
        bare.mkdir()
        code, out, _ = init(bare, env, headron)
        assert code == 1 and "git repository" in out, f"outside git: rc={code} {out!r}"
        print("onboard: 3 clean-room repositories set up under budget, no unexplained term, wiring idempotent")
    finally:
        shutil.rmtree(top, ignore_errors=True)


def public(out_path: Path) -> int:
    """The measured path: a fresh `uv tool install` of this tree, then pinned public repositories."""
    top = Path(tempfile.mkdtemp(prefix="headron-onboard-public-"))
    env = _clean_env(top / "home") | {
        "UV_TOOL_DIR": str(top / "tools"),
        "UV_TOOL_BIN_DIR": str(top / "bin"),
        "UV_CACHE_DIR": str(top / "uv"),
        "HEADRON_ROOT": str(ROOT),
    }
    env["PATH"] = f"{top / 'bin'}{os.pathsep}{env['PATH']}"
    (top / "home").mkdir()
    start = time.monotonic()
    subprocess.run(["uv", "tool", "install", str(ROOT)], env=env, check=True, capture_output=True, timeout=600)
    install = round(time.monotonic() - start, 1)
    rows, failed = [], []
    for name, url, tag in PUBLIC:
        repo = top / name
        start = time.monotonic()
        subprocess.run(
            ["git", "clone", "-q", "--depth", "1", "--branch", tag, url, str(repo)],
            env=env,
            check=True,
            capture_output=True,
            timeout=600,
        )
        clone = round(time.monotonic() - start, 1)
        try:
            row = judge(name, repo, env, ["headron"])
        except AssertionError as error:
            failed.append(str(error)[:300])
            row = {"repository": name, "seconds": None, "minutes": None, "failed": str(error)[:300]}
        total = round(install + clone + (row["seconds"] or 0), 1)
        rows.append(
            row
            | {
                "url": url,
                "tag": tag,
                "install_seconds": install,
                "clone_seconds": clone,
                "total_minutes": round(total / 60, 2),
            }
        )
    record = {
        "schema": 1,
        "measured": "headron init, clean HOME, fresh uv tool install of this tree",
        "budget_seconds": BUDGET,
        "repositories": rows,
    }
    out_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    for r in rows:
        print(f"{r['repository']:<11} {r['tag']:<8} total {r['total_minutes']} min (init {r['seconds']}s)")
    shutil.rmtree(top, ignore_errors=True)
    print("\n".join(failed))
    return 1 if failed else 0


def run(module: ModuleType) -> None:  # noqa: ARG001 — the case-module signature atlas_guards_test.py calls
    fixture_cases()


if __name__ == "__main__":
    if "--public" in sys.argv:
        sys.exit(public(Path(sys.argv[sys.argv.index("--public") + 1])))
    fixture_cases()
