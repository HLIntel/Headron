"""Discover contract artifacts without inferring producer or consumer relationships."""

from __future__ import annotations

import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

# A scan that reaches a bound fails rather than reporting a partial inventory as complete.
_MAX_ENTRIES = 100_000
_MAX_SECONDS = 5.0
_IGNORED_DIRS = frozenset({"build", "dist", "node_modules", "vendor", "__pycache__"})


@dataclass(frozen=True)
class CrossLanguageContract:
    source_route: str
    target_route: str
    contract_type: str
    evidence_path: str
    state: str = "contract_present"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def scan_files(root: Path) -> list[Path]:
    """Return bounded, non-symlink files, or raise if the inventory is incomplete."""
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    deadline = time.monotonic() + _MAX_SECONDS
    pending = [root]
    files: list[Path] = []
    count = 0
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                count += 1
                if count > _MAX_ENTRIES or time.monotonic() > deadline:
                    raise OSError("project discovery exceeded its scan budget")
                if entry.name.startswith(".") or entry.name in _IGNORED_DIRS or entry.is_symlink():
                    continue
                path = Path(entry.path)
                if entry.is_dir(follow_symlinks=False):
                    pending.append(path)
                elif entry.is_file(follow_symlinks=False):
                    files.append(path)
    return sorted(files)


def detect_cross_language_contracts(root: Path) -> list[CrossLanguageContract]:
    """Find schema artifacts; their presence does not establish cross-language links."""
    contracts: list[CrossLanguageContract] = []
    migrations: set[Path] = set()
    for path in scan_files(root):
        name = path.name.lower()
        kind = None
        if name.endswith(".proto"):
            kind = "protobuf"
        elif name in {"openapi.json", "openapi.yaml", "openapi.yml", "swagger.json", "swagger.yaml"}:
            kind = "api_schema"
        elif name.endswith(".graphql"):
            kind = "graphql"
        elif name.endswith(".sql") and path.parent.name == "migrations":
            migrations.add(path.parent)
        if kind:
            contracts.append(CrossLanguageContract("unknown", "unknown", kind, path.relative_to(root).as_posix()))
    contracts.extend(
        CrossLanguageContract("unknown", "unknown", "database_migration", path.relative_to(root).as_posix())
        for path in sorted(migrations)
    )
    return sorted(contracts, key=lambda contract: contract.evidence_path)


# Manifest to route and build system mapping
MANIFEST_ROUTES: tuple[tuple[str, str, str], ...] = (
    ("pyproject.toml", "python", "uv"),
    ("Cargo.toml", "rust", "cargo"),
    ("go.mod", "go", "go"),
    ("package.json", "unknown", "npm/pnpm"),
    ("pom.xml", "java", "maven"),
    ("build.gradle", "unknown", "gradle"),
    ("Package.swift", "swift", "swiftpm"),
    ("CMakeLists.txt", "unknown", "cmake"),
)


def detect_boundaries(root: Path) -> list[dict[str, str]]:
    """Detect project and module boundaries by manifest presence."""
    routes = {name: route for name, route, _ in MANIFEST_ROUTES}
    boundaries = []
    for path in scan_files(root):
        if path.name in routes:
            boundaries.append(
                {
                    "root": path.parent.relative_to(root).as_posix(),
                    "route": routes[path.name],
                    "manifest": path.relative_to(root).as_posix(),
                }
            )
    return sorted(boundaries, key=lambda b: (b["root"], b["route"]))


def project_languages(root: Path) -> list[str]:
    """Known language routes among the project's manifests, sorted."""
    return sorted({b["route"] for b in detect_boundaries(root) if b["route"] != "unknown"})


discover_boundaries = detect_cross_language_contracts
