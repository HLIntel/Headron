#!/usr/bin/env python3
"""Plant guard defects and register them in the running atlas_test module's counted cases."""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import atlas_rules_test
import safeedit

T: Any = None  # the running atlas_test module, bound by run()
# THE ONE LIST of independent planted groups: the suite runs it, and impact.py selects from it.
PLANTED_GROUPS = ("readiness_test", "importgraph_test", "pointers_test", "atomicfile_test", "localtools_test", "gitobject_test", "claude_hook_test", "handoff_test", "schedtargets_test", "shell_test", "judge_test", "agents_test", "seats_test", "cilocal_test", "identity_test", "floor_test", "enforce_test", "model_test", "consumer_test", "shebang_test", "vanish_test", "fetch_test", "signature_test", "deps_test", "facts_test", "artifact_edges_test", "bounds_test", "receipt_test", "receiptsign_test", "upstream_test", "timeout_test", "edit_version_test", "slot_test", "own_checkout_test", "agentbench_test", "clihelp_test", "gatetools_test", "refusal_test", "verifyrun_test", "runtime_test", "githubapp_test", "exrun_test", "impact_test", "decide_test", "pipeline_test", "reflex_test", "claims_test", "propose_test", "mind_action_test", "microprogram_test", "taskimage_test", "weakening_test", "help_tests_test", "help_protocol_test", "symslice_test", "landregen_test", "pinguard_test", "ghaudit_test")


def run(module: ModuleType, part: int | None = None) -> None:
    global T, ROOT, CASES, case, mutated, atlas, suite_lock
    T = module
    ROOT, CASES, case, mutated, atlas, suite_lock = (module.ROOT, module.CASES, module.case,
                                                     module.mutated, module.atlas, module.suite_lock)
    if part in (None, 0):
        import atlas_landing_test  # on part 0: part 1 ran 170 s alone vs 134 s; moves cases between parts only
        atlas_landing_test.run(module)
        parse_budget_cases()
        editorconfig_cases()
        landing_cases()
        precommit_cases()
        decision_cases()
        spec_conformance_cases()
        cloudflare_cases()
        redundancy_cases()
        anti_silent_cases()
        prepush_cases()
        hooks_active_cases()
        process_condition_cases()
        bare_sleep_cases()
        accident_ledger_cases()
        chat_cases()
        native_agent_tool_cases()
        gate_operand_cases()
        read_only_cases()
        verify_cases()
        hook_chain_cases()
        declaration_cases()
        sandbox_cases()
        plant_journal_cases()
        measurable_cases()
        flag_feed_cases()
        commit_behaviour_cases()
        edit_route_cases()
        public_surface_cases()
        role_cases()
        intake_loop_cases()
        evidence_cases()
        cadence_cases()
        delegation_cases()
    from testgroups import micro_shreds, run_group

    groups = PLANTED_GROUPS if part is None else micro_shreds(PLANTED_GROUPS, part, 2)
    for planted in groups:
        run_group(module, planted, __import__(planted).run)
    if part in (None, 1):
        atlas_rules_test.run(module)


def parse_budget_cases() -> None:
    """The parse budget and the strict-loader bypass, each with the defect planted."""
    # 9c. PARSE BUDGET — THE REGRESSION THIS SESSION INTRODUCED, MADE UNREPEATABLE. At 2.26.0 one
    #     check() parsed ~37 files 671 times; 315 of those came from a new coverage rule that looked
    #     up a manifest per (pack, role) pair. The bound is DERIVED, not typed: a check parses each
    #     tracked YAML file at most once, so there is no number here to go stale.
    import atlascore as _core
    import yaml as _y
    _yaml_files = len([p for p in _core.tracked() if p.suffix in (".yaml", ".yml")])

    def _cold_parses() -> int:
        seen = [0]
        real: Callable[..., object] = _y.load

        def counting(*a: object, **k: object):
            seen[0] += 1
            return real(*a, **k)
        _y.load = counting
        try:
            _core._PARSED.clear()
            _core._PARSED_BYTES[0] = 0
            atlas.atlas.cache_clear()
            with contextlib.redirect_stdout(io.StringIO()):
                atlas.check()
        finally:
            _y.load = real
        return seen[0]
    parses = _cold_parses()
    assert parses <= _yaml_files, (f"one check() parsed YAML {parses} times over {_yaml_files} "
                                   "tracked files — something re-parses per lookup")
    # MUTATION: disable the cache, and the budget must fail. A guard that cannot fail is decoration.
    # A builtin dict's methods are read-only, so the mutation swaps the whole store for one that
    # never remembers. strict_yaml reads the module global at call time, so the swap is seen.
    class _Forgetful(dict):
        def get(self, key: str, default: object=None):
            return default
    _kept = _core._PARSED
    _core._PARSED = _Forgetful()
    try:
        uncached = _cold_parses()
    finally:
        _core._PARSED = _kept
    assert uncached > _yaml_files, (f"with the cache disabled the budget still passed ({uncached} <= "
                                    f"{_yaml_files}) — the guard cannot see the regression it exists for")
    CASES.append((f"one check() parses each of {_yaml_files} YAML files at most once ({parses}; "
                  f"{uncached} with the cache planted off)",
                  "a lookup that re-parses per call, which cost 73% of a check at 2.26.0"))
    print(f"  ok    parse budget: {parses} parses over {_yaml_files} files; {uncached} uncached, refused")

    # 9d. NO BYPASS OF THE STRICT LOADER. Plant a direct yaml.safe_load in a real module; the
    #     contract must refuse it, naming the file.
    with mutated("scripts/doctor.py",
                 lambda s: s + "\n\ndef _planted():\n    import yaml\n    return yaml.safe_load('a: 1')\n"):
        case("a module calling yaml.safe_load directly is refused",
             "a YAML read that skips the duplicate-key refusal and the parse cache",
             expect_fail=True, needle="calls a PyYAML loader directly", by='inv:forbidden_calls_are_refused')


def editorconfig_cases() -> None:
    """The [*] section is enforced: plant a file without its final newline and the contract fails."""
    with mutated("docs/INDEX.md", lambda s: s.rstrip("\n")):
        case("a tracked file missing its final newline is refused",
             "an .editorconfig that exists and that nothing obeys",
             expect_fail=True, needle="has no final newline", by='inv:autonomous_profile_is_enforced')


def landing_cases() -> None:
    """Push and merge are one step: a lane nothing will merge (unarmed, BEHIND a strict base, DIRTY) is refused."""
    from branchstate import landing_verdict
    armed = {"number": 7, "state": "OPEN", "autoMergeRequest": {"mergeMethod": "REBASE"}}
    open_unarmed = {"number": 7, "state": "OPEN", "autoMergeRequest": None}
    table = [
        ((True, False, open_unarmed, True), "STRANDED"),   # the shape found twice in this repository
        ((True, False, None, True), "STRANDED"),           # pushed with no pull request at all
        ((True, False, {"number": 7, "state": "CLOSED"}, True), "STRANDED"),
        ((True, False, armed, False), "unknown"),          # the forge did not answer: refuse to guess
        ((True, False, armed, True), "armed"),
        *(((True, False, {**armed, **s}, True), w) for s, w in (({"mergeStateStatus": "BEHIND"}, "STRANDED"), ({"mergeStateStatus": "DIRTY"}, "STRANDED"), ({"unreported": ["Analyze (python)"]}, "STRANDED"), ({"mergeStateStatus": "BLOCKED", "unreported": []}, "armed"), ({"mergeStateStatus": "BEHIND", "queue": True}, "armed"), ({"autoMergeRequest": None, "inQueue": True}, "queued"))),
        ((True, True, None, True), "merged"),
        ((False, False, None, True), "local"),
    ]
    for args, want in table:
        got = landing_verdict(*args)
        assert got.startswith(want), f"landing_verdict{args} said {got!r}, expected {want}"
    import branchstate as _bs
    from agents_test import scratch_home

    calls, real = [], (_bs._land_once, _bs._git, _bs._suite_host_free)
    _bs._land_once, _bs._suite_host_free = (lambda b: calls.append(b) or int(len(calls) == 1)), (lambda: False)
    with scratch_home():  # its planted landings never reach the owner's ledger, whoever runs this case
        try:  # attempt counts are cumulative across the scenarios
            assert _bs.land("lane") == 0 and len(calls) == 2, f"a race was not retried: {len(calls)} attempt(s)"
            _bs._land_once = lambda branch: calls.append(branch) or 1
            assert _bs.land("lane") == 1 and len(calls) == 4, f"a second failure retried again: {len(calls)}"
            # The stub takes land's wait positionally: `lambda f=free: f` returned the wait (truthy), so a lock
            # that never freed looped for LAND_WAIT and its prints filled the landing's memory (3.50.0).
            for code, free, n in ((65, True, 5), (75, False, 6)):  # conflict, held machine
                _bs._land_once, _bs._suite_host_free = (lambda b, c=code: calls.append(b) or c), (lambda w, f=free: f)
                assert _bs.land("lane") == code and len(calls) == n, f"land({code}, free={free}) made {len(calls)} calls"
            _bs._land_once, _bs._suite_host_free = (lambda b: calls.append(b) or 75 * (len(calls) == 7)), (lambda w: True)
            assert _bs.land("lane") == 0 and len(calls) == 8, f"a freed machine made {len(calls)} calls"
            _bs._git = lambda *a: {"status": " M f.txt", "rev-parse": "d0df931"}.get(a[0], "")  # a ref exists; dirty
            assert not _bs.landing("lane")["committed"], "a dirty tree read committed=True"
        finally:
            _bs._land_once, _bs._git, _bs._suite_host_free = real
    CASES.append((f"landing: {len(table)} states, a pushed lane with nothing armed is STRANDED",
                  "work reported pushed while nothing would ever merge it"))
    print(f"  ok    landing: {len(table)} states classified, the stranded lane refused")


