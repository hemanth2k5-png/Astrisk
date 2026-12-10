# Dev environment. Fake data only; real customer data never goes in this account.
#
# Skeleton for now. Modules are added phase by phase:
#   Phase 3: data (DynamoDB), auth (Cognito)
#   Phase 4: api (API Gateway + Lambda)
#   Phase 5: frontend (S3 + CloudFront)
#   Phase 7: monitoring (alarms here; alert topic and CloudTrail in infra/bootstrap)

data "aws_caller_identity" "current" {}

locals {
  # Every resource in this environment is named "<project>-<env>-..." so the
  # CI deploy role (scoped to that prefix) can manage it.
  name_prefix = "${var.project}-${var.environment}"

  # Created by infra/bootstrap (it holds the email subscriptions, which must not appear in
  # CI plan comments). Built from names so this stack needs no variable or remote state.
  alerts_topic_arn = "arn:aws:sns:${var.aws_region}:${data.aws_caller_identity.current.account_id}:${var.project}-${var.environment}-alerts"

  # Must match the boundary created by infra/bootstrap; every IAM role here uses it.
  workload_boundary_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.project}-workload-boundary-${var.environment}"
}

module "data" {
  source = "../../modules/data"

  name_prefix         = local.name_prefix
  deletion_protection = true # real customer data lives in this table
}

module "auth" {
  source = "../../modules/auth"

  name_prefix         = local.name_prefix
  deletion_protection = true
}

module "api" {
  source = "../../modules/api"

  name_prefix           = local.name_prefix
  source_dir            = "${path.module}/../../../backend/build" # run backend/build.sh first
  workload_boundary_arn = local.workload_boundary_arn
  table_name            = module.data.table_name
  table_and_index_arns  = module.data.table_and_index_arns
  user_pool_id          = module.auth.user_pool_id
  user_pool_arn         = module.auth.user_pool_arn
  user_pool_client_id   = module.auth.web_client_id
  cors_origins          = ["https://${module.frontend.domain_name}"]
  require_admin_mfa     = false # owner decision 2026-12-10: too complicated for the admins. Admin passwords must be strong; switch on later if wanted
}

module "monitoring" {
  source = "../../modules/monitoring"

  name_prefix          = local.name_prefix
  alert_topic_arn      = local.alerts_topic_arn
  lambda_function_name = module.api.function_name
  api_id               = module.api.api_id
  table_name           = module.data.table_name
}

module "frontend" {
  source = "../../modules/frontend"

  name_prefix = local.name_prefix
  source_dir  = "${path.module}/../../../frontend"
  # The API's address isn't known until after it exists, and it needs this module's
  # domain for CORS, so the policy allows API Gateway addresses in this region.
  api_connect_sources = [
    "https://*.execute-api.${var.aws_region}.amazonaws.com",
    "https://cognito-idp.${var.aws_region}.amazonaws.com",
  ]
}

# Runtime settings for the browser app. Not secrets: they are public identifiers.
resource "aws_s3_object" "frontend_config" {
  bucket        = module.frontend.bucket_name
  key           = "config.json"
  content_type  = "application/json"
  cache_control = "no-cache"
  content = jsonencode({
    api_url   = module.api.api_url
    region    = var.aws_region
    client_id = module.auth.web_client_id
  })
}
