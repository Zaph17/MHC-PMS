"""
db_setup.py - Database Setup Script for MHC-PMS
================================================
Creates the SQLite database (mhc_pms.db), defines all 6 required tables,
and inserts starter dummy data so you can log in and test immediately.

Run this script once before starting the Flask app:
    python db_setup.py
"""

import os
import sqlite3
from werkzeug.security import generate_password_hash

# Save the SQLite database file in the same folder as this script
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "mhc_pms.db")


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

    # --- 2. Insert 5 Sample Patients ---
    patients = [
        ("Alice Jones", "1992-04-15", "Female", "555-0101", 1, 0, "Active"),
        ("Brian Miller", "1985-11-02", "Male", "555-0102", 1, 1, "Under Observation"),
        ("Clara Chen", "1998-07-23", "Female", "555-0103", 2, 0, "Active"),
        ("David Patel", "1976-01-30", "Male", "555-0104", 2, 0, "Active"),
        ("Eva Kowalski", "2001-09-12", "Female", "555-0105", 1, 0, "Discharged"),
    ]
    cursor.executemany(
        """
        INSERT INTO patients (name, dob, gender, contact, clinic_id, is_sectioned, status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        patients,
    )

    # --- 3. Insert 1 User per Role (with hashed passwords) ---
    # Using generate_password_hash() so plain-text passwords are never stored
    sample_users = [
        ("receptionist", "Receptionist", generate_password_hash("password123"), None),
        ("dr_smith", "Doctor", generate_password_hash("password123"), None),
        ("manager", "Health Service Manager", generate_password_hash("password123"), None),
        # Patient user is linked to Patient #1 (Alice Jones)
        ("alice_jones", "Patient", generate_password_hash("password123"), 1),
    ]
    cursor.executemany(
        """
        INSERT INTO users (name, role, password, patient_id)
        VALUES (?, ?, ?, ?)
        """,
        sample_users,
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
    print("Seeded: 2 clinics, 5 sample patients, and 4 users (1 per role).")


if __name__ == "__main__":
    setup_database()