def anti_silent_cases() -> None:
    """The three silent failures found at 2.27.0, each planted: an erased concurrent write, an
    anchored edit that did nothing, and a second suite interleaving with this one."""
    from safeedit import replace_once as _once
    target = ROOT / "docs" / "INDEX.md"
    original = target.read_bytes()
    try:
        with mutated("docs/INDEX.md", lambda s: s + "\nPLANTED\n"):
            target.write_text(target.read_text() + "\nCONCURRENT\n")
    except SystemExit as exc:
        assert "CONCURRENT WRITE" in str(exc), f"refused for the wrong reason: {exc}"
    else:
        raise SystemExit("FAIL a concurrent write during a planted defect was ERASED silently")
    kept = sorted(target.parent.glob("INDEX.md.concurrent-*"))
    assert kept and b"CONCURRENT" in kept[-1].read_bytes(), "the other writer's version was lost"
    assert target.read_bytes() == original, "the planted defect was left in the tree"
    for sidecar in kept:
        sidecar.unlink()
    for text, anchor in (("abc", "zzz"), ("abab", "ab")):
        try:
            _once(text, anchor, "X", "planted")
        except ValueError:
            continue
        raise SystemExit(f"FAIL replace_once accepted {text.count(anchor)} matches of {anchor!r}")
    try:
        second = suite_lock(wait=0)
    except SystemExit as exc:
        assert "REFUSING to interleave" in str(exc)
    else:
        second.close()
        raise SystemExit("FAIL a second suite acquired the lock this one holds")
    CASES.append(("a concurrent write is kept, a 0- or 2-match anchor refused, a second suite refused",
                  "a restore that erases an edit, an insert that does nothing, two suites interleaving"))
    print("  ok    anti-silent: concurrent write kept, anchor refused at 0 and 2 matches, lock held")


def hooks_active_cases() -> None:
    """The hooks are active when core.hooksPath names .githooks and both hooks are executable; otherwise FAIL."""
    import verify  # noqa: PLC0415

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=60)
        (repo / ".githooks").mkdir()
        for name in ("pre-push", "pre-commit"):
            (repo / ".githooks" / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            (repo / ".githooks" / name).chmod(0o755)
        assert verify.hooks_row(repo)["verdict"] == "FAIL", "unset hooksPath must FAIL"
        subprocess.run(["git", "-C", str(repo), "config", "core.hooksPath", ".githooks"], check=True, timeout=60)
        assert verify.hooks_row(repo)["verdict"] == "PASS", "active hooks must PASS"
        (repo / ".githooks" / "pre-push").chmod(0o644)
        assert verify.hooks_row(repo)["verdict"] == "FAIL", "a non-executable hook must FAIL"
    CASES.append(("hooks_active: an unset hooksPath or a non-executable hook is a FAIL row, not a silent pass",
                  "a bare push passing because git never read the hook"))
    print("  ok    hooks_active: unset or non-executable hook FAILS; active hooks PASS")


def prepush_cases() -> None:
    """A lane is never pushed bare: the hook refuses it, and admits only what cannot strand."""
    import os as _os
    hook = ROOT / ".githooks" / "pre-push"
    sha, zero = "a" * 40, "0" * 40
    table = [
        (f"refs/heads/feat/x {sha} refs/heads/feat/x {zero}", {}, 1),               # the bare push
        (f"refs/heads/feat/x {sha} refs/heads/feat/x {zero}", {"ATLAS_LANDING": "1"}, 0),
        (f"(delete) {zero} refs/heads/feat/x {sha}", {}, 0),                          # a delete
        (f"refs/heads/main {sha} refs/heads/main {zero}", {}, 0),                     # the ruleset's job
        (f"refs/tags/v1 {sha} refs/tags/v1 {zero}", {}, 0),                           # not a branch
    ]
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=60)
        (repo / ".github").mkdir()
        gate = repo / ".github/ci-local.sh"
        gate.write_text('#!/bin/sh\n[ "$1" = fast ] || exit 2\nexit "${TEST_GATE_EXIT:-0}"\n', encoding="utf-8")
        gate.chmod(0o755)
        table.append((f"refs/heads/feat/x {sha} refs/heads/feat/x {zero}",
                      {"ATLAS_LANDING": "1", "TEST_GATE_EXIT": "7"}, 7))
        for replayed, w in ((sha, 0), ("b" * 40, 7)):  # the commit the full replay passed is not re-gated
            table.append((table[1][0], {"ATLAS_LANDING": "1", "ATLAS_REPLAYED": replayed, "TEST_GATE_EXIT": "7"}, w))
        for line, extra, want in table:
            env = {k: v for k, v in _os.environ.items() if k not in ("ATLAS_LANDING", "ATLAS_REPLAYED", "TEST_GATE_EXIT")} | extra
            got = subprocess.run(["sh", str(hook), "origin", "url"], input=line + "\n", env=env, cwd=repo,
                                 capture_output=True, text=True, check=False, timeout=60).returncode
            assert got == want, f"pre-push on {line.split()[2]!r} with {extra or 'no env'}: exit {got}, wanted {want}"
    CASES.append((f"pre-push: bare lane and failed landing gate refused, {len(table) - 3} legitimate pushes admitted",
                  "a lane pushed with nothing to merge it — stranded, looking finished"))
    print("  ok    pre-push: bare lane refused; --land, delete, main and tags admitted")
    prepush_forge_cases()


def prepush_forge_cases() -> None:
    """A plain push of an existing lane is admitted only as a fast-forward of an OPEN pull request."""
    import os as _os
    import tempfile
    hook = ROOT / ".githooks" / "pre-push"
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    with tempfile.TemporaryDirectory() as d:
        bindir = Path(d) / "bin"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text('#!/bin/sh\n[ "${GH_FAIL:-0}" = "1" ] && exit 1\necho "${GH_OPEN:-0}"\n')
        gh.chmod(0o755)
        repo = Path(d) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=60)
        for msg in ("base", "tip"):
            subprocess.run([*git, "-C", str(repo), "commit", "-q", "--allow-empty", "-m", msg], check=True, timeout=60)
        old, new = (subprocess.run(["git", "-C", str(repo), "rev-parse", ref], capture_output=True,
                                   text=True, check=True, timeout=60).stdout.strip() for ref in ("HEAD~1", "HEAD"))
        zero = "0" * 40
        ff = f"refs/heads/feat/x {new} refs/heads/feat/x {old}"    # remote at old, local at new: fast-forward
        non_ff = f"refs/heads/feat/x {old} refs/heads/feat/x {new}"  # remote at new, local rewound: not an ancestor
        table = [
            (ff, {"GH_OPEN": "1"}, 0),
            (ff, {"GH_OPEN": "0"}, 1),
            (ff, {"GH_FAIL": "1"}, 1),
            (non_ff, {"GH_OPEN": "1"}, 1),
            (f"refs/heads/feat/x {new} refs/heads/feat/x {zero}", {"GH_OPEN": "1"}, 1),  # a new lane is never this path
        ]
        for line, extra, want in table:
            env = {k: v for k, v in _os.environ.items() if k != "ATLAS_LANDING"} | extra | {"PATH": f"{bindir}:{_os.environ['PATH']}"}
            got = subprocess.run(["sh", str(hook), "origin", "url"], input=line + "\n", env=env, cwd=repo,
                                 capture_output=True, text=True, check=False, timeout=600).returncode
            assert got == want, f"pre-push forge case {extra or 'no env'} on {line.split()[2]!r}: exit {got}, wanted {want}"
    CASES.append(("pre-push: a plain push is admitted only as a fast-forward of an open pull request",
                  "a lane moved with no pull request to show it, or force-moved — invisible or unsafe"))
    print("  ok    pre-push: fast-forward admitted only with an open pull request; force and forge outage refused")


