"""Architecture rules from docs/ARCHITECTURE.md section 1, enforced on source imports."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# package directory -> module prefixes it must never import
FORBIDDEN = {
    "packages/ai-engine": ("worldos_spatial", "worldos_sim", "worldos_api"),
    "packages/spatial-engine": (
        "worldos_ai",
        "worldos_api",
        "worldos_loader",
        "sqlalchemy",
        "boto3",
    ),
    "packages/simulation-engine": ("worldos_ai", "worldos_api"),
    "packages/world-loader": ("worldos_ai", "worldos_api", "worldos_spatial", "sqlalchemy"),
    "packages/contracts": (
        "worldos_ai",
        "worldos_spatial",
        "worldos_sim",
        "worldos_loader",
        "worldos_api",
    ),
}


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


def test_package_import_boundaries():
    violations = []
    for package, banned in FORBIDDEN.items():
        for py in (ROOT / package).rglob("*.py"):
            if "tests" in py.parts:
                continue
            for module in _imports(py):
                if module.split(".")[0] in banned:
                    violations.append(f"{py.relative_to(ROOT)} imports {module}")
    assert not violations, "\n".join(violations)
