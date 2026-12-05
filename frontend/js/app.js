import { ApiError, NetworkError, api, publicConfig } from './api.js';
import { AuthError, loadConfig, session, signOut } from './auth.js';
import * as drafts from './drafts.js';
import { h, toast } from './ui.js';
import { adminBillsView } from './views/admin/bills.js';
import { enrolView } from './views/admin/enrol.js';
import { exportView } from './views/admin/export.js';
import { summaryView } from './views/admin/summary.js';
import { addWorkerView, workersView } from './views/admin/workers.js';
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

const show = (el) => {
  screen.replaceChildren(el);
  window.scrollTo(0, 0);
};

function showLogin(notice = '') {
  user = null;
  document.querySelector('.toast')?.remove();
  show(loginView({ biz, notice, onDone: () => { location.hash = '#/'; route(); } }));
}

async function currentUser() {
  const s = session();
  if (user?.id === s.sub) return user;
  const cacheKey = `astrisk.user.${s.sub}`;
  try {
    user = await api('/me');
    localStorage.setItem(cacheKey, JSON.stringify(user));
  } catch (e) {
    if (!(e instanceof NetworkError)) throw e;
    user = JSON.parse(localStorage.getItem(cacheKey) || 'null') || { id: s.sub, name: s.username }; // offline: use what we saved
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
    if (page === 'draft') {
      const draft = drafts.get(arg);
      if (!draft) return (location.hash = '#/');
      return show(formView({ biz, mode: { kind: 'draft', draft } }));
    }
    if (page === 'bill' && arg) {
      const bill = await loadBill(arg);
      return show(sub === 'edit' ? formView({ biz, mode: { kind: 'edit', bill } }) : detailView({ biz, bill }));
    }
    show(historyView({ user: me, biz, onSignOut }));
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

async function adminRoute(me, page, arg) {
  if (me.authenticator === false) {
    return show(enrolView({ biz, onSignOut, onDone: () => { user = null; location.hash = '#/'; route(); } }));
  }
  if (page === 'bill' && arg) return show(detailView({ biz, bill: await loadBill(arg, { admin: true }), admin: true }));
  if (page === 'summary') return show(summaryView({ biz }));
  if (page === 'workers') return show(arg === 'new' ? addWorkerView() : workersView({ me }));
  if (page === 'export') return show(exportView());
  return show(adminBillsView({ biz }));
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
      route();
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
  biz = await publicConfig().catch(() => null);
  trackOnline();
  addEventListener('hashchange', route);
  addEventListener('astrisk:enrol', () => { user = null; route(); });
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
  await route();
  syncDrafts();
}

boot().catch(() => {
  screen.replaceChildren(h('main', { class: 'screen login' }, h('p', { class: 'error', text: 'The app could not start. Check your connection and reload.' })));
});