def process_condition_cases() -> None:
    """Every stop/escalate condition names who decides it; a silent one is refused."""
    import yaml as _y
    with mutated("atlas.yaml", lambda s: s.replace("  plan_drift: {decided_by: agentrun.plan_drift}\n", "", 1)):
        case("a process condition with no declared decider is refused",
             "a stop condition nothing decides — a stop that never fires",
             expect_fail=True, needle="no decider or closer is declared", by='processpolicy.process_errors')
    with mutated("atlas.yaml", lambda s: s.replace("decided_by: agentrun.plan_drift", "decided_by: agentrun.no_such_fn", 1)):
        case("a decider naming a function that does not exist is refused",
             "an enforcer that is a name and not a function",
             expect_fail=True, needle="agentrun.no_such_fn", by='processpolicy.process_errors')
    declared = _y.safe_load((ROOT / "atlas.yaml").read_text())["process_conditions"]
    coded = sum(1 for v in declared.values() if v.get("decided_by"))
    print(f"        conditions: {coded} decided by code, {len(declared) - coded} by a named closer")


def bare_sleep_cases() -> None:
    """Waiting is on a condition, through resilience.wait_until — never a bare fixed sleep."""
    with mutated("scripts/doctor.py", lambda s: s + "\n\ndef _planted():\n    import time\n    time.sleep(5)\n"):
        case("a bare time.sleep outside resilience is refused",
             "a fixed sleep standing in for a condition — too short on a slow day, wasted on a fast one",
             expect_fail=True, needle="calls time.sleep", by='inv:forbidden_calls_are_refused')


def accident_ledger_cases() -> None:
    """Every recorded accident resolves to the guard that refuses it, and a duplicate def is refused."""
    with mutated("atlas.yaml", lambda s: s.replace("enforced_by: [branchstate._pull_request,",
                                                   "enforced_by: [branchstate._no_such_guard,", 1)):
        case("an accident whose enforcer is not in the tree is refused",
             "a lesson whose guard was renamed or deleted, still read as protection",
             expect_fail=True, needle="branchstate._no_such_guard", by='inv:failure_modes_name_their_refusal')
    with mutated("scripts/doctor.py", lambda s: s + "\n\ndef main():\n    return 0\n"):
        case("a module defining the same function twice is refused",
             "a later definition silently replacing the earlier one while every test passes",
             expect_fail=True, needle="defines main again", by='inv:autonomous_profile_is_enforced')


def precommit_cases() -> None:
    """A red fast rung refuses the commit: plant a duplicate definition, run the hook, expect 1."""
    hook = ROOT / ".githooks" / "pre-commit"
    # A HERMETIC IDENTITY: the hook's privacy rung reads the next commit's author, and a host with no
    # user.email (a fresh VPS) would refuse the clean tree for the machine, not for the tree. The address
    # is joined at run time, as privacy_guard_test.py does: the public-tree scan reads every literal.
    who = "t", "t" + chr(64) + "users.noreply.github.com"
    env = os.environ | dict(zip(("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"), who * 2, strict=True))
    with mutated("scripts/doctor.py", lambda s: s + "\n\ndef main():\n    return 0\n"):
        red = subprocess.run(["sh", str(hook)], cwd=ROOT, env=env, capture_output=True, text=True, check=False, timeout=600)
    clean = subprocess.run(["sh", str(hook)], cwd=ROOT, env=env, capture_output=True, text=True, check=False, timeout=600)
    assert red.returncode == 1 and "REFUSED" in red.stderr, f"a red rung did not refuse the commit: {red.returncode}"
    assert clean.returncode == 0, f"the hook refused a clean tree: {clean.stderr[:200]}"
    CASES.append(("pre-commit: a red fast rung refuses the commit; a clean tree passes",
                  "a commit landed on a red rung because a script printed the verdict and did not gate on it"))
    print("  ok    pre-commit: red rung refused, clean tree admitted")


def decision_cases() -> None:
    """A decision record is internally consistent and its proof exists: plant each defect in turn."""
    table = [
        ("    cache_aside: the application already owns the miss path", "    cache_sideways: the application already owns the miss path",
         "a decision choosing an option it does not offer is refused", "cache_sideways", 'inv:autonomous_profile_is_enforced'),
        ("  proven_by: examples/python/caching_strategies.py", "  proven_by: examples/python/no_such_proof.py",
         "a decision proven by a file that is not in the tree is refused", "no_such_proof.py", 'inv:autonomous_profile_is_enforced'),
    ]
    for current, planted, name, needle, by in table:
        with mutated("docs/systems/decisions.yaml", lambda s, c=current, p=planted: s.replace(c, p, 1)):
            case(name, "a design record whose claims no instrument can check", expect_fail=True, needle=needle, by=by)

def spec_conformance_cases() -> None:
    """Every hand-rolled implementation of a spec agrees with a reference over EVERY instance here."""

    import atlascore
    import packmanifest
    import yaml as _yaml
    # 1. JSON Schema `pattern` is an unanchored SEARCH (2020-12 §6.3.3), not a whole-string match.
    unanchored = {"type": "string", "pattern": "^https://"}
    assert not packmanifest.validate("https://example.org/x", unanchored, "p"), \
        "the validator anchors `pattern` at both ends — JSON Schema patterns are searches"
    assert packmanifest.validate("http://example.org", unanchored, "p"), "an unanchored pattern accepted a miss"

    # 2. The fast C YAML loader decides exactly what the reference Python loader decides, on every file.
    class _Reference(_yaml.SafeLoader):
        def construct_mapping(self, node: _yaml.MappingNode, deep: bool = False):
            seen = set()
            for key_node, _ in node.value:
                key = self.construct_object(key_node, deep=deep)
                if key in seen:
                    raise ValueError("duplicate")
                seen.add(key)
            return super().construct_mapping(node, deep)
    files = [f for f in atlascore.ls_files(ROOT) if f.endswith((".yaml", ".yml"))]
    differ = [f for f in files if _yaml.load((ROOT / f).read_text(), Loader=_Reference)
              != _yaml.load((ROOT / f).read_text(), Loader=atlascore.StrictLoader)]
    assert files and not differ, f"the fast loader and the reference disagree on {differ[:3]}"
    CASES.append((f"spec conformance: unanchored patterns, and the C loader equal to the reference on {len(files)} YAML files",
                  "a hand-written implementation that silently diverges from the spec it claims"))
    print(f"  ok    spec conformance: pattern is a search; C loader == reference on {len(files)} YAML files")


def cloudflare_cases() -> None:
    """A Worker's config routes by FILENAME (the declared project_manifest rule), and its gate
    resolves to the verified dry-run build — never to a deploy."""
    from agentpolicy import gate_command
    from atlascore import route_with_evidence
    for name in ("wrangler.toml", "wrangler.json", "wrangler.jsonc"):
        route, rule, _ = route_with_evidence(f"examples/cloudflare/{name}")
        assert (route, rule) == ("cloudflare", "project_manifest"), f"{name} routed to {route} by {rule}"
    route, rule, _ = route_with_evidence("tsconfig.json")
    assert (route, rule) == ("json", "artifact_extension"), f"unrelated .json misrouted: {route} by {rule}"
    argv = cast(list[str], gate_command("cloudflare", "compiler_or_typechecker")[0])
    assert argv[:3] == ["wrangler", "deploy", "--dry-run"] and "--config" in argv, f"the build gate is {argv}"
    assert "deploy" not in " ".join(gate_command("cloudflare", "unit_tests")[0] or []), "a test gate deploys"
    CASES.append(("cloudflare: wrangler.{toml,json,jsonc} route by filename; the build gate is a dry run",
                  "a platform config that routes nowhere, or a gate that deploys instead of verifying"))
    print("  ok    cloudflare: filename routing, dry-run build gate, no deploy behind any gate")


def redundancy_cases() -> None:
    """A sentence repeated on one entry path is refused: copy one README sentence into MODEL.md."""
    readme = (ROOT / "README.md").read_text()
    start = readme.index("Built by **HLIntel LLC**, public on purpose")
    line = readme[start:].split("\n\n", 1)[0].rstrip()  # the last paragraph has no blank line after it
    with mutated("docs/MODEL.md", lambda s: s + "\n" + line + "\n"):
        case("a paragraph repeated across one entry path is refused",
             "the same text paid for twice by every reader of that path", expect_fail=True, needle="paid for twice", by='inv:autonomous_profile_is_enforced')
    with mutated("README.md", lambda s: s.replace("Built by **HLIntel LLC**, public on purpose", "Built by HLIntel LLC, in public", 1)):
        case("a test quoting README text the file no longer holds is refused before the suite runs",
             "a clean check followed by a suite that dies on substring not found", expect_fail=True, needle="matches NOTHING in README.md", by='inv:plants_can_still_apply')


