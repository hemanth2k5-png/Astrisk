# Astrisk

A mobile-first billing app for field service teams. Workers create, share and print PDF invoices from their phones; admins track every bill and call. Serverless on AWS (Lambda, DynamoDB, Cognito), built with Terraform and GitHub Actions.

> **Status:** early build. Infrastructure, worker API and worker app are written; admin features and production cut-over are still to do.

## Repository layout

| Path | Contents |
|---|---|
| `infra/bootstrap/` | One-time, per-AWS-account stack: Terraform state bucket, GitHub OIDC roles, budget alerts |
| `infra/envs/dev/` | Dev environment (fake data only) |
| `infra/modules/` | Reusable Terraform modules (`data`, `auth`, `api`, `frontend`) |
| `infra/envs/prod/` | Production environment *(later)* |
| `backend/` | FastAPI API running in a single Lambda |
| `frontend/` | Installable web app (PWA), plain HTML/CSS/JS |
| `docs/` | Design references and documentation |

## Architecture (summary)

- **Region:** `ap-south-1` (Mumbai)
- **Frontend:** PWA on S3 + CloudFront
- **API:** API Gateway (HTTP API) → one Lambda running FastAPI
- **Data:** DynamoDB (on-demand), point-in-time recovery
- **Auth:** Cognito user pool, `worker` and `admin` groups, TOTP MFA for admins
- **IaC / CI:** Terraform with S3 remote state; GitHub Actions with OIDC (no stored AWS keys)
- **Ops:** CloudWatch alarms, CloudTrail, AWS Budgets alerts

The design goal is to cost close to nothing when idle.

## Getting started (infrastructure)

See [`infra/README.md`](infra/README.md).

## Data and privacy

This is a public repository. It contains **no real business or customer data**: all names, numbers and addresses in code, tests and screenshots are fictional. Business details are runtime configuration stored outside the repo.

## AI assistance

This project is built with AI assistance (Claude by Anthropic) for planning, infrastructure code and frontend generation. All changes are reviewed by the author.

## Licence

All rights reserved. See [`LICENSE`](LICENSE).

---

Built by Hemanth Sai C.
