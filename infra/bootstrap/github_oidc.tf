# GitHub Actions -> AWS via OIDC. No long-lived keys anywhere.
#
#   plan role   : assumable from pull requests in this repo. AWS ReadOnlyAccess
#                 minus data-plane reads (no customer data, no secrets).
#   deploy role : assumable only from the GitHub environment named after this
#                 account's environment (prod gets a required-reviewer gate).
#                 Can manage only "<project>-<env>-*" resources, and every IAM
#                 role it creates must carry the workload permissions boundary.

locals {
  github_oidc_host = "token.actions.githubusercontent.com"

  github_oidc_provider_arn = (
    var.create_github_oidc_provider
    ? aws_iam_openid_connect_provider.github[0].arn
    : data.aws_iam_openid_connect_provider.github[0].arn
  )

  state_bucket_arn = aws_s3_bucket.tfstate.arn
  boundary_name    = "${var.project}-workload-boundary-${var.environment}"
  boundary_arn     = "arn:${local.partition}:iam::${local.account_id}:policy/${local.boundary_name}"

  arn_region_account = "${var.aws_region}:${local.account_id}"
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 1 : 0

  url            = "https://${local.github_oidc_host}"
  client_id_list = ["sts.amazonaws.com"]
}

locals {
  # How GitHub names this repo in the token. Repos with the default setting send "repo:owner/name".
  # Newer repos use immutable subjects with numeric IDs ("repo:owner@123/name@456"); see
  # github_subject_prefix. Wrong value = "Not authorized to perform sts:AssumeRoleWithWebIdentity".
  github_subject_prefix = coalesce(var.github_subject_prefix, "repo:${var.github_repository}")
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 0 : 1

  url = "https://${local.github_oidc_host}"
}

# ---------------------------------------------------------------------------
# Plan role (pull requests, read-only)
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "github_plan_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_oidc_host}:sub"
      values   = ["${local.github_subject_prefix}:pull_request"]
    }
  }
}

resource "aws_iam_role" "github_plan" {
  name                 = "${var.project}-gha-plan-${var.environment}"
  description          = "GitHub Actions: terraform plan on pull requests (read-only)."
  assume_role_policy   = data.aws_iam_policy_document.github_plan_trust.json
  max_session_duration = 3600
}

resource "aws_iam_role_policy_attachment" "github_plan_readonly" {
  role       = aws_iam_role.github_plan.name
  policy_arn = "arn:${local.partition}:iam::aws:policy/ReadOnlyAccess"
}

# ReadOnlyAccess can read data, not just configuration. Block the data plane so a
# PR workflow can never read customer records, logs or secrets.
data "aws_iam_policy_document" "github_plan_deny_data" {
  statement {
    sid    = "DenyDataPlaneReads"
    effect = "Deny"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:BatchGetItem",
      "dynamodb:Query",
      "dynamodb:Scan",
      "dynamodb:PartiQLSelect",
      "dynamodb:GetRecords",
      "dynamodb:ExportTableToPointInTime",
      "cognito-idp:AdminGetUser",
      "cognito-idp:ListUsers",
      "cognito-idp:ListUsersInGroup",
      "logs:GetLogEvents",
      "logs:FilterLogEvents",
      "logs:StartQuery",
      "logs:GetQueryResults",
      "secretsmanager:GetSecretValue",
    ]
    resources = ["*"]
  }

  # Plan needs the state file, and the refresh of the uploaded app files (a HEAD
  # request that needs GetObject). The web bucket holds only the public app code
  # from this repo. Reading Lambda code (lambda:GetFunction) is likewise allowed
  # because the code is public; nothing else in S3 is readable.
  statement {
    sid           = "DenyObjectReadsExceptStateAndWebApp"
    effect        = "Deny"
    actions       = ["s3:GetObject", "s3:GetObjectVersion"]
    not_resources = ["${local.state_bucket_arn}/*", "arn:${local.partition}:s3:::${local.name_prefix}-web-*/*"]
  }
}

resource "aws_iam_role_policy" "github_plan_deny_data" {
  name   = "deny-data-plane"
  role   = aws_iam_role.github_plan.id
  policy = data.aws_iam_policy_document.github_plan_deny_data.json
}