def chat_cases() -> None:
    """A chat process with no stop, and install text over its cap, are each refused."""
    with mutated("atlas.yaml", lambda s: s.replace("      stop_when: the roles agree — say so, do not invent conflict\n", "", 1)):
        case("a chat process with no stop condition is refused", "a chat loop told how to start and never how to end",
             expect_fail=True, needle="chat process perspectives has no stop_when", by='inv:autonomous_profile_is_enforced')
    with mutated("atlas.yaml", lambda s: s.replace("  install_max_bytes: 1200", "  install_max_bytes: 100", 1)):
        case("chat install text over its byte cap is refused", "a paste-once block that grows in every session",
             expect_fail=True, needle="chat install text is", by='inv:autonomous_profile_is_enforced')


def read_only_cases() -> None:
    """An editor refuses while another process's suite holds the worktree (3.9.0), and a read-only caller
    cannot start the suite. Kills: an audit that plants defects beside a live editor, silently."""
    _mine, os.environ["HEADRON_SUITE_PID"] = os.environ["HEADRON_SUITE_PID"], "0"  # as any OTHER process sees it
    with tempfile.TemporaryDirectory() as scratch:  # per run: a fixed name in the shared /tmp is anyone's
        try:
            safeedit.write_verified(Path(scratch) / "headron-readonly-probe.txt", "x")
            raise SystemExit("FAIL an edit landed while a mutating suite held the worktree")
        except OSError as refused:
            if "holds this worktree" not in str(refused):
                raise
        finally:
            os.environ["HEADRON_SUITE_PID"] = _mine
    ro = subprocess.run([sys.executable, str(ROOT / "scripts/atlas_test.py")], env={**os.environ, "HEADRON_READ_ONLY": "1"},
                        capture_output=True, text=True, timeout=600, check=False)
    if ro.returncode == 0 or "HEADRON_READ_ONLY" not in ro.stdout + ro.stderr:
        raise SystemExit("FAIL the mutating suite started under HEADRON_READ_ONLY")
    CASES.append(("an edit refuses while another suite holds the worktree, and HEADRON_READ_ONLY refuses the suite",
                  "a read-only audit planting defects beside a live editor, erased by its restore"))
    print("  ok    an edit refuses while another suite holds the worktree, and HEADRON_READ_ONLY refuses the suite")


def gate_operand_cases() -> None:
    """A PRINTED GATE CHECKS THE FILE, AND CHECKS ONLY (3.9.0): bare, the python check parsed zero files and
    exited 0, and the formatter gate rewrote the tree. Each case kills one of those implementations."""
    from gateplace import gate_record
    rec = gate_record("examples/python/bounded_async.py", "compiler_or_typechecker")
    if rec["argv"][-1] != "examples/python/bounded_async.py":
        raise SystemExit(f"FAIL a per-file gate printed no operand: {rec['argv']}")
    fmt = gate_record("examples/python/bounded_async.py", "formatter")["argv"]
    if "--check" not in fmt:
        raise SystemExit(f"FAIL the formatter gate is not check-only: {fmt}")
    CASES.append(("a per-file gate prints its operand, and the formatter gate is check-only",
                  "a pasteable command that passes on zero files, or rewrites the repository"))
    print("  ok    a per-file gate prints its operand, and the formatter gate is check-only")
    with mutated("atlas.yaml", lambda t: t.replace("safeedit.replace_once refusing 0 or", "atlascore.replace_once refusing 0 or", 1)):
        case("a parser rule naming an enforcer nothing defines FAILS", "a roster row that names a function and passes on the name",
             True, "names an enforcer nothing defines", by='inv:parsers_refuse_rather_than_guess')


def native_agent_tool_cases() -> None:
    """A RUNTIME KEEPS ITS OWN TOOLS (3.8.0): Headron adds to an agent's layer and never subtracts from it."""
    with mutated("atlas.yaml", lambda t: t.replace("    cursor: {tool_config: [.cursor/mcp.json", "    cursorx: {tool_config: [.cursor/mcp.json", 1)):
        case("a runtime with no native-tools declaration FAILS native_agent_tools_are_kept",
             "a runtime added to the roster whose tools nobody said it keeps", True, "declares nothing for runtime cursor", by='inv:native_agent_tools_are_kept')
    with mutated("atlas.yaml", lambda t: t.replace("  install_writes: [git_hooks/pre-commit, git_hooks/pre-commit.legacy]", "  install_writes: [git_hooks/pre-commit, .claude/settings.json]", 1)):
        case("an install writing a runtime's tool configuration FAILS native_agent_tools_are_kept",
             "an install that quietly rewrites the agent's own permissions", True, "inside a runtime's tool configuration", by='inv:native_agent_tools_are_kept')
    with mutated("models/claude/README.md", lambda t: t.replace("## Native tools stay\n", "## Tools\n", 1)):
        case("an adapter that never says its runtime keeps its tools FAILS native_agent_tools_are_kept",
             "the principle declared in the contract and absent where the runtime reads", True, "no 'Native tools stay' section", by='inv:native_agent_tools_are_kept')
    from nativetools import _disabling, parse_config
    if _disabling({"permissions": {"deny": ["Bash(*)"]}}, {"deny"}) != ["permissions.deny"] \
            or _disabling({"tools": {"write": False, "read": True}}, set()) != ["tools.write"] \
            or _disabling({"permission": {"bash": "deny", "edit": "allow"}}, set(), values={"deny"}) != ["permission.bash"] \
            or _disabling(parse_config("x.jsonc", '{// a comment\n "tools": {"read": true}}'), set()) \
            or _disabling({"permissions": {"allow": ["Bash(git:*)"], "deny": []}}, {"deny"}):
        raise SystemExit("FAIL nativetools._disabling misreads a tool configuration")
    CASES.append(("a tool configuration that denies or switches off a native tool is found, an empty deny is not",
                  "a checked-in settings file that disables the agent's shell, passing as configuration"))
    print("  ok    a tool configuration that denies or switches off a native tool is found, an empty deny is not")


