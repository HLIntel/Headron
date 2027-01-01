"""The step that runs every leftover test: each file is started, and no file's result is lost to another's."""

import contextlib
import io
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import orphans

PLANTED = {
    "good": "print('1 passed')",
    "red": "import sys; print('boom'); print('1 failed'); sys.exit(1)",
    "unimportable": "import sys; print('no module'); sys.exit(2)",
    "endless": "import time; time.sleep(60)",
}


CASES: list[tuple[list[str], int]] = [
    (["good", "good"], 0),
    (["red", "good"], 1),
    (["good", "red"], 1),
    (["unimportable", "good"], 1),
    (["endless", "good"], 2),
    (["endless", "red"], 1),
    ([], 2),
]


def ran(names: list[str]) -> tuple[int, str]:
    """run_rest() over planted files, with what it printed."""
    policy = {"verification_policy": {"done_set": [{"id": "artifacts_tests", "argv": ["python", "x_test.py"]}]}}
    said = io.StringIO()
    with tempfile.TemporaryDirectory() as scratch, contextlib.redirect_stdout(said):
        (Path(scratch) / "scripts").mkdir()
        for name in names:
            (Path(scratch) / "scripts" / f"{name}.py").write_text(PLANTED[name])
        with (
            patch.object(orphans, "ROOT", Path(scratch)),
            patch.object(orphans, "tests_left", return_value=names),
            patch.object(orphans, "atlas", return_value=policy),
            patch.object(orphans, "find_tool", return_value=sys.executable),
            patch.object(orphans, "REST_TIMEOUT_S", 2),
        ):
            return orphans.run_rest(), said.getvalue()


def test_every_file_is_run_and_the_worst_result_decides() -> None:
    for names, expected in CASES:
        code, printed = ran(names)
        assert code == expected, f"{names}: exit {code}\n{printed}"
        assert all(f"scripts/{name}.py" in printed for name in names)
        assert ("boom" in printed) == ("red" in names)
        assert ("no verdict within 2s" in printed) == ("endless" in names)


def test_a_missing_runner_is_not_a_pass() -> None:
    with patch.object(orphans, "find_tool", return_value=None):
        assert orphans.run_rest() == 2


def main() -> int:
    test_every_file_is_run_and_the_worst_result_decides()
    test_a_missing_runner_is_not_a_pass()
    print("orphans: every leftover test file is run, and the worst result decides")
    return 0


if __name__ == "__main__":
    sys.exit(main())
