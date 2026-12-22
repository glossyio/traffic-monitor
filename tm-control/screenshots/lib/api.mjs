// The four API calls that bring the fake unit to a state. Everything else a picture needs is on the page itself.

export const ADMIN = { username: 'gallery', password: 'gallery-pass-123' }
export const VIEWER = { username: 'viewer1', password: 'viewer-pass-123' }

// `request` belongs to a browser context, so a session it gets is the context's too.
async function call(request, base, method, path, data) {
  // The backend's cross-site check wants JSON, and an Origin that matches the Host
  const answer = await request.fetch(base + path, { method, data, headers: { Origin: base } })
  if (!answer.ok()) throw new Error(`${method} ${path} answered ${answer.status()}`)
  return answer
}

export async function claim(request, base, code, who) {
  const { version } = await (await call(request, base, 'GET', '/api/v1/setup/eula')).json()
  await call(request, base, 'POST', '/api/v1/setup/claim', { setup_code: code, ...who, eula_version: version })
}

export const addViewer = (request, base, who) => call(request, base, 'POST', '/api/v1/users', who)

export const signIn = (request, base, who) => call(request, base, 'POST', '/api/v1/auth/login', who)