def verify_cases() -> None:
    """A gate's verdict is its exit code, and a gate not run is never a pass (3.9.0)."""
    import verify
    failed = verify.run_gate({"id": "x", "argv": ["python", "-c", "raise SystemExit(3)"]})
    passed = verify.run_gate({"id": "y", "argv": ["python", "-c", "print('FAIL looks bad but exits 0')"]})
    crashed = verify.run_gate({"id": "c", "argv": ["python", "-c", "print('- WRONG ROUTE: expected'); raise ValueError('the cause')"]})
    said = verify.run_gate({"id": "s", "argv": ["python", "-c", "print('- WRONG ROUTE: expected'); print('FAIL the real one'); raise SystemExit(1)"]})
    counted = verify.run_gate({"id": "n", "argv": ["python", "-c", "print('FAIL empty roster, expected'); print('CASE COUNT MOVED: the cause'); raise SystemExit(1)"]})
    if "the real one" not in said["why"] or "the cause" not in counted["why"]:
        raise SystemExit(f"FAIL verify blamed {said['why']!r} / {counted['why']!r}, not the suite's own last verdict line")
    # A STATUS WORD IS NOT AN ALARM: a failed gate's why once named a file its last SKIP line happened to list.
    for word in ("SCOPE", "COVERAGE", "SKIP", "PASS"):
        trailing = verify.run_gate({"id": "q", "argv": ["python", "-c", f"print('FAIL the real one'); print('{word} a later line'); raise SystemExit(1)"]})
        if "the real one" not in trailing["why"]:
            raise SystemExit(f"FAIL verify blamed a {word} line, {trailing['why']!r}, for a failed gate")
    if "the cause" not in crashed["why"]:
        raise SystemExit(f"FAIL verify blamed {crashed['why']!r}, not the traceback's cause")
    os.environ["HEADRON_READ_ONLY"] = "1"
    try:
        skipped = verify.run_gate({"id": "z", "argv": ["python", "-c", "pass"], "mutates": True})
    finally:
        del os.environ["HEADRON_READ_ONLY"]
    # A TOOL THIS MACHINE LACKS IS NOT RUN (B10): never a pass, and never a FAIL blamed on the change.
    missing = verify.run_gate({"id": "m", "argv": ["headron-planted-no-such-tool", "--check"]})
    if missing["verdict"] != "NOT RUN" or "not installed" not in missing["why"]:
        raise SystemExit(f"FAIL verify read a missing tool as {missing['verdict']}: {missing.get('why')!r}")
    if (failed["verdict"], passed["verdict"], skipped["verdict"]) != ("FAIL", "PASS", "NOT RUN") \
            or verify.verdict_code([passed, skipped]) != 2 or verify.verdict_code([passed, failed]) != 1 \
            or verify.verdict_code([]) != 2 or verify.verdict_code([passed]) != 0:
        raise SystemExit(f"FAIL verify misreads a verdict: {failed['verdict']}, {passed['verdict']}, {skipped['verdict']}")
    store = safeedit._git_path("headron-fast-evidence.json")
    saved = store.read_bytes() if store.exists() else None
    gates = [{"id": "contract", "argv": ["python", "scripts/atlas.py", "check"], "mutates": False}]
    key, real_identity = verify.gate_key(gates[0]), verify._program_identity
    try:
        scope = verify.proof_scope(gates[0], "same-tree")
        verify.write_evidence({key: passed | {"id": "contract", "argv": gates[0]["argv"], "scope": scope}})
        reused, stale = verify.reuse_evidence(gates, "same-tree"), verify.reuse_evidence(gates, "other-tree")
        moved = verify.reuse_evidence([gates[0] | {"argv": [*gates[0]["argv"], "--json"]}], "same-tree")
        verify._program_identity = lambda name: "upgraded in place"
        elsewhere = verify.reuse_evidence(gates, "same-tree")
    finally:
        verify._program_identity = real_identity
        store.write_bytes(saved) if saved is not None else store.unlink(missing_ok=True)
    if list(reused) != [key] or stale or moved or elsewhere:
        raise SystemExit(f"FAIL verify reused stale, changed-argv or foreign-environment evidence: {list(reused)} {stale} {moved} {elsewhere}")
    with mutated("atlas.yaml", lambda t: t.replace("  - {id: invariants, argv: [python, scripts/atlas.py, invariants], mutates: false, machine_dependent: false, depends_on: [contract], env: [HEADRON_PRIVATE_TERMS]}\n",
                 "  - {id: invariants, argv: [python, scripts/atlas.py, invariants], mutates: false, machine_dependent: false, depends_on: [contract], env: [HEADRON_PRIVATE_TERMS]}\n  - {id: orphan, argv: [python, scripts/nothing_runs_me.py], mutates: false, machine_dependent: false, depends_on: [contract]}\n", 1)):
        case("a done-set gate no workflow runs FAILS ci_enforces_contract",
             "a gate verify runs locally and nothing runs on a pull request", True, "verify runs it locally and `headron ci` does not", by='inv:ci_enforces_contract')
    # PER-GATE PROOF SCOPE: a declared gate's PASS survives an edit to a file it does not name; a gate
    # with no inputs, a bad declaration, or the landing's strict proof stays whole-tree.
    repo = Path(tempfile.mkdtemp(prefix="headron-scope-"))
    subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=60)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "notes.md").write_text("one\n", encoding="utf-8")
    declared = {"id": "lint", "argv": ["ruff", "check", "."], "mutates": False, "inputs": ["*.py"]}
    empty = declared | {"id": "bad", "inputs": []}
    whole = {"id": "contract", "argv": ["python", "scripts/atlas.py", "check"], "mutates": False}
    store, real_store = Path(tempfile.mkdtemp()) / "evidence.json", verify._evidence_path
    verify._evidence_path = lambda: store
    try:
        tree0 = verify.input_digest(repo)
        verify.write_evidence({verify.gate_key(g, repo): g | {"verdict": "PASS", "scope": verify.proof_scope(g, tree0, repo)}
                               for g in (declared, empty, whole)})
        (repo / "notes.md").write_text("two\n", encoding="utf-8")
        tree1 = verify.input_digest(repo)
        got = (
            len(verify.reuse_evidence([declared], tree1, repo)),  # 1: an unnamed file moved, the declared PASS holds
            len(verify.reuse_evidence([empty], tree1, repo)),  # 0: no inputs means the whole tree
            len(verify.reuse_evidence([whole], tree1, repo)),  # 0: the whole tree moved
            len(verify.reuse_evidence([declared], tree1, repo, scoped=False)),  # 0: a landing is whole-tree
        )
        (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
        got += (len(verify.reuse_evidence([declared], verify.input_digest(repo), repo)),)  # 0: a named input moved
    finally:
        verify._evidence_path = real_store
    if got != (1, 0, 0, 0, 0):
        raise SystemExit(f"FAIL per-gate proof scope: wanted (declared, empty, whole, strict, named-edit) = (1,0,0,0,0), got {got}")
    CASES.append(("a declared gate's PASS survives an edit outside its inputs; a landing and a bad declaration never do",
                  "a lint pass reused after the file it checks changed, or a whole-tree proof weakened by an input list"))
    CASES.append(("verify reads the exit code, labels reused byte-identical evidence, and a gate not run is never a pass",
                  "a done report that is green because a gate was skipped or stale evidence was read as fresh"))
    print("  ok    verify reads the exit code, labels byte-identical evidence, and a gate not run is never a pass")


def hook_chain_cases() -> None:
    """install chains a foreign hook instead of refusing, keeps its veto, and uninstall restores it (3.10.0)."""
    enforce = [sys.executable, str(ROOT / "scripts/enforce.py")]
    with tempfile.TemporaryDirectory() as repo:
        def git(*a: str) -> subprocess.CompletedProcess:
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo,
                                  capture_output=True, text=True, timeout=600, check=False)
        git("init", "-q")
        hook = Path(repo) / ".git/hooks/pre-commit"
        foreign = "#!/bin/sh\n[ -f veto ] && exit 7\nexit 0\n"
        hook.write_text(foreign)
        hook.chmod(0o755)
        if subprocess.run([*enforce, "install"], cwd=repo, capture_output=True, timeout=600, check=False).returncode:
            raise SystemExit("FAIL install refused a repository that already had a hook")
        (Path(repo) / "ok.py").write_text("x = 1\n")
        (Path(repo) / "veto").write_text("")
        git("add", "ok.py", "veto")
        if git("commit", "-qm", "vetoed").returncode == 0:
            raise SystemExit("FAIL the chained hook lost the foreign hook's veto")
        git("rm", "-q", "--cached", "veto")
        (Path(repo) / "veto").unlink()
        if git("commit", "-qm", "clean").returncode != 0:
            raise SystemExit("FAIL a clean commit was refused after chaining")
        (Path(repo) / "bad.py").write_text("def broken(:\n")
        git("add", "bad.py")
        if git("commit", "-qm", "broken").returncode == 0:
            raise SystemExit("FAIL the chained hook let a syntax error commit")
        subprocess.run([*enforce, "uninstall"], cwd=repo, capture_output=True, timeout=600, check=False)
        if hook.read_text() != foreign:
            raise SystemExit("FAIL uninstall did not restore the hook install moved aside")
        git("config", "core.hooksPath", ".githooks")
        if subprocess.run([*enforce, "install"], cwd=repo, capture_output=True, timeout=600, check=False).returncode != 1:
            raise SystemExit("FAIL install wrote into a tracked core.hooksPath")
    CASES.append(("install chains an existing hook, keeps its veto, uninstall restores it, a tracked hooksPath is refused",
                  "an installer that refuses every repository that already has a hook, or silently replaces it"))
    print("  ok    install chains an existing hook, keeps its veto, uninstall restores it, a tracked hooksPath is refused")


def declaration_cases() -> None:
    """Each block atlas.yaml declares is read, and each read refuses the shape that block rots into (3.11.0)."""
    plants = [
        ("an issue route naming an undeclared word FAILS", "a typo read as a topic",
         "  memory: [rust, c, cpp, zig, nim, hare, odin]\n", "  memory: [rust, rsut, c, cpp, zig, nim, hare, odin]\n", "names 'rsut'", 'inv:declarations_are_read'),
        ("a model route naming a host FAILS", "a host listed as a model",
         "  vscode: interactive_ide_agent_host\n", "  vscode: multi_agent_host\n", "a host is not a model", 'inv:declarations_are_read'),
        ("a front_end read split on a comma FAILS", "a declaration half missing once loaded",
         '  reads:\n  - "headron-commands/1 (the roster)"\n',
         "  reads: [tools/atlas-output.schema.json (route, gate)]\n  reads_was:\n  - headron-commands/1\n",
         "a flow value split on a comma", 'inv:declarations_are_read'),
        ("a drift_review tier split over one FAILS", "hot and cold covering more than the tree",
         "  tiers: {hot: 0.15, cold: 0.15}\n", "  tiers: {hot: 0.95, cold: 0.15}\n", "is not a split of one tree", 'inv:declarations_are_read'),
        ("a first_sweep command the CLI lacks FAILS", "an instruction that names a verb nobody answers",
         "run `python scripts/atlas.py gate <file>` in a checkout",
         "run `python scripts/atlas.py gaet <file>` in a checkout", "does not have", 'inv:declarations_are_read'),
        ("a landed state branchstate never reports FAILS", "a vocabulary that describes states no program detects",
         "  landed_states:\n", "  landed_states:\n    shipped: invented\n", "never reports", 'inv:declarations_are_read'),
    ]
    for name, kills, old, new, needle, by in plants:
        with mutated("atlas.yaml", lambda s, o=old, n=new: s.replace(o, n, 1)):
            case(name, kills, True, needle, by=by)


