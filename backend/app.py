"""MediFlow backend: PostgreSQL-backed appointments and queue."""

import os
from datetime import datetime, time as dtime, timedelta
from functools import wraps
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_file, session
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

RECORD_UPLOAD_DIR = BASE_DIR / "backend" / "uploads" / "records"
ALLOWED_RECORD_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
MAX_RECORD_FILE_SIZE = 5 * 1024 * 1024

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
    MAX_CONTENT_LENGTH=MAX_RECORD_FILE_SIZE,
)

CORS(
    app,
    resources={
        r"/api/*": {
            "origins": [
                r"http://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+):5173"
            ]
        }
    },
    supports_credentials=True,
)
app.json.sort_keys = False

CONSULTATION_MINUTES = 10
STATUSES = ("Waiting", "In Consultation", "Completed", "Cancelled")
_STATUS_LOOKUP = {status.lower(): status for status in STATUSES}

_APPOINTMENT_QUERY = """
    SELECT
        t.id AS id,
        t.token_number AS token,
        t.patient_id,
        p.full_name AS patient_name,
        a.doctor_name AS doctor,
        a.appointment_date,
        a.appointment_time,
        t.queue_status AS status,
        t.estimated_wait_mins,
        a.created_at,
        s.name AS service_name,
        COALESCE(s.duration_minutes, 10) AS duration_minutes
    FROM tokens AS t
    JOIN appointments AS a ON a.id = t.appointment_id
    JOIN patients AS p ON p.id = t.patient_id
    LEFT JOIN services AS s ON s.id = a.service_id
"""


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------
def get_db_connection():
    """Open a PostgreSQL connection using the Neon connection string."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is missing")
    return psycopg.connect(database_url, row_factory=dict_row)


def _error(message, code):
    return jsonify(error=message), code


def _database_error():
    app.logger.exception("MediFlow database operation failed")
    return _error("Database operation failed. Check the database connection settings.", 503)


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


# ---------------------------------------------------------------------------
# Time, slots and services
# ---------------------------------------------------------------------------
def _to_time(value):
    if isinstance(value, timedelta):
        return (datetime.min + value).time()
    if isinstance(value, dtime):
        return value
    return datetime.strptime(str(value)[:5], "%H:%M").time()


DEFAULT_HOURS = {
    "start": dtime(9, 0),
    "end": dtime(17, 0),
    "slot": 15,
    "days": [0, 1, 2, 3, 4, 5],
}


def _doctor_hours(cursor, doctor_name):
    cursor.execute(
        """
        SELECT start_time, end_time, slot_minutes, working_days
        FROM doctor_hours
        WHERE doctor_name = %s
        """,
        (doctor_name,),
    )
    row = cursor.fetchone()
    if row is None:
        return {**DEFAULT_HOURS, "days": list(DEFAULT_HOURS["days"])}

    days = [int(day) for day in str(row["working_days"]).split(",") if day.strip()]
    return {
        "start": _to_time(row["start_time"]),
        "end": _to_time(row["end_time"]),
        "slot": int(row["slot_minutes"]),
        "days": days,
    }


def _hours_view(doctor_name, hours):
    return {
        "doctor_name": doctor_name,
        "start": hours["start"].strftime("%H:%M"),
        "end": hours["end"].strftime("%H:%M"),
        "slot_minutes": hours["slot"],
        "days": hours["days"],
    }


def _slots_for(hours, day):
    if day.weekday() not in hours["days"]:
        return []

    slots = []
    current = datetime.combine(day, hours["start"])
    end = datetime.combine(day, hours["end"])
    step = timedelta(minutes=hours["slot"])

    while current + step <= end:
        slots.append(current)
        current += step

    return slots


def _check_slot(cursor, doctor, date_text, time_text, patient_id=None):
    """Return a message if the slot cannot be booked, otherwise None."""
    try:
        day = datetime.strptime(date_text, "%Y-%m-%d").date()
        datetime.strptime(time_text, "%H:%M")
    except ValueError:
        return "Use date YYYY-MM-DD and time HH:MM."

    hours = _doctor_hours(cursor, doctor)
    slots = {slot.strftime("%H:%M"): slot for slot in _slots_for(hours, day)}
    slot = slots.get(time_text)

    if slot is None:
        return f"{doctor} is not available at that time. Choose one of the listed slots."

    if slot <= datetime.now():
        return "Choose a time in the future."

    cursor.execute(
        """
        SELECT id FROM appointments
        WHERE doctor_name = %s AND appointment_date = %s AND appointment_time = %s
          AND COALESCE(status, '') <> 'Cancelled'
        LIMIT 1
        """,
        (doctor, date_text, f"{time_text}:00"),
    )
    if cursor.fetchone():
        return "That slot is already booked. Choose another time."

    if patient_id:
        cursor.execute(
            """
            SELECT id FROM appointments
            WHERE patient_id = %s AND appointment_date = %s AND appointment_time = %s
              AND COALESCE(status, '') <> 'Cancelled'
            LIMIT 1
            """,
            (patient_id, date_text, f"{time_text}:00"),
        )
        if cursor.fetchone():
            return "This patient already has an appointment at that time."

    return None


def _resolve_service(cursor, raw_service_id):
    """Return a valid active service id, or None to use the default length."""
    try:
        service_id = int(raw_service_id)
    except (TypeError, ValueError):
        return None

    cursor.execute(
        "SELECT id FROM services WHERE id = %s AND is_active = TRUE",
        (service_id,),
    )
    row = cursor.fetchone()
    return row["id"] if row else None


def _service_view(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "duration_minutes": row["duration_minutes"],
        "is_active": bool(row["is_active"]),
    }


# ---------------------------------------------------------------------------
# Appointment views and wait estimates
# ---------------------------------------------------------------------------
def _appointment_views(cursor):
    """Appointments in queue order. Each doctor has a separate queue per date."""
    cursor.execute(
        _APPOINTMENT_QUERY
        + " ORDER BY a.appointment_date, a.doctor_name, t.token_number, t.id"
    )
    rows = cursor.fetchall()

    queue_key = None
    people_ahead = 0
    minutes_ahead = 0
    result = []

    for row in rows:
        key = (row["appointment_date"], row["doctor"])
        if key != queue_key:
            queue_key = key
            people_ahead = 0
            minutes_ahead = 0

        status = row["status"]
        waiting = status == "Waiting"
        appointment_date = row["appointment_date"]
        appointment_time = row["appointment_time"]
        created_at = row["created_at"]

        result.append(
            {
                "id": row["id"],
                "token": row["token"],
                "patient_id": row["patient_id"],
                "patient": row["patient_name"],
                "patient_name": row["patient_name"],
                "doctor": row["doctor"],
                "service": row["service_name"],
                "duration_minutes": row["duration_minutes"],
                "date": appointment_date.isoformat() if appointment_date else None,
                "appointment_date": (
                    appointment_date.isoformat() if appointment_date else None
                ),
                "time": (
                    _to_time(appointment_time).strftime("%H:%M")
                    if appointment_time
                    else None
                ),
                "status": status,
                "patients_ahead": people_ahead if waiting else None,
                "wait": minutes_ahead if waiting else None,
                "estimated_wait_minutes": minutes_ahead if waiting else None,
                "issued_at": created_at.isoformat() if created_at else None,
            }
        )

        if status in ("Waiting", "In Consultation"):
            people_ahead += 1
            minutes_ahead += row["duration_minutes"]

    return result


def _refresh_wait_estimates(cursor):
    """Save the current wait estimate on every token."""
    for item in _appointment_views(cursor):
        cursor.execute(
            "UPDATE tokens SET estimated_wait_mins = %s WHERE id = %s",
            (item["wait"] or 0, item["id"]),
        )


def _patient_appointment_views(cursor, patient_id):
    return [
        {
            "id": item["id"],
            "token": item["token"],
            "patient": item["patient_name"],
            "doctor": item["doctor"],
            "service": item["service"],
            "date": item["date"],
            "time": item["time"],
            "status": item["status"],
            "wait": item["wait"],
            "patients_ahead": item["patients_ahead"],
        }
        for item in _appointment_views(cursor)
        if item["patient_id"] == patient_id
    ]


def _visible_to_current_user(appointments):
    """Doctors only see appointments booked under their own name."""
    if session.get("role") == "doctor":
        doctor_name = session.get("doctor_name")
        return [a for a in appointments if a["doctor"] == doctor_name]
    return appointments


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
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
        cursor = connection.cursor()

        cursor.execute("SELECT id FROM users WHERE email = %s", (email,))
        if cursor.fetchone():
            return _error("An account with that email already exists.", 409)

        cursor.execute(
            'INSERT INTO patients (full_name, phone) VALUES (%s, %s) RETURNING id',
            (full_name, phone),
        )
        patient_id = cursor.fetchone()["id"]

        password_hash = generate_password_hash(password)
        cursor.execute(
            "\n            INSERT INTO users\n                (full_name, email, password_hash, role, patient_id)\n            VALUES (%s, %s, %s, 'patient', %s) RETURNING id",
            (full_name, email, password_hash, patient_id),
        )
        user_id = cursor.fetchone()["id"]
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

    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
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
        cursor = connection.cursor()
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

    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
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


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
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
    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


# ---------------------------------------------------------------------------
# Patients
# ---------------------------------------------------------------------------
@app.get("/api/patients")
@role_required("doctor", "receptionist")
def list_patients():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT id, full_name FROM patients ORDER BY full_name")
        return jsonify(cursor.fetchall())

    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


# ---------------------------------------------------------------------------
# Follow-ups
# ---------------------------------------------------------------------------
_FOLLOW_UP_SELECT = """
    SELECT
        f.id,
        f.patient_id,
        p.full_name AS patient_name,
        f.follow_up_date,
        f.notes,
        f.reminder_sent,
        f.status
    FROM follow_ups AS f
    JOIN patients AS p ON p.id = f.patient_id
