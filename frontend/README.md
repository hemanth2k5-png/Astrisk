# Frontend

An installable web app (PWA): plain HTML, CSS and JavaScript modules. No framework, no build step. Terraform uploads this folder to S3 behind CloudFront (`infra/modules/frontend`).

| Path | What |
|---|---|
| `index.html`, `css/app.css` | Shell and the "Carbon Copy" styles |
| `js/app.js` | Hash router, boot, offline banner, draft sync |
| `js/auth.js` | Sign-in with Cognito (password, then a TOTP code for admins), token refresh |
| `js/api.js` | Authenticated calls; tells "no signal" apart from "access switched off" |
| `js/drafts.js` | Bills saved on the phone when offline; each has a `client_id` so a retry can't duplicate |
| `js/share.js` | Share sheet with the PDF attached, download, print |
| `js/views/` | Login, My work, bill form (new, draft, edit), bill detail (also used by admins) |
| `js/views/admin/` | Admin: all bills, summary, workers, export, authenticator set-up |
| `sw.js` | Offline shell (network first) |
| `config.json` | **Not in git.** Terraform writes it (API URL, Cognito client ID) |

## Rules

- Text from users is only ever inserted with `textContent` (the `h()` helper), never `innerHTML`.
- No inline scripts or `style` attributes: CloudFront sends a strict Content-Security-Policy.
- Company-specific wording (business name, bill title, payment modes) comes from the API's `/config`, not from this code.
- Amounts are previewed in whole paise to avoid floating point errors. The server calculates the real total.

## Tests

```powershell
node --test js/        # money helpers (amount in words, Indian digit grouping)
# browser tests: see ../e2e
```

## Running locally

There is no local server in the repo. Serve this folder with any static server and put a `config.json` next to `index.html`:

```json
{ "api_url": "https://<api-id>.execute-api.ap-south-1.amazonaws.com", "region": "ap-south-1", "client_id": "<cognito web client id>" }
```

The deployed API only allows the CloudFront origin (CORS), so test against the deployed app, or temporarily widen `cors_origins` in dev.

## Admins

The app asks `/me` for the role. Admins get the tab bar (Bills, Summary, Workers, Export) instead of My work, and do not create bills. An admin without an authenticator app is sent to the set-up screen before any admin data is requested. Admin screens need a connection (no offline drafts).

Browser tests live in `../e2e` (see its README).
