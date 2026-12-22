import { useEffect, useState } from 'react'
import { apiRequest } from '../api'

const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export default function DoctorHoursPanel() {
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true

    apiRequest('/admin/doctor-hours')
      .then((data) => {
        if (active) setRows(data)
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

  async function save(event, doctorName) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)

    setError('')
    setNotice('')

    try {
      const saved = await apiRequest('/admin/doctor-hours', {
        method: 'PUT',
        body: JSON.stringify({
          doctor_name: doctorName,
          start: data.get('start'),
          end: data.get('end'),
          slot_minutes: Number(data.get('slot_minutes')),
          days: data.getAll('days').map(Number),
        }),
      })

      setRows((current) =>
        current.map((row) => (row.doctor_name === doctorName ? saved : row)),
      )
      setNotice(`Hours saved for ${doctorName}.`)
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  return (
    <section className="content-card">
      <div className="section-heading">
        <div>
          <h2>Doctor working hours</h2>
          <p>Patients can only book free slots inside these hours.</p>
        </div>
      </div>

      {error && <p className="api-error" role="alert">{error}</p>}
      {notice && <div className="notice">{notice}</div>}

      {loading ? (
        <p>Loading…</p>
      ) : rows.length === 0 ? (
        <p>Add a doctor account first.</p>
      ) : (
        rows.map((row) => (
          <form
            className="hours-form"
            key={`${row.doctor_name}-${row.start}-${row.end}-${row.slot_minutes}-${row.days.join('')}`}
            onSubmit={(event) => save(event, row.doctor_name)}
          >
            <h3>{row.doctor_name}</h3>

            <div className="hours-grid">
              <label>
                Start
                <input name="start" type="time" defaultValue={row.start} required />
              </label>
              <label>
                End
                <input name="end" type="time" defaultValue={row.end} required />
              </label>
              <label>
                Slot (minutes)
                <input name="slot_minutes" type="number" min="5" max="120" step="5" defaultValue={row.slot_minutes} required />
              </label>
            </div>

            <div className="day-picks">
              {DAY_NAMES.map((name, index) => (
                <label key={name} className="day-pick">
                  <input type="checkbox" name="days" value={index} defaultChecked={row.days.includes(index)} />
                  {name}
                </label>
              ))}
            </div>

            <button className="primary-button" type="submit">Save hours</button>
          </form>
        ))
      )}
    </section>
  )
}