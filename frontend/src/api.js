const API_BASE = `http://${window.location.hostname}:5000/api`
export async function apiRequest(path, options = {}) {
  const isFormData = options.body instanceof FormData

  const headers = isFormData
    ? { ...options.headers }
    
    : {
        'Content-Type': 'application/json',
        ...options.headers,
      }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: 'include',
    headers,
  })

  const data = await response.json().catch(() => ({}))

  if (!response.ok) {
    throw new Error(data.error || 'The request could not be completed.')
  }

  return data
}