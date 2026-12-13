import { useEffect, useState } from 'react'
import { apiRequest } from '../api'

export default function PatientsPage() {
  const [patients, setPatients] = useState([])
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true

    apiRequest('/patients')
      .then((rows) => {
        if (active) setPatients(rows)
      })
      .catch((requestError) => {
        if (active) {
          setError(requestError.message || 'Could not load patients.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [])

  const filteredPatients = patients.filter((patient) =>
    patient.full_name.toLowerCase().includes(search.trim().toLowerCase()),
  )

  return (
    <section className="content-card">
      <div className="section-heading">
        <div>
          <h2>Patient directory</h2>
          <p>{patients.length} patients saved in MediFlow.</p>
        </div>
      </div>

        <label className="patient-search">
          Search patients
          <input
          type="search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Type a patient name"
        />
      </label>

      {error && <p className="api-error" role="alert">{error}</p>}

      <div className="appointment-list">
        {loading ? (
          <p>Loading patients…</p>
        ) : filteredPatients.length === 0 ? (
          <p>{search ? 'No matching patients found.' : 'No patients found yet.'}</p>
        ) : (
          filteredPatients.map((patient) => (
            <div className="appointment-row" key={patient.id}>
              <div className="time-badge">#{patient.id}</div>
              <div className="patient-info">
                <strong>{patient.full_name}</strong>
                <span>Patient ID {patient.id}</span>
              </div>
            </div>
          ))
        )}
      </div>
    </section>
  )
}