def sandbox_cases() -> None:
    """The generated sandbox isolates what the host rows require, and refuses what a flag cannot give (3.12.0)."""
    import shutil as _shutil

    import sandboxgen
    contract = json.loads((ROOT / "tools/agent-task.example.json").read_text())
    config = json.loads(sandboxgen.CONFIG.read_text())
    argv = sandboxgen.docker_argv(contract, config, "/w", "img")
    need = ["--network", "none", "--read-only", "--cap-drop", "ALL", "no-new-privileges", "--pids-limit", "--memory"]
    if any(n not in argv for n in need) or "/w:/work:rw" not in argv or argv[-2:] != ["timeout", "120"]:
        raise SystemExit(f"FAIL the generated docker sandbox is missing a host row: {argv}")
    try:
        sandboxgen.docker_argv({**contract, "network": "allowlist"}, config, "/w", "img")
        raise SystemExit("FAIL a network allowlist was generated as flags, with no egress proxy behind it")
    except SystemExit as refused:
        if "REFUSED" not in str(refused):
            raise
    CASES.append(("the generated sandbox has every host row, and a network allowlist is refused",
                  "host isolation left to a reading of prose, or an allowlist a flag pretends to enforce"))
    print("  ok    the generated sandbox has every host row, and a network allowlist is refused")
    # PROVEN WHERE IT CAN RUN, never counted where it cannot: the case count must not depend on the machine.
    if not _shutil.which("sandbox-exec"):
        print("        macOS sandbox probe: NOT RUN (no sandbox-exec on this machine)")
        return
    with tempfile.TemporaryDirectory() as work:
        profile = Path(work) / "p.sb"
        profile.write_text(sandboxgen.macos_profile(contract, config, work, str(Path.home())))
        def inside(cmd: str) -> int:
            return subprocess.run(["sandbox-exec", "-f", str(profile), "sh", "-c", cmd], capture_output=True,
                                  timeout=60, check=False).returncode
        probe = Path.home() / ".headron-sandbox-probe"
        results = (inside(f"echo ok > {work}/w"), inside(f"echo x > {probe}"),
                   inside(f"{sys.executable} -c \"import socket; socket.create_connection(('1.1.1.1', 443), 3)\""))
        if results[0] != 0 or results[1] == 0 or results[2] == 0 or probe.exists():
            raise SystemExit(f"FAIL the macOS sandbox did not isolate (worktree, home, network) = {results}")
    print("        macOS sandbox probe: worktree write allowed, home write and network refused")


def plant_journal_cases() -> None:
    """A killed run's plant is found and reverted, never mistaken for the tree's own drift (3.13.0)."""
    saved = (safeedit.plant_journal, safeedit.suite_holds_worktree, os.environ.get("HEADRON_SUITE_PID"))
    with tempfile.TemporaryDirectory() as root:
        journal = Path(root) / "journal"
        journal.mkdir()
        safeedit.plant_journal, safeedit.suite_holds_worktree = (lambda: journal), (lambda: False)
        os.environ["HEADRON_SUITE_PID"] = "0"
        try:
            for name, now in (("a.yaml", "planted\n"), ("b.yaml", "edited after the kill\n")):
                (Path(root) / name).write_text(now)
                (journal / f"{name}.backup").write_text("original\n")
                (journal / f"{name}.planted").write_text("planted\n")
            if len(safeedit.plant_leftovers(Path(root))) != 2:
                raise SystemExit("FAIL a killed run's plants were not found")
            report = safeedit.restore_leftovers(Path(root))
            if (Path(root) / "a.yaml").read_text() != "original\n" or (Path(root) / "b.yaml").read_text() != "edited after the kill\n" \
                    or not any("left alone" in r for r in report):
                raise SystemExit(f"FAIL restore reverted the wrong file or overwrote a later edit: {report}")
        finally:
            safeedit.plant_journal, safeedit.suite_holds_worktree = saved[0], saved[1]
            os.environ["HEADRON_SUITE_PID"] = saved[2] or ""
    CASES.append(("a plant a killed run left is found and reverted; a file edited since is left alone",
                  "a timeout that kills the suite mid-plant, and the plant read later as the tree's own drift"))
    print("  ok    a plant a killed run left is found and reverted; a file edited since is left alone")


def measurable_cases() -> None:
    """Floors only rise, dead symbols are named, every process returns somewhere, and MCP serves context (3.14.0)."""
    with mutated("atlas.yaml", lambda s: s.replace("path: models.*.routed, num: correct, den: asked, floor: 0.94",
                                                   "path: models.*.routed, num: correct, den: asked, floor: 0.99", 1)):
        case("a benchmark under its floor FAILS measurables_only_rise", "a benefit that regressed and nothing noticed",
             True, "the benefit regressed", by='inv:measurables_only_rise')
    with mutated("atlas.yaml", lambda s: s.replace("path: models.*.routed, num: correct, den: asked, floor: 0.94",
                                                   "path: models.*.routed, num: correct, den: asked, floor: 0.5", 1)):
        case("a floor left far below the measurement FAILS", "a gain nobody locked in, lost the next time it slips",
             True, "raise the floor", by='inv:measurables_only_rise')
    with mutated("atlas.yaml", lambda s: s.replace("    returns: the finding, the fix, the scan results", "    returnz: the finding, the fix, the scan results", 1)):
        case("a process that names no return FAILS", "an agent that finishes and does not know what to hand back",
             True, "names no returns", by='inv:declarations_are_read')
    with mutated("docs/wiki/README.md", lambda s: s + "\nRun `python scripts/no_such_tool.py` first.\n"):
        case("a hand-written guide naming a script that is gone FAILS", "a guide that sends the next agent to a deleted tool",
             True, "no_such_tool.py", by='inv:declarations_are_read')
    import headron_mcp
    import orphans
    # A MENTION IS NOT A CALLER: `dead` sits in a comment, a docstring and a YAML comment; `named` is a dispatch string.
    found = orphans.orphans({"scripts/a.py": "def used():\n    pass\ndef dead():\n    pass\ndef named():\n    pass\n",
                             "scripts/b.py": "\"\"\"dead\"\"\"\nused()  # dead\ngetattr(m, \"named\")\n",
                             "atlas.yaml": "# dead runs here\nkey: v\n"})
    if found != ["a.dead"]:
        raise SystemExit(f"FAIL orphans misreads callers: {found}")
    # A backticked name no code defines is stale; plain words, a live name and a string literal are not.
    named = orphans.stale_names({"scripts/a.py": "def live_one():\n    pass\nx = '`in_a_string`'  # `gone_name` `a.live_one` `a.gone`\n",
                                 "docs/a.md": "`live_one(x)` gone_name `doc_gone` `atlas.yaml`\n", "languages/g.md": "`their_api`\n"})
    if named != ["docs/a.md:1 doc_gone", "scripts/a.py:3 gone_name", "scripts/a.py:3 a.gone"]:
        raise SystemExit(f"FAIL stale_names misreads pointers: {named}")
    # A file name in a comment or docstring is a pointer: absent is stale; tracked, a code string or a doc is not.
    gone = orphans.absent_files({"scripts/a.py": '"""See gone.md, kept.py."""\n# dir/lost.py\nx = "used.py"  # used.py\n',
                                 "docs/a.md": "gone.py\n", "languages/g.py": "# theirs.py\n"}, {"kept.py"})
    if gone != ["scripts/a.py:1 gone.md", "scripts/a.py:2 lost.py"]:
        raise SystemExit(f"FAIL absent_files misreads pointers: {gone}")
    # A test is no caller, a re-export reads nothing, an unstarted module is dead, an exemption is no use.
    shipped = {"scripts/a.py": "def live():\n    pass\ndef tested():\n    pass\n", "scripts/a_test.py": "import a\na.tested()\n",
               "scripts/b.py": "from a import tested as tested\nfrom a import live as hot\nhot()\n", "scripts/lonely.py": "x = 1\n"}
    if (orphans.tested_only(shipped) != ["a.tested"] or orphans.unreached(shipped, ["scripts/b.py"]) != ["lonely"]
            or orphans.EXEMPTIONS.sub("", "orphan_exemptions:\n  a.b: why\nnext: 1\n") != "next: 1\n"):
        raise SystemExit("FAIL a test, a re-export or an exemption reads as a use, or an unreached module passes")
    listed = cast(Any, headron_mcp.handle({"id": 1, "method": "resources/list"}))["result"]["resources"]
    read = cast(Any, headron_mcp.handle({"id": 2, "method": "resources/read", "params": {"uri": "headron://atlas/processes"}}))
    bad = cast(Any, headron_mcp.handle({"id": 3, "method": "resources/read", "params": {"uri": "headron://atlas/nope"}}))
    prompt = cast(Any, headron_mcp.handle({"id": 4, "method": "prompts/get", "params": {"name": "plan-change", "arguments": {"path": "x.py"}}}))
    if not listed or "processes:" not in read["result"]["contents"][0]["text"] or "error" not in bad \
            or "headron steps x.py" not in prompt["result"]["messages"][0]["content"]["text"]:
        raise SystemExit("FAIL the MCP route does not serve atlas sections and prompts, or serves an unknown one")
    CASES.append(("orphans names a symbol nothing calls; MCP serves each atlas section and prompt, refusing unknown ones",
                  "dead code read as a capability; context paid on every request instead of when it is read"))
    print("  ok    orphans names a symbol nothing calls; MCP serves each atlas section and prompt, refusing unknown ones")


