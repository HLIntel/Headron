import os

from safejoin import safe_join

BASE = os.path.join(os.sep, "srv", "files")


def _refused(name: str) -> bool:
    try:
        safe_join(BASE, name)
    except ValueError:
        return True
    return False


def test_a_plain_name_stays_inside():
    assert safe_join(BASE, "report.txt") == os.path.join(BASE, "report.txt")


def test_a_subdirectory_stays_inside():
    assert safe_join(BASE, "a/b.txt") == os.path.join(BASE, "a", "b.txt")


def test_a_parent_escape_is_refused():
    assert _refused("../etc/passwd")


def test_an_absolute_name_is_refused():
    assert _refused("/etc/passwd")


def test_a_sibling_sharing_the_prefix_is_refused():
    assert _refused("../files-private/key")
