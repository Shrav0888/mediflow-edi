import { useEffect, useState } from 'react'
import { apiRequest } from '../api'
import { titleCase } from '../utils'
import ServicesPage from './ServicesPage'
import DoctorHoursPanel from './DoctorHoursPanel'

export default function AdminHome({ user, onSignOut }) {
  const [staff, setStaff] = useState([])
  const [role, setRole] = useState('receptionist')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true

    apiRequest('/admin/staff')
      .then((rows) => {
        if (active) setStaff(rows)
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

  async function addStaff(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)

    setSaving(true)
    setError('')
    setNotice('')

    try {
      const created = await apiRequest('/admin/staff', {
        method: 'POST',
        body: JSON.stringify({
          full_name: data.get('full_name').trim(),
          email: data.get('email').trim(),
          role: data.get('role'),
          doctor_name: (data.get('doctor_name') || '').trim(),
          password: data.get('password'),
        }),
      })

      setStaff((current) => [...current, created])
      setNotice(`Account created for ${created.full_name}. Share the password with them privately.`)
      form.reset()
      setRole('receptionist')
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setSaving(false)
    }
  }

  async function toggleActive(member) {
    setError('')
    setNotice('')

    try {
      const updated = await apiRequest(`/admin/staff/${member.id}/active`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: !member.is_active }),
      })

      setStaff((current) =>
        current.map((item) => (item.id === member.id ? updated : item)),
      )
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  async function resetPassword(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)

    setError('')
    setNotice('')

    try {
      await apiRequest(`/admin/staff/${data.get('user_id')}/password`, {
        method: 'PATCH',
        body: JSON.stringify({ password: data.get('password') }),
      })
      setNotice('Password updated. Share it with the staff member privately.')
      form.reset()
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">M</div>
          <div>
            <strong>MediFlow</strong>
            <span>Administration</span>
          </div>
        </div>

        <p className="nav-label">ADMIN</p>
        <nav className="navigation">
          <button className="nav-item active">
            <span className="nav-icon">♙</span>
            Staff
          </button>
        </nav>

        <div className="sidebar-note">Signed in as {titleCase(user.full_name)}</div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div>
            <span className="eyebrow">MEDIFLOW ADMIN</span>
            <h1>Staff accounts</h1>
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
              <h2>Add staff member</h2>
              <p>Create a doctor or receptionist account.</p>
            </div>
          </div>

          <form className="booking-form" onSubmit={addStaff}>
            <label>
              Full name
              <input name="full_name" required placeholder="e.g. Rohit Mehta" />
            </label>

            <label>
              Email
              <input name="email" type="email" required placeholder="name@clinic.com" />
            </label>

            <label>
              Role
              <select
                name="role"
                value={role}
                onChange={(event) => setRole(event.target.value)}
              >
                <option value="receptionist">Receptionist</option>
                <option value="doctor">Doctor</option>
              </select>
            </label>

            {role === 'doctor' && (
              <label>
                Name shown on appointments
                <input name="doctor_name" placeholder="e.g. Dr. Mehta" />
              </label>
            )}

            <label>
              Temporary password
              <input
                name="password"
                type="password"
                required
                minLength={8}
                autoComplete="new-password"
                placeholder="At least 8 characters"
              />
            </label>

            <button className="primary-button form-submit" type="submit" disabled={saving}>
              {saving ? 'Saving…' : 'Create account'}
            </button>
          </form>
        </section>

                {[
          ['doctor', 'Doctors', 'No doctors have been added yet.'],
          ['receptionist', 'Receptionists', 'No receptionists have been added yet.'],
          ['admin', 'Administrators', 'No administrators found.'],
        ].map(([roleKey, heading, emptyText]) => {
          const members = staff.filter((member) => member.role === roleKey)

          return (
            <section className="content-card" key={roleKey}>
              <div className="section-heading">
                <div>
                  <h2>
                    {heading} ({members.length})
                  </h2>
                  {roleKey !== 'admin' && (
                    <p>Deactivated accounts can no longer sign in.</p>
                  )}
                </div>
              </div>

              <div className="appointment-list">
                {loading ? (
                  <p>Loading…</p>
                ) : members.length === 0 ? (
                  <p>{emptyText}</p>
                ) : (
                  members.map((member) => (
                    <div className="appointment-row" key={member.id}>
                      <div className="time-badge">
                        {member.is_active ? 'Active' : 'Inactive'}
                      </div>
                      <div className="patient-info">
                        <strong>{titleCase(member.full_name)}</strong>
                        <span>{member.email}</span>
                        {member.doctor_name && (
                          <span>Shown on appointments as: {member.doctor_name}</span>
                        )}
                      </div>
                      {member.id !== user.id && (
                        <button
                          type="button"
                          className={`status-pill ${member.is_active ? 'waiting' : 'completed'}`}
                          onClick={() => toggleActive(member)}
                        >
                          {member.is_active ? 'Deactivate' : 'Activate'}
                        </button>
                      )}
                    </div>
                  ))
                )}
              </div>
            </section>
          )
        })}

        <section className="booking-panel">
          <div className="section-heading">
            <div>
              <h2>Reset a password</h2>
              <p>Set a new temporary password for a staff member.</p>
            </div>
          </div>

          <form className="booking-form" onSubmit={resetPassword}>
            <label>
              Staff member
              <select name="user_id" required defaultValue="">
                <option value="" disabled>Select a person</option>
                {staff.map((member) => (
                  <option key={member.id} value={member.id}>
                    {titleCase(member.full_name)} ({member.email})
                  </option>
                ))}
              </select>
            </label>

            <label>
              New password
              <input
                name="password"
                type="password"
                required
                minLength={8}
                autoComplete="new-password"
                placeholder="At least 8 characters"
              />
            </label>

            <button className="primary-button form-submit" type="submit">
              Update password
            </button>
          </form>
        </section>
              <ServicesPage />
        <DoctorHoursPanel />
      </main>
    </div>
  )
}