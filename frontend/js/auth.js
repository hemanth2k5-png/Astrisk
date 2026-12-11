// Sign-in against Cognito's username/password flow, called directly from the
// browser (no SDK, no build step). Tokens live in localStorage: acceptable for
// this app's threat model; a strict CSP (set in CloudFront) limits XSS risk.

import { NetworkError } from './errors.js';

const KEY = 'astrisk.session';
const CONFIG_KEY = 'astrisk.config';
let cfg;

export class AuthError extends Error {}

/** Site settings (API address, sign-in client). The last good copy is kept on the phone, so a failed
 *  or odd response (a dropped connection during a reload) does not stop the app from starting. */
export async function loadConfig() {
  try {
    const res = await fetch('config.json', { cache: 'no-store' });
    if (!res.ok) throw new Error(`config.json ${res.status}`);
    cfg = await res.json();
    if (!cfg?.api_url || !cfg?.client_id) throw new Error('config.json is incomplete');
    localStorage.setItem(CONFIG_KEY, JSON.stringify(cfg));
  } catch (e) {
    const kept = JSON.parse(localStorage.getItem(CONFIG_KEY) || 'null');
    if (!kept) throw e;
    cfg = kept;
  }
  return cfg;
}
export const config = () => cfg;

async function idp(target, body) {
  let res;
  try {
    res = await fetch(`https://cognito-idp.${cfg.region}.amazonaws.com/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-amz-json-1.1', 'X-Amz-Target': `AWSCognitoIdentityProviderService.${target}` },
      body: JSON.stringify(body),
    });
  } catch {
    throw new NetworkError('No signal. Check your internet connection and try again.');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const code = (data.__type || '').split('#').pop();
    const message = {
      NotAuthorizedException: 'Wrong username or password, or the account is switched off.',
      UserNotFoundException: 'Wrong username or password, or the account is switched off.',
      PasswordResetRequiredException: 'Your password was reset. Ask your admin for the new one.',
      CodeMismatchException: 'That code is not right. Try the next one.',
      ExpiredCodeException: 'That code has expired. Try the next one.',
      TooManyRequestsException: 'Too many attempts. Wait a minute and try again.',
      LimitExceededException: 'Too many attempts. Wait a minute and try again.',
      InvalidPasswordException: 'The new password needs at least 10 characters, with upper and lower case letters and a number.',
    }[code];
    throw Object.assign(new AuthError(message || 'Sign-in failed. Try again.'), { code });
  }
  return data;
}

function decode(jwt) {
  const part = jwt.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
  return JSON.parse(atob(part.padEnd(part.length + ((4 - (part.length % 4)) % 4), '=')));
}

function store(result, previous = {}) {
  const claims = decode(result.AccessToken);
  const session = {
    access: result.AccessToken,
    refresh: result.RefreshToken || previous.refresh, // refresh calls don't return a new one
    exp: claims.exp * 1000,
    sub: claims.sub,
    username: claims.username,
  };
  localStorage.setItem(KEY, JSON.stringify(session));
  return session;
}

export function session() {
  try {
    return JSON.parse(localStorage.getItem(KEY));
  } catch {
    return null;
  }
}

/** Step 1. Returns {done:true} or {mfa:true, session} when a TOTP code is needed. */
export async function signIn(username, password) {
  const data = await idp('InitiateAuth', {
    AuthFlow: 'USER_PASSWORD_AUTH',
    ClientId: cfg.client_id,
    AuthParameters: { USERNAME: username, PASSWORD: password },
  });
  if (data.AuthenticationResult) {
    store(data.AuthenticationResult);
    return { done: true };
  }
  if (data.ChallengeName === 'SOFTWARE_TOKEN_MFA') return { mfa: true, challenge: data.Session, username };
  throw new AuthError('This account needs to be set up by an admin before it can sign in.');
}

/** Change the signed-in person's own password. Cognito checks the current one and the new one's rules. */
export async function changePassword(previous, proposed) {
  const token = await accessToken();
  try {
    await idp('ChangePassword', { PreviousPassword: previous, ProposedPassword: proposed, AccessToken: token });
  } catch (e) {
    if (e instanceof AuthError && e.code === 'NotAuthorizedException') throw new AuthError('Your current password is not right.');
    if (e instanceof AuthError && e.code === 'InvalidParameterException') throw new AuthError('The new password needs at least 10 characters, with upper and lower case letters and a number.');
    throw e;
  }
}

/** Step 2 for admins. */
export async function submitMfa({ challenge, username }, code) {
  const data = await idp('RespondToAuthChallenge', {
    ClientId: cfg.client_id,
    ChallengeName: 'SOFTWARE_TOKEN_MFA',
    Session: challenge,
    ChallengeResponses: { USERNAME: username, SOFTWARE_TOKEN_MFA_CODE: code.replace(/\s/g, '') },
  });
  store(data.AuthenticationResult);
}

let refreshing;
export function refresh() {
  refreshing ??= (async () => {
    const current = session();
    if (!current?.refresh) throw new AuthError('Please sign in again.');
    try {
      const data = await idp('InitiateAuth', {
        AuthFlow: 'REFRESH_TOKEN_AUTH',
        ClientId: cfg.client_id,
        AuthParameters: { REFRESH_TOKEN: current.refresh },
      });
      return store(data.AuthenticationResult, current);
    } catch (e) {
      // Offline is not the same as revoked: only a real rejection ends the session.
      if (e.code) clearSession();
      throw e;
    }
  })().finally(() => (refreshing = null));
  return refreshing;
}

/** A token with at least a minute left, refreshing if needed. */
export async function accessToken() {
  const current = session();
  if (!current) throw new AuthError('Please sign in.');
  if (current.exp - Date.now() > 60_000) return current.access;
  return (await refresh()).access;
}

export function clearSession() {
  localStorage.removeItem(KEY);
}

export async function signOut() {
  const current = session();
  clearSession();
  if (current?.refresh) {
    try {
      await idp('RevokeToken', { ClientId: cfg.client_id, Token: current.refresh });
    } catch {
      /* best effort: the token also expires on its own */
    }
  }
}

/**
 * Admin set-up, step 1: the secret key to type or scan into an authenticator app.
 * Every request to Cognito for a key replaces the previous one, so the key is kept for
 * this tab session: if the phone reloads the page while the admin is in the authenticator
 * app, the key they added still matches.
 */
let enrolRequest;
export function startEnrol() {
  const key = `astrisk.enrol.${session()?.sub}`;
  const kept = sessionStorage.getItem(key);
  if (kept) return Promise.resolve(kept);
  // The router can render this screen twice in a row; two requests would issue two keys,
  // and the second silently replaces the first.
  enrolRequest ??= (async () => {
    const data = await idp('AssociateSoftwareToken', { AccessToken: await accessToken() });
    sessionStorage.setItem(key, data.SecretCode);
    return data.SecretCode;
  })().finally(() => (enrolRequest = null));
  return enrolRequest;
}

/** Step 2: prove the app works with a code, then make it required at every sign-in. */
export async function finishEnrol(code) {
  const token = await accessToken();
  const wrong = new AuthError('That code is not right. If you added a key earlier, delete it in your app and add the one shown here.');
  try {
    const res = await idp('VerifySoftwareToken', { AccessToken: token, UserCode: code.replace(/\s/g, ''), FriendlyDeviceName: 'Authenticator' });
    if (res.Status !== 'SUCCESS') throw wrong;
  } catch (e) {
    if (e.code === 'EnableSoftwareTokenMFAException' || e.code === 'CodeMismatchException') throw wrong;
    throw e;
  }
  await idp('SetUserMFAPreference', { AccessToken: token, SoftwareTokenMfaSettings: { Enabled: true, PreferredMfa: true } });
  sessionStorage.removeItem(`astrisk.enrol.${session()?.sub}`);
}
