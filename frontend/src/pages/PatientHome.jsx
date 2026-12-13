import { useEffect, useState } from 'react'
import { apiRequest } from '../api'
import RecordsPage from './RecordsPage'
import { titleCase } from '../utils'

export default function PatientHome({ user, onSignOut }) {
  const [tab, setTab] = useState('Appointments')
  const [appointments, setAppointments] = useState([])
  const [followUps, setFollowUps] = useState([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [doctors, setDoctors] = useState([])

  useEffect(() => {
    let active = true

    Promise.all([
      apiRequest('/patient/appointments'),
      apiRequest('/patient/follow-ups'),
    ])
      .then(([appointmentRows, followUpRows]) => {
        if (!active) return
        setAppointments(appointmentRows)
        setFollowUps(followUpRows)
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
  }, [])

    const activeAppointment = appointments.find(
    (appointment) =>
      appointment.status === 'Waiting' || appointment.status === 'In Consultation',
  )

  useEffect(() => {
    const timer = setInterval(() => {
      apiRequest('/patient/appointments')
        .then(setAppointments)
        .catch(() => {})
    }, 15000)

    return () => clearInterval(timer)
  }, [])
  
    useEffect(() => {
    apiRequest('/doctors')
      .then(setDoctors)
      .catch(() => {})
  }, [])
  
  async function bookAppointment(event) {
    event.preventDefault()
    const form = event.currentTarget
    const formData = new FormData(form)

    setSaving(true)
    setError('')
    setNotice('')

    try {
      const appointment = await apiRequest('/patient/appointments', {
        method: 'POST',
        body: JSON.stringify({
          doctor: formData.get('doctor'),
          date: formData.get('date'),
          time: formData.get('time'),
        }),
      })

      setAppointments((current) => [...current, appointment])
      setNotice(`Appointment booked. Your token is #${appointment.token}.`)
      form.reset()
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">M</div>
          <div>
            <strong>MediFlow</strong>
            <span>Patient portal</span>
          </div>
        </div>

        <p className="nav-label">MY HEALTH</p>
        <nav className="navigation">
          {[
            ['Appointments', '▦'],
            ['Medical Records', '▤'],
            ['Follow-ups', '◷'],
          ].map(([label, icon]) => (
            <button
              className={`nav-item ${tab === label ? 'active' : ''}`}
              key={label}
              onClick={() => {
                setTab(label)
                setError('')
                setNotice('')
              }}
            >
              <span className="nav-icon">{icon}</span>
              {label}
            </button>
          ))}
        </nav>

        <div className="sidebar-note">Signed in as {titleCase(user.full_name)}</div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div>
            <span className="eyebrow">MEDIFLOW PATIENT PORTAL</span>
            <h1>{tab}</h1>
          </div>
          <button className="text-button" onClick={onSignOut}>
            Sign out
          </button>
        </header>

        {error && <p className="api-error" role="alert">{error}</p>}
        {notice && <div className="notice">{notice}</div>}

        {tab === 'Appointments' && (
          <>
                      {activeAppointment && (
              <section className="content-card">
                <div className="section-heading">
                  <div>
                    <h2>Your place in the queue</h2>
                    <p>Updates automatically every 15 seconds.</p>
                  </div>
                </div>
                <div className="stat-grid">
                  <article className="stat-card">
                    <p>Your token</p>
                    <strong>#{activeAppointment.token}</strong>
                    <small>{activeAppointment.doctor}</small>
                  </article>
                  <article className="stat-card">
                    <p>Status</p>
                    <strong>{activeAppointment.status}</strong>
                    <small>Current status</small>
                  </article>
                  {activeAppointment.status === 'Waiting' && (
                    <>
                      <article className="stat-card">
                        <p>Patients ahead</p>
                        <strong>{activeAppointment.patients_ahead ?? 0}</strong>
                        <small>Before your turn</small>
                      </article>
                      <article className="stat-card">
                        <p>Estimated wait</p>
                        <strong>{activeAppointment.wait ?? 0} min</strong>
                        <small>This is an estimate</small>
                      </article>
                    </>
                  )}
                </div>
              </section>
            )}

            <section className="booking-panel">
              <div className="section-heading">
                <div>
                  <h2>Book an appointment</h2>
                  <p>Choose a doctor, date, and time.</p>
                </div>
              </div>

              <form className="booking-form" onSubmit={bookAppointment}>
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
                <button className="primary-button form-submit" type="submit" disabled={saving}>
                  {saving ? 'Booking…' : 'Book appointment'}
                </button>
              </form>
            </section>

            <section className="content-card">
              <div className="section-heading">
                <div>
                  <h2>My appointments</h2>
                  <p>Only appointments linked to your account are shown here.</p>
                </div>
              </div>

              <div className="appointment-list">
                {loading ? (
                  <p>Loading your appointments…</p>
                ) : appointments.length === 0 ? (
                  <p>You haven’t booked an appointment yet.</p>
                ) : (
                  appointments.map((appointment) => (
                    <div className="appointment-row" key={appointment.token}>
                      <div className="time-badge">
                        {appointment.date} · {appointment.time || '—'}
                      </div>
                      <div className="patient-info">
                        <strong>{appointment.doctor}</strong>
                        <span>
                          Token #{appointment.token}
                            {appointment.status === 'Waiting' &&
                            ` · ${appointment.patients_ahead ?? 0} ahead · Estimated wait: ${appointment.wait ?? 0} min`}
                        </span>
                      </div>
                      <span className={`status-pill ${appointment.status.toLowerCase().replaceAll(' ', '-')}`}>
                        {appointment.status}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </section>
          </>
        )}

        {tab === 'Medical Records' && <RecordsPage user={user} />}

        {tab === 'Follow-ups' && (
          <section className="content-card">
            <div className="section-heading">
              <div>
                <h2>My follow-ups</h2>
                <p>Follow-ups your clinic has scheduled for you.</p>
              </div>
            </div>

            <div className="appointment-list">
              {loading ? (
                <p>Loading follow-ups…</p>
              ) : followUps.length === 0 ? (
                <p>You have no follow-ups scheduled.</p>
              ) : (
                followUps.map((item) => (
                  <div className="appointment-row" key={item.id}>
                    <div className="time-badge">{item.follow_up_date}</div>
                    <div className="patient-info">
                      <strong>Follow-up visit</strong>
                      <span>{item.notes || 'No note added'}</span>
                    </div>
                    <span className="status-pill waiting">{item.reminder_status}</span>
                  </div>
                ))
              )}
            </div>
          </section>
        )}
      </main>
    </div>
  )
}