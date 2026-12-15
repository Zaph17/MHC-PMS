"""
db_setup.py - Database Setup Script for MHC-PMS
================================================
Creates the SQLite database (mhc_pms.db), defines all 6 required tables,
and inserts starter dummy data so you can log in and test immediately.

Run this script once before starting the Flask app:
    python db_setup.py
"""

import os
import sys
import sqlite3
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash

# Save the SQLite database file in the same folder as this script
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "mhc_pms.db")

# Password given to the 4 demo accounts. Set SEED_PASSWORD when deploying.
SEED_PASSWORD = os.environ.get("SEED_PASSWORD", "password123")


def create_tables(cursor):
    """Create all 6 tables for the MHC-PMS database."""

    # Drop existing tables first so running this script gives a clean reset
    cursor.execute("DROP TABLE IF EXISTS prescriptions")
    cursor.execute("DROP TABLE IF EXISTS visits")
    cursor.execute("DROP TABLE IF EXISTS appointments")
    cursor.execute("DROP TABLE IF EXISTS users")
    cursor.execute("DROP TABLE IF EXISTS patients")
    cursor.execute("DROP TABLE IF EXISTS clinics")

    # 1. Clinics table
    cursor.execute("""
        CREATE TABLE clinics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL
        )
    """)

    # 2. Patients table
    # is_sectioned: 0 = voluntary / not sectioned, 1 = sectioned under Mental Health Act
    cursor.execute("""
        CREATE TABLE patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            dob TEXT NOT NULL,
            gender TEXT NOT NULL,
            contact TEXT NOT NULL,
            clinic_id INTEGER,
            is_sectioned INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Active',
            registered_date TEXT NOT NULL,
            discharge_date TEXT,
            FOREIGN KEY (clinic_id) REFERENCES clinics(id)
        )
    """)

    # 3. Users table
    # Roles: 'Receptionist', 'Doctor', 'Health Service Manager', 'Patient'
    # patient_id is NULL for staff, and links to patients(id) for Patient accounts
    cursor.execute("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL,
            password TEXT NOT NULL,
            patient_id INTEGER,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        )
    """)

    # 4. Appointments table
    cursor.execute("""
        CREATE TABLE appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            datetime TEXT NOT NULL,
            status TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id),
            FOREIGN KEY (doctor_id) REFERENCES users(id)
        )
    """)

    # 5. Visits table
    cursor.execute("""
        CREATE TABLE visits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            diagnosis TEXT,
            notes TEXT,
            FOREIGN KEY (patient_id) REFERENCES patients(id),
            FOREIGN KEY (doctor_id) REFERENCES users(id)
        )
    """)

    # 6. Prescriptions table
    cursor.execute("""
        CREATE TABLE prescriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            drug TEXT NOT NULL,
            dose TEXT NOT NULL,
            cost REAL NOT NULL,
            date TEXT NOT NULL,
            FOREIGN KEY (patient_id) REFERENCES patients(id)
        )
    """)


def insert_dummy_data(cursor):
    """Insert 2 clinics, 5 sample patients, and 1 user per role."""

    # --- 1. Insert 2 Clinics ---
    clinics = [
        ("Central Mental Health Clinic",),
        ("Riverside Community Clinic",),
    ]
    cursor.executemany("INSERT INTO clinics (name) VALUES (?)", clinics)

    # Helper to format relative dates/times so upcoming & past data stay accurate
    now = datetime.now()
    curr_month_start = now.replace(day=1)
    prev_month_last = curr_month_start - timedelta(days=1)
    two_months_ago_last = prev_month_last.replace(day=1) - timedelta(days=1)

    curr_month_01 = curr_month_start.strftime("%Y-%m-%d")
    prev_month_12 = prev_month_last.replace(day=12).strftime("%Y-%m-%d")
    prev_month_15 = prev_month_last.replace(day=15).strftime("%Y-%m-%d")
    prev_month_18 = prev_month_last.replace(day=18).strftime("%Y-%m-%d")
    prev_month_20 = prev_month_last.replace(day=20).strftime("%Y-%m-%d")
    two_months_ago_10 = two_months_ago_last.replace(day=10).strftime("%Y-%m-%d")

    def dt_offset(days, hour=10, minute=0):
        target = (now + timedelta(days=days)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        return target.strftime("%Y-%m-%d %H:%M")

    def date_offset(days):
        return (now + timedelta(days=days)).strftime("%Y-%m-%d")

    # --- 2. Insert 5 Sample Patients ---
    # Spread registered_date across the last 3 months; Discharged patient has discharge_date last month
    patients = [
        ("Alice Jones", "1992-04-15", "Female", "555-0101", 1, 0, "Active", two_months_ago_10, None),
        ("Brian Miller", "1985-11-02", "Male", "555-0102", 1, 1, "Under Observation", prev_month_15, None),
        ("Clara Chen", "1998-07-23", "Female", "555-0103", 2, 0, "Active", curr_month_01, None),
        ("David Patel", "1976-01-30", "Male", "555-0104", 2, 0, "Active", two_months_ago_10, None),
        ("Eva Kowalski", "2001-09-12", "Female", "555-0105", 1, 0, "Discharged", two_months_ago_10, prev_month_20),
    ]
    cursor.executemany(
        """
        INSERT INTO patients (
            name, dob, gender, contact, clinic_id, is_sectioned, status, registered_date, discharge_date
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        patients,
    )

    # --- 3. Insert 1 User per Role (with hashed passwords) ---
    # Using generate_password_hash() so plain-text passwords are never stored
    sample_users = [
        ("receptionist", "Receptionist", generate_password_hash(SEED_PASSWORD), None),
        ("dr_smith", "Doctor", generate_password_hash(SEED_PASSWORD), None),
        ("manager", "Health Service Manager", generate_password_hash(SEED_PASSWORD), None),
        # Patient user is linked to Patient #1 (Alice Jones)
        ("alice_jones", "Patient", generate_password_hash(SEED_PASSWORD), 1),
    ]
    cursor.executemany(
        """
        INSERT INTO users (name, role, password, patient_id)
        VALUES (?, ?, ?, ?)
        """,
        sample_users,
    )

    # --- 4. Insert 8 Sample Appointments ---
    # Doctor user 'dr_smith' has id = 2
    # Brian Miller (patient_id = 2) has 2 Missed appointments
    # David Patel (patient_id = 4) has no visit/completed appointment in over 30 days
    sample_appointments = [
        (1, 2, dt_offset(1, 9, 30), "Scheduled"),     # Alice Jones - upcoming
        (2, 2, dt_offset(-20, 11, 0), "Missed"),       # Brian Miller - Missed #1
        (2, 2, dt_offset(-8, 14, 0), "Missed"),        # Brian Miller - Missed #2
        (2, 2, dt_offset(3, 10, 0), "Scheduled"),      # Brian Miller - upcoming
        (3, 2, dt_offset(-5, 15, 0), "Completed"),     # Clara Chen - recent completed
        (3, 2, dt_offset(5, 11, 30), "Scheduled"),     # Clara Chen - upcoming
        (4, 2, dt_offset(-45, 10, 0), "Completed"),    # David Patel - >30 days ago
        (1, 2, dt_offset(-12, 16, 0), "Cancelled"),    # Alice Jones - cancelled
    ]
    cursor.executemany(
        """
        INSERT INTO appointments (patient_id, doctor_id, datetime, status)
        VALUES (?, ?, ?, ?)
        """,
        sample_appointments,
    )

    # --- 5. Insert Sample Visits (current month + previous month) ---
    # David Patel's last visit was 45 days ago (over 30 days)
    # Brian Miller still has 0 visits (triggers monitoring alert)
    sample_visits = [
        (1, 2, date_offset(-10), "Generalized Anxiety", "Responding well to initial therapy."),
        (3, 2, date_offset(-5), "Mild Depression", "Follow-up scheduled; sleep improving."),
        (4, 2, date_offset(-45), "Panic Disorder", "Reviewed breathing techniques; monitor progress."),
        (1, 2, prev_month_12, "Generalized Anxiety", "Initial assessment and care plan."),
        (5, 2, prev_month_18, "Adjustment Disorder", "Completed treatment; ready for discharge."),
    ]
    cursor.executemany(
        """
        INSERT INTO visits (patient_id, doctor_id, date, diagnosis, notes)
        VALUES (?, ?, ?, ?, ?)
        """,
        sample_visits,
    )

    # --- 6. Insert Sample Prescriptions (current month + previous month) ---
    sample_prescriptions = [
        (1, "Sertraline", "50mg once daily", 18.50, date_offset(-10)),
        (3, "Fluoxetine", "20mg once daily", 14.00, date_offset(-5)),
        (4, "Lorazepam", "1mg as needed", 22.75, date_offset(-45)),
        (1, "Sertraline", "50mg once daily", 18.50, prev_month_12),
        (5, "Citalopram", "20mg once daily", 16.25, prev_month_18),
        (3, "Fluoxetine", "20mg once daily", 14.00, prev_month_20),
    ]
    cursor.executemany(
        """
        INSERT INTO prescriptions (patient_id, drug, dose, cost, date)
        VALUES (?, ?, ?, ?, ?)
        """,
        sample_prescriptions,
    )


def setup_database():
    """Connect to SQLite, create tables, and seed dummy data."""
    conn = sqlite3.connect(DB_PATH)
    # Enable foreign key checks in SQLite
    conn.execute("PRAGMA foreign_keys = ON")
    cursor = conn.cursor()

    create_tables(cursor)
    insert_dummy_data(cursor)

    conn.commit()
    conn.close()

    print(f"Database created successfully at: {DB_PATH}")
    print(
        "Seeded: 2 clinics, 5 patients, 4 users, 8 appointments, 5 visits, and 6 prescriptions."
    )


if __name__ == "__main__":
    # This script DROPS every table. Refuse to overwrite an existing database
    # unless the person running it explicitly passes --force.
    if os.path.exists(DB_PATH) and "--force" not in sys.argv:
        print("mhc_pms.db already exists. Running this would erase all data.")
        print("Re-run with:  python db_setup.py --force   if you really want a reset.")
        sys.exit(1)
    if SEED_PASSWORD == "password123":
        print("Warning: using the default demo password. Set SEED_PASSWORD before deploying.")
    setup_database()
