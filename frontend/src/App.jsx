import { useEffect, useState } from 'react'
import './App.css'
import LoginPage from './pages/LoginPage'
import { apiRequest } from './api'
import PatientHome from './pages/PatientHome'
import RecordsPage from './pages/RecordsPage'
import FollowUpsPage from './pages/FollowUpsPage'
import PatientsPage from './pages/PatientsPage'
import AdminHome from './pages/AdminHome'
import ServicesPage from './pages/ServicesPage'
import BookingFields from './components/BookingFields'
import { dateText, greeting, titleCase } from './utils'

const MENU = [
  ['Overview', '⌂'],
  ['Appointments', '▦'],
  ['Patients', '♙'],
  ['Medical Records', '▤'],
  ['Services', '✚'],
  ['Follow-ups', '◷'],
]

const APPOINTMENT_TABS = ['Today', 'Upcoming', 'Completed', 'All']

function byTime(a, b) {
  return `${a.date} ${a.time || ''}`.localeCompare(`${b.date} ${b.time || ''}`)
}

function AppointmentRow({ appointment, onStatusChange }) {
  const statusClass = appointment.status.toLowerCase().replaceAll(' ', '-')

  return (
    <div className="appointment-row">
      <div className="time-badge">{appointment.time || '—'}</div>
      <div className="patient-info">
        <strong>{titleCase(appointment.patient)}</strong>
        <span>
          {appointment.doctor}
          {appointment.service ? ` · ${appointment.service}` : ''}
        </span>
        <span>
          {appointment.date} · Token #{appointment.token}
          {appointment.status === 'Waiting' &&
            ` · Estimated wait: ${appointment.wait ?? 0} min`}
        </span>
      </div>
      <select
        className={`status-pill ${statusClass}`}
        value={appointment.status}
        onChange={(event) => onStatusChange(appointment.id, event.target.value)}
        aria-label={`Status for ${appointment.patient}`}
      >
        <option value="Waiting">Waiting</option>
        <option value="In Consultation">In Consultation</option>
        <option value="Completed">Completed</option>
      </select>
    </div>
  )
}

