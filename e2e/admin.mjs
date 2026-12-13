import { chromium } from 'playwright-core';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../frontend');
const types = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.webmanifest': 'application/manifest+json' };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (p === '/') p = '/index.html';
  const file = path.join(ROOT, p);
  if (!file.startsWith(ROOT) || !fs.existsSync(file)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': types[path.extname(file)] || 'application/octet-stream', 'content-security-policy': "default-src 'none'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self' https://api.test https://cognito-idp.ap-south-1.amazonaws.com; frame-src blob:; object-src blob:; manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'" });
  res.end(fs.readFileSync(file));
}).listen(0);
const base = `http://localhost:${server.address().port}`;

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const jwt = () => `${b64({ alg: 'none' })}.${b64({ sub: 'w1', username: 'asha', token_use: 'access', exp: Math.floor(Date.now() / 1000) + 900 })}.x`;


const today = new Date().toISOString().slice(0, 10);
const mk = (no, name, worker, wid, total, mode, status = 'active', edited = false) => ({ type: 'bill', bill_no: no, customer_name: name, phone: '9876543210', total, payment_mode: mode, created_at: new Date().toISOString(), day: today, edited, worker_id: wid, worker_name: worker, status, items: [{ description: 'Capacitor', amount: total }], pin_code: '', address: '', machine_model: '', machine_serial: '', customer_id: '', purchase_date: '', version: 1 });
const bills = [mk('D-000003', 'Third Person', 'Meena T', 'w2', '850.00', 'Cash', 'active', true), mk('D-000002', 'Second Person', 'Ravi K', 'w1', '1200.00', 'UPI'), mk('D-000001', 'Old Cancelled', 'Ravi K', 'w1', '300.00', 'Cash', 'cancelled')];
const calls = [{ type: 'call', id: 'c1', created_at: new Date().toISOString(), day: today, worker_id: 'w1', worker_name: 'Ravi K' }];
const users = [
  { id: 'a1', username: 'owner.a', display_name: 'Owner Admin', role: 'admin', active: true, authenticator: true },
  { id: 'w1', username: 'ravi.k', display_name: 'Ravi K', role: 'worker', active: true },
  { id: 'w2', username: 'meena.t', display_name: 'Meena T', role: 'worker', active: true },
];
let mfaOn = false, mode403 = null, lastCode = '', assoc = 0, lastPost = null, failBillPost = false;
const log = [];
const problems = [];

const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, channel: process.env.CHROME_PATH ? undefined : 'chrome', headless: true });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block', acceptDownloads: true });
const page = await ctx.newPage();
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
page.on('console', (m) => { if (m.type() === 'error') problems.push('console: ' + m.text()); });
page.on('dialog', (d) => d.accept());

