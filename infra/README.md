# Infrastructure

All AWS resources are created by Terraform. Nothing is created by hand in the console.

```
infra/
  bootstrap/   one-time, per account: state bucket, GitHub OIDC roles, budget alerts
  envs/dev/    dev environment (fake data only)
  envs/prod/   production (client's account) - later
  modules/     reusable modules - later
```

One AWS account per environment. `bootstrap` is applied **by a human** once per account; everything else is applied by GitHub Actions via OIDC.

## Security model

| Role | Assumable from | Can do |
|---|---|---|
| `astrisk-gha-plan-<env>` | Pull requests in this repo | AWS `ReadOnlyAccess` **minus** data-plane reads (DynamoDB items, Cognito users, logs, S3 objects other than state and the public web app files). Plans run with `-lock=false`. |
| `astrisk-gha-deploy-<env>` | GitHub environment `<env>` only | Manage `astrisk-<env>-*` resources and this env's state keys. Any IAM role it creates **must** carry the `astrisk-workload-boundary-<env>` permissions boundary, which it cannot remove or edit. |

Naming rule: every workload resource is named `astrisk-<env>-...`, or the deploy role can't manage it.

## Bootstrap an account (run once)

Prerequisites: Terraform 1.11+, AWS CLI, an admin profile for the target account (IAM user or SSO, with MFA; never root).

```powershell
cd infra/bootstrap
$env:AWS_PROFILE = "<your-admin-profile>"
aws sts get-caller-identity          # confirm you're in the right account

copy terraform.tfvars.example terraform.tfvars   # set environment + alert email
```

**1. First apply, with local state** (the bucket doesn't exist yet). Create `local_override.tf` (git-ignored):

```hcl
terraform {
  backend "local" {}
}
```

```powershell
terraform init
terraform plan -out tfplan
terraform apply tfplan
terraform output state_bucket
```

**2. Move the bootstrap state into the bucket.** Delete `local_override.tf`, copy `backend.hcl.example` to `backend.hcl`, set the bucket name, then:

```powershell
terraform init -migrate-state -backend-config=backend.hcl
```

Answer `yes`, then delete the local `terraform.tfstate*` files.

**3. Confirm the budget alert subscription** email AWS sends.

## Dev environment

```powershell
cd infra/envs/dev
copy backend.hcl.example backend.hcl    # same bucket, key dev/terraform.tfstate
terraform init -backend-config=backend.hcl
terraform plan
```

From Phase 2 on, dev is applied by CI, not locally.

## Cost

Bootstrap resources are effectively free: S3 state is a few KB, IAM and OIDC are free, and the first two AWS budgets are free.

## CI/CD (Phase 2)

Workflows live in `.github/workflows/`:

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | Pull requests | `terraform fmt -check`, `validate` (all stacks), TFLint, Checkov; then `plan` for dev with the read-only role, posted as a PR comment |
| `deploy-dev.yml` | Push to `main` (infra/backend/frontend paths) | `plan` + `apply` for dev with the deploy role, inside the `dev` GitHub environment |

`infra/bootstrap` is never applied by CI; a human applies it.

### One-time GitHub setup

Repo **Settings → Secrets and variables → Actions → Variables** (these are not secrets):

| Variable | Value (from `terraform output` in `infra/bootstrap`) |
|---|---|
| `AWS_PLAN_ROLE_ARN` | `github_plan_role_arn` |
| `AWS_DEPLOY_ROLE_ARN` | `github_deploy_role_arn` |
| `TF_STATE_BUCKET` | `state_bucket` |

Also: create a GitHub **environment** named `dev` (the deploy role trusts only that), enable secret scanning and push protection, and protect `main` (require the `CI` checks and a PR).
For production, add a `prod` environment with required reviewers and its own variables.

## First deploy of the app (dev)

1. Re-apply `infra/bootstrap` if it changed (the plan role gained read access to the public web app files).
2. Merge to `main`. The `Deploy dev` workflow tests, builds and applies; the output `app_url` is the address to open on a phone.
3. Create the first users with `backend/scripts/seed_user.py` (until the admin screens exist).
4. Admin MFA is on by default in the api module, but dev turns it off (`require_admin_mfa = false` in `envs/dev/main.tf`) while developing. Remove that line (or set `true`) and apply before real use or before showing the demo publicly: admins then have to set up an authenticator app. A new environment gets it on without doing anything.
5. Optional: put real business details in the SSM parameter `/astrisk/<env>/business` (JSON: `name`, `tagline`, `address`, `phones`, `bill_prefix`, `bill_title`, `bill_note`, `payment_modes`). Terraform never overwrites it.
