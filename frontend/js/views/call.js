import { ApiError, NetworkError, api } from '../api.js';
import { busy, h, icon, toast } from '../ui.js';

/** A call that ended without a bill: which product and where, so the day's calls can be counted and traced. */
export function callView() {
  const error = h('p', { class: 'error', role: 'alert' });
  const field = (id, label, placeholder) => {
    const input = h('input', { id, type: 'text', placeholder, maxlength: 100, autocomplete: 'off', enterkeyhint: 'next' });
    return { input, el: h('div', { class: 'field big' }, h('label', { for: id, text: label }), input) };
  };
  const product = field('call-product', 'Product', 'e.g. Washing machine');
  const place = field('call-location', 'Location', 'Area or street');
  const save = h('button', { class: 'btn primary', type: 'submit', text: 'Save call, no bill' });
  const form = h('form', { class: 'scroll', novalidate: true }, product.el, place.el, error, save);
  form.onsubmit = (e) => {
    e.preventDefault();
    error.textContent = '';
    if (!product.input.value.trim() || !place.input.value.trim()) {
      error.textContent = 'Enter the product and the location.';
      return;
    }
    busy(save, async () => {
      try {
        await api('/calls', { method: 'POST', body: { product: product.input.value.trim(), location: place.input.value.trim() } });
        toast('Call recorded as done, no bill.');
        location.hash = '#/';
      } catch (err) {
        error.textContent = err instanceof NetworkError ? 'No signal. Try again when you are online.' : err instanceof ApiError ? err.message : 'Could not save. Try again.';
      }
    });
  };
  return h(
    'main',
    { class: 'screen' },
    h(
      'header',
      { class: 'bar' },
      h('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Back', onclick: () => history.back() }, icon('back')),
      h('div', { class: 'titles' }, h('h1', { text: 'Call done, no bill' }), h('span', { class: 'sub', text: 'Counts towards your calls today' })),
    ),
    form,
  );
}