"""


def _follow_up_view(row):
    follow_up_date = row["follow_up_date"]

    return {
        "id": row["id"],
        "patient_id": row["patient_id"],
        "patient_name": row["patient_name"],
        "follow_up_date": follow_up_date.isoformat() if follow_up_date else None,
        "notes": row["notes"],
        "reminder_sent": bool(row["reminder_sent"]),
        "status": row["status"],
        "reminder_status": row["status"],
    }


@app.get("/api/follow-ups")
@role_required("doctor", "receptionist")
def list_follow_ups():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(_FOLLOW_UP_SELECT + " ORDER BY f.follow_up_date, f.id DESC")
        return jsonify([_follow_up_view(row) for row in cursor.fetchall()])

    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.post("/api/follow-ups")
@role_required("doctor", "receptionist")
def create_follow_up():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send patient_id, follow_up_date, and notes as JSON.", 400)

    try:
        patient_id = int(body.get("patient_id"))
    except (TypeError, ValueError):
        return _error("Choose a patient.", 400)

    follow_up_date = str(body.get("follow_up_date") or "").strip()
    notes = str(body.get("notes") or "").strip() or None

    try:
        datetime.strptime(follow_up_date, "%Y-%m-%d")
    except ValueError:
        return _error("Use date format YYYY-MM-DD.", 400)

    if notes and len(notes) > 255:
        return _error("The note must be 255 characters or fewer.", 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("SELECT id FROM patients WHERE id = %s", (patient_id,))
        if cursor.fetchone() is None:
            return _error("Patient not found.", 404)

        cursor.execute(
            '\n            INSERT INTO follow_ups (patient_id, follow_up_date, notes)\n            VALUES (%s, %s, %s) RETURNING id',
            (patient_id, follow_up_date, notes),
        )
        follow_up_id = cursor.fetchone()["id"]
        connection.commit()

        cursor.execute(_FOLLOW_UP_SELECT + " WHERE f.id = %s", (follow_up_id,))
        return jsonify(_follow_up_view(cursor.fetchone())), 201

    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.get("/api/patient/follow-ups")
@role_required("patient")
def list_patient_follow_ups():
    patient_id = session.get("patient_id")
    if not patient_id:
        return _error("This patient account is not linked to a patient record.", 403)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            _FOLLOW_UP_SELECT
            + " WHERE f.patient_id = %s ORDER BY f.follow_up_date, f.id DESC",
            (patient_id,),
        )
        return jsonify([_follow_up_view(row) for row in cursor.fetchall()])

    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.patch("/api/follow-ups/<int:follow_up_id>/status")
@role_required("doctor", "receptionist")
def update_follow_up_status(follow_up_id):
    body = request.get_json(silent=True)
    status = str(body.get("status") or "").strip() if isinstance(body, dict) else ""

    if status not in ("Pending", "Completed"):
        return _error("status must be Pending or Completed.", 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("SELECT id FROM follow_ups WHERE id = %s", (follow_up_id,))
        if cursor.fetchone() is None:
            return _error("Follow-up not found.", 404)

        cursor.execute(
            "UPDATE follow_ups SET status = %s WHERE id = %s",
            (status, follow_up_id),
        )
        connection.commit()

        cursor.execute(_FOLLOW_UP_SELECT + " WHERE f.id = %s", (follow_up_id,))
        return jsonify(_follow_up_view(cursor.fetchone()))

    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


# ---------------------------------------------------------------------------
# Medical records
# ---------------------------------------------------------------------------
@app.get("/api/records")
@role_required("patient", "doctor")
def list_records():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        query = """
            SELECT
                d.id,
                d.patient_id,
                p.full_name AS patient_name,
                d.title,
                d.document_type,
                d.document_date,
                d.file_name,
                d.uploaded_at
            FROM medical_documents AS d
            JOIN patients AS p ON p.id = d.patient_id
        """
        parameters = ()

        if session.get("role") == "patient":
            patient_id = session.get("patient_id")
            if not patient_id:
                return _error(
                    "This patient account is not linked to a patient record.", 403
                )

            query += " WHERE d.patient_id = %s"
            parameters = (patient_id,)

        query += " ORDER BY d.uploaded_at DESC"
        cursor.execute(query, parameters)

        records = []
        for row in cursor.fetchall():
            records.append(
                {
                    "id": row["id"],
                    "patient_id": row["patient_id"],
                    "patient_name": row["patient_name"],
                    "title": row["title"],
                    "type": row["document_type"],
                    "date": (
                        row["document_date"].isoformat()
                        if row["document_date"]
                        else None
                    ),
                    "file_name": row["file_name"],
                    "download_url": f"/api/records/{row['id']}/file",
                    "uploaded_at": (
                        row["uploaded_at"].isoformat()
                        if row["uploaded_at"]
                        else None
                    ),
                }
            )

        return jsonify(records)

    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.post("/api/records")
@role_required("patient", "doctor")
def upload_record():
    title = request.form.get("title", "").strip()
    document_type = request.form.get("document_type", "").strip()
    document_date_text = request.form.get("document_date", "").strip()
    uploaded_file = request.files.get("file")

    allowed_types = {
        "Prescription",
        "Test Result",
        "Lab Report",
        "Consultation Note",
    }

    if not title or not document_date_text or not uploaded_file:
        return _error("Title, document date, and file are required.", 400)

    if document_type not in allowed_types:
        return _error("Choose a valid document type.", 400)

    try:
        document_date = datetime.strptime(document_date_text, "%Y-%m-%d").date()
    except ValueError:
        return _error("Use date format YYYY-MM-DD.", 400)

    patient_id = session.get("patient_id")
    if session.get("role") != "patient":
        try:
            patient_id = int(request.form.get("patient_id", ""))
        except ValueError:
            return _error("Choose a patient.", 400)

    if not patient_id:
        return _error("This account is not linked to a patient.", 400)

    original_name = secure_filename(uploaded_file.filename or "")
    if not original_name:
        return _error("Choose a valid file.", 400)

    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_RECORD_EXTENSIONS:
        return _error("Only PDF, PNG, JPG, and JPEG files are allowed.", 400)

    stored_name = f"{uuid4().hex}{extension}"
    stored_path = RECORD_UPLOAD_DIR / stored_name
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("SELECT id FROM patients WHERE id = %s", (patient_id,))
        if cursor.fetchone() is None:
            return _error("That patient could not be found.", 404)

        RECORD_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        uploaded_file.save(stored_path)

        cursor.execute(
            '\n            INSERT INTO medical_documents\n                (patient_id, title, document_type, document_date, file_name, file_path)\n            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id',
            (
                patient_id,
                title,
                document_type,
                document_date,
                original_name,
                stored_name,
            ),
        )
        record_id = cursor.fetchone()["id"]
        connection.commit()

        return jsonify(
            {
                "id": record_id,
                "patient_id": patient_id,
                "title": title,
                "type": document_type,
                "date": document_date.isoformat(),
                "file_name": original_name,
                "download_url": f"/api/records/{record_id}/file",
            }
        ), 201

    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        if stored_path.exists():
            stored_path.unlink()
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.get("/api/records/<int:record_id>/file")
@role_required("patient", "doctor")
def download_record(record_id):
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT patient_id, file_name, file_path
            FROM medical_documents
            WHERE id = %s
            """,
            (record_id,),
        )
        record = cursor.fetchone()

        if record is None:
            return _error("Record not found.", 404)

        if (
            session.get("role") == "patient"
            and record["patient_id"] != session.get("patient_id")
        ):
            return _error("Record not found.", 404)

        stored_name = record["file_path"]
        if Path(stored_name).name != stored_name:
            return _error("Record file not found.", 404)

        file_path = RECORD_UPLOAD_DIR / stored_name
        if not file_path.is_file():
            return _error("Record file not found.", 404)

        return send_file(
            file_path,
            as_attachment=True,
            download_name=record["file_name"],
        )

    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.errorhandler(413)
