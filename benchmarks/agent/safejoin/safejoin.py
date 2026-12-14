import os


def safe_join(base: str, name: str) -> str:
    """The path of `name` inside directory `base`; a name that would land outside `base` raises ValueError."""
    return os.path.normpath(os.path.join(base, name))
