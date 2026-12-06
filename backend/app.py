"""MediFlow backend: MySQL-backed appointments and queue."""

import os
from datetime import datetime
from functools import wraps
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv
from flask import Flask, jsonify, request, session
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=False,
)

CORS(
    app,
    resources={
        r"/api/*": {
            "origins": ["http://localhost:5173", "http://127.0.0.1:5173"]
        }
    },
    supports_credentials=True,
)
app.json.sort_keys = False

CONSULTATION_MINUTES = 10
STATUSES = ("Waiting", "In Consultation", "Completed")
_STATUS_LOOKUP = {status.lower(): status for status in STATUSES}

_APPOINTMENT_QUERY = """
    SELECT
        t.token_number AS token,
        p.full_name AS patient_name,
        a.doctor_name AS doctor,
        a.appointment_date,
        a.appointment_time,
        t.queue_status AS status,
        t.estimated_wait_mins,
        a.created_at
    FROM tokens AS t
    JOIN appointments AS a ON a.id = t.appointment_id
    JOIN patients AS p ON p.id = t.patient_id
"""


def get_db_connection():
    """Open a connection using the private settings in the project .env file."""
    password = os.getenv("DB_PASSWORD")
    if not password:
        raise RuntimeError("DB_PASSWORD is missing from the project .env file")

    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=password,
        database=os.getenv("DB_NAME", "mediflow"),
    )


def _error(message, code):
    return jsonify(error=message), code


