import { useState } from 'react'
import { apiRequest } from '../api'

export default function LoginPage({ onSignedIn }) {
  const [isRegistering, setIsRegistering] = useState(false)
  const [fullName, setFullName] = useState('')
  const [phone, setPhone] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    setBusy(true)

    const details = isRegistering
      ? { full_name: fullName, phone, email, password }
      : { email, password }

    try {
      const result = await apiRequest(
        isRegistering ? '/auth/register' : '/auth/login',
        {
          method: 'POST',
          body: JSON.stringify(details),
        },
      )
      onSignedIn(result.user)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main style={{ maxWidth: 420, margin: '80px auto', padding: 24 }}>
      <h1>MediFlow</h1>
      <p>{isRegistering ? 'Create a patient account' : 'Sign in to continue'}</p>

      <form onSubmit={handleSubmit}>
        {isRegistering && (
          <>
            <label htmlFor="full-name">Full name</label>
            <input
              id="full-name"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              required
              style={{ display: 'block', width: '100%', margin: '8px 0 18px', padding: 10 }}
            />

            <label htmlFor="phone">Phone (optional)</label>
            <input
              id="phone"
              type="tel"
              value={phone}
              onChange={(event) => setPhone(event.target.value)}
              style={{ display: 'block', width: '100%', margin: '8px 0 18px', padding: 10 }}
            />
          </>
        )}

        <label htmlFor="email">Email</label>
        <input
          id="email"
          type="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          required
          style={{ display: 'block', width: '100%', margin: '8px 0 18px', padding: 10 }}
        />

        <label htmlFor="password">Password</label>
        <input
          id="password"
          type="password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          minLength={8}
          required
          style={{ display: 'block', width: '100%', margin: '8px 0 18px', padding: 10 }}
        />

        {error && <p role="alert" style={{ color: 'firebrick' }}>{error}</p>}

        <button type="submit" disabled={busy}>
          {busy
            ? 'Please wait…'
            : isRegistering
              ? 'Create account'
              : 'Sign in'}
        </button>
      </form>

      <p>
        {isRegistering ? 'Already have an account?' : 'Patient new to MediFlow?'}
        {' '}
        <button
          type="button"
          onClick={() => {
            setIsRegistering(!isRegistering)
            setError('')
          }}
        >
          {isRegistering ? 'Sign in' : 'Create patient account'}
        </button>
      </p>
    </main>
  )
}