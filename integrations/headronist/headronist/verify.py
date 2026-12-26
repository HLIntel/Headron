"""Headronist verification runner: executes declared gates and emits a self-verifying receipt.

Exit codes mirror Headron verify:
  0 -> PASS
  1 -> FAIL
  2 -> NOT RUN (incomplete or skipped gate, including unavailable rendered runner)
"""

import argparse
import functools
import hashlib
import json
import py_compile
import sys
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import composition, hygiene, quality_gate, receipt, registry

ROOT = Path(__file__).resolve().parents[1]
INPUT_DIRS = ("contracts", "foundations", "components", "engines", "examples", "headronist", "tests")


def _tree_digest(root=ROOT):
    digest = hashlib.sha256()
    files = []
    for folder in INPUT_DIRS:
        base = root / folder
        if base.is_dir():
            files.extend(
                p
                for p in base.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith(".")
            )
    for path in sorted(files):
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def _policy_digest(root=ROOT):
    raw = json.loads((root / "contracts/quality.v1.json").read_text(encoding="utf-8"))
    return receipt.digest_json(raw)


def _check_syntax_parse(root=ROOT):
    errors = []
    for path in sorted((root / "contracts").glob("*.json")):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            errors.append(f"{path.relative_to(root)}: {exc}")
    with tempfile.TemporaryDirectory() as tmp:
        for path in sorted((root / "headronist").glob("*.py")):
            try:
                py_compile.compile(str(path), cfile=str(Path(tmp) / (path.stem + ".pyc")), doraise=True)
            except py_compile.PyCompileError as exc:
                errors.append(f"{path.relative_to(root)}: {exc}")
    if errors:
        return "FAIL", "; ".join(errors[:3])
    return "PASS", None


def _run_rendered_playwright(root=ROOT):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "NOT RUN", "playwright python package not installed"

    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    findings = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width in (375, 1280):
                ctx = browser.new_context(viewport={"width": width, "height": 812})
                page = ctx.new_page()
                for example in sorted((root / "examples").glob("*.html")):
                    url = f"http://127.0.0.1:{port}/examples/{example.name}"
                    page.goto(url, wait_until="domcontentloaded")
                    metrics = page.evaluate("""() => {
                        const vw = document.documentElement.clientWidth || window.innerWidth;
                        const hscroll = document.documentElement.scrollWidth > vw + 1;
                        const smallTaps = [...document.querySelectorAll('a,button,input,select,textarea,[role=button]')]
                          .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && (r.width < 44 || r.height < 44); })
                          .map(e => e.tagName.toLowerCase());
                        return { hscroll, smallTaps };
                    }""")
                    if metrics["hscroll"]:
                        findings.append(f"{example.name}@{width}: horizontal overflow")
                    if metrics["smallTaps"]:
                        findings.append(f"{example.name}@{width}: {len(metrics['smallTaps'])} tap targets < 44px")
                ctx.close()
            # Planted-defect calibration check (600px overflow at 375px viewport)
            ctx = browser.new_context(viewport={"width": 375, "height": 812})
            page = ctx.new_page()
            page.goto(f"http://127.0.0.1:{port}/examples/workspace.html", wait_until="domcontentloaded")
            planted = page.evaluate("""() => {
                const box = document.createElement('div');
                box.style.width = '600px';
                box.textContent = 'defect';
                document.body.appendChild(box);
                return document.documentElement.scrollWidth > document.documentElement.clientWidth + 1;
            }""")
            ctx.close()
            browser.close()
        if not planted:
            return "FAIL", "planted 600px defect did not trigger overflow"
        if findings:
            return "FAIL", "; ".join(findings[:4])
        return "PASS", None
    finally:
        server.shutdown()
        server.server_close()


def run_verify(root=ROOT, include_rendered=False):
    proofs = json.loads((root / "contracts/quality.v1.json").read_text(encoding="utf-8")).get("proofs", {})
    checks = []

    def record(cid, name, proof_key, fn):
        t0 = time.monotonic()
        state, why = fn()
        ms = int((time.monotonic() - t0) * 1000)
        entry = {"id": cid, "name": name, "state": state, "duration_ms": ms}
        meta = proofs.get(proof_key, {})
        if "proves" in meta:
            entry["proves"] = meta["proves"]
        if "does_not_prove" in meta:
            entry["does_not_prove"] = meta["does_not_prove"]
        if state != "PASS" and why:
            entry["why"] = str(why)[:200]
        checks.append(entry)

    def _registry_check():
        errors = registry.check(registry.load())
        return ("FAIL", "; ".join(errors[:3])) if errors else ("PASS", None)

    def _quality_check():
        res = quality_gate.audit()
        return ("PASS", None) if res["ok"] else ("FAIL", "; ".join(res["errors"][:3]))

    def _hygiene_check():
        res = hygiene.audit(root)
        return ("PASS", None) if res["ok"] else ("FAIL", f"{len(res['errors'])} hygiene findings")

    record("syntax_parse", "JSON and Python syntax parse", "registry", lambda: _check_syntax_parse(root))
    record("registry_check", "Registry and aliases resolve", "registry", _registry_check)
    record("quality_gate", "Static surface and contrast gates", "staticSurface", _quality_check)
    record("hygiene", "Links, personal paths, and secrets hygiene", "hygiene", _hygiene_check)

    def _comp_check():
        high = []
        for html in sorted((root / "examples").glob("*.html")):
            res = composition.analyze(html.read_text(encoding="utf-8"))
            if any(w["code"] == "heading-length" for w in res["warnings"]):
                high.append(html.name)
        return ("FAIL", f"long heading in {', '.join(high)}") if high else ("PASS", None)

    record("composition_examples", "Example headline composition budget", "composition", _comp_check)

    if include_rendered:
        record(
            "rendered_dom",
            "Rendered multi-viewport Playwright DOM audit",
            "renderedDom",
            lambda: _run_rendered_playwright(root),
        )
    else:
        checks.append(
            {
                "id": "rendered_dom",
                "name": "Rendered multi-viewport Playwright DOM audit",
                "state": "NOT RUN",
                "why": "pass --rendered to execute browser DOM audit",
            }
        )

    return receipt.build_receipt(
        input_digest=_tree_digest(root),
        policy_digest=_policy_digest(root),
        checks=checks,
        metadata={"mode": "rendered" if include_rendered else "static"},
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run Headronist verification gates and emit a receipt")
    parser.add_argument("--rendered", action="store_true", help="Also run headless Playwright DOM audit")
    parser.add_argument("--receipt", help="Optional path to write verification receipt JSON")
    parser.add_argument("--json", action="store_true", help="Print compact JSON receipt")
    args = parser.parse_args(argv)
    rec = run_verify(ROOT, include_rendered=args.rendered)
    if args.receipt:
        Path(args.receipt).write_text(json.dumps(rec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.json or not args.receipt:
        print(json.dumps(rec, sort_keys=True, separators=(",", ":")))
    verdict = rec["verdict"]
    print(f"headronist verify: {verdict}. {receipt.CORE_HANDOFF}", file=sys.stderr)  # stdout stays pure JSON
    if verdict == "PASS":
        return 0
    if verdict == "NOT RUN":
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
