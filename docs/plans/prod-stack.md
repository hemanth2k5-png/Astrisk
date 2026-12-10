# Plan: the `prod` stack (step 4 of docs/plans/multi-company.md)

Status: **superseded (owner, 2026-12-10).** The owner chose one stack for everything: real companies plus a fake test company `TESTMNC` in the same table, which also tests company isolation. Reasons: a side project, minimum cost, little to look after. Kept as a record; the sections below describe the separate-stack design that was not built. Only step 1 (the bootstrap flags, which stay harmless) was applied. Because real data now lives in the one stack, the go-live checklist still applies there: MFA on the AWS login, admin MFA on, deletion protection on, and deploys that wait for the owner's approval.

## 1. Goal

A second stack, `prod`, in the same AWS account as `dev`. Every real company lives in it. It is deployed only after a manual approval, with the authenticator switched on for admins and deletion protection on. `dev` stays the fake-data demo.

## 2. What exists today

- `infra/envs/dev` builds everything the app needs (data, auth, api, frontend, monitoring), all named `astrisk-dev-*`.
- `infra/bootstrap` is one root stack with `environment = "dev"`. It mixes two kinds of things:
  - **Account-level, one per account:** the Terraform state bucket, the GitHub OIDC provider, the CloudTrail trail and its log bucket.
  - **Per-environment:** the plan and deploy roles (`astrisk-gha-plan-dev`, `astrisk-gha-deploy-dev`), the permissions boundary, the budget, the alerts topic, and the CloudTrail data-event selector (it names `astrisk-dev-main` only).
- The deploy role can touch only `astrisk-<env>-*` resources, the state prefix `<env>/` and SSM `/astrisk/<env>/*`, and can only be assumed from the GitHub environment named after the stack. So a `prod` deploy role is separate from the `dev` one by design.
- `data` and `auth` modules already take `deletion_protection`. Point-in-time recovery is always on.
- CI: `ci.yml` runs a read-only plan for dev on pull requests; `deploy-dev.yml` applies on every push to main under the GitHub environment `dev`.

## 3. Design

### 3.1 Bootstrap: the same code, a second state, one flag

Keep one bootstrap root. Add:

- `create_account_resources` (default `true`). Wrap the state bucket, OIDC provider and CloudTrail in `count`, and add `moved` blocks so the existing `dev` bootstrap state maps onto the new addresses with no change. With `false`, the stack reads the state bucket by name and skips the account-level pieces.
- `audited_environments` (default `["dev"]`, set to `["dev","prod"]` on the dev bootstrap). The CloudTrail selector then covers `astrisk-prod-main` as well. The trail belongs to the dev bootstrap state, so that change is applied there.

Then `prod` is a second apply of the same root with its own state key:

```
terraform init -backend-config=backend-prod.hcl     # key = bootstrap-prod/terraform.tfstate
terraform apply -var environment=prod -var create_account_resources=false \
  -var create_github_oidc_provider=false -var create_cloudtrail=false
```

This creates only `astrisk-gha-plan-prod`, `astrisk-gha-deploy-prod`, the prod boundary and the prod alerts topic (the alert email must be confirmed once, as for dev).

Why not a module per environment? It would move every dev resource in state. The flag approach changes dev's addresses only through `moved` blocks, which Terraform can show in a plan before anything happens.

### 3.2 The environment stack

Copy `infra/envs/dev` to `infra/envs/prod` (about 85 lines; differences are explicit rather than hidden in variables):

- `require_admin_mfa = true`, `deletion_protection = true` on `data` and `auth`.
- State key `prod/terraform.tfstate`.
- Its own Cognito user pool, table, API, bucket and CloudFront distribution, so real users and data never share anything with dev.

If the two files drift in the future, fold them into one root with a tfvars file per environment. Not worth it for two stacks.

### 3.3 CI

- `ci.yml`: add a plan job for prod, using the prod plan role (read-only, data reads denied), so a pull request shows what it would change in both stacks.
- New `deploy-prod.yml`: runs only by hand (`workflow_dispatch`), only on `main`, under the GitHub environment `prod` with the owner as required reviewer. It runs the same steps as dev: backend tests, build, init, plan, apply. The plan is visible before approval is given.
- Branch rules do not change. The `prod` environment's deploy role trusts only `environment:prod`.
- GitHub setting to remember: a required reviewer is the same person who triggers the run, so "prevent self-review" must be off.

### 3.4 Alarms, budget and costs

- Alarms: the `monitoring` module is already per stack. Prod gets the same nine alarms and its own alerts topic.
- Budget: the existing budget is account-wide (it has no filter), so a second one would only send duplicate emails. Instead raise the single limit (for example from about $6 to $10) in `terraform.tfvars` when prod goes live. Revisit if a company is added.
- Extra monthly cost of an idle prod stack is small: a second table, pool, API and distribution cost close to nothing when unused. The first-company estimate in `multi-company.md` section 12 still holds.

### 3.5 Account safety before real data

- MFA on the `Sai-Admin` IAM user (still open). Required before any real data goes in.
- Prod table, pool and bucket have deletion protection and versioning/PITR; test a table recovery rehearsal once (still pending from phase 7).
- The deploy role for prod cannot read customer data (it manages infrastructure only), and the plan role has data reads denied.

## 4. Order of work (each a separate PR, in this order)

1. **Bootstrap flags and moved blocks.** Gate: the dev bootstrap plan must show **only moves, no creates and no destroys**. Back up the state file first (S3 versioning is on, so also note the version id).
2. **Apply bootstrap for prod** (second state): roles, boundary, alerts topic. Confirm the alert email. Update the CloudTrail selector for prod through the dev bootstrap.
3. **`infra/envs/prod` and the CI jobs** (plan on PRs, `deploy-prod.yml`). Create the GitHub environment `prod` with the reviewer and set the repo variables for the prod role ARN.
4. **First prod deploy** by hand, with approval. Then create the first company and its admin with `create_company.py` and `seed_user.py`, run against the prod table.
5. **Go-live checklist**: admin MFA enforced and tested; alert email test and a restore test against prod; budget limit raised; real company details only from `local/`.

## 5. Risks

| Risk | Mitigation |
|---|---|
| The bootstrap refactor changes dev's state | `moved` blocks only, and the "no creates, no destroys" gate before applying |
| A wrong `-var` applies prod settings to the dev bootstrap state (or the reverse) | Separate state key and a separate backend file; the apply command is written in the runbook |
| Prod deployed by mistake | Manual trigger only, `main` only, required reviewer, separate deploy role |
| Dev and prod mix up in the browser | They have different CloudFront addresses and pools; nothing is shared, and `dev` holds fake data only |
| The deploy role's reach is wider than the stack's | Unchanged: it already limits itself to `astrisk-<env>-*` and its own state prefix |

## 6. Decisions for the owner

1. Prod trigger: manual button after merge (recommended), or automatic after dev succeeds with the approval only on prod?
2. One account-wide budget with a higher limit (recommended), or a second budget filtered by a cost tag?
3. Copy the environment folder (recommended for two stacks), or one shared root with tfvars?
4. Who approves a prod deploy: the owner alone (two people could, later)?
