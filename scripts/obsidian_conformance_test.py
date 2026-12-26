#!/usr/bin/env python3
"""The Obsidian plugin's verifier, integrations/obsidian, answers as the Python reference does.

proves: the plugin's stored vectors are the ones receiptvectors.py, ronvectors.py and the `cases` part write now; and, run directly
  with Node and the plugin's packages installed, its verifier agrees with `receipt.verify_any` and
  `ronbundle.verify` on goverify_conformance_test's seeded mutations, finding for finding.
does_not_prove: anything about the plugin's screens or Obsidian itself, or who signed.
closed_by: `npm run check` in integrations/obsidian, which lints, builds and runs the vectors through the plugin.

  python scripts/obsidian_conformance_test.py [--write]

--write refreshes the stored vectors and prints the digests test/verify.test.ts pins. The planted suite runs only the
vector comparison. Without Node or the plugin's packages the differential is NOT RUN (exit 3), never a pass.
"""

from __future__ import annotations

import base64
import hashlib
import json
import random
import shutil
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory

import design
import extension
import goverify_conformance_test
import receipt
import receiptvectors
import ronvectors

DESIGN_SEED, DESIGN_STORED, DESIGN_MUTATIONS = 20, 60, 3000
PLUGIN = Path(__file__).resolve().parent.parent / "integrations" / "obsidian"
STORED = PLUGIN / "test" / "vectors"


def design_receipts(count: int) -> list[bytes]:
    """Seeded design receipts, about a third intact: built by the module, then changed, then mostly resealed."""
    module, rng = design.module("receipt"), random.Random(DESIGN_SEED)
    made = []
    while len(made) < count:
        states = [rng.choice(("PASS", "PASS", "PASS", *module.STATES)) for _ in range(rng.choice((1, 1, 2, 4)))]
        checks = [{"id": f"check{at}", "state": state, "duration_ms": at} for at, state in enumerate(states)]
        body = module.build_receipt("c" * 64, rng.choice(("b" * 64, "b" * 64, None)), checks, {"mode": "static"})
        if len(made) % 3:
            goverify_conformance_test.change(rng, body)
        if rng.random() < 0.7:
            with suppress(ValueError, TypeError, KeyError, AttributeError):
                for at, check in enumerate(body["checks"]):
                    check["evidence_digest"] = module.check_evidence_digest(
                        at, body["input_digest"], body["policy_digest"], check
                    )
            with suppress(ValueError, TypeError):
                body["receipt_id"] = module.digest_json({k: v for k, v in body.items() if k != "receipt_id"})
        with suppress(ValueError, TypeError):
            made.append(json.dumps(body).encode())
    return made


def generated() -> dict[str, str]:
    """The stored files as the generators would write them: contents in base64, each refusal with its phrases."""
    receipts = [
        {"name": c["name"], "expect": c["expect"], "data": base64.b64encode(c["text"].encode()).decode()}
        for c in receiptvectors.vectors()
    ]
    designs = [
        {"name": f"design {at}", "findings": receipt.verify_any(data), "data": base64.b64encode(data).decode()}
        for at, data in enumerate(design_receipts(DESIGN_STORED))
        if json.loads(data).get("kind") == receipt.DESIGN_KIND
    ]
    bundles = [{**c, "marks": list(ronvectors.MARKS.get(c["expect"], ()))} for c in ronvectors.vectors()]
    held = extension.load("cases")
    return {
        name: json.dumps(cases, indent=1) + "\n"
        for name, cases in (
            ("receipts.json", receipts),
            ("designs.json", designs),
            ("bundles.json", bundles),
            *(held.plugin_vectors().items() if held else ()),
        )
    }


def test_stored_vectors_are_current() -> None:
    stale = [name for name, text in generated().items() if (STORED / name).read_text(encoding="utf-8") != text]
    assert not stale, f"{stale} drifted from the generators: run `python scripts/obsidian_conformance_test.py --write`"


def run_cases() -> None:
    """The planted suite's entry, called by receipt_test.py; it adds no case row."""
    test_stored_vectors_are_current()


def differential() -> str | None:
    """The seeded differential against the plugin's own command line, or None where it cannot be built."""
    node = shutil.which("node")
    if not node or not (PLUGIN / "node_modules" / "esbuild").is_dir():
        return None
    subprocess.run([node, "esbuild.config.mjs", "--test"], cwd=PLUGIN, check=True, timeout=120)
    with TemporaryDirectory() as tmp:
        command = Path(tmp) / "verify"
        command.write_text(f'#!/bin/sh\nexec "{node}" "{PLUGIN / "build" / "cli.mjs"}" "$@"\n', encoding="utf-8")
        command.chmod(0o755)
        inputs = design_receipts(DESIGN_MUTATIONS)
        said = goverify_conformance_test.batch(command, [{"data": base64.b64encode(data).decode()} for data in inputs])
        wanted = [receipt.verify_any(data) for data in inputs]
        wrong = [
            f"{data[:400]!r}\n  python {want}\n  plugin {got}"
            for data, want, got in zip(inputs, wanted, said, strict=True)
            if json.loads(data).get("kind") == receipt.DESIGN_KIND and want != got.get("findings")
        ]
        assert not wrong, f"{len(wrong)} design disagreements\n" + "\n".join(wrong[:8])
        intact = sum(not want for want in wanted)
        assert intact >= DESIGN_MUTATIONS // 8, f"too few intact design receipts: {intact}"
        line = goverify_conformance_test.differential(command)
        return f"{line}; {len(inputs)} design receipts ({intact} intact), 0 disagreements"


def main() -> int:
    if sys.argv[1:] == ["--write"]:
        for name, text in generated().items():
            (STORED / name).write_text(text, encoding="utf-8")
            print(f"{name} {hashlib.sha256(text.encode()).hexdigest()[:16]}")
        return 0
    if sys.argv[1:]:
        print(__doc__)
        return 0 if sys.argv[1] in {"-h", "--help"} else 2
    test_stored_vectors_are_current()
    print("ok    stored vectors match the generators")
    line = differential()
    if line is None:
        print("NOT RUN differential: needs node and `npm ci` in integrations/obsidian")
        return 3
    print(f"ok    {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
