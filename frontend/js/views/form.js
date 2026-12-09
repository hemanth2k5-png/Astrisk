// One form for three jobs: a new bill, a saved-but-unsent draft, and editing an existing bill.
// An admin billing for an associate gets one extra field at the top ("Attended by"); the rest is the same.

import { ApiError, NetworkError, api } from '../api.js';
import * as drafts from '../drafts.js';
import { amountInWords, formatInr, toPaise } from '../money.js';
import { sharePdf } from '../share.js';
import { busy, dateTimeLabel, h, icon, toast } from '../ui.js';

// Extra fields a company can insist on (configuration, `required_fields`); label shown in the error message.
const REQUIRED_LABELS = { pin_code: 'the pin code', address: 'the customer address', machine_model: 'the machine model', machine_serial: 'the serial number', purchase_date: 'the date of purchase', customer_id: 'the customer ID' };
const FIELDS = ['customer_name', 'phone', 'pin_code', 'address', 'machine_model', 'machine_serial', 'purchase_date', 'customer_id'];
const ERROR_ID = 'form-error';

/**
 * mode: {kind:'new'} | {kind:'draft', draft} | {kind:'edit', bill}
 * admin: {me} when an admin is entering the bill (adds "Attended by").
 */
export function formView({ biz, mode, admin = null }) {
  const source = mode.kind === 'edit' ? mode.bill : mode.kind === 'draft' ? mode.draft.payload : {};
  const modes = biz?.payment_modes?.length ? biz.payment_modes : ['Cash', 'UPI', 'Cheque'];
  const billTitle = biz?.bill_title || 'Invoice cum Receipt';
  const required = new Set(biz?.required_fields || []);
  let payment = source.payment_mode || null;
  const error = h('p', { class: 'error', id: ERROR_ID, role: 'alert' });
  let flagged = null;

  // Mark the first wrong control, focus it and bring it into view.
  function unflag() {
    flagged?.removeAttribute('aria-invalid');
    flagged?.removeAttribute('aria-describedby');
    flagged = null;
  }
  function flag(el) {
    unflag();
    // Attributes first, then focus, so the description is in place when the screen reader lands.
    if (modeButtons.includes(el)) {
      // A mode button cannot carry aria-invalid. The group names the problem instead.
      flagged = modesGroup;
    } else {
      flagged = el;
      el.setAttribute('aria-invalid', 'true');
    }
    flagged.setAttribute('aria-describedby', ERROR_ID);
    el.focus();
    el.scrollIntoView({ block: 'center' });
  }

  // Placeholder for a field that may be left empty: say so, unless this company requires it.
  const opt = (name, hint) => (required.has(name) ? hint : hint ? `${hint}, optional` : 'Optional');
  const inputs = {};
  const text = (name, label, { span2 = false, placeholder = '', type = 'text', inputmode, enterkeyhint = 'next' } = {}) => {
    inputs[name] = h('input', { id: name, type, placeholder, inputmode, enterkeyhint, autocomplete: 'off', value: source[name] || '' });
    return h('div', { class: `field ${span2 ? 'span2' : ''}` }, h('label', { for: name, text: label }), inputs[name]);
  };

  // --- admin: who this bill is for ----------------------------------------------
  let attended = null;
  let attendedHint = null;
  if (admin) {
    const wanted = source.attended_by || '';
    const wantedName = mode.draft?.attended_by_name || 'Associate';
    const youOption = h('option', { value: '', text: `${admin.me.name || 'Me'} (you)` });
    attendedHint = h('span', { class: 'sub', id: 'attended-hint' });
    attended = h('select', { id: 'attended', 'aria-describedby': 'attended-hint' }, youOption, wanted && h('option', { value: wanted, text: wantedName }));
    attended.value = wanted;
    // Active associates, by name. Until they load, a draft's own associate is still shown, so it is never dropped.
    api('/admin/users')
      .then(({ items }) => {
        const chosen = attended.value;
        const people = items
          .filter((u) => u.role === 'worker' && u.active)
          .sort((a, b) => (a.display_name || a.username).localeCompare(b.display_name || b.username, 'en-IN'));
        attended.replaceChildren(youOption, ...people.map((u) => h('option', { value: u.id, text: u.display_name || u.username })));
        if (chosen && !people.some((u) => u.id === chosen)) attended.append(h('option', { value: chosen, text: wantedName }));
        attended.value = chosen;
      })
      .catch(() => {
        attendedHint.textContent = 'The associate list needs a connection. Try again when you are online.';
      });
  }

  // --- particulars ----------------------------------------------------------
  const linesBox = h('div');
  const totalSum = h('span', { class: 'sum' });
  const totalWords = h('span', { class: 'words' });
  // Screen readers hear the total when a field is left, not on every keystroke.
  const announce = h('span', { class: 'sr-only', role: 'status' });
  const lines = [];

  function recompute() {
    const total = lines.reduce((sum, l) => sum + toPaise(l.amount.value), 0);
    totalSum.textContent = '₹' + formatInr(total);
    totalWords.textContent = amountInWords(total);
  }

  function addLine(item = {}) {
    const line = {
      desc: h('input', { type: 'text', placeholder: 'Describe the item', 'aria-label': 'Particulars', enterkeyhint: 'next', value: item.description || '' }),
      amount: h('input', { class: 'amount', type: 'text', inputmode: 'decimal', placeholder: '0', 'aria-label': 'Amount', enterkeyhint: 'next', value: item.amount ? String(Number(item.amount)) : '' }),
    };
    line.amount.addEventListener('input', recompute);
    line.amount.addEventListener('change', () => (announce.textContent = `Total ${totalSum.textContent}`));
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
      announce.textContent = `Total ${totalSum.textContent}`;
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
  const modesGroup = h('div', { class: 'modes', role: 'group', 'aria-labelledby': 'payment-label' }, modeButtons);

  // --- collect + validate -----------------------------------------------------
  // Returns the payload, or the problem text and the control that has the problem.
  function collect() {
    const payload = {};
    for (const f of FIELDS) payload[f] = inputs[f].value.trim();
    if (!payload.purchase_date) payload.purchase_date = null;
    payload.items = lines
      .map((l) => ({ description: l.desc.value.trim(), amount: l.amount.value.replace(/,/g, '').trim() || '0' }))
      .filter((i) => i.description || Number(i.amount) > 0);
    payload.payment_mode = payment;
    if (attended?.value) payload.attended_by = attended.value;

    const fail = (problem, target) => ({ problem, target });
    const digits = payload.phone.replace(/\D/g, '');
    if (!payload.customer_name) return fail('Enter the customer name.', inputs.customer_name);
    if (!(digits.length === 10 || (digits.length === 12 && digits.startsWith('91')) || (digits.length === 11 && digits.startsWith('0')))) {
      return fail('Enter a 10-digit phone number.', inputs.phone);
    }
    for (const name of FIELDS) {
      if (required.has(name) && !payload[name]) return fail(`Enter ${REQUIRED_LABELS[name]}.`, inputs[name]);
    }
    if (!payload.items.length) return fail('Add at least one item.', lines[0].desc);
    if (payload.items.some((i) => !i.description)) {
      const line = lines.find((l) => !l.desc.value.trim() && l.amount.value.trim()) || lines[0];
      return fail('Every item needs a description.', line.desc);
    }
    if (payload.items.some((i) => !Number.isFinite(Number(i.amount)) || Number(i.amount) < 0)) {
      const line = lines.find((l) => {
        const n = Number(l.amount.value.replace(/,/g, '').trim() || '0');
        return !Number.isFinite(n) || n < 0;
      }) || lines[0];
      return fail('Check the item amounts. Use numbers only, with no minus sign.', line.amount);
    }
    if (!payment) return fail('Choose how the customer paid.', modeButtons[0]);
    return { payload };
  }

  // --- actions ----------------------------------------------------------------
  const saveLabel = mode.kind === 'edit' ? 'Save changes' : admin ? 'Save bill' : 'Save and share PDF';
  const save = h('button', { class: 'btn dark', type: 'button' }, admin ? null : icon('share'), saveLabel);
  save.onclick = () =>
    busy(save, async () => {
      error.textContent = '';
      unflag();
      const { payload, problem, target } = collect();
      if (problem) {
        error.textContent = problem;
        flag(target);
        return;
      }
      // Kept with the draft so a later sync still knows which associate it was for.
      const meta = { attended_by_name: payload.attended_by ? attended.options[attended.selectedIndex].text : undefined };
      try {
        if (mode.kind === 'edit') {
          // Only admins edit a saved bill; associates never reach this screen.
          const bill = await api(`/admin/bills/${encodeURIComponent(mode.bill.bill_no)}`, { method: 'PATCH', body: { ...payload, version: mode.bill.version } });
          toast(bill.edited ? 'Saved. Share the PDF again so the customer has the corrected bill.' : 'Nothing changed.');
          location.hash = `#/bill/${encodeURIComponent(bill.bill_no)}`;
          return;
        }
        const clientId = mode.kind === 'draft' ? mode.draft.client_id : crypto.randomUUID();
        drafts.save({ client_id: clientId, payload, saved_at: new Date().toISOString(), ...meta }); // safe on the phone before we try
        try {
          const bill = await api('/bills', { method: 'POST', body: { ...payload, client_id: clientId } });
          drafts.remove(clientId);
          if (admin) {
            // Admins go to the bill itself; sharing is done from the admin detail screen.
            location.hash = `#/bill/${encodeURIComponent(bill.bill_no)}`;
            toast(`Saved as ${bill.bill_no}.`);
            return;
          }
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
            drafts.save({ client_id: clientId, payload, saved_at: new Date().toISOString(), ...meta, error: e.message });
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
  if (mode.kind === 'new' && !admin) {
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

  const title = mode.kind === 'edit' ? `Edit ${mode.bill.bill_no}` : billTitle;
  const subtitle = mode.kind === 'edit' ? dateTimeLabel(mode.bill.created_at) : mode.kind === 'draft' ? 'Not sent yet. Number assigned on save.' : 'No. assigned on save';

  // The primary action sits in the sticky footer, under the thumb. The error
  // message sits right above it, so a failed save is seen where the tap was.
  const footbar = h('div', { class: 'footbar stack' }, error, save, ...extra);

  const attendedField = attended && h('div', { class: 'field' }, h('label', { for: 'attended', text: 'Attended by' }), attended, attendedHint);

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
      attendedField,
      h(
        'div',
        { class: 'grid2' },
        text('customer_name', 'Customer name', { span2: true, placeholder: 'Full name' }),
        text('phone', 'Phone', { placeholder: '10-digit mobile', type: 'tel', inputmode: 'tel' }),
        text('pin_code', 'Pin code', { placeholder: required.has('pin_code') ? '6 digits' : '6 digits, optional', inputmode: 'numeric' }),
        text('address', 'Customer address', { span2: true, placeholder: required.has('address') ? 'House no., street, area' : 'House no., street, area (optional)' }),
        text('machine_model', 'Machine model', { placeholder: opt('machine_model', 'Model name or number') }),
        text('machine_serial', 'Serial no.', { placeholder: opt('machine_serial', 'Serial number') }),
        text('purchase_date', 'Date of purchase', { type: 'date' }),
        text('customer_id', 'Customer ID', { placeholder: opt('customer_id', ''), enterkeyhint: 'done' }),
      ),
      h(
        'div',
        { class: 'ptable' },
        h('div', { class: 'head' }, h('span', { text: 'Particulars' }), h('span', { text: 'Amount' })),
        linesBox,
        h('button', { class: 'add', type: 'button', onclick: () => addLine() }, icon('plus'), 'Add item'),
        h('div', { class: 'total' }, h('div', { class: 'l' }, h('span', { class: 'label', text: 'Total amount' }), totalWords, announce), totalSum),
      ),
      h('div', { class: 'row' }, removeLast),
      h(
        'div',
        { class: 'field' },
        h('span', { class: 'label', id: 'payment-label', text: 'Payment' }),
        modesGroup,
      ),
    ),
    footbar,
  );
}
