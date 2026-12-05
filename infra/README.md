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
| `astrisk-gha-plan-<env>` | Pull requests in this repo | AWS `ReadOnlyAccess` **minus** data-plane reads (DynamoDB items, Cognito users, logs, S3 objects other than state). Plans run with `-lock=false`. |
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
