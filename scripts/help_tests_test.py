"""Evidence and scope tests for the read-only test plan."""

from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import help_tests


def test_no_map_is_not_run():
    with patch.object(help_tests.impact, "load", return_value=None):
        result = help_tests.tests_for_file("scripts/help_tests.py")
    assert any(row["verdict"] == "NOT RUN" for row in result["unavailable_checks"])
    assert not result["measured_affected_tests"]


def test_stale_record_is_never_current_evidence():
    record = {"deps": {"scripts/help_tests.py": "old"}}
    with (
        patch.object(help_tests.impact, "load", return_value={"groups": {"g": record}}),
        patch.object(help_tests.impact, "groups", return_value=("g",)),
        patch.object(help_tests.impact, "digest", return_value="new"),
    ):
        result = help_tests.tests_for_file("scripts/help_tests.py")
    assert not result["measured_affected_tests"]
    assert any(row["gate"] == "g" and row["verdict"] == "NOT RUN" for row in result["unavailable_checks"])


def test_fresh_record_is_measured():
    record = {"deps": {"scripts/help_tests.py": "current"}}
    with (
        patch.object(help_tests.impact, "load", return_value={"groups": {"g": record}}),
        patch.object(help_tests.impact, "groups", return_value=("g",)),
        patch.object(help_tests.impact, "digest", return_value="current"),
    ):
        result = help_tests.tests_for_file("scripts/help_tests.py")
    assert result["measured_affected_tests"][0]["group"] == "g"
    assert result["change_class"] == "source_change"


def test_path_escape_refused():
    try:
        help_tests.tests_for_file("../other.py")
    except ValueError:
        return
    raise AssertionError("path escape accepted")


def run(module: ModuleType | SimpleNamespace) -> None:
    for case in (
        test_no_map_is_not_run,
        test_stale_record_is_never_current_evidence,
        test_fresh_record_is_measured,
        test_path_escape_refused,
    ):
        case()
        module.CASES.append((case.__name__, "test impact evidence must not overstate scope or freshness"))
        print(f"  ok    {case.__name__}")


if __name__ == "__main__":
    from types import SimpleNamespace

    run(SimpleNamespace(CASES=[]))
