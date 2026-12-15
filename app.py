"""
app.py - Main Flask Application for MHC-PMS (Step 1)
====================================================
Handles user authentication (login/logout), password verification,
role-based redirects, and server-side route protection.

Run this file after running db_setup.py:
    python app.py
"""

import os
import sqlite3
from functools import wraps
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

app = Flask(__name__)

# Secret key is required by Flask to sign session cookies securely.
# In production, load this from an environment variable instead of hardcoding.
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "mhc_pms.db")

# Maps each role name in the database to its Flask dashboard endpoint
ROLE_DASHBOARDS = {
    "Receptionist": "receptionist_dashboard",
    "Doctor": "doctor_dashboard",
    "Health Service Manager": "manager_dashboard",
    "Patient": "patient_dashboard",
}


def get_db_connection():
    """Open a connection to the SQLite database with dict-like row access."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # Lets us access columns by name, e.g. user["role"]
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ---------------------------------------------------------------------------
# Access-Control Decorators (Server-Side Protection)
# ---------------------------------------------------------------------------

def login_required(view_func):
    """Ensure the user is logged in before accessing a route."""
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)
    return wrapped_view


def role_required(*allowed_roles):
    """
    Ensure the user is logged in AND has one of the allowed roles.
    Example: @role_required("Health Service Manager")
    If a Receptionist types /manager/dashboard in the browser, they get HTTP 403.
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            # Step 1: Must be logged in
            if "user_id" not in session:
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("login"))

            # Step 2: Must have an allowed role
            user_role = session.get("user_role")
            if user_role not in allowed_roles:
                return render_template(
                    "403.html",
                    required_roles=", ".join(allowed_roles),
                ), 403

            return view_func(*args, **kwargs)
        return wrapped_view
    return decorator


@app.context_processor
def inject_navigation_helpers():
    """Make the logged-in user's dashboard URL available in all templates."""
    role = session.get("user_role")
    dashboard_endpoint = ROLE_DASHBOARDS.get(role)
    dashboard_url = url_for(dashboard_endpoint) if dashboard_endpoint else None
    return {"dashboard_url": dashboard_url}


# ---------------------------------------------------------------------------
# Authentication Routes (Home, Login, Logout)
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    """Redirect logged-in users to their role dashboard, otherwise to login."""
    role = session.get("user_role")
    if "user_id" in session and role in ROLE_DASHBOARDS:
        return redirect(url_for(ROLE_DASHBOARDS[role]))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    """Render the login page and verify user credentials on form submit."""
    # If already logged in, send straight to their dashboard
    if "user_id" in session and session.get("user_role") in ROLE_DASHBOARDS:
        return redirect(url_for(ROLE_DASHBOARDS[session["user_role"]]))

    if request.method == "POST":
        username = request.form.get("name", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Please enter both your username and password.", "danger")
            return render_template("login.html")

        # Look up the user in SQLite
        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE name = ?",
            (username,),
        ).fetchone()
        conn.close()

        # Verify that the user exists and the hashed password matches
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["user_role"] = user["role"]
            session["patient_id"] = user["patient_id"]

            flash(f"Welcome, {user['name']}!", "success")

            # Redirect to the matching role's dashboard
            target_endpoint = ROLE_DASHBOARDS.get(user["role"])
            if target_endpoint:
                return redirect(url_for(target_endpoint))

            flash("Your account does not have a valid role configured.", "danger")
            session.clear()
            return redirect(url_for("login"))

        flash("Invalid username or password.", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    """Clear the session and redirect back to the login page."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Role-Specific Dashboards (Protected on the Server)
# ---------------------------------------------------------------------------

@app.route("/receptionist/dashboard")
@role_required("Receptionist")
def receptionist_dashboard():
    """Dashboard for Receptionists."""
    return render_template("dashboards/receptionist.html")


@app.route("/doctor/dashboard")
@role_required("Doctor")
def doctor_dashboard():
    """Dashboard for Doctors."""
    return render_template("dashboards/doctor.html")


@app.route("/manager/dashboard")
@role_required("Health Service Manager")
def manager_dashboard():
    """Dashboard for Health Service Managers."""
    return render_template("dashboards/manager.html")


@app.route("/patient/dashboard")
@role_required("Patient")
def patient_dashboard():
    """Dashboard for Patients."""
    return render_template("dashboards/patient.html")


if __name__ == "__main__":
    # Remind the developer if the database hasn't been created yet
    if not os.path.exists(DB_PATH):
        print("Warning: mhc_pms.db not found. Run 'python db_setup.py' first.")
    app.run(debug=True)
