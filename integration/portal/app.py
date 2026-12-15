"""Main Flask application for the integrated EduSphere Portal (Port 5000)."""

import sys
from pathlib import Path
from flask import Flask, abort, redirect, render_template, url_for
from flask_wtf.csrf import CSRFProtect

PORTAL_DIR = Path(__file__).resolve().parent
SHARED_DIR = PORTAL_DIR.parent / "shared_components"
if str(SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_DIR))

from auth import auth_bp, get_current_portal_user, get_user_memberships, portal_login_required
from config import Config
from database.db import close_db, get_db, init_db, log_portal_event
from proxy import dispatch_in_process, forward_to_module
from sso_helper import create_sso_token

csrf = CSRFProtect()

MODULE_CATALOG = {
    "academic360": {
        "name": "KTU Academic360",
        "tagline": "KTU student attendance, internal marks, corrections, and activity points.",
        "badge": "College Portal",
        "color": "primary",
    },
    "teachmate": {
        "name": "TeachMate",
        "tagline": "School teacher attendance, vacant period detection, and fair substitute allocation.",
        "badge": "School Operations",
        "color": "success",
    },
    "syllabussync": {
        "name": "SyllabusSync",
        "tagline": "Official syllabus coverage tracking, topic notes, and separate student revision checklists.",
        "badge": "Curriculum & Notes",
        "color": "info",
    },
}


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the EduSphere Portal Flask app."""
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    csrf.init_app(app)
    app.teardown_appcontext(close_db)
    app.register_blueprint(auth_bp)

    init_db(app)

    @app.context_processor
    def inject_portal_context():
        user = get_current_portal_user()
        memberships = get_user_memberships(user["id"]) if user else {}
        return {
            "portal_user": user,
            "memberships": memberships,
            "module_catalog": MODULE_CATALOG,
        }

    @app.route("/")
    def home():
        user = get_current_portal_user()
        return render_template("home.html", portal_user=user)

    @app.route("/workspaces")
    @portal_login_required
    def workspaces():
        user = get_current_portal_user()
        memberships = get_user_memberships(user["id"])
        return render_template("workspaces.html", memberships=memberships)

    @app.route("/account")
    @portal_login_required
    def account():
        user = get_current_portal_user()
        memberships = get_user_memberships(user["id"])
        return render_template("account.html", memberships=memberships)

    @app.route("/open/<module_key>")
    @portal_login_required
    def open_module(module_key: str):
        if module_key not in MODULE_CATALOG:
            abort(404)
        user = get_current_portal_user()
        memberships = get_user_memberships(user["id"])
        membership = memberships.get(module_key)
        if membership is None:
            abort(403)

        token = create_sso_token(
            app.config["SSO_SECRET"],
            module_key=module_key,
            target_username=membership["target_username"],
            role=membership["module_role"],
        )
        db = get_db()
        log_portal_event(db, user["id"], "open_module", f"module={module_key}, role={membership['module_role']}")
        db.commit()
        return redirect(f"/{module_key}/sso?token={token}")

    def _handle_module_proxy(module_key: str, subpath: str = ""):
        user = get_current_portal_user()
        if user is None:
            return redirect(url_for("auth.login"))
        memberships = get_user_memberships(user["id"])
        if module_key not in memberships:
            abort(403)
        in_process = app.config.get("IN_PROCESS_BACKENDS") or {}
        if module_key in in_process:
            return dispatch_in_process(in_process[module_key], module_key, subpath)
        backend_url = app.config["MODULE_BACKENDS"][module_key]
        return forward_to_module(backend_url, module_key, subpath)

    # Exempt proxied module POST forms from portal CSRF (each module verifies its own CSRF token!)
    @app.route("/academic360", defaults={"subpath": ""}, methods=["GET", "POST"])
    @app.route("/academic360/", defaults={"subpath": ""}, methods=["GET", "POST"])
    @app.route("/academic360/<path:subpath>", methods=["GET", "POST"])
    @csrf.exempt
    def proxy_academic360(subpath: str):
        return _handle_module_proxy("academic360", subpath)

    @app.route("/teachmate", defaults={"subpath": ""}, methods=["GET", "POST"])
    @app.route("/teachmate/", defaults={"subpath": ""}, methods=["GET", "POST"])
    @app.route("/teachmate/<path:subpath>", methods=["GET", "POST"])
    @csrf.exempt
    def proxy_teachmate(subpath: str):
        return _handle_module_proxy("teachmate", subpath)

    @app.route("/syllabussync", defaults={"subpath": ""}, methods=["GET", "POST"])
    @app.route("/syllabussync/", defaults={"subpath": ""}, methods=["GET", "POST"])
    @app.route("/syllabussync/<path:subpath>", methods=["GET", "POST"])
    @csrf.exempt
    def proxy_syllabussync(subpath: str):
        return _handle_module_proxy("syllabussync", subpath)

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template(
            "error.html",
            code=403,
            message="You are not authorized to access this EduSphere workspace.",
        ), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", code=404, message="Page not found."), 404

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
    )