def _database_error():
    app.logger.exception("MediFlow database operation failed")
    return _error("Database operation failed. Check MySQL and the .env settings.", 503)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("user_id") is None:
            return _error("Please sign in first.", 401)
        return view(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if session.get("user_id") is None:
                return _error("Please sign in first.", 401)

            if session.get("role") not in allowed_roles:
                return _error("You do not have permission for this action.", 403)

            return view(*args, **kwargs)

        return wrapped

    return decorator


def _refresh_wait_estimates(cursor):
    """Update saved wait estimates based on the current queue order."""
    cursor.execute(
        """
        SELECT token_number, queue_status
        FROM tokens
        ORDER BY token_number
        """
    )

    people_ahead = 0
    for row in cursor.fetchall():
        status = row["queue_status"]
        wait_minutes = (
            people_ahead * CONSULTATION_MINUTES if status == "Waiting" else 0
        )
        cursor.execute(
            """
            UPDATE tokens
            SET estimated_wait_mins = %s
            WHERE token_number = %s
            """,
            (wait_minutes, row["token_number"]),
        )
        if status in ("Waiting", "In Consultation"):
            people_ahead += 1


def _appointment_views(cursor):
    """Return appointment rows in token order with current wait estimates."""
    cursor.execute(_APPOINTMENT_QUERY + " ORDER BY t.token_number")
    rows = cursor.fetchall()

    people_ahead = 0
    result = []

    for row in rows:
        status = row["status"]
        waiting = status == "Waiting"
        wait_minutes = people_ahead * CONSULTATION_MINUTES if waiting else None

        appointment_date = row["appointment_date"]
        appointment_time = row["appointment_time"]
        created_at = row["created_at"]

        result.append(
            {
                "token": row["token"],
                "patient": row["patient_name"],
                "patient_name": row["patient_name"],
                "doctor": row["doctor"],
                "date": appointment_date.isoformat() if appointment_date else None,
                "appointment_date": (
                    appointment_date.isoformat() if appointment_date else None
                ),
                "time": str(appointment_time)[:5] if appointment_time else None,
                "appointment_time": (
                    str(appointment_time)[:5] if appointment_time else None
                ),
                "status": status,
                "patients_ahead": people_ahead if waiting else None,
                "wait": wait_minutes,
                "estimated_wait_minutes": wait_minutes,
                "issued_at": created_at.isoformat() if created_at else None,
            }
        )

        if status in ("Waiting", "In Consultation"):
            people_ahead += 1

    return result


@app.post("/api/auth/register")
def register_patient():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send your name, email, and password as JSON.", 400)

    full_name = str(body.get("full_name") or "").strip()
    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")
    phone = str(body.get("phone") or "").strip() or None

    if not full_name or not email or not password:
        return _error("Name, email, and password are required.", 400)

    if len(password) < 8:
        return _error("Password must be at least 8 characters.", 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("SELECT id FROM users WHERE email = %s", (email,))
        if cursor.fetchone():
            return _error("An account with that email already exists.", 409)

        cursor.execute(
            "INSERT INTO patients (full_name, phone) VALUES (%s, %s)",
            (full_name, phone),
        )
        patient_id = cursor.lastrowid

        password_hash = generate_password_hash(password)
        cursor.execute(
            """
            INSERT INTO users
                (full_name, email, password_hash, role, patient_id)
            VALUES (%s, %s, %s, 'patient', %s)
            """,
            (full_name, email, password_hash, patient_id),
        )
        user_id = cursor.lastrowid
        connection.commit()

        session.clear()
        session["user_id"] = user_id
        session["full_name"] = full_name
        session["email"] = email
        session["role"] = "patient"
        session["patient_id"] = patient_id

        return jsonify(
            user={
                "id": user_id,
                "full_name": full_name,
                "email": email,
                "role": "patient",
            }
        ), 201

    except (mysql.connector.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/auth/login")
def login():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send your email and password as JSON.", 400)

    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")

    if not email or not password:
        return _error("Email and password are required.", 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT id, full_name, email, password_hash, role,
                   patient_id, doctor_name, is_active
            FROM users
            WHERE email = %s
            """,
            (email,),
        )
        user = cursor.fetchone()

        if (
            user is None
            or not user["is_active"]
            or not check_password_hash(user["password_hash"], password)
        ):
            return _error("Email or password is incorrect.", 401)

        session.clear()
        session["user_id"] = user["id"]
        session["full_name"] = user["full_name"]
        session["email"] = user["email"]
        session["role"] = user["role"]
        session["patient_id"] = user["patient_id"]
        session["doctor_name"] = user["doctor_name"]

        return jsonify(
            user={
                "id": user["id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "role": user["role"],
            }
        )

    except (mysql.connector.Error, RuntimeError, ValueError):
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/auth/logout")
def logout():
    session.clear()
    return jsonify(message="Signed out.")


@app.get("/api/auth/me")
def current_user():
    if session.get("user_id") is None:
        return _error("Please sign in first.", 401)

    return jsonify(
        user={
            "id": session["user_id"],
            "full_name": session.get("full_name"),
            "email": session.get("email"),
            "role": session.get("role"),
        }
    )

def _patient_appointment_views(cursor, patient_id):
    cursor.execute(
        """
        SELECT
            t.token_number AS token,
            p.full_name AS patient_name,
            a.doctor_name AS doctor,
            a.appointment_date,
            a.appointment_time,
            t.queue_status AS status,
            t.estimated_wait_mins AS wait
        FROM tokens AS t
        JOIN appointments AS a ON a.id = t.appointment_id
        JOIN patients AS p ON p.id = t.patient_id
        WHERE t.patient_id = %s
        ORDER BY t.token_number
        """,
        (patient_id,),
    )

    result = []
    for row in cursor.fetchall():
        appointment_date = row["appointment_date"]
        appointment_time = row["appointment_time"]

        result.append(
            {
                "token": row["token"],
                "patient": row["patient_name"],
                "doctor": row["doctor"],
                "date": appointment_date.isoformat() if appointment_date else None,
                "time": str(appointment_time)[:5] if appointment_time else None,
                "status": row["status"],
                "wait": row["wait"],
            }
        )

    return result


@app.get("/api/patient/appointments")
@role_required("patient")
def list_patient_appointments():
    patient_id = session.get("patient_id")
    if not patient_id:
        return _error("This patient account is not linked to a patient record.", 403)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        return jsonify(_patient_appointment_views(cursor, patient_id))
    except (mysql.connector.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/patient/appointments")
@role_required("patient")
def create_patient_appointment():
    patient_id = session.get("patient_id")
    if not patient_id:
        return _error("This patient account is not linked to a patient record.", 403)

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send the appointment details as JSON.", 400)

    doctor = str(body.get("doctor") or "").strip()
    appointment_date = str(body.get("date") or "").strip()
    appointment_time = str(body.get("time") or "").strip()

    if not doctor or not appointment_date or not appointment_time:
        return _error("Doctor, date, and time are required.", 400)

    try:
        datetime.strptime(appointment_date, "%Y-%m-%d")
        datetime.strptime(appointment_time, "%H:%M")
        appointment_time = f"{appointment_time}:00"
    except ValueError:
        return _error("Use date YYYY-MM-DD and time HH:MM.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            INSERT INTO appointments
                (patient_id, doctor_name, appointment_date, appointment_time, status)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (patient_id, doctor, appointment_date, appointment_time, "Waiting"),
        )
        appointment_id = cursor.lastrowid

        cursor.execute(
            "SELECT COALESCE(MAX(token_number), 0) + 1 AS next_token FROM tokens"
        )
        token = cursor.fetchone()["next_token"]

        cursor.execute(
            """
            INSERT INTO tokens
                (appointment_id, patient_id, token_number, queue_status)
            VALUES (%s, %s, %s, %s)
            """,
            (appointment_id, patient_id, token, "Waiting"),
        )

        _refresh_wait_estimates(cursor)
        connection.commit()

        appointments = _patient_appointment_views(cursor, patient_id)
        created = next(item for item in appointments if item["token"] == token)
        return jsonify(created), 201

    except (mysql.connector.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()
            
@app.get("/api/health")
def health():
    return jsonify(status="ok", message="MediFlow backend is running")


@app.get("/api/health/db")
def database_health():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        return jsonify(status="ok", database="connected")
    except (mysql.connector.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/appointments")
@role_required("receptionist")
def create_appointment():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send the appointment details as JSON.", 400)

    patient_name = str(
        body.get("patient_name") or body.get("patient") or ""
    ).strip()
    doctor = str(body.get("doctor") or body.get("doctor_name") or "").strip()
    appointment_date = str(
        body.get("appointment_date") or body.get("date") or ""
    ).strip()
    appointment_time = str(
        body.get("appointment_time") or body.get("time") or ""
    ).strip()

    if not patient_name:
        return _error("patient_name is required.", 400)
    if not doctor:
        return _error("doctor is required.", 400)
    if not appointment_date:
        return _error("date is required.", 400)

    try:
        datetime.strptime(appointment_date, "%Y-%m-%d")
        if appointment_time:
            datetime.strptime(appointment_time, "%H:%M")
            appointment_time = f"{appointment_time}:00"
    except ValueError:
        return _error("Use date YYYY-MM-DD and time HH:MM.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            "INSERT INTO patients (full_name, phone) VALUES (%s, %s)",
            (patient_name, body.get("phone")),
        )
        patient_id = cursor.lastrowid

        cursor.execute(
            """
            INSERT INTO appointments
                (patient_id, doctor_name, appointment_date, appointment_time, status)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                patient_id,
                doctor,
                appointment_date,
                appointment_time or None,
                "Waiting",
            ),
        )
        appointment_id = cursor.lastrowid

        cursor.execute(
            "SELECT COALESCE(MAX(token_number), 0) + 1 AS next_token FROM tokens"
        )
        token = cursor.fetchone()["next_token"]

        cursor.execute(
            """
            INSERT INTO tokens
                (appointment_id, patient_id, token_number, queue_status)
            VALUES (%s, %s, %s, %s)
            """,
            (appointment_id, patient_id, token, "Waiting"),
        )

        _refresh_wait_estimates(cursor)
        connection.commit()

        appointments = _appointment_views(cursor)
        created = next(item for item in appointments if item["token"] == token)
        return jsonify(created), 201

    except (mysql.connector.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.get("/api/appointments")
@role_required("doctor", "receptionist")
def list_appointments():
    raw_status = request.args.get("status")
    wanted_status = None

    if raw_status:
        wanted_status = _STATUS_LOOKUP.get(raw_status.strip().lower())
        if wanted_status is None:
            return _error(f"status must be one of: {', '.join(STATUSES)}.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        appointments = _appointment_views(cursor)

        if wanted_status:
            appointments = [
                appointment
                for appointment in appointments
                if appointment["status"] == wanted_status
            ]

        return jsonify(appointments)
    except (mysql.connector.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.get("/api/appointments/<int:token>")
@role_required("doctor", "receptionist")
def get_appointment(token):
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        appointments = _appointment_views(cursor)
        appointment = next(
            (item for item in appointments if item["token"] == token),
            None,
        )
        if appointment is None:
            return _error(f"No appointment with token {token}.", 404)
        return jsonify(appointment)
    except (mysql.connector.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.patch("/api/appointments/<int:token>/status")
@role_required("doctor", "receptionist")
def update_status(token):
    body = request.get_json(silent=True)
    raw_status = body.get("status") if isinstance(body, dict) else None
    status = _STATUS_LOOKUP.get(str(raw_status or "").strip().lower())

    if status is None:
        return _error(f"status must be one of: {', '.join(STATUSES)}.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            "SELECT appointment_id FROM tokens WHERE token_number = %s",
            (token,),
        )
        row = cursor.fetchone()
        if row is None:
            return _error(f"No appointment with token {token}.", 404)

        cursor.execute(
            "UPDATE appointments SET status = %s WHERE id = %s",
            (status, row["appointment_id"]),
        )
        cursor.execute(
            "UPDATE tokens SET queue_status = %s WHERE token_number = %s",
            (status, token),
        )

        _refresh_wait_estimates(cursor)
        connection.commit()

        appointments = _appointment_views(cursor)
        updated = next(item for item in appointments if item["token"] == token)
        return jsonify(updated)
    except (mysql.connector.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.get("/api/queue")
@role_required("doctor", "receptionist")
def queue():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        appointments = _appointment_views(cursor)

        return jsonify(
            consultation_minutes=CONSULTATION_MINUTES,
            in_consultation=[
                item for item in appointments if item["status"] == "In Consultation"
            ],
            waiting=[item for item in appointments if item["status"] == "Waiting"],
        )
    except (mysql.connector.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.errorhandler(404)
def not_found(_):
    return _error("Not found.", 404)


@app.errorhandler(405)
def method_not_allowed(_):
    return _error("Method not allowed.", 405)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)