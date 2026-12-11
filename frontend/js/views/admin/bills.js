import { ApiError, NetworkError, api } from '../../api.js';
import * as drafts from '../../drafts.js';
import { rupees, toPaise } from '../../money.js';
import { addDays, dayLabel, h, icon, timeLabel, todayIst } from '../../ui.js';
import { adminShell, dateField, rangeChips } from './shell.js';

const callDetail = (item) => [item.product, item.location].filter(Boolean).join(' · ');

// Bills saved on this phone that have not reached the server yet (admins can open and fix them).
function draftBlock() {
  const pending = drafts.list();
  if (!pending.length) return [];
  return [
    h(
      'div',
      { class: 'drafts' },
      h('span', { class: 'day', text: `Not synced (${pending.length})` }),
      pending.map((d) =>
        h(
          'div',
          { class: 'item' },
          h(
            'button',
            { class: 'main', type: 'button', onclick: () => (location.hash = `#/draft/${d.client_id}`) },
            h('span', { class: 't', text: d.payload.customer_name }),
            h('span', { class: 'tags' }, h('span', { class: 'badge', text: d.error ? 'Fix needed' : 'Not synced' })),
            h('span', { class: 'd', text: d.error || 'Waiting for signal' }),
          ),
        ),
      ),
    ),
  ];
}

// Remembered while the app is open, so coming back from a bill keeps the filters.
const filters = { range: '7', start: '', end: '', q: '', worker: '', mode: '', cancelled: false };

function dates() {
  const today = todayIst();
  if (filters.range === 'today') return { start: today, end: today };
  if (filters.range === '30') return { start: addDays(today, -29), end: today };
  if (filters.range === 'custom') return { start: filters.start || addDays(today, -6), end: filters.end || today };
  return { start: addDays(today, -6), end: today };
}

export function adminBillsView({ biz, account }) {
  const list = h('div', { class: 'scroll' });
  let timer;
  const reload = () => {
    clearTimeout(timer);
    timer = setTimeout(load, 250);
  };

  const search = h('input', { class: 'search', id: 'q', type: 'search', placeholder: 'Bill no. or customer phone', autocomplete: 'off', value: filters.q });
  search.addEventListener('input', () => {
    filters.q = search.value.trim();
    reload();
  });

  const customRow = h('div', { class: 'grid2', hidden: filters.range !== 'custom' });
  const from = dateField('from', 'From', dates().start, (v) => { filters.start = v; load(); });
  const to = dateField('to', 'To', dates().end, (v) => { filters.end = v; load(); });
  customRow.append(from.el, to.el);

  const chips = rangeChips({
    options: [['Today', 'today'], ['7 days', '7'], ['30 days', '30'], ['Custom', 'custom']],
    cols: 4,
    current: () => filters.range,
    onPick: (key) => {
      filters.range = key;
      customRow.hidden = key !== 'custom';
      load();
    },
  });

  const workerSel = h('select', { id: 'worker', 'aria-label': 'Associate' }, h('option', { value: '', text: 'Associate: All' }));
  workerSel.onchange = () => { filters.worker = workerSel.value; load(); };
  const modeSel = h('select', { id: 'mode', 'aria-label': 'Payment mode' }, h('option', { value: '', text: 'Payment: All' }), (biz?.payment_modes || []).map((m) => h('option', { value: m, text: m })));
  modeSel.value = filters.mode;
  modeSel.onchange = () => { filters.mode = modeSel.value; load(); };
  const cancelled = h('input', { id: 'cancelled', type: 'checkbox' });
  cancelled.checked = filters.cancelled;
  cancelled.onchange = () => { filters.cancelled = cancelled.checked; load(); };

  api('/admin/users').then(({ items }) => {
    for (const u of items) workerSel.append(h('option', { value: u.id, text: u.display_name || u.username }));
    workerSel.value = filters.worker;
  }).catch(() => {});

  function row(item) {
    if (item.type === 'call') {
      return h('div', { class: 'item' }, h('div', { class: 'main' }, h('span', { class: 't', text: 'Call done, no bill' }), h('span', { class: 'd', text: item.worker_name }), callDetail(item) && h('span', { class: 'd', text: callDetail(item) }), h('span', { class: 'd', text: timeLabel(item.created_at) })), h('span', { class: 'd', text: 'No bill' }));
    }
    const gone = item.status === 'cancelled';
    return h(
      'div',
      { class: 'item' },
      h(
        'button',
        { class: 'main', type: 'button', onclick: () => (location.hash = `#/bill/${encodeURIComponent(item.bill_no)}`) },
        h('span', { class: 't', text: item.customer_name }),
        (item.edited || gone) && h('span', { class: 'tags' }, item.edited && h('span', { class: 'badge', text: 'Edited' }), gone && h('span', { class: 'badge', text: 'Cancelled' })),
        h('span', { class: 'd', text: item.bill_no }),
        h('span', { class: 'd', text: `${item.payment_mode}, ${item.worker_name}, ${timeLabel(item.created_at)}` }),
      ),
      h('span', { class: `amt ${gone ? 'strike' : ''}`, text: rupees(toPaise(item.total)) }),
    );
  }

  async function load() {
    const { start, end } = dates();
    const params = new URLSearchParams({ start, end });
    if (filters.q) params.set('q', filters.q);
    if (filters.worker) params.set('worker', filters.worker);
    if (filters.mode) params.set('payment_mode', filters.mode);
    if (filters.cancelled) params.set('include_cancelled', 'true');
    try {
      const { items, truncated } = await api(`/admin/bills?${params}`);
      const parts = draftBlock();
      if (!items.length) parts.push(h('p', { class: 'empty', text: 'Nothing matches these filters.' }));
      let current;
      for (const item of items) {
        if (item.day !== current) {
          current = item.day;
          parts.push(h('span', { class: 'day', text: dayLabel(current) }));
        }
        parts.push(row(item));
      }
      parts.push(h('p', { class: 'note left', text: truncated ? 'Showing the first 500. Narrow the dates or filters.' : `${items.length} in this view` }));
      list.replaceChildren(...parts);
    } catch (e) {
      if (!(e instanceof ApiError || e instanceof NetworkError)) throw e;
      list.replaceChildren(h('p', { class: e instanceof ApiError ? 'error' : 'empty', role: 'alert', text: e instanceof ApiError ? e.message : 'No signal. Try again when you are online.' }));
    }
  }

  load();
  return adminShell({
    active: 'bills',
    title: 'All bills',
    sub: 'Admin',
    account,
    action: h(
      'div',
      { class: 'action-pair' },
      h('button', { class: 'btn primary small', type: 'button', onclick: () => (location.hash = '#/new') }, icon('plus'), 'New bill'),
      h('button', { class: 'btn outline small', type: 'button', onclick: () => (location.hash = '#/call') }, 'No bill'),
    ),
    headerExtra: [
      h('label', { class: 'sr-only', for: 'q', text: 'Search' }),
      search,
      chips,
      customRow,
      h('div', { class: 'row filters' }, workerSel, modeSel),
      h('label', { class: 'check', for: 'cancelled' }, cancelled, 'Show cancelled bills'),
    ],
    body: list,
  });
}
