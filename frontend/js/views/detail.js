import { ApiError, NetworkError, api } from '../api.js';
import { rupees, toPaise } from '../money.js';
import { downloadPdf, printPdf, sharePdf } from '../share.js';
import { busy, dateTimeLabel, h, icon, toast } from '../ui.js';

export async function loadBill(billNo, { admin = false } = {}) {
  return api(`${admin ? '/admin/bills' : '/bills'}/${encodeURIComponent(billNo)}`);
}

/** One bill. Associates can read and share their own; only admins edit or cancel a saved bill. */
export function detailView({ biz, bill, admin = false }) {
  const base = admin ? '/admin/bills' : '/bills';
  const cancelled = bill.status === 'cancelled';
  const act = (fn) => (e) =>
    busy(e.currentTarget, async () => {
      try {
        await fn(bill.bill_no, base);
      } catch (err) {
        toast(err instanceof NetworkError ? 'No signal. Try again when you are online.' : err.message);
      }
    });

  const kv = [
    ['Customer', bill.customer_name],
    ['Phone', bill.phone],
    ['Address', [bill.address, bill.pin_code].filter(Boolean).join(', ') || '—'],
    ['Model', bill.machine_model || '—'],
    ['Serial no.', bill.machine_serial || '—'],
    ['Customer ID', bill.customer_id || '—'],
    ['Purchased', bill.purchase_date || '—'],
    ['Payment', bill.payment_mode],
    ['Attended by', bill.worker_name || '—'],
  ];

  const logBox = h('div', { class: 'log' });
  if (bill.edited || cancelled) {
    api(`${base}/${encodeURIComponent(bill.bill_no)}/log`)
      .then(({ items }) => {
        logBox.replaceChildren(
          h('h2', { class: 'label', text: 'Edit history' }),
          ...items.map((e) =>
            h('div', { class: 'entry' }, h('div', { class: 'when', text: dateTimeLabel(e.at) }), h('div', { class: 'when', text: `By ${e.by_name || 'unknown'}` }), h('div', { text: describe(e) })),
          ),
        );
      })
      .catch((e) => {
        if (!(e instanceof ApiError || e instanceof NetworkError)) throw e;
      });
  }

  const adminExtras = [];
  if (admin && !cancelled) {
    const confirmBox = h('div', { class: 'warn', hidden: true, role: 'alertdialog', 'aria-label': 'Confirm cancel' });
    const open = h('button', { class: 'btn danger small', type: 'button', text: 'Cancel bill' });
    const yes = h('button', { class: 'btn primary small', type: 'button', text: 'Yes, cancel it' });
    const no = h('button', { class: 'btn outline small', type: 'button', text: 'Keep it' });
    confirmBox.append(
      h('b', { text: `Cancel bill ${bill.bill_no}?` }),
      h('span', { text: 'It stays on record but is hidden from the associate and left out of totals. The number is never reused. This cannot be undone.' }),
      h('div', { class: 'btn-row' }, yes, no),
    );
    open.onclick = () => { confirmBox.hidden = false; open.hidden = true; yes.focus(); };
    no.onclick = () => { confirmBox.hidden = true; open.hidden = false; };
    yes.onclick = () =>
      busy(yes, async () => {
        try {
          await api(`/admin/bills/${encodeURIComponent(bill.bill_no)}/cancel`, { method: 'POST' });
          toast(`${bill.bill_no} cancelled.`);
          location.hash = '#/';
        } catch (e) {
          if (!(e instanceof ApiError || e instanceof NetworkError)) throw e;
          toast(e instanceof ApiError ? e.message : 'No signal. Try again when you are online.');
        }
      });
    adminExtras.push(open, confirmBox);
  }

  const secondRow = [
    h('button', { class: 'btn outline small', type: 'button', text: 'Download', onclick: act(downloadPdf) }),
    h('button', { class: 'btn outline small', type: 'button', text: 'Print', onclick: act(printPdf) }),
  ];
  if (admin && !cancelled) secondRow.push(h('button', { class: 'btn outline small', type: 'button', text: 'Edit', onclick: () => (location.hash = `#/bill/${encodeURIComponent(bill.bill_no)}/edit`) }));

  const subLines = [
    dateTimeLabel(bill.created_at),
    admin && bill.worker_name ? `Associate: ${bill.worker_name}` : null,
    admin && bill.entered_by_name ? `Entered by ${bill.entered_by_name}` : null,
  ].filter(Boolean);

  return h(
    'main',
    { class: 'screen' },
    h(
      'header',
      { class: 'bar' },
      h('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Back', onclick: () => (location.hash = '#/') }, icon('back')),
      h('div', { class: 'titles' }, h('h1', { text: `Bill ${bill.bill_no}` }), ...subLines.map((line) => h('span', { class: 'sub', text: line }))),
      cancelled && h('span', { class: 'badge', text: 'Cancelled' }),
    ),
    h(
      'div',
      { class: 'scroll' },
      h(
        'div',
        { class: 'card' },
        h('div', { class: 'top' }, h('span', { class: 'biz', text: biz?.business_name || '' }), h('span', { class: 'ttl', text: biz?.bill_title || 'Invoice cum Receipt' })),
        h('dl', { class: 'kv' }, kv.flatMap(([k, v]) => [h('dt', { text: k }), h('dd', { text: v })])),
        h('div', { class: 'lines' }, bill.items.map((i) => h('div', {}, h('span', { text: i.description }), h('span', { text: formatAmount(i.amount) })))),
        h('div', { class: 'sumrow' }, h('span', { class: 'l', text: 'Total' }), h('span', { class: 'v', text: rupees(toPaise(bill.total)) })),
      ),
      logBox,
      h('div', { class: 'btn-row' }, secondRow),
      ...adminExtras,
      h('p', { class: 'note', text: admin ? 'Edits are recorded in the edit log. Share the PDF again after editing.' : 'A saved bill cannot be changed here. Ask your admin to correct it.' }),
    ),
    !cancelled && h('div', { class: 'footbar' }, h('button', { class: 'btn dark', type: 'button', onclick: act(sharePdf) }, icon('share'), 'Share PDF')),
  );
}

const formatAmount = (a) => rupees(toPaise(a));

const LABELS = { customer_name: 'Customer name', phone: 'Phone', pin_code: 'Pin code', address: 'Address', machine_model: 'Machine model', machine_serial: 'Serial no.', purchase_date: 'Date of purchase', customer_id: 'Customer ID', items: 'Items', payment_mode: 'Payment mode', status: 'Status' };

function describe(entry) {
  const label = LABELS[entry.field] || entry.field;
  if (entry.field === 'items') {
    const fmt = (s) => {
      try {
        return JSON.parse(s).map((i) => `${i.description} ${rupees(toPaise(i.amount))}`).join(', ');
      } catch {
        return s;
      }
    };
    return `${label}: ${fmt(entry.old)} → ${fmt(entry.new)}`;
  }
  return `${label}: ${entry.old || '—'} → ${entry.new || '—'}`;
}