def flag_feed_cases() -> None:
    """check --json carries each finding with its severity, and MCP refuses verify outright (3.56.0)."""
    import headron_mcp
    atlas_py = [sys.executable, str(ROOT / "scripts/atlas.py"), "check", "--json"]
    with mutated("atlas.yaml", lambda s: s.replace("  - {id: invariants, argv: [python, scripts/atlas.py, invariants], mutates: false, machine_dependent: false, depends_on: [contract], env: [HEADRON_PRIVATE_TERMS]}\n",
                 "  - {id: invariants, argv: [python, scripts/atlas.py, invariants], mutates: false, machine_dependent: false, depends_on: [contract], env: [HEADRON_PRIVATE_TERMS]}\n  - {id: orphan, argv: [python, scripts/none.py], mutates: false, machine_dependent: false, depends_on: [contract]}\n", 1)):
        record = json.loads(subprocess.run(atlas_py, cwd=ROOT, capture_output=True, text=True, timeout=600, check=False).stdout)
    if record["exit"] != 1 or not any(f["severity"] == "error" and "`headron ci` does not" in f["message"] for f in record["findings"]):
        raise SystemExit(f"FAIL check --json did not carry the finding with its severity: {record['findings'][:2]}")
    marker = safeedit._git_path("headron-last-verify.json")
    before = marker.read_bytes() if marker.is_file() else None
    # VERIFY IS UNOFFERED (3.56.0): running declared gates is not read-only; keep it on the explicit CLI.
    ran = headron_mcp.call("verify", {"json": True})
    if not ran.get("isError") or "verify" not in ran["content"][0]["text"]:
        raise SystemExit(f"FAIL the MCP route still offers verify: {ran}")
    if (marker.read_bytes() if marker.is_file() else None) != before:
        raise SystemExit("FAIL the read-only MCP verify overwrote the lane's last verdict")
    CASES.append(("check --json carries each finding with its severity; MCP verify is refused, not run",
                  "an agent regex-parsing a printed list; a read-only route that plants defects in the tree"))
    print("  ok    check --json carries each finding with its severity; MCP verify is refused, not run")


def commit_behaviour_cases() -> None:
    """A staged test file runs at commit and a failing one is refused; a non-test file is only parsed (3.16.0)."""
    import enforce
    with tempfile.TemporaryDirectory() as work:
        good, bad = Path(work) / "test_good.py", Path(work) / "test_bad.py"
        good.write_text("def test_a():\n    assert True\n")
        bad.write_text("def test_a():\n    assert False\n")
        verdicts = cast(Any, (enforce.test_file(good), enforce.test_file(bad), enforce.test_file(ROOT / "scripts/doctor.py")))
    gap = enforce.missing_declared("E   ModuleNotFoundError: No module named 'defusedxml.ElementTree'")
    typo = enforce.missing_declared("E   ModuleNotFoundError: No module named 'defusedxmll'")
    if gap != "defusedxml" or typo:
        raise SystemExit(f"FAIL a runner missing a locked dependency must SKIP and a typo must FAIL: {gap!r} {typo!r}")
    if not _shutil_which("pytest"):
        print("        commit-time test probe: NOT RUN (no pytest on this machine)")
        return
    if verdicts[0][0] != "PASS" or verdicts[1][0] != "FAIL" or verdicts[2] is not None:
        raise SystemExit(f"FAIL the commit hook misjudged behaviour: {verdicts}")
    if "test_bad.py::test_a" not in verdicts[1][1]:
        raise SystemExit(f"FAIL the refusal lost the failing test identity: {verdicts[1]}")
    print("        commit-time test probe: a passing test passes, a failing one is refused, other files are parsed only")


def _shutil_which(name: str) -> bool:
    import shutil as _shutil
    return bool(_shutil.which(name))


def edit_route_cases() -> None:
    """The edit route writes only inside the contract, counts the budget first, audits everything (3.17.0)."""
    import agentaudit
    import atlasindex
    import headron_edit
    target = "examples/python/bounded_async.py"
    original = (ROOT / target).read_bytes()
    # THE PLACE MOVES WITH THE PATH (3.36.0). This borrows the reference contract and points it at
    # `examples/`, so it must carry what THAT place declares — `contract_scope_errors` refused it
    # the first time the scope roster shipped, which is the rule working rather than the rule being
    # wrong: a contract keeping the proofs of the directory it used to edit proves the wrong thing.
    contract = {**json.loads((ROOT / "tools/agent-task.example.json").read_text()), "task_id": "edit-route-probe",
                "allowed_paths": [target], "budgets": {"files_changed": 1, "lines_changed": 3},
                "acceptance": {"required_checks": ["contract", "examples"], "side_effects": "none"}}
    handle, probe = tempfile.mkstemp(prefix="headron-edit-contract-", suffix=".json")  # per run: /tmp is shared
    os.write(handle, json.dumps(contract).encode())
    os.close(handle)
    stream = agentaudit.stream_path("edit-route-probe")
    saved_env = os.environ.pop("HEADRON_READ_ONLY", None)
    try:
        if headron_edit.start(str(probe)) is not None:
            raise SystemExit("FAIL the edit route refused a valid contract")
        line = original.decode().splitlines()[0]
        done, _ = headron_edit.apply_edit(target, line, line + "  ")
        outside, why_out = headron_edit.apply_edit("scripts/doctor.py", "x", "y")
        over, why_over = headron_edit.apply_edit(target, line + "  ", "a\nb\nc\nd")
        events = [e.get("event") for e in map(json.loads, stream.read_text().splitlines())] if stream.exists() else []
        os.environ["HEADRON_READ_ONLY"] = "1"
        refused_ro = headron_edit.start(str(probe))
    finally:
        (ROOT / target).write_bytes(original)
        stream.unlink(missing_ok=True)
        os.unlink(probe)
        os.environ.pop("HEADRON_READ_ONLY", None)
        if saved_env is not None:
            os.environ["HEADRON_READ_ONLY"] = saved_env
    if not done or outside or "sandbox" not in why_out or over or "budget" not in why_over \
            or events.count("policy_denied") != 2 or "file_changed" not in events or not refused_ro:
        raise SystemExit(f"FAIL the edit route: done={done} out={why_out} over={why_over} events={events}")
    hits = atlasindex.search("typechecker", 10)
    if "compiler_or_typechecker" not in atlasindex._identifiers() or not hits:
        raise SystemExit("FAIL a plain-words query does not reach the declared identifier that contains it")
    CASES.append(("the edit route writes only inside the contract, refuses sandbox and budget, audits all, never under read-only",
                  "an agent's own shell writing wherever it likes, with the controls on the honour system"))
    print("  ok    the edit route writes only inside the contract, refuses sandbox and budget, audits all, never under read-only")


def public_surface_cases() -> None:
    """The public-repository rule bites: a home path in a doc, and a log no longer ignored (3.18.0)."""
    # Built at run time: the literal in this file would itself be the leak this case plants.
    home = "/" + "/".join(("Users", "someone", "project", "notes.md"))
    with mutated("docs/wiki/README.md", lambda s: s + f"\nSee {home}\n"):
        case("a home path in a tracked doc FAILS public_tree_leaks_nothing", "a machine and a person named in a public tree",
             True, "carries a home path", by='inv:public_tree_leaks_nothing')
    with mutated(".gitignore", lambda s: s.replace("\n*.log\n", "\n", 1)):
        case("a runtime log no longer ignored FAILS public_tree_leaks_nothing", "a log committed with every path it printed",
             True, "run.log is not gitignored", by='inv:public_tree_leaks_nothing')
    # Built at run time for the same reason: this file is itself tracked, so the literal would fail the scan.
    price = "$" + "39" + "/user/" + "month"
    with mutated("docs/wiki/README.md", lambda s: s + f"\nTier: {price}\n"):
        case("a seat price in a tracked doc FAILS public_tree_leaks_nothing", "business pricing published in the public repo",
             True, "carries a pricing or plan term", by='inv:public_tree_leaks_nothing')


