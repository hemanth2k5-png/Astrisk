# Astrisk

A mobile-first billing app for small field-service businesses. Associates create, share and print PDF invoices from their phones; admins track every bill and call. Serverless on AWS (Lambda, DynamoDB, Cognito), built with Terraform and GitHub Actions.

> **Status:** built and tested locally; deployed to a dev AWS account. See [`docs/issues-log.md`](docs/issues-log.md). Production cut-over is still to do.

## Repository layout

| Path | Contents |
|---|---|
| `infra/bootstrap/` | One-time, per-AWS-account stack: state bucket, GitHub OIDC roles, alert topic, CloudTrail, budget alerts |
| `infra/envs/dev/` | Dev environment (fake data only) |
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
