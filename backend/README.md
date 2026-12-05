# Backend

FastAPI running in one Lambda behind an API Gateway HTTP API.

```powershell
cd backend
python -m venv .venv ; .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q          # uses moto, no AWS account needed
ruff check . ; ruff format --check .
```

`./build.sh` assembles the Lambda package into `build/` (Linux arm64 wheels, Python 3.13). Terraform zips it. CI runs it before every plan and deploy.

## Endpoints (worker)

| Method and path | Purpose |
|---|---|
| `GET /me` | Who am I (name, role) |
| `POST /bills` | Create a bill; the server assigns the number and total. Send a `client_id` per draft so a retry never duplicates |
| `GET /bills?kind=all\|bill\|call&q=&start=&end=` | My work, newest first. Searching without dates searches all time |
| `GET /bills/{no}` · `PATCH /bills/{no}` | View, or edit (send the `version` you loaded; a stale one gets 409) |
| `GET /bills/{no}/log` | Edit history |
| `GET /bills/{no}/pdf` | PDF generated on demand |
| `POST /calls` | Mark a call done, no bill |

## Endpoints (admin)

All need an active admin whose account has an authenticator app enrolled (otherwise 403 `authenticator_required`; the app then shows the set-up screen). Workers always get 403.

| Method and path | Purpose |
|---|---|
| `GET /admin/bills?start&end&q&worker&payment_mode&include_cancelled` | Every bill and call, newest first. `q` is a bill number or a phone. Max 93 days |
| `GET /admin/bills/{no}` · `/log` · `/pdf` | Any bill, its edit log, its PDF (cancelled bills are marked) |
| `POST /admin/bills/{no}/cancel` | Cancel (logged, never deleted, number never reused) |
| `GET /admin/summary?start&end&payment_mode` | Money, call counts, by worker, by payment mode. Cancelled bills are left out of money |
| `GET /admin/export.csv?start&end` | CSV with spreadsheet-formula protection |
| `GET /admin/users` · `POST /admin/users` | List; add a worker |
| `POST /admin/users/{id}/password` · `/revoke` · `/restore` · `/reset-authenticator` | Manage accounts. You cannot revoke yourself or the last active admin |

Admins do not edit bills (not in the requirements). Each admin action writes one `audit` line to CloudWatch.

## Rules enforced here

- Token is verified by API Gateway; every request then re-reads the user record, so a revoked account is refused immediately (403).
- Workers only reach their own bills. Someone else's bill answers 404, not 403.
- Cancelled bills are hidden from workers.
- An edit and its log entries are written in one DynamoDB transaction. There is no endpoint that changes or deletes log entries, and the Lambda role has no `DeleteItem`.
- Business details come from the SSM parameter named by `BUSINESS_PARAM` (JSON), never from the repo.

## Dev bootstrap

Create the first admins (and any dev worker) with `scripts/seed_user.py`. After that, associates are added from the app.

## Company bill

`scripts/company_bill.py <details.json>` turns one company's details into the SSM configuration and a preview PDF. Keep the details under `local/` (git-ignored). It is wrapped by the `company-bill` Claude Code skill in `.claude/skills/`.

## Known limits

- PDFs use built-in fonts, so text outside Latin-1 (for example Tamil) prints as `?`. Fix by bundling a font if the client needs it.
