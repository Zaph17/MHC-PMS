# MHC-PMS (Mental Health Care Patient Management System)

A beginner-friendly web application built with **Python Flask**, **SQLite**, **Jinja2 HTML templates**, and **Bootstrap 5 (CDN)**.

## Step 1 Features
- Project folder structure (`app.py`, `db_setup.py`, `templates/`, `static/`)
- SQLite database schema (`clinics`, `patients`, `users`, `appointments`, `visits`, `prescriptions`)
- Dummy data seeder: 2 clinics, 5 sample patients, and 1 user per role
- Login / Logout with hashed passwords (`werkzeug.security`)
- Role-based redirect and server-side route protection (`403 Forbidden` if a user tries to open another role's URL)

## How to Run

1. **Create and activate a virtual environment (recommended):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

3. **Initialize the SQLite database with dummy data:**
   ```powershell
   python db_setup.py
   ```
   This creates `mhc_pms.db`.

4. **Start the Flask development server:**
   ```powershell
   python app.py
   ```

5. **Open the app in your browser:**
   Go to `http://127.0.0.1:5000`

## Demo Login Accounts

All demo accounts use the password **`password123`**:

| Role | Username | Redirects To |
| --- | --- | --- |
| Receptionist | `receptionist` | `/receptionist/dashboard` |
| Doctor | `dr_smith` | `/doctor/dashboard` |
| Health Service Manager | `manager` | `/manager/dashboard` |
| Patient | `alice_jones` | `/patient/dashboard` |
