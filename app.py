"""
app.py - Main Flask Application for MHC-PMS
===========================================
Handles user authentication (login/logout), password verification,
role-based redirects, server-side route protection, and Receptionist
patient management features.

Run this file after running db_setup.py:
    python app.py
"""

import math
import os
import secrets
import sqlite3
from datetime import datetime, timedelta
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
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

# Harden the session cookie. SECURE is only switched on when SECRET_KEY is set
# (i.e. on the deployed HTTPS server) so local http://127.0.0.1 testing still works.
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("SECRET_KEY")),
)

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

# Exact allowed appointment status values
ALLOWED_APPOINTMENT_STATUSES = ("Scheduled", "Completed", "Missed", "Cancelled")
RECEPTIONIST_STATUS_ACTIONS = ("Completed", "Missed", "Cancelled")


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


def get_doctor_alerts(conn):
    """
    Return monitoring alerts for all non-Discharged patients who have either:
      - 2 or more appointments with status 'Missed'
      - No visits recorded, or their last visit was more than 30 days ago
    """
    today = datetime.now().date()
    rows = conn.execute(
        """
        SELECT
            p.id,
            p.name,
            (
                SELECT COUNT(*)
                FROM appointments a
                WHERE a.patient_id = p.id AND a.status = ?
            ) AS missed_count,
            (
                SELECT MAX(v.date)
                FROM visits v
                WHERE v.patient_id = p.id
            ) AS last_visit_date
        FROM patients p
        WHERE p.status != ?
        ORDER BY p.name ASC
        """,
        ("Missed", "Discharged"),
    ).fetchall()

    alerts = []
    for row in rows:
        reasons = []
        details = []

        if row["missed_count"] >= 2:
            reasons.append("Missed appointments")
            details.append(f"{row['missed_count']} missed appointments")

        last_visit_str = row["last_visit_date"]
        if not last_visit_str:
            reasons.append("No recent visit")
            details.append("no visits recorded")
        else:
            last_visit_date = datetime.strptime(last_visit_str, "%Y-%m-%d").date()
            days_ago = (today - last_visit_date).days
            if days_ago > 30:
                reasons.append("No recent visit")
                details.append(f"last visit {days_ago} days ago")

        if reasons:
            alerts.append(
                {
                    "patient_id": row["id"],
                    "patient_name": row["name"],
                    "reasons": reasons,
                    "details": details,
                }
            )

    return alerts


@app.route("/doctor/dashboard")
@role_required("Doctor")
def doctor_dashboard():
    """Dashboard for Doctors, including patient monitoring alerts."""
    conn = get_db_connection()
    alerts = get_doctor_alerts(conn)
    conn.close()
    return render_template("dashboards/doctor.html", alerts=alerts)


@app.route("/manager/dashboard")
@role_required("Health Service Manager")
def manager_dashboard():
    """Dashboard for Health Service Managers."""
    return render_template("dashboards/manager.html")