def file_too_large(_):
    return _error("File is too large. The limit is 5 MB.", 413)


# ---------------------------------------------------------------------------
# Appointments (staff)
# ---------------------------------------------------------------------------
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
        cursor = connection.cursor()
        appointments = _visible_to_current_user(_appointment_views(cursor))

        if wanted_status:
            appointments = [
                appointment
                for appointment in appointments
                if appointment["status"] == wanted_status
            ]

        return jsonify(appointments)
    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.post("/api/appointments/call-next")
@role_required("doctor", "receptionist")
def call_next():
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}

    if session.get("role") == "doctor":
        doctor = session.get("doctor_name")
    else:
        doctor = str(body.get("doctor") or "").strip()

    date_text = str(body.get("date") or "").strip() or datetime.now().strftime(
        "%Y-%m-%d"
    )

    try:
        datetime.strptime(date_text, "%Y-%m-%d")
    except ValueError:
        return _error("Use date YYYY-MM-DD.", 400)

    if not doctor:
        return _error("Choose a doctor.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        queue_today = [
            item
            for item in _appointment_views(cursor)
            if item["doctor"] == doctor and item["date"] == date_text
        ]

        if any(item["status"] == "In Consultation" for item in queue_today):
            return _error("Complete the current consultation first.", 400)

        waiting = [item for item in queue_today if item["status"] == "Waiting"]
        if not waiting:
            return _error("No patients are waiting.", 400)

        chosen = waiting[0]

        cursor.execute(
            "SELECT appointment_id FROM tokens WHERE id = %s", (chosen["id"],)
        )
        row = cursor.fetchone()

        cursor.execute(
            "UPDATE appointments SET status = 'In Consultation' WHERE id = %s",
            (row["appointment_id"],),
        )
        cursor.execute(
            "UPDATE tokens SET queue_status = 'In Consultation' WHERE id = %s",
            (chosen["id"],),
        )

        _refresh_wait_estimates(cursor)
        connection.commit()

        appointments = _appointment_views(cursor)
        called = next(item for item in appointments if item["id"] == chosen["id"])
        return jsonify(called)
    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.patch("/api/patient/appointments/<int:token_id>/cancel")
