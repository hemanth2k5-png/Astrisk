import { ApiError, NetworkError, api } from '../../api.js';
import { busy, h, icon, toast } from '../../ui.js';
import { adminShell } from './shell.js';

const problem = (e) => (e instanceof ApiError ? e.message : e instanceof NetworkError ? 'No signal. Try again when you are online.' : null);

function passwordField(id, label, hint) {
  const hintId = `${id}-hint`;
  const input = h('input', { id, type: 'password', autocomplete: 'new-password', spellcheck: 'false', 'aria-describedby': hint ? hintId : null });
  const toggle = h('button', { class: 'chip', type: 'button', text: 'Show', 'aria-controls': id, 'aria-expanded': 'false' });
  toggle.onclick = () => {
    const showing = input.type === 'text';
    input.type = showing ? 'password' : 'text';
    toggle.textContent = showing ? 'Show' : 'Hide';
    toggle.setAttribute('aria-expanded', String(!showing));
  };
  return { input, el: h('div', { class: 'field' }, h('label', { for: id, text: label }), h('div', { class: 'row' }, input, toggle), hint && h('span', { class: 'sub', id: hintId, text: hint })) };
}

export function workersView({ me, account }) {
  const list = h('div', { class: 'scroll flush' });
  let openId = null;

  function actions(u) {
    const self = u.id === me.id;
    if (self) return h('p', { class: 'note left', text: 'This is you. Another admin can reset your password or authenticator.' });
    const err = h('p', { class: 'error', role: 'alert' });
    const run = (button, fn, done) => busy(button, async () => {
      err.textContent = '';
      try {
        await fn();
        toast(done);
        load();
      } catch (e) {
        const msg = problem(e);
        if (!msg) throw e;
        err.textContent = msg;
      }
    });

    const box = h('div', { class: 'actions' });
    const pw = passwordField(`pw-${u.id}`, 'New password', 'At least 10 characters with upper and lower case and a number.');
    pw.el.hidden = true;
    const reset = h('button', { class: 'btn outline small', type: 'button', text: 'Reset password' });
    const confirmReset = h('button', { class: 'btn dark small', type: 'button', text: 'Set this password', hidden: true });
    reset.onclick = () => {
      pw.el.hidden = false;
      confirmReset.hidden = false;
      reset.hidden = true;
      pw.input.focus();
    };
    confirmReset.onclick = () => run(confirmReset, () => api(`/admin/users/${u.id}/password`, { method: 'POST', body: { password: pw.input.value } }), 'Password changed. They are signed out everywhere.');

    const toggle = h('button', { class: `btn small ${u.active ? 'danger' : 'outline'}`, type: 'button', text: u.active ? 'Switch off' : 'Switch on' });
    toggle.onclick = () => {
      if (u.active && !confirm(`Switch off ${u.display_name}? They are signed out within minutes. Their bills stay.`)) return;
      run(toggle, () => api(`/admin/users/${u.id}/${u.active ? 'revoke' : 'restore'}`, { method: 'POST' }), u.active ? 'Switched off.' : 'Switched on.');
    };
    box.append(h('div', { class: 'btn-row' }, reset, toggle), pw.el, confirmReset);
    if (u.role === 'admin') {
      const mfa = h('button', { class: 'btn outline small', type: 'button', text: 'Reset authenticator' });
      mfa.onclick = () => {
        if (!confirm(`Reset the authenticator for ${u.display_name}? They must set it up again before they can see any data.

If the phone was lost, reset their password too: anyone who knows the password could otherwise set up a new authenticator.`)) return;
        run(mfa, () => api(`/admin/users/${u.id}/reset-authenticator`, { method: 'POST' }), 'Authenticator reset.');
      };
      box.append(mfa);
    }
    box.append(err);
    return box;
  }

  function row(u) {
    const role = u.role === 'worker' ? 'associate' : u.role;
    const mfa = u.role === 'admin' ? (u.authenticator ? 'authenticator on' : 'authenticator not set up') : null;
    const open = openId === u.id;
    const main = h(
      'button',
      { class: 'main', type: 'button', 'aria-expanded': String(open) },
      h('span', { class: 't', text: u.display_name || u.username }),
      !u.active && h('span', { class: 'tags' }, h('span', { class: 'badge rust', text: 'Switched off' })),
      h('span', { class: 'd', text: u.username }),
      h('span', { class: 'd', text: [role, mfa].filter(Boolean).join(', ') }),
    );
    main.onclick = () => {
      openId = open ? null : u.id;
      load();
    };
    return h('div', { class: 'item col' }, main, open && actions(u));
  }

  async function load() {
    try {
      const { items } = await api('/admin/users');
      list.replaceChildren(...items.map(row));
    } catch (e) {
      const msg = problem(e);
      if (!msg) throw e;
      list.replaceChildren(h('p', { class: 'error', role: 'alert', text: msg }));
    }
  }

  load();
  return adminShell({
    active: 'workers',
    title: 'Associates',
    sub: 'Add, reset or switch off accounts',
    account,
    action: h('button', { class: 'btn primary small auto', type: 'button', onclick: () => (location.hash = '#/workers/new') }, icon('plus'), 'Add associate'),
    body: list,
  });
}

export function addWorkerView() {
  const err = h('p', { class: 'error', role: 'alert' });
  const name = h('input', { id: 'dn', type: 'text', autocomplete: 'off', placeholder: 'Full name' });
  const user = h('input', { id: 'un', type: 'text', autocomplete: 'off', autocapitalize: 'none', spellcheck: 'false', placeholder: 'e.g. ravi' });
  const pw = passwordField('npw', 'Password', 'Tell them in person; they cannot reset it themselves.');
  const save = h('button', { class: 'btn dark', type: 'button', text: 'Create associate' });
  save.onclick = () =>
    busy(save, async () => {
      err.textContent = '';
      if (!name.value.trim() || !user.value.trim() || !pw.input.value) {
        err.textContent = 'Fill in all three fields.';
        return;
      }
      try {
        const made = await api('/admin/users', { method: 'POST', body: { display_name: name.value, username: user.value, password: pw.input.value } });
        toast(`${name.value.trim()} can sign in as ${made.username}.`);
        location.hash = '#/workers';
      } catch (e) {
        const msg = problem(e);
        if (!msg) throw e;
        err.textContent = msg;
      }
    });
  return h(
    'main',
    { class: 'screen' },
    h('header', { class: 'bar' },
      h('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Back', onclick: () => (location.hash = '#/workers') }, icon('back')),
      h('div', { class: 'titles' }, h('h1', { text: 'Add associate' }), h('span', { class: 'sub', text: 'They sign in with these details' }))),
    h('div', { class: 'scroll' },
      h('div', { class: 'field' }, h('label', { for: 'dn', text: 'Name on bills' }), name),
      h('div', { class: 'field' }, h('label', { for: 'un', text: 'Username' }), user, h('span', { class: 'sub', text: 'Letters, numbers, dot, dash. Your company code is added in front.' })),
      pw.el, err, save),
  );
}