function App() {
  const [user, setUser] = useState(null)
  const [checkingSession, setCheckingSession] = useState(true)
  const [activePage, setActivePage] = useState('Overview')
  const [appointmentTab, setAppointmentTab] = useState('Today')
  const [appointments, setAppointments] = useState([])
  const [patients, setPatients] = useState([])
  const [doctors, setDoctors] = useState([])
  const [followUpCount, setFollowUpCount] = useState(0)
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [bookingOpen, setBookingOpen] = useState(false)
  const [notice, setNotice] = useState('')

  const canBookAppointments = user?.role === 'receptionist'

  useEffect(() => {
    let active = true

    apiRequest('/auth/me')
      .then(({ user: currentUser }) => {
        if (active) setUser(currentUser)
      })
      .catch(() => {
        if (active) setUser(null)
      })
      .finally(() => {
        if (active) setCheckingSession(false)
      })

    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!user || user.role === 'patient' || user.role === 'admin') {
      setAppointments([])
      setLoading(false)
      return undefined
    }

    let active = true

    function load(first) {
      if (first) setLoading(true)

      apiRequest('/appointments')
        .then((data) => {
          if (!active) return
          setAppointments(data)
          if (first) setError('')
        })
        .catch((requestError) => {
          if (active && first) setError(requestError.message)
        })
        .finally(() => {
          if (active) setLoading(false)
        })
    }

    load(true)
    const timer = setInterval(() => load(false), 15000)

    return () => {
      active = false
      clearInterval(timer)
    }
  }, [user])

  useEffect(() => {
    if (user?.role !== 'receptionist') return undefined

    let active = true

    Promise.all([apiRequest('/patients'), apiRequest('/doctors')])
      .then(([patientRows, doctorNames]) => {
        if (!active) return
        setPatients(patientRows)
        setDoctors(doctorNames)
      })
      .catch(() => {})

    return () => {
      active = false
    }
  }, [user])

  useEffect(() => {
    if (!user || user.role === 'patient' || user.role === 'admin') return undefined

    let active = true

    apiRequest('/follow-ups')
      .then((rows) => {
        if (!active) return
        const today = dateText()
        setFollowUpCount(
          rows.filter(
            (row) => row.follow_up_date >= today && row.status !== 'Completed',
          ).length,
        )
      })
      .catch(() => {})

    return () => {
      active = false
    }
  }, [user, activePage])

  async function addAppointment(event) {
    event.preventDefault()

    const form = event.currentTarget
    const formData = new FormData(form)

    setSubmitting(true)
    setError('')

    try {
      const newAppointment = await apiRequest('/appointments', {
        method: 'POST',
        body: JSON.stringify({
          patient_id: formData.get('patient_id') || null,
          patient_name: (formData.get('patient') || '').trim(),
          doctor: formData.get('doctor'),
          service_id: formData.get('service_id') || null,
          date: formData.get('date'),
          time: formData.get('time'),
        }),
      })

      setAppointments((current) => [...current, newAppointment])
      apiRequest('/appointments').then(setAppointments).catch(() => {})
      apiRequest('/patients').then(setPatients).catch(() => {})

      setNotice(
        `Appointment booked for ${titleCase(newAppointment.patient)}. Token #${newAppointment.token}.`,
      )
      setBookingOpen(false)
      setActivePage('Appointments')
      setAppointmentTab(newAppointment.date === dateText() ? 'Today' : 'Upcoming')
    } catch (requestError) {
      setError(requestError.message || 'Could not connect to the MediFlow backend.')
    } finally {
      setSubmitting(false)
    }
  }

  async function changeAppointmentStatus(id, status) {
    setError('')

    try {
      const updatedAppointment = await apiRequest(`/appointments/${id}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      })

      setAppointments((current) =>
        current.map((appointment) =>
          appointment.id === id ? updatedAppointment : appointment,
        ),
      )
      apiRequest('/appointments').then(setAppointments).catch(() => {})
    } catch (requestError) {
      setError(requestError.message || 'Could not update the appointment status.')
    }
  }

  async function handleSignOut() {
    try {
      await apiRequest('/auth/logout', { method: 'POST' })
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setUser(null)
      setAppointments([])
      setBookingOpen(false)
      setNotice('')
      setActivePage('Overview')
    }
  }

  const today = dateText()
  const todaysAppointments = appointments.filter((item) => item.date === today)
  const activeToday = todaysAppointments.filter((item) => item.status !== 'Completed')
  const waitingToday = todaysAppointments.filter((item) => item.status === 'Waiting')
  const upcomingAppointments = appointments.filter(
    (item) => item.date > today && item.status !== 'Completed',
  )
  const completedAppointments = appointments.filter((item) => item.status === 'Completed')

  const tabLists = {
    Today: [...todaysAppointments].sort(byTime),
    Upcoming: [...upcomingAppointments].sort(byTime),
    Completed: [...completedAppointments].sort((a, b) => byTime(b, a)),
    All: [...appointments].sort(byTime),
  }
  const shownAppointments = tabLists[appointmentTab]

  const todayLabel = new Intl.DateTimeFormat('en-IN', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
  })
    .format(new Date())
    .toUpperCase()

  if (checkingSession) {
    return <main style={{ padding: 32 }}>Checking sign-in…</main>
  }

  if (!user) {
    return <LoginPage onSignedIn={setUser} />
  }

  if (user.role === 'admin') {
    return <AdminHome user={user} onSignOut={handleSignOut} />
  }

  if (user.role === 'patient') {
    return <PatientHome user={user} onSignOut={handleSignOut} />
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">M</div>
          <div>
            <strong>MediFlow</strong>
            <span>Clinic management · {user.role}</span>
          </div>
        </div>

        <p className="nav-label">WORKSPACE</p>
        <nav className="navigation">
          {MENU.filter(
            ([label]) => !(label === 'Medical Records' && user.role === 'receptionist'),
          ).map(([label, icon]) => (
            <button
              className={`nav-item ${activePage === label ? 'active' : ''}`}
              key={label}
              onClick={() => {
                setActivePage(label)
                setBookingOpen(false)
                setNotice('')
              }}
            >
              <span className="nav-icon">{icon}</span>
              {label}
            </button>
          ))}
        </nav>

        <div className="sidebar-note">
          <span className="status-dot" />
          Clinic system ready
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div>
            <span className="eyebrow">{todayLabel}</span>
            <h1>{bookingOpen ? 'Book an appointment' : activePage}</h1>
          </div>
          <div>
            <button className="profile-button" aria-label="Signed-in user">
              {user.full_name
                .split(' ')
                .map((part) => part[0])
                .join('')
                .slice(0, 2)
                .toUpperCase()}
            </button>
            {' '}
            <button className="text-button" onClick={handleSignOut}>
              Sign out
            </button>
          </div>
        </header>

        {notice && <div className="notice">{notice}</div>}
        {error && <p className="api-error" role="alert">{error}</p>}

        {bookingOpen ? (
          <section className="booking-panel">
            <div className="section-heading">
              <div>
                <h2>New appointment</h2>
                <p>Choose the patient, doctor, service and a free time slot.</p>
              </div>
              <button className="text-button" onClick={() => setBookingOpen(false)}>
                Cancel
              </button>
            </div>

            <form className="booking-form" onSubmit={addAppointment}>
              <label>
                Existing patient
                <select name="patient_id" defaultValue="">
                  <option value="">New patient (enter name below)</option>
                  {patients.map((patient) => (
                    <option key={patient.id} value={patient.id}>
                      {titleCase(patient.full_name)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                New patient name (only if not in the list)
                <input name="patient" placeholder="e.g. Anaya Deshmukh" />
              </label>

              <BookingFields doctors={doctors} />

              <button
                className="primary-button form-submit"
                type="submit"
                disabled={submitting}
              >
                {submitting ? 'Saving...' : 'Confirm appointment'}
              </button>
            </form>
          </section>
        ) : activePage === 'Overview' ? (
          <>
            <section className="welcome-row">
              <div>
                <h2>
                  {greeting()}, {titleCase(user.full_name)}
                </h2>
                <p>Here’s what’s happening at your clinic today.</p>
              </div>
              {canBookAppointments && (
                <button className="primary-button" onClick={() => setBookingOpen(true)}>
                  + New appointment
                </button>
              )}
            </section>

            <section className="stat-grid">
              <article className="stat-card">
                <span className="stat-icon blue">▦</span>
                <p>Today’s appointments</p>
                <strong>{todaysAppointments.length}</strong>
                <small>Scheduled visits</small>
              </article>
              <article className="stat-card">
                <span className="stat-icon green">♙</span>
                <p>Patients in queue</p>
                <strong>{waitingToday.length}</strong>
                <small>Waiting to be seen</small>
              </article>
              <article className="stat-card">
                <span className="stat-icon orange">◷</span>
                <p>Upcoming follow-ups</p>
                <strong>{followUpCount}</strong>
                <small>Reminders to review</small>
              </article>
            </section>

            <section className="content-card">
              <div className="section-heading">
                <div>
                  <h2>Today’s appointments</h2>
                  <p>Active visits for today</p>
                </div>
                <button className="text-button" onClick={() => setActivePage('Appointments')}>
                  View all
                </button>
              </div>

              <div className="appointment-list">
                {loading ? (
                  <p>Loading appointments…</p>
                ) : activeToday.length === 0 ? (
                  <p>No active appointments for today.</p>
                ) : (
                  [...activeToday]
                    .sort(byTime)
                    .slice(0, 4)
                    .map((appointment) => (
                      <AppointmentRow
                        key={appointment.id}
                        appointment={appointment}
                        onStatusChange={changeAppointmentStatus}
                      />
                    ))
                )}
              </div>
            </section>

            <section className="content-card">
              <div className="section-heading">
                <div>
                  <h2>Queue preview</h2>
                  <p>Patients currently waiting today</p>
                </div>
              </div>

              <div className="appointment-list">
                {waitingToday.length === 0 ? (
                  <p>No patients are waiting right now.</p>
                ) : (
                  waitingToday.map((appointment) => (
                    <div className="appointment-row" key={`queue-${appointment.id}`}>
                      <div className="time-badge">Token #{appointment.token}</div>
                      <div className="patient-info">
                        <strong>{titleCase(appointment.patient)}</strong>
                        <span>
                          {appointment.doctor} · Estimated wait: {appointment.wait ?? 0} min
                        </span>
                      </div>
                      <span className="status-pill waiting">Waiting</span>
                    </div>
                  ))
                )}
              </div>
            </section>
          </>
        ) : activePage === 'Appointments' ? (
          <section className="content-card">
            <div className="section-heading">
              <div>
                <h2>Appointment list</h2>
                <p>Completed visits move out of Today once the day ends.</p>
              </div>
              {canBookAppointments && (
                <button className="primary-button" onClick={() => setBookingOpen(true)}>
                  + New appointment
                </button>
              )}
            </div>

            <div className="tab-bar">
              {APPOINTMENT_TABS.map((tab) => (
                <button
                  key={tab}
                  type="button"
                  className={`tab-button ${appointmentTab === tab ? 'active' : ''}`}
                  onClick={() => setAppointmentTab(tab)}
                >
                  {tab} ({tabLists[tab].length})
                </button>
              ))}
            </div>

            <div className="appointment-list">
              {loading ? (
                <p>Loading appointments…</p>
              ) : shownAppointments.length === 0 ? (
                <p>No appointments in this view.</p>
              ) : (
                shownAppointments.map((appointment) => (
                  <AppointmentRow
                    key={appointment.id}
                    appointment={appointment}
                    onStatusChange={changeAppointmentStatus}
                  />
                ))
              )}
            </div>
          </section>
        ) : activePage === 'Patients' ? (
          <PatientsPage />
        ) : activePage === 'Medical Records' ? (
          <RecordsPage user={user} />
        ) : activePage === 'Follow-ups' ? (
          <FollowUpsPage />
        ) : activePage === 'Services' ? (
          <ServicesPage />
        ) : (
          <section className="content-card coming-soon">
            <span className="stat-icon blue">✦</span>
            <h2>{activePage}</h2>
            <p>Coming soon.</p>
          </section>
        )}
      </main>
    </div>
  )
}

export default App