@role_required("patient")
def cancel_patient_appointment(token_id):
    patient_id = session.get("patient_id")
    if not patient_id:
        return _error("This patient account is not linked to a patient record.", 403)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            SELECT appointment_id, queue_status
            FROM tokens
            WHERE id = %s AND patient_id = %s
            """,
            (token_id, patient_id),
        )
        row = cursor.fetchone()
        if row is None:
            return _error("Appointment not found.", 404)

        if row["queue_status"] != "Waiting":
            return _error("Only waiting appointments can be cancelled.", 400)

        cursor.execute(
            "UPDATE appointments SET status = 'Cancelled' WHERE id = %s",
            (row["appointment_id"],),
        )
        cursor.execute(
            "UPDATE tokens SET queue_status = 'Cancelled' WHERE id = %s",
            (token_id,),
        )

        _refresh_wait_estimates(cursor)
        connection.commit()

        appointments = _patient_appointment_views(cursor, patient_id)
        cancelled = next(item for item in appointments if item["id"] == token_id)
        return jsonify(cancelled)
    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()
            
@app.get("/api/appointments/<int:token_id>")
@role_required("doctor", "receptionist")
def get_appointment(token_id):
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        appointments = _visible_to_current_user(_appointment_views(cursor))
        appointment = next(
            (item for item in appointments if item["id"] == token_id), None
        )
        if appointment is None:
            return _error("Appointment not found.", 404)
        return jsonify(appointment)
    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.post("/api/appointments")
@role_required("receptionist")
def create_appointment():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send the appointment details as JSON.", 400)

    patient_name = str(body.get("patient_name") or body.get("patient") or "").strip()
    doctor = str(body.get("doctor") or "").strip()
    appointment_date = str(body.get("date") or "").strip()
    appointment_time = str(body.get("time") or "").strip()

    patient_id = None
    raw_patient_id = body.get("patient_id")
    if raw_patient_id not in (None, ""):
        try:
            patient_id = int(raw_patient_id)
        except (TypeError, ValueError):
            return _error("Choose a valid patient.", 400)
    elif not patient_name:
        return _error("Choose a patient or enter a new patient name.", 400)

    if not doctor:
        return _error("Choose a doctor.", 400)
    if not appointment_date or not appointment_time:
        return _error("Choose a date and a time slot.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        if patient_id is not None:
            cursor.execute("SELECT id FROM patients WHERE id = %s", (patient_id,))
            if cursor.fetchone() is None:
                return _error("Patient not found.", 404)

        problem = _check_slot(
            cursor, doctor, appointment_date, appointment_time, patient_id
        )
        if problem:
            return _error(problem, 400)

        service_id = _resolve_service(cursor, body.get("service_id"))

        if patient_id is None:
            cursor.execute(
                'INSERT INTO patients (full_name, phone) VALUES (%s, %s) RETURNING id',
                (patient_name, body.get("phone")),
            )
            patient_id = cursor.fetchone()["id"]

        cursor.execute(
            '\n            INSERT INTO appointments\n                (patient_id, doctor_name, appointment_date, appointment_time,\n                 status, service_id)\n            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id',
            (
                patient_id,
                doctor,
                appointment_date,
                f"{appointment_time}:00",
                "Waiting",
                service_id,
            ),
        )
        appointment_id = cursor.fetchone()["id"]

        cursor.execute(
            """
            SELECT COALESCE(MAX(t.token_number), 0) + 1 AS next_token
            FROM tokens AS t
            JOIN appointments AS a ON a.id = t.appointment_id
            WHERE a.appointment_date = %s
            """,
            (appointment_date,),
        )
        token = cursor.fetchone()["next_token"]

        cursor.execute(
            '\n            INSERT INTO tokens\n                (appointment_id, patient_id, token_number, queue_status)\n            VALUES (%s, %s, %s, %s) RETURNING id',
            (appointment_id, patient_id, token, "Waiting"),
        )
        token_id = cursor.fetchone()["id"]

        _refresh_wait_estimates(cursor)
        connection.commit()

        appointments = _appointment_views(cursor)
        created = next(item for item in appointments if item["id"] == token_id)
        return jsonify(created), 201

    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.patch("/api/appointments/<int:token_id>/status")
@role_required("doctor", "receptionist")
def update_status(token_id):
    body = request.get_json(silent=True)
    raw_status = body.get("status") if isinstance(body, dict) else None
    status = _STATUS_LOOKUP.get(str(raw_status or "").strip().lower())

    if status is None:
        return _error(f"status must be one of: {', '.join(STATUSES)}.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            "SELECT appointment_id FROM tokens WHERE id = %s", (token_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return _error("Appointment not found.", 404)

        if session.get("role") == "doctor":
            visible = _visible_to_current_user(_appointment_views(cursor))
            if not any(item["id"] == token_id for item in visible):
                return _error("Appointment not found.", 404)

        cursor.execute(
            "UPDATE appointments SET status = %s WHERE id = %s",
            (status, row["appointment_id"]),
        )
        cursor.execute(
            "UPDATE tokens SET queue_status = %s WHERE id = %s",
            (status, token_id),
        )

        _refresh_wait_estimates(cursor)
        connection.commit()

        appointments = _appointment_views(cursor)
        updated = next(item for item in appointments if item["id"] == token_id)
        return jsonify(updated)
    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.get("/api/queue")
@role_required("doctor", "receptionist")
def queue():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        appointments = _visible_to_current_user(_appointment_views(cursor))

        return jsonify(
            consultation_minutes=CONSULTATION_MINUTES,
            in_consultation=[
                item for item in appointments if item["status"] == "In Consultation"
            ],
            waiting=[item for item in appointments if item["status"] == "Waiting"],
        )
    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


# ---------------------------------------------------------------------------
# Appointments (patient)
# ---------------------------------------------------------------------------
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
        cursor = connection.cursor()
        return jsonify(_patient_appointment_views(cursor, patient_id))
    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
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
        return _error("Choose a doctor, a date and a time slot.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        problem = _check_slot(
            cursor, doctor, appointment_date, appointment_time, patient_id
        )
        if problem:
            return _error(problem, 400)

        service_id = _resolve_service(cursor, body.get("service_id"))

        cursor.execute(
            '\n            INSERT INTO appointments\n                (patient_id, doctor_name, appointment_date, appointment_time,\n                 status, service_id)\n            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id',
            (
                patient_id,
                doctor,
                appointment_date,
                f"{appointment_time}:00",
                "Waiting",
                service_id,
            ),
        )
        appointment_id = cursor.fetchone()["id"]

        cursor.execute(
            """
            SELECT COALESCE(MAX(t.token_number), 0) + 1 AS next_token
            FROM tokens AS t
            JOIN appointments AS a ON a.id = t.appointment_id
            WHERE a.appointment_date = %s
            """,
            (appointment_date,),
        )
        token = cursor.fetchone()["next_token"]

        cursor.execute(
            '\n            INSERT INTO tokens\n                (appointment_id, patient_id, token_number, queue_status)\n            VALUES (%s, %s, %s, %s) RETURNING id',
            (appointment_id, patient_id, token, "Waiting"),
        )
        token_id = cursor.fetchone()["id"]

        _refresh_wait_estimates(cursor)
        connection.commit()

        appointments = _patient_appointment_views(cursor, patient_id)
        created = next(item for item in appointments if item["id"] == token_id)
        return jsonify(created), 201

    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


# ---------------------------------------------------------------------------
# Free time slots and services
# ---------------------------------------------------------------------------
@app.get("/api/slots")
@login_required
def available_slots():
    doctor = request.args.get("doctor", "").strip()
    date_text = request.args.get("date", "").strip()

    if not doctor or not date_text:
        return _error("doctor and date are required.", 400)

    try:
        day = datetime.strptime(date_text, "%Y-%m-%d").date()
    except ValueError:
        return _error("Use date YYYY-MM-DD.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        hours = _doctor_hours(cursor, doctor)
        cursor.execute(
            """
            SELECT appointment_time FROM appointments
            WHERE doctor_name = %s AND appointment_date = %s
              AND appointment_time IS NOT NULL
              AND COALESCE(status, '') <> 'Cancelled'
            """,
            (doctor, date_text),
        )
        booked = {
            _to_time(row["appointment_time"]).strftime("%H:%M")
            for row in cursor.fetchall()
        }

        now = datetime.now()
        free = [
            slot.strftime("%H:%M")
            for slot in _slots_for(hours, day)
            if slot > now and slot.strftime("%H:%M") not in booked
        ]
        return jsonify(free)
    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.get("/api/services")
@login_required
def list_services():
    include_inactive = request.args.get("all") == "1" and session.get("role") in (
        "admin",
        "doctor",
        "receptionist",
    )

    query = "SELECT id, name, duration_minutes, is_active FROM services"
    if not include_inactive:
        query += " WHERE is_active = TRUE"
    query += " ORDER BY name"

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(query)
        return jsonify([_service_view(row) for row in cursor.fetchall()])
    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.post("/api/services")
@role_required("admin", "doctor", "receptionist")
def create_service():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send the service details as JSON.", 400)

    name = str(body.get("name") or "").strip()
    try:
        minutes = int(body.get("duration_minutes"))
    except (TypeError, ValueError):
        minutes = 0

    if not name or len(name) > 100:
        return _error("Enter a service name (up to 100 characters).", 400)
    if minutes < 1 or minutes > 480:
        return _error("Duration must be between 1 and 480 minutes.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            'INSERT INTO services (name, duration_minutes) VALUES (%s, %s) RETURNING id',
            (name, minutes),
        )
        service_id = cursor.fetchone()["id"]
        connection.commit()

        cursor.execute(
            "SELECT id, name, duration_minutes, is_active FROM services WHERE id = %s",
            (service_id,),
        )
        return jsonify(_service_view(cursor.fetchone())), 201
    except psycopg.IntegrityError:
        if connection:
            connection.rollback()
        return _error("A service with that name already exists.", 409)
    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.patch("/api/services/<int:service_id>")
@role_required("admin", "doctor", "receptionist")
def update_service(service_id):
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send the changes as JSON.", 400)

    fields = []
    values = []

    if "duration_minutes" in body:
        try:
            minutes = int(body.get("duration_minutes"))
        except (TypeError, ValueError):
            minutes = 0
        if minutes < 1 or minutes > 480:
            return _error("Duration must be between 1 and 480 minutes.", 400)
        fields.append("duration_minutes = %s")
        values.append(minutes)

    if "is_active" in body:
        if not isinstance(body["is_active"], bool):
            return _error("is_active must be true or false.", 400)
        fields.append("is_active = %s")
        values.append(body["is_active"])

    if not fields:
        return _error("Nothing to update.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("SELECT id FROM services WHERE id = %s", (service_id,))
        if cursor.fetchone() is None:
            return _error("Service not found.", 404)

        cursor.execute(
            f"UPDATE services SET {', '.join(fields)} WHERE id = %s",
            (*values, service_id),
        )
        connection.commit()

        cursor.execute(
            "SELECT id, name, duration_minutes, is_active FROM services WHERE id = %s",
            (service_id,),
        )
        return jsonify(_service_view(cursor.fetchone()))
    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


# ---------------------------------------------------------------------------
# Staff accounts and doctor hours (admin)
# ---------------------------------------------------------------------------
STAFF_COLUMNS = "id, full_name, email, role, doctor_name, is_active, created_at"


def _staff_view(row):
    created_at = row["created_at"]
    return {
        "id": row["id"],
        "full_name": row["full_name"],
        "email": row["email"],
        "role": row["role"],
        "doctor_name": row["doctor_name"],
        "is_active": bool(row["is_active"]),
        "created_at": created_at.isoformat() if created_at else None,
    }


@app.get("/api/doctors")
@login_required
def list_doctors():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT doctor_name
            FROM users
            WHERE role = 'doctor'
              AND is_active = TRUE
              AND doctor_name IS NOT NULL
            ORDER BY doctor_name
            """
        )
        return jsonify([row["doctor_name"] for row in cursor.fetchall()])

    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.get("/api/admin/staff")
