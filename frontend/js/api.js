import { AuthError, accessToken, clearSession, config, refresh } from './auth.js';
import { NetworkError } from './errors.js';

export { NetworkError };
export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function describe(status, data) {
  if (Array.isArray(data?.detail)) {
    return data.detail.map((d) => `${(d.loc || []).filter((p) => p !== 'body').join(' ')}: ${d.msg.replace(/^Value error, /, '')}`).join('; ');
  }
  if (typeof data?.detail === 'string') return data.detail;
  return `Request failed (${status})`;
}

async function send(path, { method, body, token }) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  try {
    return await fetch(config().api_url + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new NetworkError('No signal');
  }
}

/** Authenticated call. Returns parsed JSON, or the Response when `raw` is set (PDFs). */
export async function api(path, { method = 'GET', body, raw = false } = {}) {
  let res = await send(path, { method, body, token: await accessToken() });
  if (res.status === 401) {
    res = await send(path, { method, body, token: (await refresh()).access });
  }
  if (res.status === 401) {
    clearSession();
    throw new AuthError('Please sign in again.');
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    if (res.status === 403 && data?.detail === 'account is not active') {
      clearSession(); // switched off by an admin: a valid token no longer helps
      throw new AuthError('Your access was switched off. Ask your admin.');
    }
    if (res.status === 403 && data?.detail === 'authenticator_required') {
      dispatchEvent(new Event('astrisk:enrol')); // an admin without an authenticator: the app shows the set-up screen
      throw new ApiError(403, 'Set up your authenticator first.');
    }
    throw new ApiError(res.status, describe(res.status, data));
  }
  return raw ? res : res.json();
}

/** Unauthenticated: business name and payment modes for the login screen and form. */
export async function publicConfig() {
  const res = await send('/config', { method: 'GET' });
  if (!res.ok) throw new ApiError(res.status, 'config unavailable');
  return res.json();
}
