"""An optional part, loaded by its role when this tree declares one, and None when it does not.

atlas.yaml/extensions maps a role to the module that fills it. A caller works without the part, so a tree that
declares none is whole.

proves: an undeclared role is None, and a declared one is its module
does_not_prove: that the module does what the role asks; its own tests do
closed_by: conditions_test.py, which runs with the part and without it
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

from atlascore import atlas


def load(role: str) -> Any:
    name = (atlas().get("extensions") or {}).get(role)
    return import_module(name) if name else None
