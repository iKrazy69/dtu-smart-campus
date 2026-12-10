import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, errorMessage, getAccessToken, setAccessToken, setSessionExpiredHandler } from './client.js'

function respond(config, status, data) {
  const response = { data, status, statusText: String(status), headers: {}, config }
  if (status >= 400) {
    const error = new Error(`HTTP ${status}`)
    error.config = config
    error.response = response
    return Promise.reject(error)
  }
  return Promise.resolve(response)
}

afterEach(() => {
  setAccessToken(null)
  api.defaults.adapter = undefined
})

describe('API client', () => {
  it('adds the access token to requests', async () => {
    setAccessToken('abc')
    const seen = []
    api.defaults.adapter = (config) => {
      seen.push(config.headers.Authorization)
      return respond(config, 200, { ok: true })
    }
    await api.get('/anything')
    expect(seen).toEqual(['Bearer abc'])
  })

  it('refreshes once on 401 and retries every waiting request', async () => {
    setAccessToken('old')
    let refreshes = 0
    api.defaults.adapter = (config) => {
      if (config.url === '/auth/refresh') {
        refreshes += 1
        return respond(config, 200, { access_token: 'new', user: {} })
      }
      if (config.headers.Authorization === 'Bearer old') return respond(config, 401, {})
      return respond(config, 200, { url: config.url })
    }
    const results = await Promise.all([api.get('/a'), api.get('/b'), api.get('/c')])
    expect(results.map((r) => r.data.url)).toEqual(['/a', '/b', '/c'])
    expect(refreshes).toBe(1)
    expect(getAccessToken()).toBe('new')
  })

  it('reports an expired session when the refresh fails', async () => {
    setAccessToken('old')
    const expired = vi.fn()
    setSessionExpiredHandler(expired)
    api.defaults.adapter = (config) => respond(config, 401, {})
    await expect(api.get('/a')).rejects.toThrow('HTTP 401')
    expect(expired).toHaveBeenCalledOnce()
    expect(getAccessToken()).toBeNull()
  })
})

describe('errorMessage', () => {
  it('uses the API message', () => {
    const error = { response: { data: { error: { code: 'conflict', message: 'Slot taken' } } } }
    expect(errorMessage(error)).toBe('Slot taken')
  })

  it('names the field for validation errors', () => {
    const error = {
      response: { data: { error: { code: 'validation_error', message: 'Invalid', details: [{ loc: ['body', 'purpose'], msg: 'too short' }] } } },
    }
    expect(errorMessage(error)).toBe('purpose: too short')
  })

  it('falls back to a generic message', () => {
    expect(errorMessage({}, 'Oops')).toBe('Oops')
  })
})