# ---------------------------------------------------------------------------
# Deploy role (GitHub environment only)
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "github_deploy_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_oidc_host}:sub"
      values   = ["${local.github_subject_prefix}:environment:${var.environment}"]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  name                 = "${var.project}-gha-deploy-${var.environment}"
  description          = "GitHub Actions: deploy the ${var.environment} environment."
  assume_role_policy   = data.aws_iam_policy_document.github_deploy_trust.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "github_deploy" {
  #checkov:skip=CKV_AWS_109:Deploy role manages IAM only for astrisk-<env>-* roles that must carry the permissions boundary
  #checkov:skip=CKV_AWS_111:Write access is scoped by name prefix and region; some services (API Gateway, CloudFront) do not support resource-level scoping
  #checkov:skip=CKV_AWS_356:Services without resource-level permissions need * (region-restricted by condition where possible)
  # --- Terraform state: this environment's keys only ---
  statement {
    sid       = "StateList"
    actions   = ["s3:ListBucket"]
    resources = [local.state_bucket_arn]
  }

  statement {
    sid       = "StateReadWrite"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${local.state_bucket_arn}/${var.environment}/*"]
  }

  # --- Regional services whose resource ARNs can't be name-scoped up front ---
  statement {
    sid = "RegionalServices"
    actions = [
      "apigateway:*",
      "cognito-idp:*",
      "logs:*",
      "cloudwatch:*",
      "sns:*",
      "ssm:DescribeParameters",
      "dynamodb:List*",
      "dynamodb:Describe*",
      "lambda:List*",
      "lambda:GetAccountSettings",
    ]
    resources = ["*"]

    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = [var.aws_region]
    }
  }

  # --- Name-scoped workload resources ---
  statement {
    sid     = "DynamoDBTables"
    actions = ["dynamodb:*"]
    resources = [
      "arn:${local.partition}:dynamodb:${local.arn_region_account}:table/${local.name_prefix}-*",
      "arn:${local.partition}:dynamodb:${local.arn_region_account}:table/${local.name_prefix}-*/*",
    ]
  }

  statement {
    sid     = "LambdaFunctions"
    actions = ["lambda:*"]
    resources = [
      "arn:${local.partition}:lambda:${local.arn_region_account}:function:${local.name_prefix}-*",
      "arn:${local.partition}:lambda:${local.arn_region_account}:layer:${local.name_prefix}-*",
    ]
  }

  statement {
    sid     = "WorkloadBuckets"
    actions = ["s3:*"]
    resources = [
      "arn:${local.partition}:s3:::${local.name_prefix}-*",
      "arn:${local.partition}:s3:::${local.name_prefix}-*/*",
    ]
  }

  statement {
    sid       = "ListBuckets"
    actions   = ["s3:ListAllMyBuckets", "s3:GetBucketLocation"]
    resources = ["*"]
  }

  statement {
    sid       = "CloudFront"
    actions   = ["cloudfront:*"]
    resources = ["*"]
  }

  statement {
    sid       = "SsmParameters"
    actions   = ["ssm:*"]
    resources = ["arn:${local.partition}:ssm:${local.arn_region_account}:parameter/${var.project}/${var.environment}/*"]
  }

  # --- IAM: read anything, write only "<prefix>-*" roles that carry the boundary ---
  statement {
    sid       = "IamRead"
    actions   = ["iam:Get*", "iam:List*"]
    resources = ["*"]
  }

  statement {
    sid       = "IamCreateRoleWithBoundary"
    actions   = ["iam:CreateRole", "iam:PutRolePermissionsBoundary"]
    resources = ["arn:${local.partition}:iam::${local.account_id}:role/${local.name_prefix}-*"]

    condition {
      test     = "StringEquals"
      variable = "iam:PermissionsBoundary"
      values   = [local.boundary_arn]
    }
  }

  statement {
    sid = "IamManageWorkloadRoles"
    actions = [
      "iam:DeleteRole",
      "iam:UpdateRole",
      "iam:UpdateRoleDescription",
      "iam:UpdateAssumeRolePolicy",
      "iam:TagRole",
      "iam:UntagRole",
      "iam:AttachRolePolicy",
      "iam:DetachRolePolicy",
      "iam:PutRolePolicy",
      "iam:DeleteRolePolicy",
      "iam:PassRole",
    ]
    resources = ["arn:${local.partition}:iam::${local.account_id}:role/${local.name_prefix}-*"]
  }

  statement {
    sid = "IamManageWorkloadPolicies"
    actions = [
      "iam:CreatePolicy",
      "iam:DeletePolicy",
      "iam:CreatePolicyVersion",
      "iam:DeletePolicyVersion",
      "iam:SetDefaultPolicyVersion",
      "iam:TagPolicy",
      "iam:UntagPolicy",
    ]
    resources = ["arn:${local.partition}:iam::${local.account_id}:policy/${local.name_prefix}-*"]
  }

  # --- Guardrails ---
  statement {
    sid       = "DenyBoundaryRemoval"
    effect    = "Deny"
    actions   = ["iam:DeleteRolePermissionsBoundary"]
    resources = ["*"]
  }

  statement {
    sid    = "DenyBoundaryPolicyChanges"
    effect = "Deny"
    actions = [
      "iam:CreatePolicyVersion",
      "iam:DeletePolicy",
      "iam:DeletePolicyVersion",
      "iam:SetDefaultPolicyVersion",
    ]
    resources = [local.boundary_arn]
  }
}

