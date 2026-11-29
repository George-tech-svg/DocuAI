"""Fail when runtime environment reads are absent from docs/ENV_INVENTORY.md."""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "backend/app/core/config.py"
INVENTORY = ROOT / "docs/ENV_INVENTORY.md"
ENV_LITERAL = re.compile(
    r"(?:os\.)?getenv\s*\(\s*['\"]([A-Z][A-Z0-9_]*)['\"]"
    r"|(?:os\.)?environ(?:\.(?:get|setdefault))?\s*(?:\(\s*|\[\s*)['\"]([A-Z][A-Z0-9_]*)['\"]"
)
FRONTEND_ENV_LITERAL = re.compile(r"(?:import\.meta\.env|\benv)\.((?:VITE_)[A-Z0-9_]+)")


def config_environment_names() -> set[str]:
    tree = ast.parse(CONFIG.read_text(encoding="utf-8"))
    settings = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Settings")
    names: set[str] = set()
    for node in settings.body:
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue
        names.add(node.target.id)
        if node.value:
            for child in ast.walk(node.value):
                if isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id == "AliasChoices":
                    names.update(arg.value for arg in child.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str))
    return names


def direct_environment_names() -> set[str]:
    roots = [ROOT / "backend/app", ROOT / "backend/worker.py", ROOT / "backend/evals"]
    names: set[str] = set()
    for base in roots:
        paths = [base] if base.is_file() else base.rglob("*.py")
        for path in paths:
            source = path.read_text(encoding="utf-8")
            names.update(first or second for first, second in ENV_LITERAL.findall(source))
    for path in (ROOT / "frontend").rglob("*.ts"):
        names.update(FRONTEND_ENV_LITERAL.findall(path.read_text(encoding="utf-8")))
    for path in (ROOT / "frontend").rglob("*.tsx"):
        names.update(FRONTEND_ENV_LITERAL.findall(path.read_text(encoding="utf-8")))
    return names


def inventory_names() -> set[str]:
    names = set()
    for line in INVENTORY.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\|\s*`([A-Z][A-Z0-9_]*)`\s*\|", line)
        if match:
            names.add(match.group(1))
    return names


def main() -> int:
    required = config_environment_names() | direct_environment_names()
    missing = sorted(required - inventory_names())
    if missing:
        print("Environment variables missing from docs/ENV_INVENTORY.md:")
        print("\n".join(f"  - {name}" for name in missing))
        return 1
    print(f"Environment inventory covers all {len(required)} runtime environment names.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