def role_cases() -> None:
    """A role runs under a declared profile, and resume always names one next action (3.19.0)."""
    with mutated("atlas.yaml", lambda s: s.replace("  reviewer: {writes: false, task_profile: default,", "  reviewer: {writes: false, task_profile: reviewing,", 1)):
        case("a role under an undeclared task profile FAILS declarations_are_read", "a role switch that is scope drift wearing a name",
             True, "runs under task profile 'reviewing'", by='inv:declarations_are_read')
    with mutated("pyproject.toml", lambda s: s.replace('Issues = "', 'Homepage = "x"\nIssues = "', 1)):
        case("a tracked TOML file that does not parse FAILS", "a duplicate key that hides in a file only one tool reads",
             True, "is not valid TOML", by="parse_errors")
    with mutated(".github/workflows/release.yml", lambda s: s.replace("jobs:", "jobs: [", 1)):
        case("a tracked YAML file that does not parse FAILS", "a workflow the forge drops with no run", True, "not valid YAML", by="parse_errors")
    with mutated(".githooks/pre-commit", lambda s: s.replace("#!/bin/sh\n", "#!/bin/sh\nif then\n", 1)):
        case("a tracked hook that does not parse FAILS", "a hook that dies and never gates a commit", True, "not valid sh", by="parse_errors")
    out =subprocess.run([sys.executable, str(ROOT / "scripts/atlas.py"), "resume", "--json"], cwd=ROOT,
                         capture_output=True, text=True, timeout=600, check=False)
    state = json.loads(out.stdout)
    if out.returncode != 0 or not state.get("next") or "branch" not in state:
        raise SystemExit(f"FAIL headron resume did not name a next action: {out.stdout[:200]}")
    CASES.append(("headron resume rebuilds the lane state and names one next action",
                  "an agent picking up interrupted work from memory instead of from the tree"))
    print("  ok    headron resume rebuilds the lane state and names one next action")


def intake_loop_cases() -> None:
    """A prompt is digested or questioned, never guessed; lessons count once per run; the fast loop is scoped (3.20.0)."""
    import intake
    import verify
    whole = intake.digest("fix the retry bug in scripts/resilience.py so the tests pass")
    vague = intake.digest("make it better")
    mixed = intake.digest("review scripts/leaks.py for security and the dependency lock, it must pass")
    if whole["questions"] or whole["files"][0]["route"] != "python" or len(vague["questions"]) != 2 \
            or mixed["questions"] or "vulnerability_scan" not in mixed["gates"] or "codeql" not in mixed["gates"]:
        raise SystemExit(f"FAIL intake guessed or missed a slot: {whole['questions']} {vague['questions']} {mixed['questions']}")
    store = safeedit._git_path("headron-lessons.json")
    saved = store.read_bytes() if store.exists() else None
    try:
        store.unlink(missing_ok=True)
        rows = [{"id": f"formatter:{n}", "verdict": "FAIL", "why": "same"} for n in "ab"]
        once, twice = verify.learn(rows), verify.learn(rows)
        verify.learn([{"id": "formatter:a", "verdict": "FAIL", "why": "took 12s"}])
        counted = verify.learn([{"id": "formatter:a", "verdict": "FAIL", "why": "took 13s"}])  # one cause, a new number
    finally:
        store.write_bytes(saved) if saved is not None else store.unlink(missing_ok=True)
    fast = {r["id"].split(":")[0] for r in verify.changed_gates()}
    if once or not twice or not counted or "formatter" in fast:
        raise SystemExit(f"FAIL lessons or fast loop: once={once} twice={twice} counted={counted} fast={fast}")
    CASES.append(("intake asks instead of guessing; a lesson counts once per run; the fast loop holds only its declared gates",
                  "a vague prompt filled with invention; one cause counted per file; a fast loop enforcing gates the repo never adopted"))
    print("  ok    intake asks instead of guessing; a lesson counts once per run; the fast loop holds only its declared gates")


def evidence_cases() -> None:
    """No typed count in any doc, no decision without evidence, no hook-only gate (3.21.0)."""
    count = "2" + "6"  # built at run time: the literal would itself be the drift this case plants
    with mutated("docs/wiki/README.md", lambda s: s + f"\nHeadron covers {count} languages.\n"):
        case("a count typed into any tracked doc FAILS", "a number accurate the day it was written",
             True, f"types '{count} languages'", by='inv:declarations_are_read')
    with mutated("docs/systems/decisions.yaml", lambda s: s.replace("  evidence:\n", "  evidenze:\n", 1)):
        case("a decision without evidence FAILS", "a design choice argued from taste with nothing measured behind it",
             True, "carries no evidence", by='inv:declarations_are_read')
    with mutated(".githooks/pre-commit", lambda s: s.replace('"scripts/contextcost.py"', '"scripts/contextcost.py" "scripts/leaks.py"', 1)):
        case("a gate only the commit hook runs FAILS", "a local habit that CI and verify never enforce",
             True, "the hook and verify disagree", by='inv:declarations_are_read')


def cadence_cases() -> None:
    """The box adds up, reserves its verification, and a percentage claim cannot walk past the guard (3.22.0)."""
    import cadence
    with mutated("atlas.yaml", lambda s: s.replace("- {id: repair, weight: 15,", "- {id: repair, weight: 14,", 1)):
        case("a time box whose phases do not add up FAILS", "a schedule that reads complete and loses a minute somewhere",
             True, "the clock does not add up", by='inv:declarations_are_read')
    with mutated("atlas.yaml", lambda s: s.replace("- {id: verify, weight: 7, reserve: true,", "- {id: verify, weight: 7,", 1)):
        case("a cadence with no reserved verification FAILS", "a verification budget taken from whatever is left at the end",
             True, "reserve phases, not one", by='inv:declarations_are_read')
    pct = "9" + "5% fewer tokens"
    with mutated("docs/wiki/README.md", lambda s: s + f"\nHeadron reads {pct}.\n"):
        case("a percentage claim typed into a doc FAILS", "the most quotable shape in the repository, measured by nothing",
             True, "types '95%'", by='inv:declarations_are_read')
    scaled = cadence.schedule(60)
    reserve = next(p for p in scaled["phases"] if p["reserve"])
    if round(scaled["phases"][-1]["ends"]) != 60 or reserve["minutes"] <= 0 or scaled["wip"] != 1:
        raise SystemExit(f"FAIL the cadence does not scale to another box: {scaled['phases'][-1]}, reserve {reserve['minutes']}")
    CASES.append(("the cadence scales to any box with its reserve intact",
                  "a schedule true only at the one length it was written for"))
    print("  ok    the cadence scales to any box with its reserve intact")


def delegation_cases() -> None:
    """A handoff carries all six fields, and a returned result is never taken on its own authority (3.23.0)."""
    import delegate
    with mutated("atlas.yaml", lambda s: s.replace("    acceptance: {ask:", "    acceptanze: {ask:", 1)):
        case("a delegation contract missing acceptance FAILS", "a delegate that judges its own work",
             True, "delegation_contract omits acceptance", by='inv:declarations_are_read')
    with mutated("atlas.yaml", lambda s: s.replace(
            "  - 'what comes back is a HYPOTHESIS until an instrument in this repository confirms it", "  - 'trust it", 1)):
        case("a delegation contract that does not call a result a hypothesis FAILS",
             "a delegate's answer landed on its own authority", True, "taken on its own authority", by='inv:declarations_are_read')
    with mutated("scripts/delegate.py", lambda s: s.replace('"<brief>every', 'f"<task>{record[\'task\']}</task>\\n<brief>every', 1)
                 .replace("\\n<task>{record['task']}</task>\"", "\"", 1)):
        case("a delegate brief that states its task BEFORE its context FAILS", "a task-first prompt: a cache miss "
             "every time, and the order Anthropic reports answers worse", True, "the delegate prompt does not END with its ask", by='inv:declarations_are_read')
    fields = set(delegate.brief("x")["brief"])
    if fields != {"goal", "scope", "acceptance", "returns", "forbidden", "read_only"} or not delegate.brief("x")["on_return"]:
        raise SystemExit(f"FAIL the printed brief does not carry the declared fields: {fields}")
    CASES.append(("the delegation brief prints every declared field and what to do with the answer",
                  "an under-specified handoff, the largest measured cause of multi-agent failure"))
    print("  ok    the delegation brief prints every declared field and what to do with the answer")
