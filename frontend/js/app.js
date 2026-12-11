import { ApiError, NetworkError, api, companyConfig } from './api.js';
import { AuthError, loadConfig, session, signOut } from './auth.js';
import * as drafts from './drafts.js';
import { clearToast, h, placeToast, toast } from './ui.js';
import { adminBillsView } from './views/admin/bills.js';
import { enrolView } from './views/admin/enrol.js';
import { exportView } from './views/admin/export.js';
import { summaryView } from './views/admin/summary.js';
import { addWorkerView, workersView } from './views/admin/workers.js';
import { callView } from './views/call.js';
import { detailView, loadBill } from './views/detail.js';
import { formView } from './views/form.js';
import { historyView } from './views/history.js';
import { loginView } from './views/login.js';

const root = document.getElementById('app');
const banner = h('div', { class: 'offline', role: 'status', hidden: true, text: 'You are offline. New bills are saved on this phone and sent later.' });
const screen = h('div');
root.append(banner, screen);

let biz = null;
let user = null;

// Each screen starts with its heading focused, so a screen reader announces the new screen.
const show = (el) => {
  screen.replaceChildren(el);
  window.scrollTo(0, 0);
  placeToast();
  const heading = el.querySelector('h1');
  if (heading) {
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }
};

function showLogin(notice = '') {
  user = null;
  biz = null;
  clearToast();
  show(loginView({ notice, onDone: () => { location.hash = '#/'; return route(); } }));
}

async function currentUser() {
  const s = session();
  if (user?.id === s.sub) return user;
  const cacheKey = `astrisk.user.${s.sub}`;
  const bizKey = `astrisk.company.${s.sub}`;
  try {
    const me = await api('/me');
    localStorage.setItem(cacheKey, JSON.stringify(me));
    // The company's settings come after sign-in (the server knows which company this user is in).
    // Both must load before either is kept, so a half-loaded start cannot look finished.
    if (me.authenticator !== false) {
      biz = await companyConfig();
      localStorage.setItem(bizKey, JSON.stringify(biz));
    }
    user = me;
  } catch (e) {
    if (!(e instanceof NetworkError)) throw e;
    // offline: use what we saved, so the form and drafts still work
    user = JSON.parse(localStorage.getItem(cacheKey) || 'null') || { id: s.sub, name: s.username };
    biz = JSON.parse(localStorage.getItem(bizKey) || 'null');
  }
  return user;
}

async function route() {
  try {
    if (!session()) return showLogin();
    const me = await currentUser();
    const [, page, id, sub] = location.hash.split('/');
    const arg = id && decodeURIComponent(id);

    if (me.role === 'admin') return await adminRoute(me, page, arg);

    if (page === 'new') return show(formView({ biz, mode: { kind: 'new' } }));
    if (page === 'call') return show(callView());
    if (page === 'draft') {
      const draft = drafts.get(arg);
      if (!draft) return (location.hash = '#/');
      return show(formView({ biz, mode: { kind: 'draft', draft } }));
    }
    if (page === 'bill' && arg) {
      const bill = await loadBill(arg);
      return show(detailView({ biz, bill })); // associates cannot edit a saved bill
    }
    show(historyView({ user: me, biz, onSignOut, support: supportOf(biz) }));
  } catch (e) {
    if (e instanceof AuthError) return showLogin(e.message);
    if (e instanceof ApiError && e.status === 404) {
      toast('That bill was not found.');
      return (location.hash = '#/');
    }
    if (e instanceof NetworkError) {
      toast('No signal. Try again when you are online.');
      if (location.hash !== '#/') location.hash = '#/';
      return;
    }
    throw e;
  }
}

/** Who to contact for help, if the company has set it (shown in the Account menu). */
function supportOf(company) {
  return company && (company.support_phone || company.support_email) ? { phone: company.support_phone, email: company.support_email } : null;
}

async function adminRoute(me, page, arg) {
  if (me.authenticator === false) {
    return show(enrolView({ biz, onSignOut, onDone: () => { user = null; location.hash = '#/'; route(); } }));
  }
  const account = { name: me.name || me.id, onSignOut, support: supportOf(biz) };
  if (page === 'bill' && arg) {
    const bill = await loadBill(arg, { admin: true });
    if (location.hash.split('/')[3] === 'edit' && bill.status !== 'cancelled') return show(formView({ biz, mode: { kind: 'edit', bill } }));
    return show(detailView({ biz, bill, admin: true }));
  }
  if (page === 'new') return show(formView({ biz, mode: { kind: 'new' }, admin: { me, account } }));
  if (page === 'call') return show(callView());
  if (page === 'draft') {
    const draft = drafts.get(arg);
    if (!draft) return (location.hash = '#/');
    return show(formView({ biz, mode: { kind: 'draft', draft }, admin: { me, account } }));
  }
  if (page === 'summary') return show(summaryView({ biz, account }));
  if (page === 'workers') return show(arg === 'new' ? addWorkerView() : workersView({ me, account }));
  if (page === 'export') return show(exportView({ account }));
  return show(adminBillsView({ biz, account }));
}

async function onSignOut() {
  const pending = drafts.list().length;
  if (pending && !confirm(`${pending} bill${pending > 1 ? 's are' : ' is'} not sent yet. They stay on this phone and send after you sign in again. Sign out?`)) return;
  await signOut();
  showLogin();
}

async function syncDrafts() {
  if (!session() || !drafts.list().length) return;
  try {
    const { sent } = await drafts.syncAll();
    if (sent) {
      toast(`${sent} saved bill${sent > 1 ? 's' : ''} sent.`);
      // Re-rendering a form would wipe what the person is typing, so leave form screens alone.
      if (!/^#\/(new|draft\/|bill\/[^/]+\/edit)/.test(location.hash)) route();
    }
  } catch (e) {
    if (!(e instanceof AuthError)) throw e;
  }
}

function trackOnline() {
  const update = () => (banner.hidden = navigator.onLine);
  addEventListener('online', () => { update(); syncDrafts(); });
  addEventListener('offline', update);
  update();
}

async function boot() {
  await loadConfig();
  trackOnline();
  addEventListener('hashchange', route);
  addEventListener('astrisk:enrol', () => { user = null; route(); });
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
  await route();
  syncDrafts();
}

boot().catch((e) => {
  console.error(e);
  // Self-heal: drop the service worker and its cache, then reload from the network.
  const fix = h('button', { class: 'btn dark', type: 'button', text: 'Fix and reload' });
  fix.onclick = async () => {
    try {
      for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister();
      for (const k of await caches.keys()) await caches.delete(k);
    } catch {
      /* reload anyway */
    }
    location.reload();
  };
  screen.replaceChildren(
    h('main', { class: 'screen login' }, h('h1', { text: 'Astrisk' }), h('p', { class: 'error', text: 'The app could not start. Check your connection and reload.' }),
      fix,
    ),
  );
});
