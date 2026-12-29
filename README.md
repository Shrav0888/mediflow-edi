# MediFlow

**Smart clinic queue and medical record management.**

MediFlow is a web app, with an Android wrapper, that helps a small clinic manage appointments, queue tokens, medical documents and follow-ups. Patients book visits and track their place in the queue, while clinic staff manage the day from a role-based dashboard. It is built as an EDI project.

## Features

- **Appointments and queue:** each booking gets a token number. Staff move it through *Waiting*, *In Consultation* and *Completed*.
- **Wait estimates:** calculated at 10 minutes per patient ahead. The patient view refreshes every 15 seconds.
- **Medical records:** upload and download prescriptions, test results, lab reports and consultation notes (PDF, PNG or JPG, up to 5 MB).
- **Follow-ups:** staff schedule them and mark them completed. Patients can view their own.
- **Staff management:** admins create doctor and receptionist accounts, activate or deactivate them and reset passwords.
- **Security basics:** hashed passwords, session-based login and role checks on the API.

## User roles

| Role | What they can do |
|---|---|
| Patient | Register, book appointments, track the queue, manage their own records, view follow-ups |
| Receptionist | Book appointments (including walk-ins), update queue status, view patients, manage follow-ups |
| Doctor | View and update their own appointments, view patients, manage records and follow-ups |
| Admin | Manage staff accounts |

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite 8, CSS |
| Backend | Python, Flask, Flask-CORS |
| Database | MySQL |
| Mobile | Capacitor 9 (Android) |

## Project structure

```
mediflow-edi/
├── backend/
│   ├── app.py              # REST API
│   ├── create_staff.py     # Command-line account creation
│   └── requirements.txt
├── database/
│   └── schema.sql          # MySQL tables
├── docs/                   # API draft, user flows, HTML prototype
└── frontend/
    ├── src/                # React app
    └── android/            # Capacitor Android project
```

## Getting started

### Prerequisites

- Python 3
- Node.js 22.13 or later
- MySQL server
- Android Studio (only for the Android app)

Run the commands below from the project root unless a step says otherwise.

### 1. Create the database

```bash
mysql -u root -p < database/schema.sql
```

In PowerShell, open the MySQL client and run `SOURCE database/schema.sql;` instead.

### 2. Configure the environment

Create a `.env` file in the project root:

```env
FLASK_SECRET_KEY=replace-with-a-long-random-string
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your-mysql-password
DB_NAME=mediflow
```

Do not commit this file.

### 3. Start the backend

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
python backend/app.py
```

The API runs on `http://localhost:5000`. Check the database connection at `/api/health/db`.

### 4. Create the first admin

In a second terminal, with the virtual environment activated:

```bash
python backend/create_staff.py
```

Choose the `admin` role. The admin can then create doctor and receptionist accounts in the app. Patients register themselves.

### 5. Start the frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. To use it from another device on the same network, run `npm run dev -- --host` and open `http://<your-computer-ip>:5173`.

### 6. Run on Android (optional)

The app loads from the Vite dev server, so keep the backend and frontend running. With a device connected over USB debugging, run these from `frontend/`:

```bash
adb reverse tcp:5173 tcp:5173
adb reverse tcp:5000 tcp:5000
npx cap sync android
npx cap open android
```

Then run the app from Android Studio.

## API overview

| Method | Endpoint | Access |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login`, `/api/auth/logout` | Public |
| GET | `/api/auth/me` | Signed in |
| GET, POST | `/api/patient/appointments` | Patient |
| GET | `/api/patient/follow-ups` | Patient |
| POST | `/api/appointments` | Receptionist |
| GET | `/api/appointments`, `/api/appointments/<token>`, `/api/queue` | Doctor, receptionist |
| PATCH | `/api/appointments/<token>/status` | Doctor, receptionist |
| GET | `/api/patients` | Doctor, receptionist |
| GET, POST | `/api/follow-ups` | Doctor, receptionist |
| PATCH | `/api/follow-ups/<id>/status` | Doctor, receptionist |
| GET, POST | `/api/records` | Patient, doctor |
| GET | `/api/records/<id>/file` | Patient, doctor |
| GET | `/api/doctors` | Signed in |
| GET, POST | `/api/admin/staff` | Admin |
| PATCH | `/api/admin/staff/<id>/active`, `/api/admin/staff/<id>/password` | Admin |
| GET | `/api/health`, `/api/health/db` | Public |

## Current limitations

- The queue is shared across all doctors and dates, so wait estimates and "today's" counts include other days and doctors.
- Any doctor can access all patients' records and follow-ups.
- Follow-up reminders are not sent automatically.
- The setup is for local development and demos only. It uses plain HTTP and is not ready to hold real patient data.

## Future improvements

- Daily, per-doctor token queues
- Email or SMS reminders
- Tighter doctor access to patient records
- HTTPS and production deployment
