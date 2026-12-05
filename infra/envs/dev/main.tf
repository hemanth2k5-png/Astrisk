# Dev environment. Fake data only; real customer data never goes in this account.
#
# Skeleton for now. Modules are added phase by phase:
#   Phase 3: data (DynamoDB), auth (Cognito)
#   Phase 4: api (API Gateway + Lambda)
#   Phase 5: frontend (S3 + CloudFront)
#   Phase 7: monitoring (alarms, CloudTrail)

data "aws_caller_identity" "current" {}

locals {
  # Every resource in this environment is named "<project>-<env>-..." so the
  # CI deploy role (scoped to that prefix) can manage it.
  name_prefix = "${var.project}-${var.environment}"

  # Must match the boundary created by infra/bootstrap; every IAM role here uses it.
  workload_boundary_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.project}-workload-boundary-${var.environment}"
}

module "data" {
  source = "../../modules/data"

  name_prefix = local.name_prefix
}

module "auth" {
  source = "../../modules/auth"

  name_prefix = local.name_prefix
}