@role_required("admin")
def list_staff():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            f"""
            SELECT {STAFF_COLUMNS}
            FROM users
            WHERE role IN ('doctor', 'receptionist', 'admin')
            ORDER BY CASE role WHEN 'admin' THEN 1 WHEN 'doctor' THEN 2 WHEN 'receptionist' THEN 3 ELSE 4 END, full_name
            """
        )
        return jsonify([_staff_view(row) for row in cursor.fetchall()])

    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.post("/api/admin/staff")
@role_required("admin")
def create_staff_account():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send the staff details as JSON.", 400)

    full_name = str(body.get("full_name") or "").strip()
    email = str(body.get("email") or "").strip().lower()
    role = str(body.get("role") or "").strip().lower()
    password = str(body.get("password") or "")
    doctor_name = str(body.get("doctor_name") or "").strip() or full_name

    if not full_name or not email or "@" not in email:
        return _error("Enter a name and a valid email.", 400)

    if role not in ("doctor", "receptionist"):
        return _error("Role must be doctor or receptionist.", 400)

    if len(password) < 8:
        return _error("Password must be at least 8 characters.", 400)

    if role != "doctor":
        doctor_name = None

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("SELECT id FROM users WHERE email = %s", (email,))
        if cursor.fetchone():
            return _error("An account with that email already exists.", 409)

        if doctor_name:
            cursor.execute(
                "SELECT id FROM users WHERE role = 'doctor' AND doctor_name = %s",
                (doctor_name,),
            )
            if cursor.fetchone():
                return _error(
                    "A doctor with that appointment name already exists.", 409
                )

        cursor.execute(
            '\n            INSERT INTO users\n                (full_name, email, password_hash, role, doctor_name)\n            VALUES (%s, %s, %s, %s, %s) RETURNING id',
            (full_name, email, generate_password_hash(password), role, doctor_name),
        )
        new_id = cursor.fetchone()["id"]
        connection.commit()

        cursor.execute(
            f"SELECT {STAFF_COLUMNS} FROM users WHERE id = %s", (new_id,)
        )
        return jsonify(_staff_view(cursor.fetchone())), 201

    except psycopg.IntegrityError:
        if connection:
            connection.rollback()
        return _error("An account with that email already exists.", 409)

    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.patch("/api/admin/staff/<int:user_id>/active")
