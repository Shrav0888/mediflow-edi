from getpass import getpass

import mysql.connector
from app import get_db_connection
from werkzeug.security import generate_password_hash


def main():
    full_name = input("Staff member's name: ").strip()
    email = input("Staff email: ").strip().lower()
    role = input("Role (admin, doctor or receptionist): ").strip().lower()

    if not full_name or not email:
        print("Name and email are required.")
        return

    if role not in ("admin", "doctor", "receptionist"):
        print("Role must be admin, doctor or receptionist.")
        return

    doctor_name = None
    if role == "doctor":
        doctor_name = input("Name shown on appointments (e.g. Dr. Mehta): ").strip()
        doctor_name = doctor_name or full_name

    password = getpass("Choose a password (at least 8 characters): ")
    confirm = getpass("Type the password again: ")

    if len(password) < 8 or password != confirm:
        print("Passwords must match and contain at least 8 characters.")
        return

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            INSERT INTO users
                (full_name, email, password_hash, role, doctor_name)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                full_name,
                email,
                generate_password_hash(password),
                role,
                doctor_name,
            ),
        )
        connection.commit()
        print(f"Created {role} account for {email}.")

    except mysql.connector.IntegrityError:
        if connection:
            connection.rollback()
        print("That email already has an account.")

    except (mysql.connector.Error, RuntimeError, ValueError):
        if connection:
            connection.rollback()
        print("Could not create the account. Check that MySQL is running.")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


if __name__ == "__main__":
    main()