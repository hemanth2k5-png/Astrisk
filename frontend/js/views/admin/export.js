import { ApiError, NetworkError, api } from '../../api.js';
import { saveToDevice } from '../../share.js';
import { addDays, busy, h, monthStart, prevMonth, todayIst } from '../../ui.js';
import { adminShell, dateField } from './shell.js';

export function exportView({ account }) {
  const today = todayIst();
  let start = monthStart(today);
  let end = today;
  const from = dateField('from', 'From', start, (v) => (start = v));
  const to = dateField('to', 'To', end, (v) => (end = v));
  const error = h('p', { class: 'error', role: 'alert' });

  const set = (s, e) => {
    start = s;
    end = e;
    from.input.value = s;
    to.input.value = e;
  };
  const chip = (label, fn) => h('button', { class: 'chip', type: 'button', text: label, onclick: fn });

  const download = h('button', { class: 'btn dark', type: 'button' }, 'Download CSV');
  download.onclick = () =>
    busy(download, async () => {
      error.textContent = '';
      try {
        const res = await api(`/admin/export.csv?start=${start}&end=${end}`, { raw: true });
        saveToDevice(new File([await res.blob()], `astrisk-bills-${start}-${end}.csv`, { type: 'text/csv' }));
      } catch (e) {
        if (!(e instanceof ApiError || e instanceof NetworkError)) throw e;
        error.textContent = e instanceof ApiError ? e.message : 'No signal. Try again when you are online.';
      }
    });

  return adminShell({
    active: 'export',
    title: 'Export',
    sub: 'Download your bills as a spreadsheet',
    account,
    body: h(
      'div',
      { class: 'scroll' },
      h('div', { class: 'grid2' }, from.el, to.el),
      h('div', { class: 'chips' },
        chip('This month', () => set(monthStart(todayIst()), todayIst())),
        chip('Last month', () => { const m = prevMonth(todayIst()); set(m.start, m.end); }),
        chip('3 months', () => set(addDays(todayIst(), -92), todayIst()))),
      error,
      download,
      h('p', { class: 'note left', text: 'One row per bill: number, date, associate, customer, phone, address, machine, items, total, payment mode, status. Cancelled bills are included and marked.' }),
      h('p', { class: 'note left', text: 'Up to 3 months at a time. Keep a copy somewhere safe: it is also an extra backup.' }),
    ),
  });
}