@role_required("admin")
def set_staff_active(user_id):
    body = request.get_json(silent=True)
    is_active = body.get("is_active") if isinstance(body, dict) else None

    if not isinstance(is_active, bool):
        return _error("is_active must be true or false.", 400)

    if user_id == session.get("user_id") and not is_active:
        return _error("You cannot deactivate your own account.", 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            SELECT id FROM users
            WHERE id = %s AND role IN ('doctor', 'receptionist', 'admin')
            """,
            (user_id,),
        )
        if cursor.fetchone() is None:
            return _error("Staff account not found.", 404)

        cursor.execute(
            "UPDATE users SET is_active = %s WHERE id = %s",
            (is_active, user_id),
        )
        connection.commit()

        cursor.execute(
            f"SELECT {STAFF_COLUMNS} FROM users WHERE id = %s", (user_id,)
        )
        return jsonify(_staff_view(cursor.fetchone()))

    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.patch("/api/admin/staff/<int:user_id>/password")
@role_required("admin")
def reset_staff_password(user_id):
    body = request.get_json(silent=True)
    password = str(body.get("password") or "") if isinstance(body, dict) else ""

    if len(password) < 8:
        return _error("Password must be at least 8 characters.", 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            SELECT id FROM users
            WHERE id = %s AND role IN ('doctor', 'receptionist', 'admin')
            """,
            (user_id,),
        )
        if cursor.fetchone() is None:
            return _error("Staff account not found.", 404)

        cursor.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (generate_password_hash(password), user_id),
        )
        connection.commit()
        return jsonify(message="Password updated.")

    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()

    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.get("/api/admin/doctor-hours")
