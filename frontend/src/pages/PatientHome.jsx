import { useEffect, useState } from 'react'
import { apiRequest } from '../api'

export default function PatientHome({ user, onSignOut }) {
  const [appointments, setAppointments] = useState([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true

    apiRequest('/patient/appointments')
      .then((data) => {
        if (active) setAppointments(data)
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

        <div className="sidebar-note">
          Signed in as {user.full_name}
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div>
            <span className="eyebrow">MEDIFLOW PATIENT PORTAL</span>
            <h1>Welcome, {user.full_name}</h1>
          </div>
          <button className="text-button" onClick={onSignOut}>
            Sign out
          </button>
        </header>

        {error && <p className="api-error" role="alert">{error}</p>}
        {notice && <div className="notice">{notice}</div>}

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
                <option>Dr. Mehta</option>
                <option>Dr. Rao</option>
                <option>Dr. Kulkarni</option>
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
                    <span>Token #{appointment.token}</span>
                  </div>
                  <span className={`status-pill ${appointment.status.toLowerCase().replaceAll(' ', '-')}`}>
                    {appointment.status}
                  </span>
                </div>
              ))
            )}
          </div>
        </section>
      </main>
    </div>
  )
}