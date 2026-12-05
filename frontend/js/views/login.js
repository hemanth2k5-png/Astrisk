import { AuthError, signIn, submitMfa } from '../auth.js';
import { NetworkError } from '../errors.js';
import { busy, h } from '../ui.js';

export function loginView({ biz, notice = '', onDone }) {
  const error = h('p', { class: 'error', role: 'alert' });
  const form = h('form', { novalidate: true });
  let mfa = null;

  function credentials() {
    const user = h('input', { id: 'u', type: 'text', autocomplete: 'username', autocapitalize: 'none', spellcheck: 'false', placeholder: 'ravi.k', required: true });
    const pass = h('input', { id: 'p', type: 'password', autocomplete: 'current-password', placeholder: '••••••••', required: true });
    const btn = h('button', { class: 'btn primary', type: 'submit', text: 'Sign in' });
    form.replaceChildren(
      h('div', { class: 'field big' }, h('label', { for: 'u', text: 'Username' }), user),
      h('div', { class: 'field big' }, h('label', { for: 'p', text: 'Password' }), pass),
      error,
      btn,
      h('p', { class: 'note', text: 'Forgot your password? Ask your admin to reset it.' }),
    );
    form.onsubmit = (e) => {
      e.preventDefault();
      error.textContent = '';
      if (!user.value.trim() || !pass.value) {
        error.textContent = 'Enter your username and password.';
        return;
      }
      busy(btn, async () => {
        try {
          const result = await signIn(user.value.trim(), pass.value);
          if (result.mfa) {
            mfa = result;
            codeStep();
          } else onDone();
        } catch (err) {
          error.textContent = err instanceof AuthError || err instanceof NetworkError ? err.message : 'Sign-in failed. Try again.';
        }
      });
    };
    user.focus?.();
  }

  function codeStep() {
    const code = h('input', { id: 'c', type: 'text', inputmode: 'numeric', autocomplete: 'one-time-code', placeholder: '123456', required: true });
    const btn = h('button', { class: 'btn primary', type: 'submit', text: 'Verify' });
    form.replaceChildren(
      h('p', { class: 'note', text: 'Open your authenticator app and enter the 6-digit code.' }),
      h('div', { class: 'field big' }, h('label', { for: 'c', text: 'Code' }), code),
      error,
      btn,
    );
    form.onsubmit = (e) => {
      e.preventDefault();
      error.textContent = '';
      busy(btn, async () => {
        try {
          await submitMfa(mfa, code.value);
          onDone();
        } catch (err) {
          error.textContent = err instanceof AuthError || err instanceof NetworkError ? err.message : 'Could not verify. Try again.';
        }
      });
    };
    code.focus();
  }

  credentials();
  error.textContent = notice;
  return h(
    'main',
    { class: 'screen login' },
    h('div', { class: 'brand' }, h('span', { class: 'name', text: 'Astrisk' }), h('span', { class: 'client', text: biz?.business_name || '' })),
    h('h2', { text: 'Sign in' }),
    h('p', { text: 'Use the username your admin gave you.' }),
    form,
    h('p', { class: 'credit', text: 'Built by Hemanth Sai C' }),
  );
}
