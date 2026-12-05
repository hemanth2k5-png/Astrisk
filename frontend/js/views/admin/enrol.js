import { AuthError, finishEnrol, session, startEnrol } from '../../auth.js';
import { NetworkError } from '../../errors.js';
import { busy, h } from '../../ui.js';

/** Shown to an admin who has no authenticator yet. Nothing else works until this is done. */
export function enrolView({ biz, onDone, onSignOut }) {
  const keyBox = h('div', { class: 'key', 'aria-live': 'polite', text: 'Getting your key…' });
  const link = h('a', { class: 'center', hidden: true, text: 'Open in authenticator app' });
  const err = h('p', { class: 'error', role: 'alert' });
  const code = h('input', { id: 'code', type: 'text', inputmode: 'numeric', autocomplete: 'one-time-code', placeholder: '123456' });
  const go = h('button', { class: 'btn dark', type: 'button', text: 'Turn on', disabled: true });

  startEnrol()
    .then((secret) => {
      keyBox.textContent = secret.match(/.{1,4}/g).join(' ');
      const account = encodeURIComponent(session()?.username || 'admin');
      const issuer = encodeURIComponent(biz?.business_name || 'Astrisk');
      link.href = `otpauth://totp/${issuer}:${account}?secret=${secret}&issuer=${issuer}`;
      link.hidden = false;
      go.disabled = false;
    })
    .catch((e) => {
      keyBox.textContent = '';
      err.textContent = e instanceof NetworkError || e instanceof AuthError ? e.message : 'Could not get a key. Reload and try again.';
    });

  go.onclick = () =>
    busy(go, async () => {
      err.textContent = '';
      if (!/^\d{6}$/.test(code.value.replace(/\s/g, ''))) {
        err.textContent = 'Enter the 6-digit code from the app.';
        return;
      }
      try {
        await finishEnrol(code.value);
        onDone();
      } catch (e) {
        err.textContent = e instanceof NetworkError || e instanceof AuthError ? e.message : 'Could not turn it on. Try again.';
      }
    });

  const step = (n, ...children) => h('div', { class: 'step' }, h('b', { text: n }), h('span', {}, ...children));
  return h(
    'main',
    { class: 'screen' },
    h('header', { class: 'bar' }, h('div', { class: 'titles' }, h('h1', { text: 'Set up your authenticator' }), h('span', { class: 'sub', text: 'Admins sign in with a password and a 6-digit code' }))),
    h(
      'div',
      { class: 'scroll' },
      step('1', 'Install a free authenticator app (Google Authenticator, Microsoft Authenticator, Authy).'),
      step('2', 'In the app, add an account with this key, or tap the link on your phone.'),
      keyBox,
      link,
      step('3', 'Enter the 6-digit code the app shows.'),
      h('div', { class: 'field' }, h('label', { for: 'code', text: 'Code' }), code),
      err,
      go,
      h('button', { class: 'btn outline small', type: 'button', text: 'Sign out', onclick: onSignOut }),
    ),
  );
}
