import { useEffect, useState } from 'react'
import { apiRequest } from '../api'

export default function RecordsPage({ user }) {
  const [records, setRecords] = useState([])
  const [patients, setPatients] = useState([])
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true

    async function loadPage() {
      try {
        const loadedRecords = await apiRequest('/records')
        let loadedPatients = []

        if (user.role !== 'patient') {
          loadedPatients = await apiRequest('/patients')
        }

        if (active) {
          setRecords(loadedRecords)
          setPatients(loadedPatients)
          setError('')
        }
      } catch (requestError) {
        if (active) setError(requestError.message)
      } finally {
        if (active) setLoading(false)
      }
    }

    loadPage()

    return () => {
      active = false
    }
  }, [user.role])

  async function uploadRecord(event) {
    event.preventDefault()
    const form = event.currentTarget
    const formData = new FormData(form)

    setSaving(true)
    setError('')
    setNotice('')

    try {
      await apiRequest('/records', {
        method: 'POST',
        body: formData,
      })

      const updatedRecords = await apiRequest('/records')
      setRecords(updatedRecords)
      setNotice('Document uploaded.')
      form.reset()
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setSaving(false)
    }
  }

  const filteredRecords = records.filter((record) => {
    const text = [
      record.title,
      record.type,
      record.file_name,
      record.patient_name,
    ].join(' ').toLowerCase()

    return text.includes(search.toLowerCase())
  })

  return (
    <>
      <section className="booking-panel">
        <div className="section-heading">
          <div>
            <h2>Add medical document</h2>
            <p>Use fictional demo records only.</p>
          </div>
        </div>

        <form className="booking-form" onSubmit={uploadRecord}>
          {user.role !== 'patient' && (
            <label>
              Patient
              <select name="patient_id" required defaultValue="">
                <option value="" disabled>Select a patient</option>
                {patients.map((patient) => (
                  <option key={patient.id} value={patient.id}>
                    {patient.full_name}
                  </option>
                ))}
              </select>
            </label>
          )}

          <label>
            Document title
            <input name="title" required maxLength={150} placeholder="Demo lab report" />
          </label>

          <label>
            Document type
            <select name="document_type" required defaultValue="Prescription">
              <option>Prescription</option>
              <option>Test Result</option>
              <option>Lab Report</option>
              <option>Consultation Note</option>
            </select>
          </label>

          <label>
            Document date
            <input name="document_date" type="date" required />
          </label>

          <label>
            Choose file (PDF, PNG, JPG; max 5 MB)
            <input
              name="file"
              type="file"
              accept=".pdf,.png,.jpg,.jpeg"
              required
            />
          </label>

          <button className="primary-button form-submit" type="submit" disabled={saving}>
            {saving ? 'Uploading…' : 'Upload document'}
          </button>
        </form>
      </section>

      {error && <p className="api-error" role="alert">{error}</p>}
      {notice && <div className="notice">{notice}</div>}

      <section className="content-card">
        <div className="section-heading">
          <div>
            <h2>Medical records</h2>
            <p>Documents saved for patients.</p>
          </div>
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search records"
            aria-label="Search medical records"
          />
        </div>

        <div className="appointment-list">
          {loading ? (
            <p>Loading records…</p>
          ) : filteredRecords.length === 0 ? (
            <p>No matching records found.</p>
          ) : (
            filteredRecords.map((record) => (
              <div className="appointment-row" key={record.id}>
                <div className="patient-info">
                  <strong>{record.title}</strong>
                  <span>
                    {record.type} · {record.date || 'No document date'}
                  </span>
                  {user.role !== 'patient' && (
                    <span>Patient: {record.patient_name}</span>
                  )}
                  <span>{record.file_name}</span>
                </div>
                <a href={`http://${window.location.hostname}:5000${record.download_url}`}>
                  Download
                </a>
              </div>
            ))  
          )}
        </div>
      </section>
    </>
  )
}