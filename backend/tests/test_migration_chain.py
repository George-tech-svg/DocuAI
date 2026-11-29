"""Guard the Alembic graph and require complete Python migration modules."""
import ast
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "migrations" / "versions"


def test_migration_directory_has_one_complete_head():
    config = Config(str(BACKEND / "alembic.ini"))
    script = ScriptDirectory.from_config(config)

    migration_files = sorted(path for path in VERSIONS.glob("*.py") if path.name != "__init__.py")
    revisions = {}
    for path in migration_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        values = {}
        functions = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.add(node.name)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                        values[target.id] = ast.literal_eval(node.value)

        assert {"upgrade", "downgrade"} <= functions, f"{path.name} must define upgrade() and downgrade()"
        revision = values.get("revision")
        assert isinstance(revision, str) and revision, f"{path.name} is missing revision metadata"
        assert revision not in revisions, f"Duplicate revision {revision}: {path.name} and {revisions[revision]}"
        revisions[revision] = path

    assert revisions, "No Alembic migration files were found"
    parent_ids = set()
    roots = []
    for revision, path in revisions.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        parent = next(
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "down_revision" for target in node.targets)
        )
        parents = (parent,) if isinstance(parent, str) else tuple(parent or ())
        if not parents:
            roots.append(revision)
        for parent_id in parents:
            assert parent_id in revisions, f"{path.name} references missing parent revision {parent_id}"
            parent_ids.add(parent_id)

    heads = set(revisions) - parent_ids
    assert len(roots) == 1, f"Expected one base revision, found {roots}"
    assert len(heads) == 1, f"Expected one Alembic head, found {sorted(heads)}"
    assert script.get_heads() == list(heads), "Alembic's loaded graph disagrees with the migration files"
    assert len(list(script.walk_revisions())) == len(revisions), "Some revisions are disconnected from the head"
