import { useEffect, useState } from 'react'
import { apiRequest } from '../api'

export default function ServicesPage() {
  const [services, setServices] = useState([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true

    apiRequest('/services?all=1')
      .then((rows) => {
        if (active) setServices(rows)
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

  async function addService(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)

    setSaving(true)
    setError('')
    setNotice('')

    try {
      const created = await apiRequest('/services', {
        method: 'POST',
        body: JSON.stringify({
          name: data.get('name').trim(),
          duration_minutes: Number(data.get('duration_minutes')),
        }),
      })

      setServices((current) =>
        [...current, created].sort((a, b) => a.name.localeCompare(b.name)),
      )
      setNotice(`${created.name} added.`)
      form.reset()
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setSaving(false)
    }
  }

  async function updateService(id, changes) {
    setError('')
    setNotice('')

    try {
      const updated = await apiRequest(`/services/${id}`, {
        method: 'PATCH',
        body: JSON.stringify(changes),
      })
      setServices((current) =>
        current.map((service) => (service.id === id ? updated : service)),
      )
      setNotice('Service updated.')
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  function saveDuration(event, id) {
    event.preventDefault()
    const minutes = Number(new FormData(event.currentTarget).get('duration_minutes'))
    updateService(id, { duration_minutes: minutes })
  }

  return (
    <>
      {error && <p className="api-error" role="alert">{error}</p>}
      {notice && <div className="notice">{notice}</div>}

      <section className="booking-panel">
        <div className="section-heading">
          <div>
            <h2>Add a service</h2>
            <p>Each visit type has its own time, which sets the wait estimate.</p>
          </div>
        </div>

        <form className="booking-form" onSubmit={addService}>
          <label>
            Service name
            <input name="name" required maxLength={100} placeholder="e.g. Blood test" />
          </label>
          <label>
            Time needed (minutes)
            <input name="duration_minutes" type="number" min="1" max="480" required defaultValue="10" />
          </label>
          <button className="primary-button form-submit" type="submit" disabled={saving}>
            {saving ? 'Saving…' : 'Add service'}
          </button>
        </form>
      </section>

      <section className="content-card">
        <div className="section-heading">
          <div>
            <h2>Services</h2>
            <p>Deactivated services no longer appear in booking forms.</p>
          </div>
        </div>

        {loading ? (
          <p>Loading services…</p>
        ) : services.length === 0 ? (
          <p>No services yet.</p>
        ) : (
          services.map((service) => (
            <form
              className="service-row"
              key={`${service.id}-${service.duration_minutes}`}
              onSubmit={(event) => saveDuration(event, service.id)}
            >
              <div className="service-name">
                <strong>{service.name}</strong>
                <span>{service.is_active ? 'Active' : 'Inactive'}</span>
              </div>
              <label className="service-minutes">
                <input
                  name="duration_minutes"
                  type="number"
                  min="1"
                  max="480"
                  defaultValue={service.duration_minutes}
                />
                <span>min</span>
              </label>
              <button type="submit" className="text-button">Save</button>
              <button
                type="button"
                className={`status-pill ${service.is_active ? 'waiting' : 'completed'}`}
                onClick={() => updateService(service.id, { is_active: !service.is_active })}
              >
                {service.is_active ? 'Deactivate' : 'Activate'}
              </button>
            </form>
          ))
        )}
      </section>
    </>
  )
}