await page.route('**/config.json', (r) => r.fulfill({ json: { api_url: 'https://api.test', region: 'ap-south-1', client_id: 'cid' } }));
await page.route('https://cognito-idp.ap-south-1.amazonaws.com/', async (r) => {
  const t = r.request().headers()['x-amz-target'].split('.').pop();
  const body = JSON.parse(r.request().postData() || '{}');
  log.push('cognito ' + t);
  const ok = (json) => r.fulfill({ contentType: 'application/x-amz-json-1.1', json });
  // Like real Cognito, every request issues a NEW key that replaces the previous one.
  if (t === 'AssociateSoftwareToken') return ok({ SecretCode: assoc++ === 0 ? 'JBSWY3DPEHPK3PXPIZVT6QHZKLM2WXY4' : 'ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ' });
  if (t === 'VerifySoftwareToken') {
    lastCode = body.UserCode;
    if (body.UserCode !== '123456') return r.fulfill({ status: 400, contentType: 'application/x-amz-json-1.1', json: { __type: 'EnableSoftwareTokenMFAException', message: 'bad' } });
    return ok({ Status: 'SUCCESS' });
  }
  if (t === 'SetUserMFAPreference') { mfaOn = true; return ok({}); }
  ok({ AuthenticationResult: { AccessToken: jwt(), RefreshToken: 'rt' } });
});
const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' };
await page.route('https://api.test/**', async (r) => {
  const req = r.request(); const url = new URL(req.url()); const m = req.method(); const p = url.pathname;
  if (m === 'OPTIONS') return r.fulfill({ status: 204, headers: cors });
  const json = (body, status = 200) => r.fulfill({ status, headers: cors, json: body });
  log.push(`${m} ${p}`);
  if (p === '/config' && !req.headers()['authorization']) return json({ detail: 'Unauthorized' }, 401);
  if (p === '/config') return json({ business_name: 'Sample Service Co.', payment_modes: ['Cash', 'UPI', 'Cheque'], bill_title: 'Invoice cum Receipt', required_fields: [] });
  if (mode403) return json({ detail: mode403 }, 403);
  if (p === '/me') return json({ id: 'a1', name: 'Owner Admin', role: 'admin', authenticator: mfaOn });
  if (!mfaOn) return json({ detail: 'authenticator_required' }, 403);
  if (p === '/admin/users' && m === 'GET') return json({ items: users });
  if (p === '/bills' && m === 'POST') {
    if (failBillPost) return r.abort('internetdisconnected');
    const b = JSON.parse(req.postData()); lastPost = b;
    const who = users.find((x) => x.id === b.attended_by);
    const created = { ...mk(`D-00000${bills.length + 1}`, b.customer_name, who ? who.display_name : 'Owner Admin', b.attended_by || 'a1', Number(b.items[0].amount).toFixed(2), b.payment_mode), entered_by_name: 'Owner Admin', items: b.items.map((i) => ({ description: i.description, amount: Number(i.amount).toFixed(2) })) };
    bills.unshift(created);
    return json(created, 201);
  }
  if (p === '/admin/users' && m === 'POST') { const b = JSON.parse(req.postData()); users.push({ id: 'n' + users.length, username: b.username, display_name: b.display_name, role: 'worker', active: true }); return json({ username: 'acme.' + b.username }, 201); }
  const u = p.match(/^\/admin\/users\/([^/]+)\/(revoke|restore|password|reset-authenticator)$/);
  if (u) { const t = users.find((x) => x.id === u[1]); if (u[2] === 'revoke') t.active = false; if (u[2] === 'restore') t.active = true; return json({ ok: true }); }
  if (p === '/admin/bills') {
    const q = url.searchParams.get('q'), w = url.searchParams.get('worker'), pm = url.searchParams.get('payment_mode'), inc = url.searchParams.get('include_cancelled') === 'true';
    let items = [...bills, ...calls].filter((b) => (inc || b.status !== 'cancelled') && (!w || b.worker_id === w) && (!pm || b.payment_mode === pm || b.type === 'call'));
    if (q) items = items.filter((b) => b.type === 'bill' && (b.bill_no.toLowerCase() === q.toLowerCase() || b.phone.includes(q)));
    return json({ items: items.map(({ items: _i, ...rest }) => rest), truncated: false });
  }
  const one = p.match(/^\/admin\/bills\/([^/]+)(\/log|\/pdf|\/cancel)?$/);
  if (one) {
    const b = bills.find((x) => x.bill_no === one[1]);
    if (!b) return json({ detail: 'not found' }, 404);
    if (one[2] === '/log') return json({ items: b.edited ? [{ field: 'payment_mode', old: 'UPI', new: 'Cash', by_name: 'Meena T', at: new Date().toISOString() }] : [] });
    if (one[2] === '/cancel') { b.status = 'cancelled'; return json(b); }
    if (m === 'PATCH') { Object.assign(b, JSON.parse(req.postData()), { edited: true, version: (b.version || 1) + 1 }); return json(b); }
    return json(b);
  }
  if (p === '/admin/summary') { const live = bills.filter((b) => b.status === 'active'); return json({ start: today, end: today, payment_mode: '', amount: live.reduce((s, b) => s + Number(b.total), 0).toFixed(2), billed: live.length, no_bill: 1, calls_total: live.length + 1, cancelled: bills.length - live.length, by_worker: [{ worker_id: 'w1', name: 'Ravi K', bills: 1, no_bill: 1, amount: '1200.00' }, { worker_id: 'w2', name: 'Meena T', bills: 1, no_bill: 0, amount: '850.00' }], by_mode: [{ mode: 'UPI', bills: 1, amount: '1200.00' }, { mode: 'Cash', bills: 1, amount: '850.00' }] }); }
  if (p === '/admin/export.csv') return r.fulfill({ status: 200, headers: { ...cors, 'content-type': 'text/csv' }, body: 'Bill no,Total\r\nD-000002,1200.00\r\n' });
  return json({ detail: 'unmocked ' + p }, 500);
});

