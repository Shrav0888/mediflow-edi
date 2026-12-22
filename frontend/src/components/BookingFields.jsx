import { useEffect, useState } from 'react'
import { apiRequest } from '../api'
import { dateText } from '../utils'

export default function BookingFields({ doctors }) {
  const [doctor, setDoctor] = useState('')
  const [date, setDate] = useState('')
  const [slot, setSlot] = useState('')
  const [services, setServices] = useState([])
  const [slots, setSlots] = useState([])
  const [loadingSlots, setLoadingSlots] = useState(false)

  useEffect(() => {
    apiRequest('/services')
      .then(setServices)
      .catch(() => {})
  }, [])

  useEffect(() => {
    if (!doctor || !date) {
      setSlots([])
      return undefined
    }

    let active = true
    setLoadingSlots(true)

    apiRequest(`/slots?doctor=${encodeURIComponent(doctor)}&date=${date}`)
      .then((rows) => {
        if (active) setSlots(rows)
      })
      .catch(() => {
        if (active) setSlots([])
      })
      .finally(() => {
        if (active) setLoadingSlots(false)
      })

    return () => {
      active = false
    }
  }, [doctor, date])

  let slotMessage = 'Select a time'
  if (!doctor || !date) slotMessage = 'Pick a doctor and date first'
  else if (loadingSlots) slotMessage = 'Loading slots…'
  else if (slots.length === 0) slotMessage = 'No free slots on this day'

  return (
    <>
      <label>
        Doctor
        <select
          name="doctor"
          required
          value={doctor}
          onChange={(event) => {
            setDoctor(event.target.value)
            setSlot('')
          }}
        >
          <option value="" disabled>Select a doctor</option>
          {doctors.map((name) => (
            <option key={name} value={name}>{name}</option>
          ))}
        </select>
      </label>

      <label>
        Service
        <select name="service_id">
          {services.map((service) => (
            <option key={service.id} value={service.id}>
              {service.name} ({service.duration_minutes} min)
            </option>
          ))}
        </select>
      </label>

      <label>
        Date
        <input
          name="date"
          type="date"
          required
          min={dateText()}
          value={date}
          onChange={(event) => {
            setDate(event.target.value)
            setSlot('')
          }}
        />
      </label>

      <label>
        Time slot
        <select
          name="time"
          required
          value={slot}
          onChange={(event) => setSlot(event.target.value)}
        >
          <option value="" disabled>{slotMessage}</option>
          {slots.map((time) => (
            <option key={time} value={time}>{time}</option>
          ))}
        </select>
      </label>
    </>
  )
}