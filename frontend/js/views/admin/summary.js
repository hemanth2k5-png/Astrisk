import { ApiError, NetworkError, api } from '../../api.js';
import { rupees, toPaise } from '../../money.js';
import { h, monthStart, prevMonth, shortDate, todayIst } from '../../ui.js';
import { adminShell, dateField, rangeChips } from './shell.js';

const state = { range: 'month', start: '', end: '', mode: '' };

function dates() {
  const today = todayIst();
  if (state.range === 'today') return { start: today, end: today };
  if (state.range === 'last') return prevMonth(today);
  if (state.range === 'custom') return { start: state.start || monthStart(today), end: state.end || today };
  return { start: monthStart(today), end: today };
}

export function summaryView({ biz, account }) {
  const body = h('div', { class: 'scroll' });
  const customRow = h('div', { class: 'grid2', hidden: state.range !== 'custom' });
  const from = dateField('from', 'From', dates().start, (v) => { state.start = v; load(); });
  const to = dateField('to', 'To', dates().end, (v) => { state.end = v; load(); });
  customRow.append(from.el, to.el);

  const chips = rangeChips({
    options: [['Today', 'today'], ['This month', 'month'], ['Last month', 'last'], ['Custom', 'custom']],
    cols: 2,
    current: () => state.range,
    onPick: (key) => {
      state.range = key;
      customRow.hidden = key !== 'custom';
      load();
    },
  });
  const modeSel = h('select', { id: 'mode', 'aria-label': 'Payment mode' }, h('option', { value: '', text: 'All payment modes' }), (biz?.payment_modes || []).map((m) => h('option', { value: m, text: m })));
  modeSel.value = state.mode;
  modeSel.onchange = () => { state.mode = modeSel.value; load(); };

  const stat = (label, value) => h('div', { class: 'stat' }, h('span', { class: 'label', text: label }), h('b', { text: String(value) }));
  // A real table, so a screen reader can move across the columns.
  const table = (cols, rows) =>
    h(
      'table',
      { class: 'tbl' },
      h('thead', {}, h('tr', {}, cols.map((c, i) => h('th', { scope: 'col', class: i ? 'num' : null, text: c })))),
      h('tbody', {}, rows.map((r) => h('tr', {}, r.map((c, i) => h('td', { class: i ? 'num' : null, text: String(c) }))))),
    );

  async function load() {
    const { start, end } = dates();
    const params = new URLSearchParams({ start, end });
    if (state.mode) params.set('payment_mode', state.mode);
    try {
      const s = await api(`/admin/summary?${params}`);
      body.replaceChildren(
        h('div', {}, h('span', { class: 'label', text: 'Amount collected' }), h('div', { class: 'big', text: rupees(toPaise(s.amount)) }),
          h('div', { class: 'sub', text: `${shortDate(s.start)} – ${shortDate(s.end)}` }),
          h('div', { class: 'sub', text: `${s.billed} bills, ${s.cancelled} cancelled (left out)` })),
        h('div', { class: 'stats' }, stat('Total calls', s.calls_total), stat('Billed', s.billed), stat('No bill', s.no_bill)),
        h('h2', { class: 'label', text: 'By associate' }),
        s.by_worker.length ? table(['Associate', 'Bills', 'No bill', 'Amount'], s.by_worker.map((w) => [w.name || '—', w.bills, w.no_bill, rupees(toPaise(w.amount))])) : h('p', { class: 'empty', text: 'No work in this period.' }),
        h('h2', { class: 'label', text: 'By payment mode' }),
        s.by_mode.length ? table(['Mode', 'Bills', 'Amount'], s.by_mode.map((m) => [m.mode, m.bills, rupees(toPaise(m.amount))])) : h('p', { class: 'empty', text: 'No bills in this period.' }),
        // A spread, not a bare && : replaceChildren would print a false/null child as the text "null".
        ...(s.payment_mode ? [h('p', { class: 'note left', text: `Money figures are for ${s.payment_mode} only. Call counts are not filtered.` })] : []),
      );
    } catch (e) {
      if (!(e instanceof ApiError || e instanceof NetworkError)) throw e;
      body.replaceChildren(h('p', { class: 'error', role: 'alert', text: e instanceof ApiError ? e.message : 'No signal. Try again when you are online.' }));
    }
  }

  load();
  return adminShell({ active: 'summary', title: 'Summary', sub: 'Worked out from bills and calls when you open it', headerExtra: [chips, customRow, modeSel], body, account });
}

