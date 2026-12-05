import { ApiError, NetworkError, api } from '../api.js';
import * as drafts from '../drafts.js';
import { rupees, toPaise } from '../money.js';
import { sharePdf } from '../share.js';
import { busy, dayLabel, h, icon, timeLabel, toast } from '../ui.js';

const paise = (s) => toPaise(s);

export function historyView({ user, biz, onSignOut }) {
  let kind = 'all';
  let q = '';
  let timer;
  const list = h('div', { class: 'scroll' });
  const search = h('input', { class: 'search', type: 'search', id: 'q', placeholder: 'Search name, phone or bill no.', autocomplete: 'off' });
  const menu = h('div', { class: 'row spread', hidden: true }, h('span', { class: 'note', text: 'Signed in as ' + (user.name || user.id) }), h('button', { class: 'btn outline small auto', type: 'button', text: 'Sign out', onclick: onSignOut }));

  const chip = (label, value) => {
    const b = h('button', { class: 'chip', type: 'button', 'aria-pressed': String(kind === value), text: label });
    b.onclick = () => {
      kind = value;
      chips.querySelectorAll('.chip').forEach((c) => c.setAttribute('aria-pressed', String(c === b)));
      load();
    };
    return b;
  };
  const chips = h('div', { class: 'chips' }, chip('All', 'all'), chip('Bills', 'bill'), chip('No bill', 'call'));

  search.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      q = search.value.trim();
      load();
    }, 300);
  });

  function draftRow(d) {
    const total = (d.payload.items || []).reduce((sum, i) => sum + paise(i.amount), 0);
    return h(
      'div',
      { class: 'item' },
      h(
        'button',
        { class: 'main', type: 'button', onclick: () => (location.hash = `#/draft/${d.client_id}`) },
        h('span', { class: 't' }, d.payload.customer_name, h('span', { class: `badge ${d.error ? 'warn' : ''}`, text: d.error ? 'FIX NEEDED' : 'NOT SYNCED' })),
        h('span', { class: 'd', text: d.error || `${d.payload.payment_mode} · waiting for signal` }),
      ),
      h('span', { class: 'amt', text: rupees(total) }),
      h('span', { class: 'spacer44' }),
    );
  }

  function billRow(item) {
    const share = h('button', { class: 'icon-btn rust', type: 'button', 'aria-label': `Share bill ${item.bill_no}` }, icon('share'));
    share.onclick = () =>
      busy(share, async () => {
        try {
          await sharePdf(item.bill_no);
        } catch (e) {
          toast(e instanceof NetworkError ? 'No signal. Try again when you are online.' : e.message);
        }
      });
    return h(
      'div',
      { class: 'item' },
      h(
        'button',
        { class: 'main', type: 'button', onclick: () => (location.hash = `#/bill/${encodeURIComponent(item.bill_no)}`) },
        h('span', { class: 't' }, item.customer_name, item.edited && h('span', { class: 'badge', text: 'EDITED' })),
        h('span', { class: 'd', text: `${item.bill_no} · ${item.payment_mode} · ${timeLabel(item.created_at)}` }),
      ),
      h('span', { class: 'amt', text: rupees(paise(item.total)) }),
      share,
    );
  }

  const callRow = (item) =>
    h('div', { class: 'item' }, h('div', { class: 'main' }, h('span', { class: 't', text: 'Call done, no bill' }), h('span', { class: 'd', text: timeLabel(item.created_at) })), h('span', { class: 'd', text: '—' }), h('span', { class: 'spacer44' }));

  async function load() {
    const pending = !q && kind !== 'call' ? drafts.list() : [];
    const parts = [];
    if (pending.length) {
      const sync = h('button', { class: 'chip', type: 'button', text: 'Sync now' });
      sync.onclick = () =>
        busy(sync, async () => {
          const r = await drafts.syncAll().catch(() => ({ sent: 0, failed: 0 }));
          toast(r.sent ? `${r.sent} bill${r.sent > 1 ? 's' : ''} synced.` : 'Could not sync yet. Check your signal.');
          load();
        });
      parts.push(h('div', { class: 'drafts' }, h('div', { class: 'row spread' }, h('span', { class: 'day', text: `Not synced (${pending.length})` }), sync), pending.map(draftRow)));
    }
    try {
      const params = new URLSearchParams({ kind });
      if (q) params.set('q', q);
      const { items } = await api(`/bills?${params}`);
      if (!items.length && !pending.length) {
        parts.push(h('p', { class: 'empty', text: q ? 'Nothing matches that search.' : 'No work in the last 30 days. Tap New bill to start.' }));
      }
      let currentDay;
      for (const item of items) {
        if (item.day !== currentDay) {
          currentDay = item.day;
          parts.push(h('span', { class: 'day', text: dayLabel(currentDay) }));
        }
        parts.push(item.type === 'call' ? callRow(item) : billRow(item));
      }
      if (items.length && !q) parts.push(h('p', { class: 'note', text: 'Showing the last 30 days. Search finds older bills.' }));
    } catch (e) {
      if (e instanceof NetworkError) parts.push(h('p', { class: 'empty', text: 'No signal. Saved drafts are shown above; the rest loads when you are online.' }));
      else if (e instanceof ApiError) parts.push(h('p', { class: 'error', text: e.message }));
      else throw e;
    }
    list.replaceChildren(...parts);
  }

  const initials = (user.name || user.id || '?').split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase();
  const avatar = h('button', { class: 'avatar', type: 'button', 'aria-label': 'Account', text: initials, onclick: () => (menu.hidden = !menu.hidden) });

  const noBill = h('button', { class: 'btn outline', type: 'button', text: 'No bill' });
  noBill.onclick = () =>
    busy(noBill, async () => {
      try {
        await api('/calls', { method: 'POST' });
        toast('Call recorded as done, no bill.');
        load();
      } catch (e) {
        toast(e instanceof NetworkError ? 'No signal. Try again when you are online.' : e.message);
      }
    });

  load();
  return h(
    'main',
    { class: 'screen' },
    h(
      'header',
      { class: 'bar tall' },
      h('div', { class: 'row spread' }, h('div', { class: 'titles' }, h('h1', { text: 'My work' }), h('span', { class: 'sub', text: [user.name, biz?.business_name].filter(Boolean).join(' · ') })), avatar),
      menu,
      h('label', { class: 'sr-only', for: 'q', text: 'Search' }),
      search,
      chips,
    ),
    list,
    h('div', { class: 'footbar' }, h('button', { class: 'btn primary', type: 'button', onclick: () => (location.hash = '#/new') }, icon('plus'), 'New bill'), noBill),
  );
}
