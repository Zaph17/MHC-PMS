"""
app.py - Main Flask Application for MHC-PMS
===========================================
Handles user authentication (login/logout), password verification,
role-based redirects, server-side route protection, and Receptionist
patient management features.

Run this file after running db_setup.py:
    python app.py
"""

import os
import sqlite3
from datetime import datetime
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

# Allowed values for patient form dropdowns and validation
ALLOWED_GENDERS = ("Female", "Male", "Other")
ALLOWED_PATIENT_STATUSES = ("Active", "Under Observation", "Discharged")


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


# ---------------------------------------------------------------------------
# Receptionist Features: Patient List, Register, and Edit
# ---------------------------------------------------------------------------

def get_clinics(conn):
    """Fetch all clinics ordered alphabetically for form dropdowns."""
    return conn.execute("SELECT id, name FROM clinics ORDER BY name ASC").fetchall()


def validate_patient_form(form_data, clinics, require_status=False):
    """
    Validate and clean submitted patient form fields.
    Returns (cleaned_data_dict, list_of_error_messages).
    """
    errors = []

    name = form_data.get("name", "").strip()
    dob = form_data.get("dob", "").strip()
    gender = form_data.get("gender", "").strip()
    contact = form_data.get("contact", "").strip()
    clinic_id_raw = form_data.get("clinic_id", "").strip()
    # Checkboxes only appear in form_data when checked
    is_sectioned = 1 if "is_sectioned" in form_data else 0
    status = form_data.get("status", "Active").strip()

    if not name:
        errors.append("Patient name is required.")

    if not dob:
        errors.append("Date of birth is required.")
    else:
        try:
            datetime.strptime(dob, "%Y-%m-%d")
        except ValueError:
            errors.append("Date of birth must be a valid date (YYYY-MM-DD).")

    if gender not in ALLOWED_GENDERS:
        errors.append("Please select a valid gender.")

    if not contact:
        errors.append("Contact information is required.")

    valid_clinic_ids = {str(clinic["id"]) for clinic in clinics}
    clinic_id = None
    if clinic_id_raw not in valid_clinic_ids:
        errors.append("Please select a valid clinic.")
    else:
        clinic_id = int(clinic_id_raw)

    if require_status and status not in ALLOWED_PATIENT_STATUSES:
        errors.append("Please select a valid patient status.")

    cleaned_data = {
        "name": name,
        "dob": dob,
        "gender": gender,
        "contact": contact,
        "clinic_id": clinic_id_raw,
        "clinic_id_int": clinic_id,
        "is_sectioned": is_sectioned,
        "status": status,
    }
    return cleaned_data, errors


@app.route("/receptionist/patients")
@role_required("Receptionist")
def receptionist_patients():
    """Display all patients with optional name search and their assigned clinic."""
    search = request.args.get("search", "").strip()

    conn = get_db_connection()
    if search:
        # Parameterized LIKE query prevents SQL injection
        patients = conn.execute(
            """
            SELECT patients.*, clinics.name AS clinic_name
            FROM patients
            LEFT JOIN clinics ON patients.clinic_id = clinics.id
            WHERE patients.name LIKE ?
            ORDER BY patients.id DESC
            """,
            (f"%{search}%",),
        ).fetchall()
    else:
        patients = conn.execute(
            """
            SELECT patients.*, clinics.name AS clinic_name
            FROM patients
            LEFT JOIN clinics ON patients.clinic_id = clinics.id
            ORDER BY patients.id DESC
            """
        ).fetchall()
    conn.close()

    return render_template(
        "receptionist/patients.html",
        patients=patients,
        search=search,
    )


@app.route("/receptionist/patients/new", methods=["GET", "POST"])
@role_required("Receptionist")
def receptionist_new_patient():
    """Display and process the Register New Patient form."""
    conn = get_db_connection()
    clinics = get_clinics(conn)

    # Default empty form values for GET requests
    form_data = {
        "name": "",
        "dob": "",
        "gender": "",
        "contact": "",
        "clinic_id": "",
        "is_sectioned": 0,
        "status": "Active",
    }

    if request.method == "POST":
        form_data, errors = validate_patient_form(
            request.form, clinics, require_status=False
        )
        if errors:
            for error in errors:
                flash(error, "danger")
        else:
            conn.execute(
                """
                INSERT INTO patients (name, dob, gender, contact, clinic_id, is_sectioned, status)
                VALUES (?, ?, ?, ?, ?, ?, 'Active')
                """,
                (
                    form_data["name"],
                    form_data["dob"],
                    form_data["gender"],
                    form_data["contact"],
                    form_data["clinic_id_int"],
                    form_data["is_sectioned"],
                ),
            )
            conn.commit()
            conn.close()
            flash(f"Patient '{form_data['name']}' registered successfully.", "success")
            return redirect(url_for("receptionist_patients"))

    conn.close()
    return render_template(
        "receptionist/patient_form.html",
        mode="create",
        form_data=form_data,
        clinics=clinics,
        genders=ALLOWED_GENDERS,
        statuses=ALLOWED_PATIENT_STATUSES,
    )


@app.route("/receptionist/patients/<int:patient_id>/edit", methods=["GET", "POST"])
@role_required("Receptionist")
def receptionist_edit_patient(patient_id):
    """Display and process the Edit Patient form."""
    conn = get_db_connection()
    patient = conn.execute(
        "SELECT * FROM patients WHERE id = ?",
        (patient_id,),
    ).fetchone()

    if patient is None:
        conn.close()
        flash("Patient not found.", "warning")
        return redirect(url_for("receptionist_patients"))

    clinics = get_clinics(conn)

    # Pre-fill form with existing patient record on GET
    form_data = {
        "name": patient["name"],
        "dob": patient["dob"],
        "gender": patient["gender"],
        "contact": patient["contact"],
        "clinic_id": str(patient["clinic_id"]) if patient["clinic_id"] is not None else "",
        "is_sectioned": patient["is_sectioned"],
        "status": patient["status"],
    }

    if request.method == "POST":
        form_data, errors = validate_patient_form(
            request.form, clinics, require_status=True
        )
        if errors:
            for error in errors:
                flash(error, "danger")
        else:
            conn.execute(
                """
                UPDATE patients
                SET name = ?, dob = ?, gender = ?, contact = ?,
                    clinic_id = ?, is_sectioned = ?, status = ?
                WHERE id = ?
                """,
                (
                    form_data["name"],
                    form_data["dob"],
                    form_data["gender"],
                    form_data["contact"],
                    form_data["clinic_id_int"],
                    form_data["is_sectioned"],
                    form_data["status"],
                    patient_id,
                ),
            )
            conn.commit()
            conn.close()
            flash(f"Patient '{form_data['name']}' updated successfully.", "success")
            return redirect(url_for("receptionist_patients"))

    conn.close()
    return render_template(
        "receptionist/patient_form.html",
        mode="edit",
        patient_id=patient_id,
        form_data=form_data,
        clinics=clinics,
        genders=ALLOWED_GENDERS,
        statuses=ALLOWED_PATIENT_STATUSES,
    )


if __name__ == "__main__":
    # Remind the developer if the database hasn't been created yet
    if not os.path.exists(DB_PATH):
        print("Warning: mhc_pms.db not found. Run 'python db_setup.py' first.")
    app.run(debug=True)