@app.route("/patient/dashboard")
@role_required("Patient")
def patient_dashboard():
    """
    Read-only "My Records" page for the logged-in Patient.
    Every query is strictly scoped to session["patient_id"].
    """
    patient_id = session.get("patient_id")
    if not patient_id:
        return render_template("dashboards/patient.html", patient=None)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    conn = get_db_connection()

    patient = get_patient_with_clinic(conn, patient_id)
    if patient is None:
        conn.close()
        return render_template("dashboards/patient.html", patient=None)

    upcoming_appointments = conn.execute(
        """
        SELECT appointments.datetime, appointments.status, users.name AS doctor_name
        FROM appointments
        JOIN users ON appointments.doctor_id = users.id
        WHERE appointments.patient_id = ? AND appointments.datetime >= ?
        ORDER BY appointments.datetime ASC
        """,
        (patient_id, now_str),
    ).fetchall()

    past_appointments = conn.execute(
        """
        SELECT appointments.datetime, appointments.status, users.name AS doctor_name
        FROM appointments
        JOIN users ON appointments.doctor_id = users.id
        WHERE appointments.patient_id = ? AND appointments.datetime < ?
        ORDER BY appointments.datetime DESC
        """,
        (patient_id, now_str),
    ).fetchall()

    visits = conn.execute(
        """
        SELECT visits.date, visits.diagnosis, visits.notes, users.name AS doctor_name
        FROM visits
        JOIN users ON visits.doctor_id = users.id
        WHERE visits.patient_id = ?
        ORDER BY visits.date DESC, visits.id DESC
        """,
        (patient_id,),
    ).fetchall()

    # Do not select or expose prescription cost in the Patient portal
    prescriptions = conn.execute(
        """
        SELECT date, drug, dose
        FROM prescriptions
        WHERE patient_id = ?
        ORDER BY date DESC, id DESC
        """,
        (patient_id,),
    ).fetchall()

    conn.close()

    return render_template(
        "dashboards/patient.html",
        patient=patient,
        upcoming_appointments=upcoming_appointments,
        past_appointments=past_appointments,
        visits=visits,
        prescriptions=prescriptions,
    )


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
            today_str = datetime.now().strftime("%Y-%m-%d")
            conn.execute(
                """
                INSERT INTO patients (
                    name, dob, gender, contact, clinic_id, is_sectioned, status, registered_date
                )
                VALUES (?, ?, ?, ?, ?, ?, 'Active', ?)
                """,
                (
                    form_data["name"],
                    form_data["dob"],
                    form_data["gender"],
                    form_data["contact"],
                    form_data["clinic_id_int"],
                    form_data["is_sectioned"],
                    today_str,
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
            today_str = datetime.now().strftime("%Y-%m-%d")
            if form_data["status"] == "Discharged":
                # Set discharge_date to today when newly discharged; preserve if already set
                discharge_date = patient["discharge_date"] or today_str
            else:
                # Clear discharge_date if status is changed back from Discharged
                discharge_date = None

            conn.execute(
                """
                UPDATE patients
                SET name = ?, dob = ?, gender = ?, contact = ?,
                    clinic_id = ?, is_sectioned = ?, status = ?, discharge_date = ?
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
                    discharge_date,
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


# ---------------------------------------------------------------------------
# Receptionist Features: Appointments List, Book, and Update Status
# ---------------------------------------------------------------------------

def parse_appointment_datetime(raw_value):
    """
    Parse an HTML datetime-local string ('YYYY-MM-DDTHH:MM') or
    'YYYY-MM-DD HH:MM' into a datetime object. Returns None if invalid.
    """
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(raw_value, fmt)
        except ValueError:
            continue
    return None


@app.route("/receptionist/appointments")
@role_required("Receptionist")
def receptionist_appointments():
    """Display all appointments with buttons to update their status."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    conn = get_db_connection()
    appointments = conn.execute(
        """
        SELECT
            appointments.id,
            appointments.datetime,
            appointments.status,
            patients.name AS patient_name,
            users.name AS doctor_name
        FROM appointments
        JOIN patients ON appointments.patient_id = patients.id
        JOIN users ON appointments.doctor_id = users.id
        ORDER BY
            CASE WHEN appointments.datetime >= ? THEN 0 ELSE 1 END ASC,
            CASE WHEN appointments.datetime >= ? THEN appointments.datetime END ASC,
            appointments.datetime DESC
        """,
        (now_str, now_str),
    ).fetchall()
    conn.close()

    return render_template(
        "receptionist/appointments.html",
        appointments=appointments,
        status_actions=RECEPTIONIST_STATUS_ACTIONS,
    )


@app.route("/receptionist/appointments/new", methods=["GET", "POST"])
@role_required("Receptionist")
def receptionist_new_appointment():
    """Display and process the Book Appointment form."""
    conn = get_db_connection()
    # Only non-Discharged patients can be booked for an appointment
    patients = conn.execute(
        """
        SELECT id, name, status
        FROM patients
        WHERE status != 'Discharged'
        ORDER BY name ASC
        """
    ).fetchall()
    # Only users with role 'Doctor' appear in the doctor dropdown
    doctors = conn.execute(
        """
        SELECT id, name
        FROM users
        WHERE role = 'Doctor'
        ORDER BY name ASC
        """
    ).fetchall()

    form_data = {
        "patient_id": "",
        "doctor_id": "",
        "datetime": "",
    }

    if request.method == "POST":
        patient_id_raw = request.form.get("patient_id", "").strip()
        doctor_id_raw = request.form.get("doctor_id", "").strip()
        datetime_raw = request.form.get("datetime", "").strip()

        form_data = {
            "patient_id": patient_id_raw,
            "doctor_id": doctor_id_raw,
            "datetime": datetime_raw,
        }

        errors = []
        valid_patient_ids = {str(p["id"]) for p in patients}
        valid_doctor_ids = {str(d["id"]) for d in doctors}

        if patient_id_raw not in valid_patient_ids:
            errors.append("Please select a valid active patient.")

        if doctor_id_raw not in valid_doctor_ids:
            errors.append("Please select a valid doctor.")

        appt_dt = None
        if not datetime_raw:
            errors.append("Appointment date and time are required.")
        else:
            appt_dt = parse_appointment_datetime(datetime_raw)
            if appt_dt is None:
                errors.append("Please enter a valid date and time.")
            elif appt_dt <= datetime.now():
                errors.append("Appointment date and time cannot be in the past.")

        if errors:
            for error in errors:
                flash(error, "danger")
        else:
            # Always set initial status to 'Scheduled'
            conn.execute(
                """
                INSERT INTO appointments (patient_id, doctor_id, datetime, status)
                VALUES (?, ?, ?, 'Scheduled')
                """,
                (
                    int(patient_id_raw),
                    int(doctor_id_raw),
                    appt_dt.strftime("%Y-%m-%d %H:%M"),
                ),
            )
            conn.commit()
            conn.close()
            flash("Appointment booked successfully.", "success")
            return redirect(url_for("receptionist_appointments"))

    conn.close()
    # Minimum datetime for the HTML input (helpful UI hint alongside server check)
    min_datetime = datetime.now().strftime("%Y-%m-%dT%H:%M")
    return render_template(
        "receptionist/appointment_form.html",
        patients=patients,
        doctors=doctors,
        form_data=form_data,
        min_datetime=min_datetime,
    )


@app.route("/receptionist/appointments/<int:appointment_id>/status", methods=["POST"])
@role_required("Receptionist")
def receptionist_update_appointment_status(appointment_id):
    """Mark an appointment as Completed, Missed, or Cancelled."""
    new_status = request.form.get("status", "").strip()
    if new_status not in RECEPTIONIST_STATUS_ACTIONS:
        flash("Invalid appointment status.", "danger")
        return redirect(url_for("receptionist_appointments"))

    conn = get_db_connection()
    appointment = conn.execute(
        "SELECT id FROM appointments WHERE id = ?",
        (appointment_id,),
    ).fetchone()

    if appointment is None:
        conn.close()
        flash("Appointment not found.", "warning")
        return redirect(url_for("receptionist_appointments"))

    conn.execute(
        "UPDATE appointments SET status = ? WHERE id = ?",
        (new_status, appointment_id),
    )
    conn.commit()
    conn.close()

    flash(f"Appointment #{appointment_id} marked as {new_status}.", "success")
    return redirect(url_for("receptionist_appointments"))


# ---------------------------------------------------------------------------
# Doctor Features: My Appointments (Read-Only, Upcoming First)
# ---------------------------------------------------------------------------

@app.route("/doctor/appointments")
@role_required("Doctor")
def doctor_appointments():
    """Display only the logged-in doctor's appointments, upcoming first."""
    doctor_id = session["user_id"]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    conn = get_db_connection()
    appointments = conn.execute(
        """
        SELECT
            appointments.id,
            appointments.datetime,
            appointments.status,
            patients.name AS patient_name,
            clinics.name AS clinic_name
        FROM appointments
        JOIN patients ON appointments.patient_id = patients.id
        LEFT JOIN clinics ON patients.clinic_id = clinics.id
        WHERE appointments.doctor_id = ?
        ORDER BY
            CASE WHEN appointments.datetime >= ? THEN 0 ELSE 1 END ASC,
            CASE WHEN appointments.datetime >= ? THEN appointments.datetime END ASC,
            appointments.datetime DESC
        """,
        (doctor_id, now_str, now_str),
    ).fetchall()
    conn.close()

    return render_template(
        "doctor/appointments.html",
        appointments=appointments,
        now_str=now_str,
    )


# ---------------------------------------------------------------------------
# Doctor Features: My Patients, Patient Detail, Add Visit, Add Prescription
# ---------------------------------------------------------------------------

def validate_clinical_date(date_str, patient_dob_str):
    """
    Validate a visit or prescription date (must be YYYY-MM-DD, not in the
    future, and not before the patient's date of birth).
    Returns an error message string if invalid, or None if valid.
    """
    try:
        parsed_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return "Please enter a valid date."

    # Ensure exact YYYY-MM-DD format (e.g., reject 2026-1-5)
    if parsed_date.strftime("%Y-%m-%d") != date_str:
        return "Please enter a valid date."

    today = datetime.now().date()
    if parsed_date > today:
        return "Date cannot be in the future."

    try:
        dob_date = datetime.strptime(patient_dob_str, "%Y-%m-%d").date()
        if parsed_date < dob_date:
            return "Date cannot be before the patient's date of birth."
    except (ValueError, TypeError):
        pass

    return None


def render_doctor_patient_detail(conn, patient, visit_form=None, rx_form=None):
    """
    Gather summary data + combined visit/prescription timeline for a patient
    and render the Doctor patient detail template.
    """
    today_str = datetime.now().strftime("%Y-%m-%d")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    thirty_days_ago_str = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

    # Fetch all visits for this patient (newest first)
    visits = conn.execute(
        """
        SELECT visits.*, users.name AS doctor_name
        FROM visits
        JOIN users ON visits.doctor_id = users.id
        WHERE visits.patient_id = ?
        ORDER BY visits.date DESC, visits.id DESC
        """,
        (patient["id"],),
    ).fetchall()

    # Fetch all prescriptions for this patient (newest first)
    prescriptions = conn.execute(
        """
        SELECT *
        FROM prescriptions
        WHERE patient_id = ?
        ORDER BY date DESC, id DESC
        """,
        (patient["id"],),
    ).fetchall()

    # Latest diagnosis and last visit date come from the most recent visit
    latest_visit = visits[0] if visits else None

    # Current medications: prescriptions from the last 30 days, or the 3 most recent
    recent_30_meds = [rx for rx in prescriptions if rx["date"] >= thirty_days_ago_str]
    if recent_30_meds:
        current_meds = recent_30_meds
        meds_source = "Last 30 days"
    else:
        current_meds = prescriptions[:3]
        meds_source = "3 most recent"

    # Next upcoming Scheduled appointment for this patient
    next_appointment = conn.execute(
        """
        SELECT appointments.datetime, users.name AS doctor_name
        FROM appointments
        JOIN users ON appointments.doctor_id = users.id
        WHERE appointments.patient_id = ?
          AND appointments.status = 'Scheduled'
          AND appointments.datetime >= ?
        ORDER BY appointments.datetime ASC
        LIMIT 1
        """,
        (patient["id"], now_str),
    ).fetchone()

    # Combine visits and prescriptions into a single timeline sorted newest first
    timeline = []
    for visit in visits:
        timeline.append(
            {
                "kind": "visit",
                "date": visit["date"],
                "id": visit["id"],
                "record": visit,
            }
        )
    for rx in prescriptions:
        timeline.append(
            {
                "kind": "prescription",
                "date": rx["date"],
                "id": rx["id"],
                "record": rx,
            }
        )
    timeline.sort(key=lambda entry: (entry["date"], entry["id"]), reverse=True)

    # Default empty form values when not re-rendering after a validation error
    if visit_form is None:
        visit_form = {"date": today_str, "diagnosis": "", "notes": ""}
    if rx_form is None:
        rx_form = {"drug": "", "dose": "", "cost": "", "date": today_str}

    return render_template(
        "doctor/patient_detail.html",
        patient=patient,
        latest_visit=latest_visit,
        current_meds=current_meds,
        meds_source=meds_source,
        next_appointment=next_appointment,
        timeline=timeline,
        visit_form=visit_form,
        rx_form=rx_form,
        today_str=today_str,
    )


def get_patient_with_clinic(conn, patient_id):
    """Fetch a single patient record joined with their clinic name."""
    return conn.execute(
        """
        SELECT patients.*, clinics.name AS clinic_name
        FROM patients
        LEFT JOIN clinics ON patients.clinic_id = clinics.id
        WHERE patients.id = ?
        """,
        (patient_id,),
    ).fetchone()


@app.route("/doctor/patients")
@role_required("Doctor")
def doctor_patients():
    """List patients with name search and a View link to clinical records."""
    search = request.args.get("search", "").strip()

    conn = get_db_connection()
    if search:
        patients = conn.execute(
            """
            SELECT patients.*, clinics.name AS clinic_name
            FROM patients
            LEFT JOIN clinics ON patients.clinic_id = clinics.id
            WHERE patients.name LIKE ?
            ORDER BY patients.name ASC
            """,
            (f"%{search}%",),
        ).fetchall()
    else:
        patients = conn.execute(
            """
            SELECT patients.*, clinics.name AS clinic_name
            FROM patients
            LEFT JOIN clinics ON patients.clinic_id = clinics.id
            ORDER BY patients.name ASC
            """
        ).fetchall()
    conn.close()

    return render_template(
        "doctor/patients.html",
        patients=patients,
        search=search,
    )


@app.route("/doctor/patients/<int:patient_id>")
@role_required("Doctor")
def doctor_patient_detail(patient_id):
    """Display the patient summary panel, timeline, and visit/prescription forms."""
    conn = get_db_connection()
    patient = get_patient_with_clinic(conn, patient_id)
    if patient is None:
        conn.close()
        flash("Patient not found.", "warning")
        return redirect(url_for("doctor_patients"))

    html = render_doctor_patient_detail(conn, patient)
    conn.close()
    return html


@app.route("/doctor/patients/<int:patient_id>/visits", methods=["POST"])
@role_required("Doctor")
def doctor_add_visit(patient_id):
    """Validate and save a new clinical visit for the patient."""
    conn = get_db_connection()
    patient = get_patient_with_clinic(conn, patient_id)
    if patient is None:
        conn.close()
        flash("Patient not found.", "warning")
        return redirect(url_for("doctor_patients"))

    date_str = request.form.get("date", "").strip()
    diagnosis = request.form.get("diagnosis", "").strip()
    notes = request.form.get("notes", "").strip()

    errors = []
    date_error = validate_clinical_date(date_str, patient["dob"])
    if date_error:
        errors.append(date_error)
    if not diagnosis:
        errors.append("Diagnosis is required.")
    if not notes:
        errors.append("Visit notes are required.")

    if errors:
        for error in errors:
            flash(error, "danger")
        visit_form = {"date": date_str, "diagnosis": diagnosis, "notes": notes}
        html = render_doctor_patient_detail(conn, patient, visit_form=visit_form)
        conn.close()
        return html

    # doctor_id is always taken from the logged-in Doctor's session
    doctor_id = session["user_id"]
    conn.execute(
        """
        INSERT INTO visits (patient_id, doctor_id, date, diagnosis, notes)
        VALUES (?, ?, ?, ?, ?)
        """,
        (patient_id, doctor_id, date_str, diagnosis, notes),
    )
    conn.commit()
    conn.close()

    flash("Visit recorded successfully.", "success")
    return redirect(url_for("doctor_patient_detail", patient_id=patient_id))


@app.route("/doctor/patients/<int:patient_id>/prescriptions", methods=["POST"])
@role_required("Doctor")
def doctor_add_prescription(patient_id):
    """Validate and save a new prescription for the patient."""
    conn = get_db_connection()
    patient = get_patient_with_clinic(conn, patient_id)
    if patient is None:
        conn.close()
        flash("Patient not found.", "warning")
        return redirect(url_for("doctor_patients"))

    drug = request.form.get("drug", "").strip()
    dose = request.form.get("dose", "").strip()
    cost_raw = request.form.get("cost", "").strip()
    date_str = request.form.get("date", "").strip()

    errors = []
    if not drug:
        errors.append("Drug name is required.")
    if not dose:
        errors.append("Dose is required.")

    cost_val = None
    if not cost_raw:
        errors.append("Cost is required.")
    else:
        try:
            cost_val = float(cost_raw)
            if not math.isfinite(cost_val) or cost_val < 0:
                errors.append("Cost must be a number greater than or equal to 0.")
        except ValueError:
            errors.append("Cost must be a valid number.")

    date_error = validate_clinical_date(date_str, patient["dob"])
    if date_error:
        errors.append(date_error)

    if errors:
        for error in errors:
            flash(error, "danger")
        rx_form = {"drug": drug, "dose": dose, "cost": cost_raw, "date": date_str}
        html = render_doctor_patient_detail(conn, patient, rx_form=rx_form)
        conn.close()
        return html

    conn.execute(
        """
        INSERT INTO prescriptions (patient_id, drug, dose, cost, date)
        VALUES (?, ?, ?, ?, ?)
        """,
        (patient_id, drug, dose, round(cost_val, 2), date_str),
    )
    conn.commit()
    conn.close()

    flash("Prescription added successfully.", "success")
    return redirect(url_for("doctor_patient_detail", patient_id=patient_id))


# ---------------------------------------------------------------------------
# Health Service Manager Features: Monthly Report
# ---------------------------------------------------------------------------

def parse_month_range(raw_month):
    """
    Validate a 'YYYY-MM' month string and return:
      (selected_month, month_start, next_month_start, was_invalid)
    If raw_month is missing or invalid, safely fall back to the current month.
    """
    now = datetime.now()
    fallback_month = now.strftime("%Y-%m")
    was_invalid = False

    if not raw_month:
        selected_dt = now.replace(day=1)
    else:
        try:
            parsed = datetime.strptime(raw_month, "%Y-%m")
            # Ensure exact YYYY-MM format (reject e.g. '2026-1')
            if parsed.strftime("%Y-%m") != raw_month:
                raise ValueError("Invalid YYYY-MM format")
            selected_dt = parsed.replace(day=1)
        except ValueError:
            was_invalid = True
            selected_dt = now.replace(day=1)

    selected_month = selected_dt.strftime("%Y-%m")
    month_start = selected_dt.strftime("%Y-%m-%d")

    if selected_dt.month == 12:
        next_month_dt = selected_dt.replace(year=selected_dt.year + 1, month=1, day=1)
    else:
        next_month_dt = selected_dt.replace(month=selected_dt.month + 1, day=1)
    next_month_start = next_month_dt.strftime("%Y-%m-%d")

    if was_invalid:
        selected_month = fallback_month

    return selected_month, month_start, next_month_start, was_invalid


@app.route("/manager/report")
@role_required("Health Service Manager")
def manager_report():
    """Display aggregate monthly clinic statistics and prescribed drug summary."""
    raw_month = request.args.get("month", "").strip()
    selected_month, month_start, next_month_start, was_invalid = parse_month_range(raw_month)

    if was_invalid:
        flash("Invalid month format. Showing the current month instead.", "warning")

    conn = get_db_connection()

    # Aggregate statistics per clinic (monthly columns use >= month_start AND < next_month_start)
    clinic_rows = conn.execute(
        """
        SELECT
            c.id,
            c.name AS clinic_name,
            (
                SELECT COUNT(DISTINCT v.patient_id)
                FROM visits v
                JOIN patients p ON v.patient_id = p.id
                WHERE p.clinic_id = c.id
                  AND v.date >= ? AND v.date < ?
            ) AS patients_treated,
            (
                SELECT COUNT(*)
                FROM patients p
                WHERE p.clinic_id = c.id
                  AND p.registered_date >= ? AND p.registered_date < ?
            ) AS new_patients,
            (
                SELECT COUNT(*)
                FROM patients p
                WHERE p.clinic_id = c.id
                  AND p.discharge_date IS NOT NULL
                  AND p.discharge_date >= ? AND p.discharge_date < ?
            ) AS discharged_patients,
            (
                SELECT COUNT(*)
                FROM prescriptions rx
                JOIN patients p ON rx.patient_id = p.id
                WHERE p.clinic_id = c.id
                  AND rx.date >= ? AND rx.date < ?
            ) AS prescriptions_issued,
            (
                SELECT COALESCE(SUM(rx.cost), 0)
                FROM prescriptions rx
                JOIN patients p ON rx.patient_id = p.id
                WHERE p.clinic_id = c.id
                  AND rx.date >= ? AND rx.date < ?
            ) AS prescription_cost,
            (
                SELECT COUNT(*)
                FROM patients p
                WHERE p.clinic_id = c.id
                  AND p.is_sectioned = 1
                  AND p.status != ?
            ) AS currently_sectioned
        FROM clinics c
        ORDER BY c.name ASC
        """,
        (
            month_start, next_month_start,
            month_start, next_month_start,
            month_start, next_month_start,
            month_start, next_month_start,
            month_start, next_month_start,
            "Discharged",
        ),
    ).fetchall()

    # Calculate Total row across all clinics
    totals = {
        "patients_treated": sum(row["patients_treated"] for row in clinic_rows),
        "new_patients": sum(row["new_patients"] for row in clinic_rows),
        "discharged_patients": sum(row["discharged_patients"] for row in clinic_rows),
        "prescriptions_issued": sum(row["prescriptions_issued"] for row in clinic_rows),
        "prescription_cost": sum(row["prescription_cost"] for row in clinic_rows),
        "currently_sectioned": sum(row["currently_sectioned"] for row in clinic_rows),
    }

    # Second table: Drugs prescribed this month, sorted by total cost descending
    drug_rows = conn.execute(
        """
        SELECT
            drug,
            COUNT(*) AS times_prescribed,
            COALESCE(SUM(cost), 0) AS total_cost
        FROM prescriptions
        WHERE date >= ? AND date < ?
        GROUP BY drug
        ORDER BY total_cost DESC, drug ASC
        """,
        (month_start, next_month_start),
    ).fetchall()

    conn.close()

    return render_template(
        "manager/report.html",
        selected_month=selected_month,
        clinic_rows=clinic_rows,
        totals=totals,
        drug_rows=drug_rows,
    )


if __name__ == "__main__":
    # Remind the developer if the database hasn't been created yet
    if not os.path.exists(DB_PATH):
        print("Warning: mhc_pms.db not found. Run 'python db_setup.py' first.")
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
