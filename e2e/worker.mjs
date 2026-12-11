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

let seq = 0;
const bills = [];
let failPost = false;
let requiredFields = [];
let blockNet = false;
const log = [];
const problems = [];

const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, channel: process.env.CHROME_PATH ? undefined : 'chrome', headless: true });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block' });
const page = await ctx.newPage();
page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
page.on('console', (m) => { if (m.type() === 'error') problems.push('console: ' + m.text()); });

await page.route('**/config.json', (r) => r.fulfill({ json: { api_url: 'https://api.test', region: 'ap-south-1', client_id: 'cid' } }));
await page.route('https://cognito-idp.ap-south-1.amazonaws.com/', async (r) => {
  if (blockNet) return r.abort('internetdisconnected');
  const target = r.request().headers()['x-amz-target'];
  log.push('cognito ' + target);
  if (target === 'AWSCognitoIdentityProviderService.ChangePassword') {
    const sent = JSON.parse(r.request().postData());
    if (!sent.AccessToken) return r.fulfill({ status: 400, contentType: 'application/x-amz-json-1.1', json: { __type: 'NotAuthorizedException' } });
    if (sent.PreviousPassword !== 'Passw0rd123') return r.fulfill({ status: 400, contentType: 'application/x-amz-json-1.1', json: { __type: 'NotAuthorizedException' } });
    if (sent.ProposedPassword.length < 10) return r.fulfill({ status: 400, contentType: 'application/x-amz-json-1.1', json: { __type: 'InvalidPasswordException' } });
    return r.fulfill({ contentType: 'application/x-amz-json-1.1', json: {} });
  }
  r.fulfill({ contentType: 'application/x-amz-json-1.1', json: { AuthenticationResult: { AccessToken: jwt(), RefreshToken: 'rt' } } });
});
const callBodies = [];
const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' };
await page.route('https://api.test/**', async (r) => {
  if (blockNet) return r.abort('internetdisconnected');
  const req = r.request(); const url = new URL(req.url()); const m = req.method();
  if (m === 'OPTIONS') return r.fulfill({ status: 204, headers: cors });
  const json = (body, status = 200) => r.fulfill({ status, headers: cors, json: body });
  log.push(`${m} ${url.pathname}`);
  if (url.pathname === '/config') {
    if (!req.headers()['authorization']) return json({ detail: 'Unauthorized' }, 401); // like the real API: no token, no settings
    return json({ business_name: 'Sample Service Co.', payment_modes: ['Cash', 'UPI', 'Cheque'], bill_title: 'Invoice cum Receipt', required_fields: requiredFields, support_phone: '+91 90000 00000', support_email: 'help@example.com' });
  }
  if (url.pathname === '/me') return json({ id: 'w1', name: 'Asha Test', role: 'worker' });
  if (url.pathname === '/calls') {
    callBodies.push(req.postDataJSON());
    return json({ type: 'call', id: 'c1', created_at: new Date().toISOString(), day: new Date().toISOString().slice(0, 10), product: 'Washing machine', location: 'Adyar' }, 201);
  }
  if (m === 'POST' && url.pathname === '/bills') {
    if (failPost) return r.abort('internetdisconnected');
    const body = JSON.parse(req.postData());
    const total = body.items.reduce((s, i) => s + Number(i.amount), 0).toFixed(2);
    const bill = { ...body, bill_no: `D-${String(++seq).padStart(6, '0')}`, total, items: body.items.map((i) => ({ ...i, amount: Number(i.amount).toFixed(2) })), version: 1, edited: false, status: 'active', worker_name: 'Asha Test', created_at: new Date().toISOString(), day: new Date().toISOString().slice(0, 10) };
    bills.unshift(bill);
    return json(bill, 201);
  }
  if (m === 'GET' && url.pathname === '/bills') return json({ items: bills.filter((b) => !url.searchParams.get('q') || b.customer_name.toLowerCase().includes(url.searchParams.get('q').toLowerCase())).map((b) => ({ type: 'bill', bill_no: b.bill_no, customer_name: b.customer_name, phone: b.phone, total: b.total, payment_mode: b.payment_mode, created_at: b.created_at, day: b.day, edited: b.edited })) });
  const one = url.pathname.match(/^\/bills\/([^/]+)(\/pdf|\/log)?$/);
  if (one) {
    const b = bills.find((x) => x.bill_no === one[1]);
    if (!b) return json({ detail: 'not found' }, 404);
    if (one[2] === '/pdf') return r.fulfill({ status: 200, headers: { ...cors, 'content-type': 'application/pdf' }, body: '%PDF-1.4 fake' });
    if (one[2] === '/log') return json({ items: [] });
    if (m === 'PATCH') { Object.assign(b, JSON.parse(req.postData()), { edited: true, version: b.version + 1 }); return json(b); }
    return json(b);
  }
  return json({ detail: 'unmocked ' + url.pathname }, 500);
});

