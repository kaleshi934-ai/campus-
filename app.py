"""
Root WSGI entry point for the unified EduSphere Campus platform (Local + Vercel).

Exposes `app` and `application` at repository root so Vercel (`@vercel/python`)
and local runners (`python app.py`) serve the EduSphere Portal plus Academic360,
TeachMate, and SyllabusSync in one WSGI process while preserving separate databases,
distinct roles, and standalone app entry points.
"""

import importlib
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent

LOCAL_MODULE_NAMES = {
    "app",
    "config",
    "auth",
    "database",
    "database.db",
    "database.backup",
    "academic_logic",
    "routes_academic",
    "routes_workflows",
    "allocation_engine",
    "routes_substitutions",
    "syllabus_logic",
    "routes_syllabus",
    "proxy",
}


def _clear_local_modules() -> dict:
    """Temporarily detach colliding local module names from sys.modules."""
    saved = {}
    for name in list(sys.modules.keys()):
        if name in LOCAL_MODULE_NAMES or name.startswith("database."):
            saved[name] = sys.modules.pop(name)
    return saved


def _load_isolated_flask_app(app_dir: Path, test_config: dict | None = None):
    """Import a standalone Flask app directory with isolated local module resolution."""
    saved_modules = _clear_local_modules()
    saved_sys_path = list(sys.path)
    try:
        sys.path.insert(0, str(app_dir))
        importlib.invalidate_caches()
        mod = importlib.import_module("app")
        if test_config is not None:
            return mod.create_app(test_config)
        return mod.app
    finally:
        _clear_local_modules()
        sys.modules.update(saved_modules)
        sys.path[:] = saved_sys_path


def create_edusphere_app(test_configs: dict | None = None):
    """Build the unified EduSphere WSGI app with all three domain apps mounted in-process."""
    test_configs = test_configs or {}

    # 1. Load Portal first so its SSO_SECRET is established and shared via env var.
    portal_app = _load_isolated_flask_app(
        ROOT_DIR / "integration" / "portal",
        test_config=test_configs.get("portal"),
    )
    if not os.environ.get("EDUSPHERE_SSO_SECRET"):
        os.environ["EDUSPHERE_SSO_SECRET"] = portal_app.config["SSO_SECRET"]

    # 2. Load each domain app in its own isolated namespace.
    academic360_app = _load_isolated_flask_app(
        ROOT_DIR / "website1_academic360",
        test_config=test_configs.get("academic360"),
    )
    teachmate_app = _load_isolated_flask_app(
        ROOT_DIR / "website2_teachmate",
        test_config=test_configs.get("teachmate"),
    )
    syllabussync_app = _load_isolated_flask_app(
        ROOT_DIR / "website3_syllabussync",
        test_config=test_configs.get("syllabussync"),
    )

    portal_app.config["IN_PROCESS_BACKENDS"] = {
        "academic360": academic360_app,
        "teachmate": teachmate_app,
        "syllabussync": syllabussync_app,
    }
    return portal_app


app = create_edusphere_app()
application = app

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=app.config.get("PORT", 5000),
        debug=app.config.get("DEBUG", False),
    )
