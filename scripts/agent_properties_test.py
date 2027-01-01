"""Property-based tests for the policy core: invariants over generated inputs, not planted examples.

WHY (2.28.0). agent_test plants the defects someone already imagined. A property states what must
hold for EVERY input — forbidden beats allowed, a lower budget never raises capacity, removing any
audit event breaks the chain — and a seeded generator hunts the boundary combinations no
hand-written fixture named. Stdlib `random` with a printed seed, so a failure replays exactly.

EACH PROPERTY IS MUTATION-TESTED BY CONSTRUCTION. It runs twice: against the real function, where
it must hold on every trial, and against a planted wrong implementation, where it must FAIL on at
least one. A property that also passes the mutant is too weak to catch the defect it names — the
harness is an instrument too. Counted into agent_test's CASES, so a skipped property moves its total.

WHAT IT DOES NOT PROVE. That the generator reaches every region: it draws from a declared alphabet
of path segments, budgets and fields. It widens what the planted suite covers; it does not replace it.
"""

from __future__ import annotations

import json
import random
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import agentaudit
import agenteffects
import agentpolicy
import headronlang
from agentpolicy import Verdict
from agentvocab import REPORTED_BUDGETS

SEED, TRIALS = 20260925, 200
SEGMENTS = ["a", "ab", "abc", "docs", "docsx", "lib", "src", "x1", "t_2", "z"]


def _path(rng: random.Random, depth: int = 3) -> str:
    return "/".join(rng.choice(SEGMENTS) for _ in range(rng.randint(1, depth)))


def forbidden_dominates(verdict: Callable[[dict, str], Verdict]) -> bool:
    rng = random.Random(SEED)
    for _ in range(TRIALS):
        forbidden = _path(rng, 2)
        child = f"{forbidden}/{_path(rng, 2)}" if rng.random() < 0.5 else forbidden
        contract = {"allowed_paths": [forbidden.split("/")[0]], "forbidden_paths": [forbidden]}
        if verdict(contract, child).allowed:
            return False
    return True


def prefix_is_a_boundary(prefixed: Callable[[str, list[str]], str | None]) -> bool:
    rng = random.Random(SEED + 1)
    for _ in range(TRIALS):
        base = rng.choice(SEGMENTS)
        sibling = base + rng.choice(["x", "_old", "2"]) + "/" + _path(rng, 2)
        if prefixed(sibling, [base]) is not None:
            return False
    return True


def traversal_never_allowed(verdict: Callable[[dict, str], Verdict]) -> bool:
    rng = random.Random(SEED + 2)
    for _ in range(TRIALS):
        head = rng.choice(SEGMENTS)
        escape = rng.choice([f"{head}/../../{_path(rng)}", f"/{head}/{_path(rng)}", f"{head}/../../../etc"])
        if verdict({"allowed_paths": [head, "."], "forbidden_paths": []}, escape).allowed:
            return False
    return True


def budgets_monotone(effective: Callable[[dict[str, dict[str, int]]], dict[str, int]]) -> bool:
    rng = random.Random(SEED + 3)
    ceilings = agentpolicy.policy().get("default_budgets") or {}
    for _ in range(TRIALS):
        asked = {k: rng.randint(0, 2 * int(v)) for k, v in ceilings.items()}
        lower = {k: rng.randint(0, v) for k, v in asked.items()}
        high, low = effective({"budgets": asked}), effective({"budgets": lower})
        if any(high[k] > int(ceilings[k]) or low[k] > high[k] for k in ceilings):
            return False
    return True


def hash_is_identity(hasher: Callable[[dict], str]) -> bool:
    rng = random.Random(SEED + 4)
    for _ in range(TRIALS):
        keys = rng.sample(["task_id", "objective", "allowed_paths", "base_commit", "budgets"], 4)
        contract = {k: rng.choice([1, "v", ["p"], {"n": rng.randint(0, 9)}]) for k in keys}
        shuffled = dict(reversed(list(contract.items())))
        changed = {**contract, keys[0]: ["changed", rng.random()]}
        if (
            hasher(contract) != hasher(shuffled)
            or hasher(contract) == hasher(changed)
            or hasher(contract) != hasher({**contract, "outcome": {"any": rng.random()}})
        ):
            return False
    return True


def approval_binds_every_field(verdict: Callable[..., Verdict]) -> bool:
    rng = random.Random(SEED + 5)
    rules = agentpolicy.policy()["approval"]
    for _ in range(TRIALS):
        action = rng.choice(rules["required_for"])
        contract = {"base_commit": f"{rng.getrandbits(40):x}", "objective": rng.random()}
        diff, now = f"{rng.getrandbits(64):x}", rng.randint(10_000, 20_000)
        token = {
            "contract_hash": agentpolicy.contract_hash(contract),
            "action": action,
            "diff_hash": diff,
            "repository": (agentpolicy.ROOT / "VERSION").parent.name,
            "base_commit": contract["base_commit"],
            "issued_at": now - rng.randint(0, 60),
            "approver_role": rng.choice(rules["approver_roles"]),
        }
        field = rng.choice(rules["binds_to"])
        if not verdict(contract, action, token, now, diff).allowed:
            return False
        if verdict(contract, action, {**token, field: "tampered"}, now, diff).allowed:
            return False
    return True


