// Offline drafts. A bill that can't be saved (no signal) is kept on the phone
// and sent later. Each draft carries a client_id, so a retry after a dropped
// connection can never create a second bill.

import { session } from './auth.js';
import { ApiError, NetworkError, api } from './api.js';

const key = () => `astrisk.drafts.${session()?.sub}`;

export function list() {
  try {
    return JSON.parse(localStorage.getItem(key())) || [];
  } catch {
    return [];
  }
}

function write(drafts) {
  localStorage.setItem(key(), JSON.stringify(drafts));
}

export const get = (id) => list().find((d) => d.client_id === id);

export function save(draft) {
  const drafts = list().filter((d) => d.client_id !== draft.client_id);
  drafts.push(draft);
  write(drafts);
}

export function remove(id) {
  write(list().filter((d) => d.client_id !== id));
}

let syncing = false;

/** Send every draft. Stops quietly if offline; marks drafts the server rejects. */
export async function syncAll() {
  if (syncing) return { sent: 0, failed: 0 };
  syncing = true;
  let sent = 0;
  let failed = 0;
  try {
    for (const draft of list()) {
      try {
        await api('/bills', { method: 'POST', body: { ...draft.payload, client_id: draft.client_id } });
        remove(draft.client_id);
        sent += 1;
      } catch (e) {
        if (e instanceof NetworkError) break;
        if (e instanceof ApiError) {
          save({ ...draft, error: e.message });
          failed += 1;
        } else {
          throw e;
        }
      }
    }
  } finally {
    syncing = false;
  }
  return { sent, failed };
}
