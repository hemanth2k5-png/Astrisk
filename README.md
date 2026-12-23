# Astrisk

A mobile-first billing app for small field-service businesses. Associates create, share and print PDF invoices from their phones; admins track every bill and call. Serverless on AWS (Lambda, DynamoDB, Cognito), built with Terraform and GitHub Actions.

> **Status:** live since December 2026 with its first business, on the web and as an Android app.

## Try it

| | |
|---|---|
| **Web app** | https://d3ewfrmbup6ge1.cloudfront.net |
| **Android app** | [Download the APK](https://github.com/hemanth2k5-png/Astrisk/releases/latest/download/Astrisk.apk) (install it, then allow "install from unknown sources" if your phone asks) |

The demo company is filled with made-up data. Sign in with either account (password `Pass123456`):

| Username | Role | What you can do |
|---|---|---|
| `demo.admin` | Admin | See every bill and call, edit and cancel bills, view the summary, export CSV, add associates |
| `demo.associate` | Associate | Create bills, share them as PDFs, mark calls done with no bill, see your own history |

Please keep it tidy: everyone shares these accounts, so don't change their passwords.

## What it is for

Small service businesses (repairs, installations, home visits) whose staff still write bills by hand in a carbon-copy book. With Astrisk:

- **Associates** fill in the bill on their phone at the customer's home. The total and the amount in words are calculated for them, the bill gets the next number automatically, and they send it to the customer as a PDF on WhatsApp or print it.
- If a visit ends without a sale, they tap **No bill** and note the product and place, so every call is counted.
- **Admins** see all bills and calls, search and filter them, correct or cancel a bill (every change is logged), see who collected how much, export to Excel (CSV) and add or switch off associates.
- No signal? The bill is saved on the phone and numbered when it reconnects.

Each business gets its own name, logo, bill number prefix, payment modes and bill wording, and its data is kept apart from every other business.

## How to use it

1. Open the web app link on your phone, or install the Android app.
2. Sign in with the username and password your admin gave you. There is no sign-up: an admin creates each account. Forgot your password? Ask your admin to reset it.
3. On the web, use the browser's **Add to Home screen** to get an app icon.
4. **New bill**: fill in the customer and the items, choose Cash or UPI, then **Save and share PDF**.
5. Change your own password any time from the **Account** menu (top right).

## Pricing

**Free for now.** Want Astrisk for your business, with your own name, logo and bill layout? Write to **[chsai2k5@gmail.com](mailto:chsai2k5@gmail.com)** and I'll set it up.

## Repository layout

| Path | Contents |
|---|---|
| `infra/bootstrap/` | One-time, per-AWS-account stack: state bucket, GitHub OIDC roles, alert topic, CloudTrail, budget alerts |
| `infra/envs/dev/` | The one live environment (real businesses plus the fake demo and test companies) |
| `infra/modules/` | Terraform modules: `data`, `auth`, `api`, `frontend`, `monitoring` |
| `backend/` | FastAPI API in one Lambda, plus scripts (first users, restore test, company bill setup) |
| `frontend/` | Installable web app (PWA), plain HTML/CSS/JS, no build step |
| `e2e/` | Browser tests against a mocked API |
| `docs/` | Data model, design mockups, runbooks, issues log |
| `.claude/skills/` | The `company-bill` skill: turns a company's details into its bill configuration |

## Architecture

- **Region:** `ap-south-1` (Mumbai)
- **Frontend:** PWA on S3 + CloudFront
- **API:** API Gateway (HTTP API), one Lambda running FastAPI
- **Data:** DynamoDB (on-demand), point-in-time recovery
- **Auth:** Cognito user pool with `worker` and `admin` groups (called associates and admins in the app); TOTP MFA for admins is built and switched off in dev (`require_admin_mfa`)
- **IaC / CI:** Terraform with S3 remote state; GitHub Actions with OIDC (no stored AWS keys)
- **Ops:** CloudWatch alarms to email, CloudTrail, AWS Budgets

The design goal is to cost close to nothing when idle.

## Working on it

```
cd backend && pip install -r requirements-dev.txt && pytest      # API tests
node --test $(find frontend -name "*.test.mjs")                  # frontend unit tests
cd e2e && npm install && node worker.mjs                         # browser tests (also admin.mjs, offline.mjs)
```

Deploying and bootstrapping an AWS account: [`infra/README.md`](infra/README.md). Monitoring, audit trail and restore: [`docs/runbooks/monitoring-and-restore.md`](docs/runbooks/monitoring-and-restore.md). Data model: [`docs/data-model.md`](docs/data-model.md).

## Data and privacy

This is a public repository. It contains **no real business or customer data**: all names, numbers and addresses in code, tests and screenshots are fictional. Company details are runtime configuration stored outside the repo.

## Licence

All rights reserved. See [`LICENSE`](LICENSE).

---

Built by Hemanth Sai C.