resource "aws_iam_role_policy" "github_deploy" {
  name   = "deploy-${var.environment}"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_deploy.json
}

# ---------------------------------------------------------------------------
# Workload permissions boundary
# ---------------------------------------------------------------------------
# The ceiling for every role the deploy role creates (e.g. the Lambda execution
# role). Even if a role gets AdministratorAccess attached, it can't exceed this.

data "aws_iam_policy_document" "workload_boundary" {
  #checkov:skip=CKV_AWS_111:A boundary is a ceiling, not a grant; the roles inside it have narrower policies
  #checkov:skip=CKV_AWS_356:Log and metric writes do not support resource-level scoping
  statement {
    sid     = "AppData"
    actions = ["dynamodb:*"]
    resources = [
      "arn:${local.partition}:dynamodb:${local.arn_region_account}:table/${local.name_prefix}-*",
      "arn:${local.partition}:dynamodb:${local.arn_region_account}:table/${local.name_prefix}-*/*",
    ]
  }

  statement {
    sid = "AppAuth"
    actions = [
      "cognito-idp:AdminGetUser",
      "cognito-idp:AdminCreateUser",
      "cognito-idp:AdminDisableUser",
      "cognito-idp:AdminEnableUser",
      "cognito-idp:AdminSetUserPassword",
      "cognito-idp:AdminResetUserPassword",
      "cognito-idp:AdminUserGlobalSignOut",
      "cognito-idp:AdminSetUserMFAPreference",
      "cognito-idp:AdminAddUserToGroup",
      "cognito-idp:AdminRemoveUserFromGroup",
      "cognito-idp:AdminListGroupsForUser",
      "cognito-idp:ListUsers",
      "cognito-idp:ListUsersInGroup",
    ]
    resources = ["arn:${local.partition}:cognito-idp:${local.arn_region_account}:userpool/*"]
  }

  statement {
    sid       = "AppConfig"
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = ["arn:${local.partition}:ssm:${local.arn_region_account}:parameter/${var.project}/${var.environment}/*"]
  }

  statement {
    sid = "Observability"
    actions = [
      "logs:CreateLogGroup",
      "logs:CreateLogStream",
      "logs:PutLogEvents",
      "cloudwatch:PutMetricData",
      "xray:PutTraceSegments",
      "xray:PutTelemetryRecords",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "Notify"
    actions   = ["sns:Publish"]
    resources = ["arn:${local.partition}:sns:${local.arn_region_account}:${local.name_prefix}-*"]
  }
}

resource "aws_iam_policy" "workload_boundary" {
  name        = local.boundary_name
  description = "Permissions boundary for every ${var.environment} workload role."
  policy      = data.aws_iam_policy_document.workload_boundary.json
}