def audit_detects_any_loss(verify: Callable[[Path], bool]) -> bool:
    rng = random.Random(SEED + 6)
    kinds = agentaudit._rules()["events"]
    with tempfile.TemporaryDirectory() as tmp:
        for trial in range(TRIALS // 10):
            path = Path(tmp) / f"s{trial}.jsonl"
            for _ in range(rng.randint(3, 8)):
                agentaudit.append(path, rng.choice(kinds), {"n": rng.random()})
            lines = path.read_text(encoding="utf-8").splitlines()
            victim = rng.randrange(len(lines) - 1)
            if rng.random() < 0.5:
                del lines[victim]
            else:
                event = json.loads(lines[victim])
                event["body"] = {"n": "rewritten"}
                lines[victim] = json.dumps(event, sort_keys=True, separators=(",", ":"))
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            if not verify(path):
                return False
    return True


# YAML'S HAZARDS, AS ATOMS: an indicator at a value's start, `: ` and ` #` mid-value, flow punctuation,
# words that load as bool/null/number/date, both quote marks, a line break, and the `?` after a
# non-ASCII letter that libyaml reads and the pure parser refuses.
YAML_ATOMS = [
    ":",
    ": ",
    "'",
    '"',
    ",",
    ", ",
    "#",
    " #",
    "{",
    "}",
    "[",
    "]",
    "- ",
    "&a",
    "*a",
    "!x",
    "|",
    ">",
    "%",
    "@",
    "`",
    " ",
    "\\",
    "yes",
    "no",
    "null",
    "~",
    "1.0",
    "0x1F",
    "1e3",
    "---",
    "?",
    "é",
    "\t",
    "\n",
    "a",
    "word",
]


def yaml_value_round_trips(quote: Callable[[str], str]) -> bool:
    """Every emitted value loads back as exactly its text, plain and inside a flow map, under BOTH parsers."""
    import yaml  # noqa: PLC0415

    loaders = [yaml.SafeLoader, *([yaml.CSafeLoader] if hasattr(yaml, "CSafeLoader") else [])]
    rng = random.Random(SEED + 7)
    for _ in range(TRIALS):
        # HALF ARE ONE HAZARD BETWEEN TWO WORDS: a pile of atoms nearly always forces quotes, so the
        # plain-style branch — where the parsers part — was reached on a handful of 200 draws.
        text = (
            "".join(rng.choice(YAML_ATOMS) for _ in range(rng.randint(0, 6)))
            if rng.random() < 0.5
            else rng.choice(["a", "word", "é"]) + rng.choice(YAML_ATOMS) + rng.choice(["", "a", "no"])
        )
        try:
            out = quote(text)
            if any(
                yaml.load(f"k: {out}", Loader=ld)["k"] != text
                or yaml.load(f"k: {{v: {out}}}", Loader=ld)["k"]["v"] != text
                for ld in loaders
            ):  # noqa: S506 — safe loaders only
                return False
        except (ValueError, yaml.YAMLError, TypeError, KeyError):
            return False
    return True


def tree_sized_cwd_refused(refuses: Callable[[str, str], bool]) -> bool:
    rng = random.Random(SEED)
    for _ in range(TRIALS):
        home = f"/Users/{rng.choice(SEGMENTS)}"
        if not all(refuses(c, home) for c in ("/", "/Users", "/tmp", home, f"{home}/")):
            return False
        if refuses(f"{home}/{_path(rng)}", home):
            return False
    return True


def _report(rng: random.Random) -> object:
    """A usage report: usually well formed, sometimes the shapes a careless host sends."""
    good = {k: rng.randint(0, 2000) for k in rng.sample(REPORTED_BUDGETS, rng.randint(1, len(REPORTED_BUDGETS)))}
    bad = [{}, [1], {"tool_calls": 1}, {"input_tokens": "few"}, {"cost_microusd": -1}, {**good, "retries": 0}]
    return good if rng.random() < 0.6 else rng.choice(bad)


def usage_held_to_reported_ceilings(verdict: Callable[[dict, object], Verdict]) -> bool:
    rng = random.Random(SEED + 9)
    for _ in range(TRIALS):
        ceilings = {
            k: rng.randint(1, 1500) for k in rng.sample(REPORTED_BUDGETS, rng.randint(0, len(REPORTED_BUDGETS)))
        }
        report = _report(rng)
        fits = (
            isinstance(report, dict)
            and bool(report)
            and set(report) <= set(REPORTED_BUDGETS)
            and all(type(v) is int and 0 <= v <= ceilings.get(k, v) for k, v in report.items())
        )
        if verdict({"budgets": ceilings}, report).allowed != fits:
            return False
    return True


def delegate_bounded_on_every_axis(errors: Callable[[dict], list[str]]) -> bool:
    rng = random.Random(SEED + 10)
    for _ in range(TRIALS):
        axes = rng.sample(headronlang.BUDGET_AXES, rng.randint(1, len(headronlang.BUDGET_AXES)))
        own = {k: rng.randint(1, 100) for k in axes}
        handed = {k: rng.randint(1, 120) for k in rng.sample(axes, rng.randint(1, len(axes)))}
        contract = {"effects": ["delegate"], "budgets": own, "delegate_budget": handed}
        if bool(errors(contract)) != any(v > own[k] for k, v in handed.items()):
            return False
    return True


def every_budget_axis_compiles(parse: Callable[[str], dict]) -> bool:
    rng = random.Random(SEED + 11)
    for _ in range(TRIALS):
        chosen = {k: rng.randint(1, 10**6) for k in rng.sample(headronlang.BUDGET_AXES, rng.randint(1, 4))}
        lines = "".join(f"    {k} {v}\n" for k, v in chosen.items())
        if parse(f'task t {{\n  objective "o"\n  budget {{\n{lines}  }}\n}}\n').get("budgets") != chosen:
            return False
    return True


def _runner_axes_only(contract: dict) -> dict:
    return {
        **contract,
        "delegate_budget": {k: v for k, v in contract["delegate_budget"].items() if k not in REPORTED_BUDGETS},
    }


def _allow_first(contract: dict, candidate: str, mode: str = "write"):
    if agentpolicy._prefixed(candidate, contract.get("allowed_paths")):
        return Verdict(True, "sandbox", "planted: allowed checked before forbidden")
    return agentpolicy.path_verdict(contract, candidate, mode)


PROPERTIES = [
    (
        "forbidden_paths dominates allowed_paths for every generated path",
        forbidden_dominates,
        agentpolicy.path_verdict,
        _allow_first,
    ),
    (
        "a prefix covers itself and its children, never a sibling sharing its spelling",
        prefix_is_a_boundary,
        agentpolicy._prefixed,
        lambda p, ps: next((x for x in ps if p.startswith(x)), None),
    ),
    (
        "traversal and absolute paths are never allowed, even under an allow of '.'",
        traversal_never_allowed,
        agentpolicy.path_verdict,
        lambda c, p, m="write": Verdict(bool(agentpolicy._prefixed(p.lstrip("/"), c["allowed_paths"])), "sandbox", ""),
    ),
    (
        "a lower contract budget never raises capacity, and nothing exceeds the ceiling",
        budgets_monotone,
        agentpolicy.effective_budgets,
        lambda c: {
            k: max(int(v), int((c.get("budgets") or {}).get(k, v)))
            for k, v in (agentpolicy.policy().get("default_budgets") or {}).items()
        },
    ),
    (
        "host-reported usage passes only as nonnegative integers within every reported ceiling",
        usage_held_to_reported_ceilings,
        agenteffects.usage_verdict,
        lambda c, u: agentpolicy.budget_verdict(c, u if isinstance(u, dict) else {}),
    ),
    (
        "a delegate is never handed more than its parent holds, on any budget axis",
        delegate_bounded_on_every_axis,
        agenteffects.delegation_errors,
        lambda c: agenteffects.delegation_errors(_runner_axes_only(c)),
    ),
    (
        "every budget axis, counted or reported, compiles from a program into its contract",
        every_budget_axis_compiles,
        headronlang.parse,
        lambda t: {"budgets": {k: v for k, v in headronlang.parse(t)["budgets"].items() if k not in REPORTED_BUDGETS}},
    ),
    (
        "the contract hash ignores key order and outcome, and moves with any value",
        hash_is_identity,
        agentpolicy.contract_hash,
        lambda c: json.dumps(c, default=str),
    ),
    (
        "an approval token refuses when ANY bound field is tampered",
        approval_binds_every_field,
        agentpolicy.approval_verdict,
        lambda c, a, t, now, d: agentpolicy.approval_verdict(c, a, {**t, "diff_hash": d}, now, d),
    ),
    (
        "removing or rewriting any audit event breaks verification",
        audit_detects_any_loss,
        agentaudit.verify,
        lambda p: [x for x in agentaudit.verify(p) if "hash to its seal" in x],
    ),
    (
        "headron doctor flags a tree-sized working directory and passes a project inside home",
        tree_sized_cwd_refused,
        lambda cwd, home: not __import__("doctor")._cwd_row(cwd, home)["ok"],
        lambda cwd, home: False,
    ),
    (
        "safeedit.yaml_value round-trips any text under both YAML parsers",
        yaml_value_round_trips,
        __import__("safeedit").yaml_value,
        lambda t: f"'{t}'",
    ),
]


def run(harness: ModuleType) -> None:
    """Each property must HOLD on the real function and FAIL on its planted mutant."""
    for name, prop, real, mutant in PROPERTIES:
        held, killed = prop(real), not prop(mutant)
        harness.check(
            f"property: {name}",
            "an invariant that holds only on the examples someone wrote",
            held and killed,
            f"real {'held' if held else 'BROKE'}, mutant {'killed' if killed else 'SURVIVED'}",
        )
    print(f"  properties: {len(PROPERTIES)} x up to {TRIALS} trials, seed {SEED}, each mutation-tested")
