import { useEffect, useState } from 'react'
import './App.css'
import LoginPage from './pages/LoginPage'
import { apiRequest } from './api'
import PatientHome from './pages/PatientHome'
import RecordsPage from './pages/RecordsPage'
import FollowUpsPage from './pages/FollowUpsPage'
import PatientsPage from './pages/PatientsPage'
import AdminHome from './pages/AdminHome'
import { greeting, titleCase } from './utils'

function App() {
  const [user, setUser] = useState(null)
  const [checkingSession, setCheckingSession] = useState(true)
  const [activePage, setActivePage] = useState('Overview')
  const [appointments, setAppointments] = useState([])
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [bookingOpen, setBookingOpen] = useState(false)
  const [notice, setNotice] = useState('')
  const [patients, setPatients] = useState([])
  const [followUpCount, setFollowUpCount] = useState(0)
  const [doctors, setDoctors] = useState([])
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
    let active = true

      if (!user || user.role === 'patient' || user.role === 'admin') {
      setAppointments([])
      setLoading(false)
      return () => {
        active = false
      }
    }

    setLoading(true)
    apiRequest('/appointments')
      .then((data) => {
        if (active) {
          setAppointments(data)
          setError('')
        }
      })
      .catch((requestError) => {
        if (active) setError(requestError.message)
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [user])

    useEffect(() => {
    if (!user || user.role === 'patient' || user.role === 'admin') return undefined

    const timer = setInterval(() => {
      apiRequest('/appointments').then(setAppointments).catch(() => {})
    }, 15000)

    return () => clearInterval(timer)
  }, [user])
  
    useEffect(() => {
    if (user?.role !== 'receptionist') return undefined

    let active = true
    apiRequest('/patients')
      .then((rows) => {
        if (active) setPatients(rows)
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
        const now = new Date()
        const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
        setFollowUpCount(rows.filter((row) => row.follow_up_date >= today).length)
      })
      .catch(() => {})

    return () => {
      active = false
    }
  }, [user, activePage])

    useEffect(() => {
    if (user?.role !== 'receptionist') return undefined

    let active = true
    apiRequest('/doctors')
      .then((names) => {
        if (active) setDoctors(names)
      })
      .catch(() => {})

    return () => {
      active = false
    }
  }, [user])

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
          date: formData.get('date'),
          time: formData.get('time'),
        }),
      })

      setAppointments((current) => [...current, newAppointment])
      apiRequest('/patients').then(setPatients).catch(() => {})
      setNotice(`Appointment booked for ${newAppointment.patient}.`)
      setBookingOpen(false)
      setActivePage('Appointments')
      form.reset()
    } catch (requestError) {
      setError(requestError.message || 'Could not connect to the MediFlow backend.')
    } finally {
      setSubmitting(false)
    }
  }

  async function changeAppointmentStatus(id, status) {
  setError('')

  try {
    const updatedAppointment = await apiRequest(
      `/appointments/${id}/status`,
      {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      },
    )

    setAppointments((current) =>
      current.map((appointment) =>
        appointment.id === id ? updatedAppointment : appointment,
      ),
    )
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
    }
  }

  const waitingAppointments = appointments.filter(
    (appointment) => appointment.status === 'Waiting',
  )

  const todayLabel = new Intl.DateTimeFormat('en-IN', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
  }).format(new Date()).toUpperCase()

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
          {[
            ['Overview', '⌂'],
            ['Appointments', '▦'],
            ['Patients', '♙'],
            ['Medical Records', '▤'],
            ['Follow-ups', '◷'],
          ]
            .filter(([label]) => !(label === 'Medical Records' && user.role === 'receptionist'))
            .map(([label, icon]) => (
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
                <p>Enter the patient and visit details.</p>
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
                      {patient.full_name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                New patient name (only if not in the list)
                <input name="patient" placeholder="e.g. Anaya Deshmukh" />
              </label>
              <label>
                Doctor
                <select name="doctor" required defaultValue="">
                  <option value="" disabled>Select a doctor</option>
                    {doctors.map((name) => (
                     <option key={name}>{name}</option>
                  ))}
                </select>
              </label>
              <label>
                Date
                <input name="date" type="date" required />
              </label>
              <label>
                Time
                <input name="time" type="time" required />
              </label>
              <button className="primary-button form-submit" type="submit" disabled={submitting}>
                {submitting ? 'Saving...' : 'Confirm appointment'}
              </button>
            </form>
          </section>
        ) : activePage === 'Overview' ? (
          <>
            <section className="welcome-row">
              <div>
                <h2>{greeting()}, {titleCase(user.full_name)}</h2>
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
                <strong>{appointments.length}</strong>
                <small>Scheduled visits</small>
              </article>
              <article className="stat-card">
                <span className="stat-icon green">♙</span>
                <p>Patients in queue</p>
                <strong>{waitingAppointments.length}</strong>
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
                  <p>Your latest scheduled visits</p>
                </div>
                <button className="text-button" onClick={() => setActivePage('Appointments')}>
                  View all
                </button>
              </div>

              <div className="appointment-list">
                {loading ? (
                  <p>Loading appointments…</p>
                ) : appointments.length === 0 ? (
                  <p>No appointments have been booked yet.</p>
                ) : (
                  appointments.slice(0, 4).map((appointment) => (
                    <div className="appointment-row" key={appointment.id}>
                      <div className="time-badge">{appointment.time || '—'}</div>
                      <div className="patient-info">
                        <strong>{appointment.patient}</strong>
                        <span>{appointment.doctor}</span>
                        <span>
                          Token #{appointment.token} · Estimated wait: {appointment.wait ?? 0} min
                        </span>
                      </div>
                      <select
                        className={`status-pill ${appointment.status.toLowerCase().replaceAll(' ', '-')}`}
                        value={appointment.status}
                        onChange={(event) =>
                          changeAppointmentStatus(appointment.id, event.target.value)
                        }
                        aria-label={`Status for ${appointment.patient}`}
                      >
                        <option value="Waiting">Waiting</option>
                        <option value="In Consultation">In Consultation</option>
                        <option value="Completed">Completed</option>
                      </select>
                    </div>
                  ))
                )}
              </div>
            </section>

            <section className="content-card">
              <div className="section-heading">
                <div>
                  <h2>Queue preview</h2>
                  <p>Patients currently waiting</p>
                </div>
              </div>

              <div className="appointment-list">
                {waitingAppointments.length === 0 ? (
                  <p>No patients are waiting right now.</p>
                ) : (
                  waitingAppointments.map((appointment) => (
                    <div className="appointment-row" key={`queue-${appointment.id}`}>
                      <div className="time-badge">Token #{appointment.token}</div>
                      <div className="patient-info">
                        <strong>{appointment.patient}</strong>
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
              </div>
              {canBookAppointments && (
                <button className="primary-button" onClick={() => setBookingOpen(true)}>
                  + New appointment
                </button>
              )}
            </div>

            <div className="appointment-list">
              {loading ? (
                <p>Loading appointments…</p>
              ) : appointments.length === 0 ? (
                <p>No appointments have been booked yet.</p>
              ) : (
                appointments.map((appointment) => (
                  <div className="appointment-row" key={appointment.id}>
                    <div className="time-badge">{appointment.time || '—'}</div>
                    <div className="patient-info">
                      <strong>{appointment.patient}</strong>
                      <span>{appointment.doctor}</span>
                      <span>
                        Token #{appointment.token} · Estimated wait: {appointment.wait ?? 0} min
                      </span>
                    </div>
                    <select
                      className={`status-pill ${appointment.status.toLowerCase().replaceAll(' ', '-')}`}
                      value={appointment.status}
                      onChange={(event) =>
                        changeAppointmentStatus(appointment.id, event.target.value)
                      }
                      aria-label={`Status for ${appointment.patient}`}
                    >
                      <option value="Waiting">Waiting</option>
                      <option value="In Consultation">In Consultation</option>
                      <option value="Completed">Completed</option>
                    </select>
                  </div>
                ))
              )}
            </div>
          </section>
        ) : activePage === 'Medical Records' ? (
  <RecordsPage user={user} />
   ) : activePage === 'Follow-ups' ? (
   <FollowUpsPage />
   ) : activePage === 'Patients' ? (
  <PatientsPage />
   ) : (
          <section className="content-card coming-soon">
            <span className="stat-icon blue">✦</span>
            <h2>{activePage}</h2>
          </section>
        )}

        
      </main>
    </div>
  )
}

export default App