const step = async (name, fn) => { try { await fn(); console.log('PASS', name); } catch (e) { console.log('FAIL', name, '-', e.message.split('\n')[0]); problems.push(name); } };
const text = async (sel) => (await page.locator(sel).first().innerText());

await page.goto(base);
await step('login shows the app name', async () => {
  await page.getByRole('heading', { name: 'Astrisk' }).waitFor({ timeout: 3000 });
});
await step('the Show button reveals the password and Hide covers it again', async () => {
  await page.getByLabel('Password').fill('abc');
  await page.getByRole('button', { name: 'Show' }).click();
  if ((await page.locator('#p').getAttribute('type')) !== 'text') throw new Error('not shown');
  await page.getByRole('button', { name: 'Hide' }).click();
  if ((await page.locator('#p').getAttribute('type')) !== 'password') throw new Error('not hidden');
  await page.getByLabel('Password').fill('');
});
await step('empty credentials are rejected without a request', async () => {
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByText('Enter your username and password.').waitFor({ timeout: 2000 });
});
await step('sign in lands on My work', async () => {
  await page.getByLabel('Username').fill('asha');
  await page.getByLabel('Password').fill('Passw0rd123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('heading', { name: 'My work' }).waitFor({ timeout: 3000 });
  await page.getByText('Asha Test', { exact: true }).waitFor();
  if (await page.getByText('Sample Service Co.', { exact: true }).count()) throw new Error('company name should not show on My work');
});
await step('reloading the page keeps the session and lands on My work (not the start-up error)', async () => {
  await page.reload();
  await page.getByRole('heading', { name: 'My work' }).waitFor({ timeout: 3000 });
});
await step('change password: wrong current password and weak new password are explained, a good change closes the form', async () => {
  await page.getByRole('button', { name: 'Account' }).click();
  await page.getByRole('button', { name: 'Change password' }).click();
  await page.getByLabel('Current password').fill('wrong-one');
  await page.getByLabel('New password').fill('Newpassw0rd99');
  await page.getByRole('button', { name: 'Save new password' }).click();
  await page.getByText('Your current password is not right.').waitFor({ timeout: 3000 });
  await page.getByLabel('Current password').fill('Passw0rd123');
  await page.getByLabel('New password').fill('short');
  await page.getByRole('button', { name: 'Save new password' }).click();
  await page.getByText('The new password needs at least 10 characters').first().waitFor({ timeout: 3000 });
  await page.getByLabel('New password').fill('Newpassw0rd99');
  await page.getByRole('button', { name: 'Save new password' }).click();
  await page.getByText('Password changed.').waitFor({ timeout: 3000 });
  if (await page.getByLabel('Current password').isVisible()) throw new Error('form still open');
  await page.getByRole('button', { name: 'Account' }).click(); // close the account panel again
});
await step('Account shows the support contact as tap-to-call and tap-to-email links', async () => {
  await page.getByRole('button', { name: 'Account' }).click();
  await page.getByRole('link', { name: '+91 90000 00000' }).waitFor({ timeout: 2000 });
  await page.getByRole('link', { name: 'help@example.com' }).waitFor({ timeout: 2000 });
  await page.getByRole('button', { name: 'Account' }).click();
});
await step('No bill asks for product and location, then records the call', async () => {
  await page.locator('.footbar').getByRole('button', { name: 'No bill', exact: true }).click(); // the bottom-bar button, not the filter chip
  await page.getByRole('heading', { name: 'Call done, no bill' }).waitFor({ timeout: 3000 });
  await page.getByRole('button', { name: 'Save call, no bill' }).click();
  await page.getByText('Enter the product and the location.').waitFor({ timeout: 2000 });
  if (callBodies.length) throw new Error('sent without details');
  await page.getByLabel('Product').fill('Washing machine');
  await page.getByLabel('Location').fill('Adyar');
  await page.getByRole('button', { name: 'Save call, no bill' }).click();
  await page.getByRole('heading', { name: 'My work' }).waitFor({ timeout: 3000 });
  if (callBodies[0]?.product !== 'Washing machine' || callBodies[0]?.location !== 'Adyar') throw new Error(JSON.stringify(callBodies));
});
await step('new bill: live total and words', async () => {
  await page.getByRole('button', { name: 'New bill' }).click();
  await page.getByLabel('Customer name').fill('Test <b>Customer</b>');
  await page.getByLabel('Phone').fill('98765 43210');
  await page.getByLabel('Particulars').first().fill('Capacitor');
  await page.getByLabel('Amount').first().fill('1,500');
  await page.getByRole('button', { name: 'Add item' }).click();
  await page.getByLabel('Particulars').nth(1).fill('Labour');
  await page.getByLabel('Amount').nth(1).fill('500');
  await page.locator('.ptable .sum', { hasText: '₹2,000' }).waitFor();
  await page.getByText('Rupees two thousand only').waitFor();
});
await step('payment mode is required', async () => {
  await page.getByRole('button', { name: 'Save and share PDF' }).click();
  await page.getByText('Choose how the customer paid.').waitFor({ timeout: 2000 });
  // The group carries the message; a mode button cannot be aria-invalid.
  if (await page.locator('.mode[aria-invalid]').count()) throw new Error('mode button marked aria-invalid');
  if ((await page.locator('.modes[aria-describedby="form-error"]').count()) !== 1) throw new Error('payment group not described by the error');
});
await step('save creates the bill and opens detail; customer text is not rendered as HTML', async () => {
  await page.getByRole('button', { name: 'UPI' }).click();
  await page.getByRole('button', { name: 'Save and share PDF' }).click();
  await page.getByRole('heading', { name: 'Bill D-000001' }).waitFor({ timeout: 4000 });
  await page.getByText('Test <b>Customer</b>').waitFor();
  if (await page.locator('dd b').count()) throw new Error('markup was injected');
});
await step('detail shows total and share/download/print, and no Edit for an associate', async () => {
  await page.getByText('₹2,000').first().waitFor();
  for (const n of ['Share PDF', 'Download', 'Print']) await page.getByRole('button', { name: n }).waitFor();
  if (await page.getByRole('button', { name: 'Edit', exact: true }).count()) throw new Error('associate can edit a saved bill');
  await page.getByText('Ask your admin to correct it.').waitFor();
});
await step('download fetches the PDF', async () => {
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 4000 }), page.getByRole('button', { name: 'Download' }).click()]);
  if (dl.suggestedFilename() !== 'D-000001.pdf') throw new Error('name ' + dl.suggestedFilename());
});
await step('a saved bill cannot be opened for editing by typing the address', async () => {
  await page.goto(base + '/#/bill/D-000001/edit');
  await page.getByRole('heading', { name: 'Bill D-000001' }).waitFor({ timeout: 3000 });
  if (await page.getByRole('button', { name: 'Save changes' }).count()) throw new Error('edit form opened');
  await page.getByRole('button', { name: 'Back' }).click();
  await page.getByRole('heading', { name: 'My work' }).waitFor();
});
await step('offline save keeps a draft on the phone', async () => {
  failPost = true;
  await page.getByRole('button', { name: 'New bill' }).click();
  await page.getByLabel('Customer name').fill('Offline Person');
  await page.getByLabel('Phone').fill('9111122222');
  await page.getByLabel('Particulars').first().fill('Hose');
  await page.getByLabel('Amount').first().fill('300');
  await page.getByRole('button', { name: 'Cash' }).click();
  await page.getByRole('button', { name: 'Save and share PDF' }).click();
  await page.locator('.badge', { hasText: 'Not synced' }).waitFor({ timeout: 4000 });
  await page.getByText('Offline Person').waitFor();
});
await step('draft syncs when the connection returns, exactly once', async () => {
  failPost = false;
  await page.getByRole('button', { name: 'Sync now' }).click();
  await page.locator('.badge', { hasText: 'Not synced' }).waitFor({ state: 'detached', timeout: 4000 });
  await page.getByText('Offline Person').waitFor();
  const posts = log.filter((l) => l === 'POST /bills').length;
  if (bills.length !== 2) throw new Error(`expected 2 bills, have ${bills.length} (posts ${posts})`);
});
await step('a company-required field blocks saving until it is filled', async () => {
  requiredFields = ['machine_serial'];
  await page.reload();
  await page.getByRole('heading', { name: 'My work' }).waitFor({ timeout: 4000 });
  await page.getByRole('button', { name: 'New bill' }).click();
  await page.getByLabel('Customer name').fill('Required Person');
  await page.getByLabel('Phone').fill('9333344444');
  await page.getByLabel('Particulars').first().fill('Switch');
  await page.getByLabel('Amount').first().fill('100');
  await page.getByRole('button', { name: 'Cash' }).click();
  const before = bills.length;
  await page.getByRole('button', { name: 'Save and share PDF' }).click();
  await page.getByText('Enter the serial number.').waitFor({ timeout: 2000 });
  if ((await page.locator('#machine_serial[aria-invalid="true"]').count()) !== 1) throw new Error('serial field not flagged');
  if (bills.length !== before) throw new Error('saved without the required field');
  if (await page.getByPlaceholder('Serial number, optional').count()) throw new Error('required field still says optional');
  await page.getByLabel('Serial no.').fill('SN-0001');
  await page.getByRole('button', { name: 'Save and share PDF' }).click();
  await page.getByRole('heading', { name: /^Bill D-/ }).waitFor({ timeout: 4000 });
  await page.getByRole('button', { name: 'Back' }).click();
  await page.getByRole('heading', { name: 'My work' }).waitFor();
  requiredFields = [];
  await page.reload();
  await page.getByRole('heading', { name: 'My work' }).waitFor({ timeout: 4000 });
});
await step('search finds by name', async () => {
  await page.getByLabel('Search').fill('offline');
  await page.waitForTimeout(600);
  if (await page.getByText('Test <b>Customer</b>').count()) throw new Error('filter ignored');
});
await step('sign out returns to login', async () => {
  await page.getByLabel('Search').fill('');
  await page.getByRole('button', { name: 'Account' }).click();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.getByRole('heading', { name: 'Sign in' }).waitFor({ timeout: 3000 });
});

