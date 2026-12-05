# Browser tests

Real Chrome, the real `frontend/` code, with the API and Cognito mocked in the test. They also enforce the same Content-Security-Policy CloudFront sends, so an inline script or style would fail here.

```powershell
cd e2e
npm install
npm test                      # uses the installed Chrome
$env:CHROME_PATH = "C:\Program Files\Google\Chrome\Application\chrome.exe"   # if Chrome is not found
```

- `worker.mjs`: sign in, new bill, share/download, edit, offline drafts and sync, expired token while offline, search, sign out.
- `admin.mjs`: authenticator set-up (no admin data is requested before it; a reload keeps the same key), filters, cancel with confirmation, summary, workers, export, a revoked account.
- `offline.mjs`: with the service worker active and the network fully cut, the app still opens and New bill works.

Not run in CI yet. The mocks stand in for the real API: they prove the screens behave, not that the deployed API answers the same way.
