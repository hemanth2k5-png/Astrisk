// One form for three jobs: a new bill, a saved-but-unsent draft, and editing an existing bill.

import { ApiError, NetworkError, api } from '../api.js';
import * as drafts from '../drafts.js';
import { amountInWords, formatInr, toPaise } from '../money.js';
import { sharePdf } from '../share.js';
import { busy, dateTimeLabel, h, icon, toast } from '../ui.js';

const FIELDS = ['customer_name', 'phone', 'pin_code', 'address', 'machine_model', 'machine_serial', 'purchase_date', 'customer_id'];

/** mode: {kind:'new'} | {kind:'draft', draft} | {kind:'edit', bill} */
export function formView({ biz, mode }) {
  const source = mode.kind === 'edit' ? mode.bill : mode.kind === 'draft' ? mode.draft.payload : {};
  const modes = biz?.payment_modes?.length ? biz.payment_modes : ['Cash', 'UPI', 'Cheque'];
  let payment = source.payment_mode || null;
  const error = h('p', { class: 'error', role: 'alert' });

  const inputs = {};
  const text = (name, label, { span2 = false, placeholder = '', type = 'text', inputmode } = {}) => {
    inputs[name] = h('input', { id: name, type, placeholder, inputmode, autocomplete: 'off', value: source[name] || '' });
    return h('div', { class: `field ${span2 ? 'span2' : ''}` }, h('label', { for: name, text: label }), inputs[name]);
  };

  // --- particulars ----------------------------------------------------------
  const linesBox = h('div');
  const totalSum = h('span', { class: 'sum' });
  const totalWords = h('span', { class: 'words' });
  const lines = [];

  function recompute() {
    const total = lines.reduce((sum, l) => sum + toPaise(l.amount.value), 0);
    totalSum.textContent = '₹' + formatInr(total);
    totalWords.textContent = amountInWords(total);
  }

  function addLine(item = {}) {
    const line = {
      desc: h('input', { type: 'text', placeholder: 'Particulars', 'aria-label': 'Particulars', value: item.description || '' }),
      amount: h('input', { class: 'amount', type: 'text', inputmode: 'decimal', placeholder: '0', 'aria-label': 'Amount', value: item.amount ? String(Number(item.amount)) : '' }),
    };
    line.amount.addEventListener('input', recompute);
    line.row = h('div', { class: 'line' }, line.desc, line.amount);
    lines.push(line);
    linesBox.append(line.row);
    recompute();
  }
  (source.items?.length ? source.items : [{}]).forEach(addLine);

  const removeLast = h('button', { class: 'btn outline small auto', type: 'button', text: 'Remove last item' });
  removeLast.onclick = () => {
    if (lines.length > 1) {
      lines.pop().row.remove();
      recompute();
    }
  };

  // --- payment --------------------------------------------------------------
  const modeButtons = modes.map((m) => {
    const b = h('button', { class: 'mode', type: 'button', 'aria-pressed': String(payment === m), text: m });
    b.onclick = () => {
      payment = m;
      modeButtons.forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    };
    return b;
  });

  // --- collect + validate -----------------------------------------------------
  function collect() {
    const payload = {};
    for (const f of FIELDS) payload[f] = inputs[f].value.trim();
    if (!payload.purchase_date) payload.purchase_date = null;
    payload.items = lines
      .map((l) => ({ description: l.desc.value.trim(), amount: l.amount.value.replace(/,/g, '').trim() || '0' }))
      .filter((i) => i.description || Number(i.amount) > 0);
    payload.payment_mode = payment;

    const digits = payload.phone.replace(/\D/g, '');
    if (!payload.customer_name) return { problem: 'Enter the customer name.' };
    if (!(digits.length === 10 || (digits.length === 12 && digits.startsWith('91')) || (digits.length === 11 && digits.startsWith('0')))) {
      return { problem: 'Enter a 10-digit phone number.' };
    }
    if (!payload.items.length) return { problem: 'Add at least one item.' };
    if (payload.items.some((i) => !i.description)) return { problem: 'Every item needs a description.' };
    if (payload.items.some((i) => !Number.isFinite(Number(i.amount)) || Number(i.amount) < 0)) return { problem: 'Check the item amounts.' };
    if (!payment) return { problem: 'Choose how the customer paid.' };
    return { payload };
  }

  // --- actions ----------------------------------------------------------------
  const save = h('button', { class: 'btn dark', type: 'button' }, icon('share'), mode.kind === 'edit' ? 'Save changes' : 'Save and share PDF');
  save.onclick = () =>
    busy(save, async () => {
      error.textContent = '';
      const { payload, problem } = collect();
      if (problem) {
        error.textContent = problem;
        return;
      }
      try {
        if (mode.kind === 'edit') {
          const bill = await api(`/bills/${encodeURIComponent(mode.bill.bill_no)}`, { method: 'PATCH', body: { ...payload, version: mode.bill.version } });
          toast(bill.edited ? 'Saved. Send the PDF again so the customer has the new bill.' : 'Nothing changed.');
          location.hash = `#/bill/${encodeURIComponent(bill.bill_no)}`;
          return;
        }
        const clientId = mode.kind === 'draft' ? mode.draft.client_id : crypto.randomUUID();
        drafts.save({ client_id: clientId, payload, saved_at: new Date().toISOString() }); // safe on the phone before we try
        try {
          const bill = await api('/bills', { method: 'POST', body: { ...payload, client_id: clientId } });
          drafts.remove(clientId);
          location.hash = `#/bill/${encodeURIComponent(bill.bill_no)}`;
          try {
            await sharePdf(bill.bill_no);
          } catch {
            toast('Saved. Tap Share PDF to send it.');
          }
        } catch (e) {
          if (e instanceof NetworkError) {
            toast('No signal. Saved on this phone; it will send when you are back online.');
            location.hash = '#/';
          } else if (e instanceof ApiError) {
            drafts.save({ client_id: clientId, payload, saved_at: new Date().toISOString(), error: e.message });
            error.textContent = e.message;
          } else throw e;
        }
      } catch (e) {
        if (e instanceof NetworkError) error.textContent = 'No signal. Try again when you are online.';
        else if (e instanceof ApiError) error.textContent = e.status === 409 ? 'This bill was changed elsewhere. Go back and open it again.' : e.message;
        else throw e;
      }
    });

  const extra = [];
  if (mode.kind === 'new') {
    const call = h('button', { class: 'btn outline small', type: 'button', text: 'Mark call done, no bill' });
    call.onclick = () =>
      busy(call, async () => {
        try {
          await api('/calls', { method: 'POST' });
          toast('Call recorded as done, no bill.');
          location.hash = '#/';
        } catch (e) {
          error.textContent = e instanceof NetworkError ? 'No signal. Try again when you are online.' : e.message;
        }
      });
    extra.push(call);
  }
  if (mode.kind === 'draft') {
    extra.push(
      h('button', {
        class: 'btn outline small',
        type: 'button',
        text: 'Discard this draft',
        onclick: () => {
          if (confirm('Discard this unsent bill? It has no number yet and cannot be recovered.')) {
            drafts.remove(mode.draft.client_id);
            location.hash = '#/';
          }
        },
      }),
    );
  }

  const title = mode.kind === 'edit' ? `Edit ${mode.bill.bill_no}` : 'Invoice cum receipt';
  const subtitle = mode.kind === 'edit' ? dateTimeLabel(mode.bill.created_at) : mode.kind === 'draft' ? 'Not sent yet · number assigned on save' : 'No. assigned on save';

  return h(
    'main',
    { class: 'screen' },
    h(
      'header',
      { class: 'bar' },
      h('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Back', onclick: () => history.back() }, icon('back')),
      h('div', { class: 'titles' }, h('h1', { text: title }), h('span', { class: 'sub', text: subtitle })),
    ),
    h(
      'div',
      { class: 'scroll' },
      mode.kind === 'draft' && mode.draft.error && h('p', { class: 'error', text: `The server did not accept this bill: ${mode.draft.error}` }),
      h(
        'div',
        { class: 'grid2' },
        text('customer_name', 'Customer name', { span2: true, placeholder: 'Anitha R' }),
        text('phone', 'Ph. no.', { placeholder: '98450 12345', type: 'tel', inputmode: 'tel' }),
        text('pin_code', 'Pin code', { placeholder: '600042', inputmode: 'numeric' }),
        text('address', 'Customer address', { span2: true, placeholder: '12, 4th Cross, Lake View Layout' }),
        text('machine_model', 'M/c model', { placeholder: 'Washer FL-7' }),
        text('machine_serial', 'M/c serial', { placeholder: 'Optional' }),
        text('purchase_date', 'DOP', { type: 'date' }),
        text('customer_id', 'Cust. ID', { placeholder: 'Optional' }),
      ),
      h(
        'div',
        { class: 'ptable' },
        h('div', { class: 'head' }, h('span', { text: 'Particulars' }), h('span', { text: 'Amount' })),
        linesBox,
        h('button', { class: 'add', type: 'button', onclick: () => addLine() }, icon('plus'), 'Add item'),
        h('div', { class: 'total' }, h('div', { class: 'l' }, h('span', { class: 'label', text: 'Total amount' }), totalWords), totalSum),
      ),
      h('div', { class: 'row' }, removeLast),
      h('div', { class: 'field' }, h('span', { class: 'label', text: 'Payment' }), h('div', { class: 'modes' }, modeButtons)),
      error,
      save,
      ...extra,
    ),
  );
}