const step = async (name, fn) => { try { await fn(); console.log('PASS', name); } catch (e) { console.log('FAIL', name, '-', e.message.split('\n')[0]); problems.push(name); } };

await page.goto(base);
await step('admin sign-in without authenticator goes to set-up (never to data)', async () => {
  await page.getByLabel('Username').fill('owner.a');
  await page.getByLabel('Password').fill('Passw0rd123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('heading', { name: 'Set up your authenticator' }).waitFor({ timeout: 4000 });
  await page.getByText('JBSW Y3DP EHPK 3PXP IZVT 6QHZ KLM2 WXY4').waitFor();
  const href = await page.getByRole('link', { name: 'Open in authenticator app' }).getAttribute('href');
  if (!href.startsWith('otpauth://totp/') || !href.includes('secret=JBSWY3DPEHPK3PXPIZVT6QHZKLM2WXY4')) throw new Error('bad link ' + href);
  if (log.some((l) => l.startsWith('GET /admin'))) throw new Error('admin data was requested before enrolment');
});
await step('reloading during set-up keeps the same key (a new one would silently break the app they just configured)', async () => {
  await page.reload();
  await page.getByRole('heading', { name: 'Set up your authenticator' }).waitFor({ timeout: 4000 });
  await page.getByText('JBSW Y3DP EHPK 3PXP IZVT 6QHZ KLM2 WXY4').waitFor({ timeout: 3000 });
  if (assoc !== 1) throw new Error('asked Cognito for ' + assoc + ' keys');
});
await step('wrong code is rejected, right code turns it on', async () => {
  await page.getByLabel('Code').fill('000000');
  await page.getByRole('button', { name: 'Turn on' }).click();
  await page.getByText('That code is not right').waitFor({ timeout: 3000 });
  await page.getByLabel('Code').fill('123 456');
  await page.getByRole('button', { name: 'Turn on' }).click();
  await page.getByRole('heading', { name: 'All bills' }).waitFor({ timeout: 4000 });
  if (lastCode !== '123456') throw new Error('code sent: ' + lastCode);
});
await step('bills list: everyone, calls included, cancelled hidden', async () => {
  await page.getByText('Third Person').waitFor();
  await page.getByText('Second Person').waitFor();
  await page.getByText('Call done, no bill').waitFor();
  await page.getByText('Edited', { exact: true }).waitFor();
  if (await page.getByText('Old Cancelled').count()) throw new Error('cancelled shown by default');
});
await step('filters: worker, search, show cancelled', async () => {
  await page.locator('#worker').selectOption('w1');
  await page.waitForTimeout(500);
  if (await page.getByText('Third Person').count()) throw new Error('worker filter ignored');
  await page.locator('#worker').selectOption('');
  await page.getByLabel('Search').fill('D-000002');
  await page.waitForTimeout(700);
  if ((await page.locator('.item .t', { hasText: 'Person' }).count()) !== 1) throw new Error('search by number');
  await page.getByLabel('Search').fill('');
  await page.getByLabel('Show cancelled bills').check();
  await page.getByText('Old Cancelled').waitFor({ timeout: 3000 });
  await page.locator('.badge', { hasText: 'Cancelled' }).waitFor();
  await page.getByLabel('Show cancelled bills').uncheck();
});
await step('admin bill detail shows edit history and an Edit button', async () => {
  await page.getByText('Third Person').click();
  await page.getByRole('heading', { name: 'Bill D-000003' }).waitFor();
  await page.getByText('Payment mode: UPI → Cash').waitFor({ timeout: 3000 });
  await page.getByRole('button', { name: 'Edit', exact: true }).waitFor();
});
await step('admin edits a saved bill through the admin API', async () => {
  await page.getByRole('button', { name: 'Edit', exact: true }).click();
  await page.getByRole('heading', { name: 'Edit D-000003' }).waitFor();
  if (await page.locator('#attended').count()) throw new Error('Attended by shown while editing');
  await page.getByRole('button', { name: 'UPI' }).click();
  log.length = 0;
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('heading', { name: 'Bill D-000003' }).waitFor({ timeout: 3000 });
  if (!log.includes('PATCH /admin/bills/D-000003')) throw new Error('edit did not use the admin API: ' + log.join(','));
});
await step('cancel needs a confirmation, then the bill leaves the list', async () => {
  await page.getByRole('button', { name: 'Cancel bill' }).click();
  await page.getByText('The number is never reused').waitFor();
  await page.getByRole('button', { name: 'Keep it' }).click();
  if (bills[0].status !== 'active') throw new Error('cancelled without confirming');
  await page.getByRole('button', { name: 'Cancel bill' }).click();
  await page.getByRole('button', { name: 'Yes, cancel it' }).click();
  await page.getByRole('heading', { name: 'All bills' }).waitFor({ timeout: 4000 });
  await page.waitForTimeout(400);
  if (await page.getByText('Third Person').count()) throw new Error('still listed');
});
await step('summary', async () => {
  await page.getByRole('link', { name: 'Summary' }).click();
  await page.getByRole('heading', { name: 'Summary' }).waitFor();
  await page.getByText('₹1,200', { exact: true }).first().waitFor({ timeout: 3000 });
  await page.getByText('By associate').waitFor();
  await page.getByText('Ravi K').first().waitFor();
});
await step('workers: list, switch off, add associate', async () => {
  await page.getByRole('link', { name: 'Associates' }).click();
  await page.getByRole('heading', { name: 'Associates' }).waitFor();
  await page.getByText('Meena T').first().click();
  await page.getByRole('button', { name: 'Switch off' }).click();
  await page.locator('.badge', { hasText: 'Switched off' }).waitFor({ timeout: 3000 });
  await page.getByRole('button', { name: 'Add associate' }).click();
  await page.getByLabel('Name on bills').fill('Arun S');
  await page.getByLabel('Username').fill('arun.s');
  await page.getByLabel('Password').fill('Passw0rd123');
  await page.getByRole('button', { name: 'Create associate' }).click();
  await page.getByText('Arun S').first().waitFor({ timeout: 4000 });
});
await step('own row has no destructive actions', async () => {
  await page.locator('.item .t', { hasText: 'Owner Admin' }).click();
  await page.getByText('This is you.').waitFor();
});
await step('export downloads a csv named for the range', async () => {
  await page.getByRole('link', { name: 'Export' }).click();
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 4000 }), page.getByRole('button', { name: 'Download CSV' }).click()]);
  if (!/^astrisk-bills-\d{4}-\d{2}-\d{2}-\d{4}-\d{2}-\d{2}\.csv$/.test(dl.suggestedFilename())) throw new Error(dl.suggestedFilename());
});
await step('admin Bills screen has New bill and No bill side by side; No bill opens the details form', async () => {
  await page.getByRole('link', { name: 'Bills' }).click();
  await page.getByRole('heading', { name: 'All bills' }).waitFor();
  const a = await page.getByRole('button', { name: 'New bill' }).boundingBox();
  const b = await page.getByRole('button', { name: 'No bill', exact: true }).boundingBox();
  if (!a || !b || Math.abs(a.y - b.y) > 4 || b.x < a.x + a.width - 1) throw new Error('not side by side: ' + JSON.stringify([a, b]));
  await page.getByRole('button', { name: 'No bill', exact: true }).click();
  await page.getByLabel('Product').waitFor({ timeout: 3000 });
  await page.goBack();
  await page.getByRole('heading', { name: 'All bills' }).waitFor();
});
await step('admin bills for an associate: Attended by is sent, Entered by is shown', async () => {
  await page.getByRole('link', { name: 'Bills' }).click();
  await page.getByRole('heading', { name: 'All bills' }).waitFor();
  await page.getByRole('button', { name: 'New bill' }).click();
  await page.locator('#attended option', { hasText: 'Ravi K' }).waitFor({ state: 'attached', timeout: 3000 });
  await page.getByRole('button', { name: 'Mark call done, no bill' }).waitFor({ timeout: 2000 }); // admins attend calls too
  await page.locator('#attended').selectOption({ label: 'Ravi K' });
  await page.getByLabel('Customer name').fill('Admin Entry');
  await page.getByLabel('Phone').fill('9988776655');
  await page.getByLabel('Particulars').first().fill('Pump');
  await page.getByLabel('Amount').first().fill('400');
  await page.getByRole('button', { name: 'Cash' }).click();
  await page.getByRole('button', { name: 'Save bill' }).click();
  await page.getByRole('heading', { name: 'Bill D-000004' }).waitFor({ timeout: 4000 });
  await page.getByText('Entered by Owner Admin').waitFor();
  if (lastPost?.attended_by !== 'w1') throw new Error('attended_by sent: ' + JSON.stringify(lastPost?.attended_by));
});
await step('account menu names the signed-in admin and signs out', async () => {
  await page.getByRole('button', { name: 'Back' }).click();
  await page.getByRole('heading', { name: 'All bills' }).waitFor();
  await page.getByRole('button', { name: 'Account' }).click();
  await page.getByText('Signed in as Owner Admin').waitFor();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.getByRole('heading', { name: 'Sign in' }).waitFor({ timeout: 3000 });
  await page.getByLabel('Username').fill('owner.a');
  await page.getByLabel('Password').fill('Passw0rd123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('heading', { name: 'All bills' }).waitFor({ timeout: 4000 });
});
await step('offline admin bill keeps the associate (attended_by) in the draft', async () => {
  failBillPost = true;
  await page.getByRole('button', { name: 'New bill' }).click();
  await page.locator('#attended option', { hasText: 'Ravi K' }).waitFor({ state: 'attached', timeout: 3000 });
  await page.locator('#attended').selectOption({ label: 'Ravi K' });
  await page.getByLabel('Customer name').fill('Offline Admin');
  await page.getByLabel('Phone').fill('9000011111');
  await page.getByLabel('Particulars').first().fill('Valve');
  await page.getByLabel('Amount').first().fill('120');
  await page.getByRole('button', { name: 'Cash' }).click();
  await page.getByRole('button', { name: 'Save bill' }).click();
  await page.getByRole('heading', { name: 'All bills' }).waitFor({ timeout: 4000 });
  await page.locator('.badge', { hasText: 'Not synced' }).waitFor({ timeout: 3000 });
  const stored = await page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith('astrisk.drafts.')).flatMap((k) => JSON.parse(localStorage.getItem(k))));
  const d = stored.find((x) => x.payload.customer_name === 'Offline Admin');
  if (!d || d.payload.attended_by !== 'w1' || d.attended_by_name !== 'Ravi K') throw new Error('draft lost the associate: ' + JSON.stringify(d));
  failBillPost = false;
  await page.locator('.item', { hasText: 'Offline Admin' }).locator('button.main').click();
  await page.locator('#attended').waitFor({ timeout: 3000 });
  await page.waitForFunction(() => document.getElementById('attended')?.value === 'w1', null, { timeout: 3000 });
  await page.getByRole('button', { name: 'Discard this draft' }).click();
  await page.getByRole('heading', { name: 'All bills' }).waitFor({ timeout: 3000 });
});
await step('lost authenticator mid-session sends the admin back to set-up', async () => {
  mfaOn = false;
  await page.getByRole('link', { name: 'Summary' }).click();
  await page.getByRole('heading', { name: 'Set up your authenticator' }).waitFor({ timeout: 4000 });
  mfaOn = true;
});
await step('switched-off account is signed out with a clear message', async () => {
  mode403 = 'account is not active';
  await page.reload();
  await page.getByText('Your access was switched off. Ask your admin.').waitFor({ timeout: 4000 });
  await page.getByRole('heading', { name: 'Sign in' }).waitFor();
});

console.log('\nrequests:', log.length, '| problems:', problems.length ? problems : 'none');
await browser.close(); server.close();
process.exit(problems.length ? 1 : 0);