@role_required("admin")
def list_doctor_hours():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT doctor_name FROM users
            WHERE role = 'doctor' AND is_active = TRUE AND doctor_name IS NOT NULL
            ORDER BY doctor_name
            """
        )
        names = [row["doctor_name"] for row in cursor.fetchall()]
        return jsonify(
            [_hours_view(name, _doctor_hours(cursor, name)) for name in names]
        )
    except (psycopg.Error, RuntimeError, ValueError):
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


@app.put("/api/admin/doctor-hours")
@role_required("admin")
def save_doctor_hours():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("Send the working hours as JSON.", 400)

    doctor_name = str(body.get("doctor_name") or "").strip()

    try:
        start = datetime.strptime(str(body.get("start")), "%H:%M").time()
        end = datetime.strptime(str(body.get("end")), "%H:%M").time()
        slot = int(body.get("slot_minutes"))
        days = sorted({int(day) for day in (body.get("days") or [])})
    except (TypeError, ValueError):
        return _error("Enter a valid start, end, slot length and days.", 400)

    if start >= end:
        return _error("The end time must be after the start time.", 400)
    if slot < 5 or slot > 120:
        return _error("Slot length must be between 5 and 120 minutes.", 400)
    if not days or any(day < 0 or day > 6 for day in days):
        return _error("Choose at least one working day.", 400)

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            "SELECT id FROM users WHERE role = 'doctor' AND doctor_name = %s",
            (doctor_name,),
        )
        if cursor.fetchone() is None:
            return _error("Doctor not found.", 404)

        cursor.execute(
            '\n            INSERT INTO doctor_hours\n                (doctor_name, start_time, end_time, slot_minutes, working_days)\n            VALUES (%s, %s, %s, %s, %s)\n            ON CONFLICT (doctor_name) DO UPDATE SET\n                start_time = EXCLUDED.start_time,\n                end_time = EXCLUDED.end_time,\n                slot_minutes = EXCLUDED.slot_minutes,\n                working_days = EXCLUDED.working_days',
            (
                doctor_name,
                start.strftime("%H:%M:%S"),
                end.strftime("%H:%M:%S"),
                slot,
                ",".join(str(day) for day in days),
            ),
        )
        connection.commit()

        return jsonify(
            _hours_view(
                doctor_name,
                {"start": start, "end": end, "slot": slot, "days": days},
            )
        )
    except (psycopg.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        return _database_error()
    finally:
        if cursor:
            cursor.close()
        if connection and not connection.closed:
            connection.close()


# ---------------------------------------------------------------------------
# Error handlers and startup
# ---------------------------------------------------------------------------
@app.errorhandler(404)
def not_found(_):
    return _error("Not found.", 404)


@app.errorhandler(405)
def method_not_allowed(_):
    return _error("Method not allowed.", 405)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)