await step('expired token + no signal: app opens, bill is kept as a draft (not sent to login)', async () => {
  await page.getByLabel('Username').fill('asha');
  await page.getByLabel('Password').fill('Passw0rd123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('heading', { name: 'My work' }).waitFor();
  await page.evaluate(() => {
    const s = JSON.parse(localStorage.getItem('astrisk.session'));
    s.exp = Date.now() - 1000;
    localStorage.setItem('astrisk.session', JSON.stringify(s));
  });
  blockNet = true;
  await page.reload();
  await page.getByRole('heading', { name: 'My work' }).waitFor({ timeout: 4000 });
  await page.getByRole('button', { name: 'New bill' }).click();
  await page.getByLabel('Customer name').fill('Tunnel Customer');
  await page.getByLabel('Phone').fill('9222233333');
  await page.getByLabel('Particulars').first().fill('Belt');
  await page.getByLabel('Amount').first().fill('250');
  await page.getByRole('button', { name: 'Cash' }).click();
  await page.getByRole('button', { name: 'Save and share PDF' }).click();
  await page.locator('.badge', { hasText: 'Not synced' }).waitFor({ timeout: 4000 });
});
await step('back online: expired token refreshes and the draft sends', async () => {
  blockNet = false;
  const before = bills.length;
  log.length = 0;
  await page.getByRole('button', { name: 'Sync now' }).click();
  await page.locator('.badge', { hasText: 'Not synced' }).waitFor({ state: 'detached', timeout: 4000 });
  if (bills.length !== before + 1) throw new Error('draft not sent');
  if (!log.includes('cognito AWSCognitoIdentityProviderService.InitiateAuth')) throw new Error('no refresh call: ' + log.join(','));
});

console.log('\nrequests:', log.length, '| problems:', problems.length ? problems : 'none');
await browser.close(); server.close();
process.exit(problems.length ? 1 : 0);
