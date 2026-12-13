// Tiny DOM helpers. Everything is built with createElement/textContent, never
// innerHTML, so customer-supplied text can't inject markup.

import { AuthError, changePassword } from './auth.js';
import { NetworkError } from './errors.js';

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value == null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key === 'text') el.textContent = value;
    else if (key.startsWith('on') && typeof value === 'function') el.addEventListener(key.slice(2), value);
    else if (value === true) el.setAttribute(key, '');
    else el.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    el.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return el;
}

const SVG_NS = 'http://www.w3.org/2000/svg';
const ICONS = {
  back: 'M15 18l-6-6 6-6',
  plus: 'M12 5v14M5 12h14',
  share: 'M4 12v7a1 1 0 001 1h14a1 1 0 001-1v-7M16 6l-4-4-4 4M12 2v13',
  close: 'M6 6l12 12M18 6L6 18',
  bills: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6',
  chart: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  people: 'M9 4.5a3.5 3.5 0 100 7 3.5 3.5 0 000-7zM2.5 20c0-3.5 3-6 6.5-6s6.5 2.5 6.5 6M17 4.5a3.5 3.5 0 010 7M21.5 20c0-2.5-1.5-4.5-3.5-5.5',
  download: 'M12 3v12M7 10l5 5 5-5M4 20h16',
  chevron: 'M6 9l6 6 6-6',
};

export function icon(name) {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('class', 'ic');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(SVG_NS, 'path');
  path.setAttribute('d', ICONS[name]);
  svg.append(path);
  return svg;
}

// One live region lives in index.html for the whole session, so screen readers
// pick up every message. Its text is cleared, never the element itself.
let toastTimer;
const region = () => document.getElementById('toast');

/** Lift the toast above whatever sticks to the bottom (a footbar or the admin tabs). */
export function placeToast() {
  const el = region();
  if (!el) return;
  const bars = [...document.querySelectorAll('#app .footbar, #app .tabs')];
  const top = bars.length ? Math.min(...bars.map((b) => b.getBoundingClientRect().top)) : window.innerHeight;
  el.style.bottom = `${Math.max(16, window.innerHeight - top + 12)}px`;
}

export function toast(message, ms = 4500) {
  const el = region();
  if (!el) return;
  placeToast();
  el.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(clearToast, ms);
}

/**
 * Account button for every signed-in screen: the visible word "Account" and a chevron.
 * The panel names the signed-in person and holds Sign out.
 */
export function accountMenu({ name, onSignOut, panelId, support = null }) {
  const form = changePasswordForm(panelId, () => (form.hidden = true));
  const change = h('button', { class: 'btn outline small auto', type: 'button', text: 'Change password' });
  change.onclick = () => {
    form.hidden = !form.hidden;
    if (!form.hidden) form.querySelector('input')?.focus();
  };
  const panel = h(
    'div',
    { class: 'account-panel', id: panelId, hidden: true },
    h('span', { class: 'note', text: `Signed in as ${name}` }),
    h('div', { class: 'account-actions' }, change, h('button', { class: 'btn outline small auto', type: 'button', text: 'Sign out', onclick: onSignOut })),
    form,
    support && supportLine(support),
  );
  const button = h('button', { class: 'account-btn', type: 'button', 'aria-controls': panelId, 'aria-expanded': 'false' }, h('span', { text: 'Account' }), icon('chevron'));
  button.onclick = () => {
    panel.hidden = !panel.hidden;
    button.setAttribute('aria-expanded', String(!panel.hidden));
  };
  return { button, panel };
}

/** "Need help?" with tap-to-call and tap-to-email links, from the company's settings (never from the repo). */
function supportLine({ phone, email }) {
  const parts = [];
  if (phone) parts.push(h('a', { href: `tel:${phone.replace(/[^\d+]/g, '')}`, text: phone }));
  if (phone && email) parts.push(' or ');
  if (email) parts.push(h('a', { href: `mailto:${email}`, text: email }));
  return h('p', { class: 'note support', 'aria-label': 'Support' }, 'Need help? Contact ', ...parts);
}

function changePasswordForm(id, close) {
  const oldPw = passwordField(`${id}-old`, 'Current password', '', { autocomplete: 'current-password' });
  const newPw = passwordField(`${id}-new`, 'New password', 'At least 10 characters with upper and lower case and a number.');
  const error = h('p', { class: 'error', role: 'alert' });
  const save = h('button', { class: 'btn primary small auto', type: 'submit', text: 'Save new password' });
  const form = h('form', { class: 'account-form', hidden: true, novalidate: true }, oldPw.el, newPw.el, error, save);
  form.onsubmit = (e) => {
    e.preventDefault();
    error.textContent = '';
    if (!oldPw.input.value || !newPw.input.value) {
      error.textContent = 'Enter your current and your new password.';
      return;
    }
    busy(save, async () => {
      try {
        await changePassword(oldPw.input.value, newPw.input.value);
        oldPw.input.value = '';
        newPw.input.value = '';
        close();
        toast('Password changed.');
      } catch (err) {
        error.textContent = err instanceof AuthError || err instanceof NetworkError ? err.message : 'Could not change the password. Try again.';
      }
    });
  };
  return form;
}

export function clearToast() {
  clearTimeout(toastTimer);
  const el = region();
  if (el) el.textContent = '';
}

/** A password box with a Show/Hide button. `autocomplete` is 'current-password' to sign in, 'new-password' to set one. */
export function passwordField(id, label, hint, { autocomplete = 'new-password', big = false } = {}) {
  const hintId = `${id}-hint`;
  const input = h('input', { id, type: 'password', autocomplete, spellcheck: 'false', 'aria-describedby': hint ? hintId : null });
  const toggle = h('button', { class: 'chip', type: 'button', text: 'Show', 'aria-controls': id, 'aria-expanded': 'false' });
  toggle.onclick = () => {
    const showing = input.type === 'text';
    input.type = showing ? 'password' : 'text';
    toggle.textContent = showing ? 'Show' : 'Hide';
    toggle.setAttribute('aria-expanded', String(!showing));
  };
  return { input, el: h('div', { class: big ? 'field big' : 'field' }, h('label', { for: id, text: label }), h('div', { class: 'row' }, input, toggle), hint && h('span', { class: 'sub', id: hintId, text: hint })) };
}

/** Run an async action while a button is disabled, so a double tap can't submit twice. */
export async function busy(button, action) {
  button.disabled = true;
  try {
    return await action();
  } finally {
    button.disabled = false;
  }
}

const IST = 'Asia/Kolkata';
export const todayIst = () => new Date().toLocaleDateString('en-CA', { timeZone: IST });
export const timeLabel = (iso) => new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: IST });
export const dateTimeLabel = (iso) =>
  new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: IST });

export function dayLabel(day) {
  const short = new Date(day + 'T12:00:00Z').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' });
  const today = todayIst();
  if (day === today) return `Today, ${short}`;
  const yesterday = new Date(new Date(today + 'T12:00:00Z').getTime() - 864e5).toISOString().slice(0, 10);
  return day === yesterday ? `Yesterday, ${short}` : short;
}

/** 'YYYY-MM-DD' plus n days (calendar arithmetic, no time zones involved). */
export const addDays = (day, n) => new Date(new Date(day + 'T12:00:00Z').getTime() + n * 864e5).toISOString().slice(0, 10);
export const monthStart = (day) => day.slice(0, 8) + '01';
export const prevMonth = (day) => {
  const end = addDays(monthStart(day), -1);
  return { start: monthStart(end), end };
};
export const shortDate = (day) => new Date(day + 'T12:00:00Z').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
