"""Keeps the modular, layered structure from slipping as the code grows."""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"

# Which other modules each module may use. The order has no circles.
ALLOWED = {
    "auth": set(),
    "predictions": set(),
    "bills": {"auth", "predictions"},
    "meters": {"auth"},
    "ml": {"auth", "bills", "predictions"},
}


def _imports(path: Path) -> set[str]:
    """Full names of everything imported, e.g. ``app.modules.bills.service``."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}: use absolute imports"
            names |= {f"{node.module}.{alias.name}" for alias in node.names}
    return names


def _module_files():
    for path in sorted((APP / "modules").glob("*/*.py")):
        yield path.parent.name, path.stem, path


def test_every_module_is_listed():
    assert {module for module, _, _ in _module_files()} == set(ALLOWED)


def test_modules_only_use_the_modules_they_may():
    for module, _, path in _module_files():
        used = {n.split(".")[2] for n in _imports(path) if n.startswith("app.modules.")}
        assert used <= ALLOWED[module] | {module}, path


def test_no_module_touches_another_modules_queries():
    for module, _, path in _module_files():
        for name in _imports(path):
            if name.startswith("app.modules.") and ".repository" in name:
                assert name.startswith(f"app.modules.{module}."), f"{path}: {name}"


def test_each_layer_stays_in_its_place():
    for _, layer, path in _module_files():
        names = _imports(path)
        sqlalchemy = {n for n in names if n.startswith("sqlalchemy")}
        if layer == "router":  # HTTP only: no queries
            assert not any(".repository" in n for n in names), path
            assert sqlalchemy <= {"sqlalchemy.orm.Session"}, path
        elif layer == "service":  # rules only: no HTTP, no queries
            assert not any(n.startswith("fastapi") for n in names), path
            assert sqlalchemy <= {"sqlalchemy.orm.Session"}, path
        elif layer == "repository":  # queries only
            assert not any(n.startswith("fastapi") or ".service" in n for n in names), path


def test_core_does_not_depend_on_modules():
    for path in (APP / "core").glob("*.py"):
        assert not any(n.startswith("app.modules") for n in _imports(path)), path


def test_training_scripts_still_import():
    import ml.generate_data  # noqa: F401
    import ml.train  # noqa: F401
