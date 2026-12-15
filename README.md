# MHC-PMS: Mental Health Care Patient Management System

A beginner-friendly web application built for a Software Engineering case study. It supports specialist mental health clinics by managing patients, appointments, treatment records, patient monitoring alerts, and monthly management reports.

**Tech stack:** Python Flask, SQLite, Jinja2 templates, Bootstrap 5 (CDN).

## Roles and features

| Role | What they can do |
|---|---|
| **Receptionist** | Register, search and edit patients (including status and sectioned flag); book appointments; mark appointments Completed, Missed or Cancelled |
| **Doctor** | View their appointments; search patients; view a clinical summary and history timeline; record visits and prescriptions; see monitoring alerts on the dashboard |
| **Health Service Manager** | View the monthly report: per-clinic patients treated, new and discharged patients, prescriptions and cost, currently sectioned patients, and drugs prescribed (aggregate numbers only, no patient names) |
| **Patient** | Read-only view of their own profile, appointments, visits and prescriptions (costs are hidden) |

### Patient monitoring alerts (Doctor dashboard)

A patient who is not Discharged is flagged when either rule applies:

- 2 or more appointments with status `Missed`
- No visits recorded, or the last visit was more than 30 days ago

### Security

- Passwords are stored hashed (werkzeug).
- Every route is protected on the server with role checks (wrong role gets HTTP 403, not logged in is redirected to login).
- All SQL uses parameterized queries.
- Patient accounts only ever read data filtered by their own `patient_id` from the session.
- Visit doctor IDs come from the session, never from the form.
- Dates and numeric inputs are validated on the server.

## Demo accounts

All demo accounts use the password set in the `SEED_PASSWORD` environment variable when you run `db_setup.py` (default for local testing: `password123`).

| Role | Username |
|---|---|
| Receptionist | `receptionist` |
| Doctor | `dr_smith` |
| Health Service Manager | `manager` |
| Patient | `alice_jones` |

Only dummy data is used. Never enter real patient information.

## Setup and run (Windows PowerShell)

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create the database with dummy data (run again any time to reset)
python db_setup.py

# 4. Start the app
python app.py
```

Open http://127.0.0.1:5000 in your browser.

> Running `python db_setup.py` deletes all existing data and reloads the dummy data.

## Project structure

```
SWTENGG/
├── app.py              # All routes, access control and business logic
├── db_setup.py         # Creates the 6 tables and seeds dummy data
├── requirements.txt    # Flask
├── mhc_pms.db          # SQLite database (created by db_setup.py)
├── static/css/         # Custom styles
└── templates/
    ├── base.html       # Shared layout and navbar
    ├── login.html, 403.html
    ├── dashboards/     # One dashboard per role
    ├── receptionist/   # Patients and appointments
    ├── doctor/         # Appointments, patients, patient detail
    └── manager/        # Monthly report
```

## Database tables

`users`, `clinics`, `patients`, `appointments`, `visits`, `prescriptions`

Appointment statuses: `Scheduled`, `Completed`, `Missed`, `Cancelled`.
Patient statuses: `Active`, `Under Observation`, `Discharged`.

## Known limitations and future work

- **Offline access** (local copies of records for clinics without a secure connection, as described in the case study) is designed but not implemented.
- "Current medications" is approximated from recent prescriptions, because prescriptions have no end date.
- Sectioning is stored as a current flag with no date, so the report shows a current count rather than a monthly figure.
- "Patients treated" is counted at each patient's current clinic.
- Only the latest discharge date is stored; there is no status history.
- Double-booking the same doctor and time is not prevented.
- No CSRF protection, audit log, or PDF/CSV export.
- Development settings are used: `debug=True` and a default secret key. For production, set the `SECRET_KEY` environment variable, turn debug off, and use a production server.
