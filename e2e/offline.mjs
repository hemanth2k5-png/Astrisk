// Opening the app with no connection at all. The service worker must be allowed here
// (the other suites block it), because it is what serves the app when the phone is offline.
import { chromium } from 'playwright-core';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../frontend');
const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.webmanifest': 'application/manifest+json' };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (p === '/') p = '/index.html';
  const file = path.join(ROOT, p);
  if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': types[path.extname(file)] || 'application/octet-stream' });
  res.end(fs.readFileSync(file));
}).listen(0);
const base = `http://localhost:${server.address().port}`;

const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const jwt = () => `${b64({ alg: 'none' })}.${b64({ sub: 'w1', username: 'asha', token_use: 'access', exp: Math.floor(Date.now() / 1000) + 900 })}.x`;
const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' };

const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, channel: process.env.CHROME_PATH ? undefined : 'chrome', headless: true });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'allow' });
const problems = [];

// context.route also covers requests made by the service worker itself.
await ctx.route('**/config.json', (r) => r.fulfill({ json: { api_url: 'https://api.test', region: 'ap-south-1', client_id: 'cid' } }));
await ctx.route('https://cognito-idp.ap-south-1.amazonaws.com/', (r) => r.fulfill({ contentType: 'application/x-amz-json-1.1', json: { AuthenticationResult: { AccessToken: jwt(), RefreshToken: 'rt' } } }));
await ctx.route('https://api.test/**', (r) => {
  const p = new URL(r.request().url()).pathname;
  if (r.request().method() === 'OPTIONS') return r.fulfill({ status: 204, headers: cors });
  const json = (b) => r.fulfill({ headers: cors, json: b });
  if (p === '/config' && !r.request().headers()['authorization']) return r.fulfill({ status: 401, headers: cors, json: { detail: 'Unauthorized' } });
  if (p === '/config') return json({ business_name: 'Sample Service Co.', payment_modes: ['Cash', 'UPI', 'Cheque'], bill_title: 'Invoice cum Receipt' });
  if (p === '/me') return json({ id: 'w1', name: 'Asha Test', role: 'worker' });
  if (p === '/bills') return json({ items: [] });
  return r.fulfill({ status: 500, headers: cors, json: { detail: 'unmocked' } });
});

const page = await ctx.newPage();
const step = async (name, fn) => { try { await fn(); console.log('PASS', name); } catch (e) { console.log('FAIL', name, '-', e.message.split('\n')[0]); problems.push(name); } };

await page.goto(base);
await step('first visit online: sign in and let the service worker take over', async () => {
  await page.getByLabel('Username').fill('asha');
  await page.getByLabel('Password').fill('Passw0rd123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('heading', { name: 'My work' }).waitFor({ timeout: 4000 });
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload(); // now controlled by the worker, which caches the app files as they load
  await page.getByRole('heading', { name: 'My work' }).waitFor({ timeout: 4000 });
  await page.waitForTimeout(500);
});
await step('no signal at all: the app still opens, with the offline notice, and New bill works', async () => {
  // Cut the network completely, localhost included. Only the service worker's cache can answer now.
  await ctx.setOffline(true);
  await page.reload();
  await page.getByRole('heading', { name: 'My work' }).waitFor({ timeout: 6000 });
  await page.getByText('You are offline').waitFor();
  await page.getByRole('button', { name: 'New bill' }).click();
  await page.getByRole('heading', { name: 'Invoice cum receipt' }).waitFor({ timeout: 4000 });
});
await ctx.setOffline(false);
console.log('\nproblems:', problems.length ? problems : 'none');
await browser.close(); server.close();
process.exit(problems.length ? 1 : 0);
