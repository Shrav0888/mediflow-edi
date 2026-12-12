import { useState } from 'react'
import { apiRequest } from '../api'

export default function LoginPage({ onSignedIn }) {
  const [isRegistering, setIsRegistering] = useState(false)
  const [fullName, setFullName] = useState('')
  const [phone, setPhone] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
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

  function switchMode(registering) {
    setIsRegistering(registering)
    setError('')
  }

  return (
    <main className="login-page">
      <section className="login-card">
        <div className="login-logo">M</div>
        <h1 className="login-title">MediFlow</h1>
        <p className="login-tagline">
          Smart clinic queue and medical records, in one place.
        </p>

        <div className="login-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={!isRegistering}
            className={`login-tab ${!isRegistering ? 'active' : ''}`}
            onClick={() => switchMode(false)}
          >
            Sign in
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={isRegistering}
            className={`login-tab ${isRegistering ? 'active' : ''}`}
            onClick={() => switchMode(true)}
          >
            Create account
          </button>
        </div>

        <form className="login-form" onSubmit={handleSubmit}>
          {isRegistering && (
            <>
              <label className="login-field">
                <span>Full name</span>
                <input
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  placeholder="Your full name"
                  autoComplete="name"
                  required
                />
              </label>

              <label className="login-field">
                <span>Phone (optional)</span>
                <input
                  type="tel"
                  value={phone}
                  onChange={(event) => setPhone(event.target.value)}
                  placeholder="e.g. 9876543210"
                  autoComplete="tel"
                />
              </label>
            </>
          )}

          <label className="login-field">
            <span>Email</span>
            <input
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@example.com"
              autoComplete="email"
              required
            />
          </label>

          <label className="login-field">
            <span>Password</span>
            <div className="login-password">
              <input
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder={isRegistering ? 'At least 8 characters' : 'Your password'}
                autoComplete={isRegistering ? 'new-password' : 'current-password'}
                minLength={8}
                required
              />
              <button
                type="button"
                className="login-show"
                onClick={() => setShowPassword(!showPassword)}
              >
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>
          </label>

          {error && (
            <p className="login-error" role="alert">
              {error}
            </p>
          )}

          <button className="login-submit" type="submit" disabled={busy}>
            {busy
              ? 'Please wait…'
              : isRegistering
                ? 'Create patient account'
                : 'Sign in'}
          </button>
        </form>

        <p className="login-footer">
          {isRegistering
            ? 'Doctor and receptionist accounts are created by the clinic.'
            : 'New patient? Choose Create account above.'}
        </p>
      </section>
    </main>
  )
}