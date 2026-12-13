import { accountMenu, h, icon } from '../../ui.js';

const TABS = [
  ['bills', 'Bills', '#/', 'bills'],
  ['summary', 'Summary', '#/summary', 'chart'],
  ['workers', 'Associates', '#/workers', 'people'],
  ['export', 'Export', '#/export', 'download'],
];

/**
 * Admin screens share one frame: header (title, Account, optional action), scrolling body,
 * bottom tab bar. account = { name, onSignOut } from the router.
 */
export function adminShell({ active, title, sub, headerExtra = [], body, action, account }) {
  const menu = accountMenu({ name: account.name, onSignOut: account.onSignOut, panelId: 'admin-account', support: account.support });
  return h(
    'main',
    { class: 'screen' },
    h(
      'header',
      { class: 'bar tall' },
      h('div', { class: 'row spread' }, h('div', { class: 'titles' }, h('h1', { text: title }), [sub].flat().filter(Boolean).map((line) => h('span', { class: 'sub', text: line }))), menu.button),
      menu.panel,
      action && h('div', { class: 'action-row' }, action),
      ...headerExtra,
    ),
    body,
    h(
      'nav',
      { class: 'tabs', 'aria-label': 'Admin sections' },
      TABS.map(([key, label, href, ic]) =>
        h('a', { class: 'tab', href, 'aria-current': key === active ? 'page' : null }, icon(ic), h('span', { text: label })),
      ),
    ),
  );
}

/** Quick date ranges shared by the bills, summary and export screens. */
export function rangeChips({ options, cols, current, onPick }) {
  const wrap = h('div', { class: `chips c${cols}` });
  for (const [label, key] of options) {
    const b = h('button', { class: 'chip', type: 'button', 'aria-pressed': String(current() === key), text: label });
    b.onclick = () => {
      onPick(key);
      wrap.querySelectorAll('.chip').forEach((c) => c.setAttribute('aria-pressed', String(c === b)));
    };
    wrap.append(b);
  }
  return wrap;
}

export function dateField(id, label, value, onChange) {
  const input = h('input', { id, type: 'date', value });
  input.addEventListener('change', () => onChange(input.value));
  return { el: h('div', { class: 'field' }, h('label', { for: id, text: label }), input), input };
}
