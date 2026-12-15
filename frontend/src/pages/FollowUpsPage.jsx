import { useEffect, useState } from 'react'
import { apiRequest } from '../api'

export default function FollowUpsPage() {
  const [patients, setPatients] = useState([])
  const [followUps, setFollowUps] = useState([])
  const [patientId, setPatientId] = useState('')
  const [patientSearch, setPatientSearch] = useState('')
  const [followUpDate, setFollowUpDate] = useState('')
  const [notes, setNotes] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true

    Promise.all([
      apiRequest('/patients'),
      apiRequest('/follow-ups'),
    ])
      .then(([patientRows, followUpRows]) => {
        if (!active) return
        setPatients(patientRows)
        setFollowUps(followUpRows)
      })
      .catch((requestError) => {
        if (active) {
          setError(requestError.message || 'Could not load follow-ups.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [])

  async function handleAddFollowUp(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setNotice('')

    try {
      const created = await apiRequest('/follow-ups', {
        method: 'POST',
        body: JSON.stringify({
          patient_id: Number(patientId),
          follow_up_date: followUpDate,
          notes: notes.trim(),
        }),
      })

      setFollowUps((current) =>
        [...current, created].sort((a, b) =>
          a.follow_up_date.localeCompare(b.follow_up_date),
        ),
      )
      setNotice(`Follow-up saved for ${created.patient_name}.`)
      setPatientId('')
      setPatientSearch('')
      setFollowUpDate('')
      setNotes('')
    } catch (requestError) {
      setError(requestError.message || 'Could not save the follow-up.')
    } finally {
      setSaving(false)
    }
  }

    async function changeStatus(id, status) {
    setError('')

    try {
      const updated = await apiRequest(`/follow-ups/${id}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      })

      setFollowUps((current) =>
        current.map((item) => (item.id === id ? updated : item)),
      )
    } catch (requestError) {
      setError(requestError.message || 'Could not update the follow-up.')
    }
  }
  
    const visiblePatients = patients.filter(
    (patient) =>
      String(patient.id) === patientId ||
      patient.full_name
        .toLowerCase()
        .includes(patientSearch.trim().toLowerCase()),
  )
  
  return (
    <section className="content-card">
      <div className="section-heading">
        <div>
          <h2>Follow-ups</h2>
          <p>Create and review patient follow-ups.</p>
        </div>
      </div>

      {error && <p className="api-error" role="alert">{error}</p>}
      {notice && <div className="notice">{notice}</div>}

      <form className="booking-form" onSubmit={handleAddFollowUp}>
       
               <label>
          Patient
          <input
            type="search"
            value={patientSearch}
            onChange={(event) => setPatientSearch(event.target.value)}
            placeholder="Type to search patients"
          />
          <select
            value={patientId}
            onChange={(event) => setPatientId(event.target.value)}
            required
          >
            <option value="">
              {visiblePatients.length === 0
                ? 'No matching patients'
                : 'Select a patient'}
            </option>
            {visiblePatients.map((patient) => (
              <option key={patient.id} value={patient.id}>
                {patient.full_name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Follow-up date
          <input
            type="date"
            value={followUpDate}
            onChange={(event) => setFollowUpDate(event.target.value)}
            required
          />
        </label>

        <label>
          Note
          <input
            type="text"
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            placeholder="Optional note"
            maxLength={255}
          />
        </label>

        <button
          className="primary-button form-submit"
          type="submit"
          disabled={saving || patients.length === 0}
        >
          {saving ? 'Saving…' : 'Create follow-up'}
        </button>
      </form>

      <h3>Upcoming follow-ups</h3>
      <div className="appointment-list">
        {loading ? (
          <p>Loading follow-ups…</p>
        ) : followUps.length === 0 ? (
          <p>No follow-ups have been created yet.</p>
        ) : (
          followUps.map((item) => (
            <div className="appointment-row" key={item.id}>
              <div className="time-badge">{item.follow_up_date}</div>
              <div className="patient-info">
                <strong>{item.patient_name}</strong>
                <span>{item.notes || 'No note added'}</span>
              </div>
                <button
                type="button"
                className={`status-pill ${item.status === 'Completed' ? 'completed' : 'waiting'}`}
                onClick={() =>
                  changeStatus(
                    item.id,
                    item.status === 'Completed' ? 'Pending' : 'Completed',
                  )
                }
              >
                {item.status === 'Completed' ? 'Completed ✓' : 'Mark completed'}
              </button>
            </div>
          ))
        )}
      </div>
    </section>
  )
}