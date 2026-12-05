# API: API Gateway HTTP API -> one Lambda running FastAPI.
# The gateway's JWT authorizer checks the Cognito token; the app then checks
# the user record on every request (revocation).

data "aws_region" "current" {}

locals {
  function_name = "${var.name_prefix}-api"
  issuer        = "https://cognito-idp.${data.aws_region.current.region}.amazonaws.com/${var.user_pool_id}"
}

# --- Business details (runtime config, kept out of the repo) -------------------

resource "aws_ssm_parameter" "business" {
  #checkov:skip=CKV2_AWS_34:Business name and address are printed on every bill; not secret
  name  = var.business_param_name
  type  = "String"
  value = var.business_param_initial_value

  lifecycle {
    ignore_changes = [value] # real values are set by hand, not by Terraform
  }
}

# --- Execution role -------------------------------------------------------------

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name                 = "${local.function_name}-role"
  assume_role_policy   = data.aws_iam_policy_document.assume.json
  permissions_boundary = var.workload_boundary_arn
}

data "aws_iam_policy_document" "lambda" {
  statement {
    sid = "Table"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:Query",
    ]
    resources = var.table_and_index_arns
  }

  # Admin screens: add workers, reset passwords, switch accounts off, reset an
  # admin's authenticator. This pool only; no delete, no list-all.
  statement {
    sid = "ManageUsers"
    actions = [
      "cognito-idp:AdminGetUser",
      "cognito-idp:AdminCreateUser",
      "cognito-idp:AdminSetUserPassword",
      "cognito-idp:AdminDisableUser",
      "cognito-idp:AdminEnableUser",
      "cognito-idp:AdminUserGlobalSignOut",
      "cognito-idp:AdminAddUserToGroup",
      "cognito-idp:AdminSetUserMFAPreference",
    ]
    resources = [var.user_pool_arn]
  }

  statement {
    sid       = "BusinessConfig"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.business.arn]
  }

  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.lambda.arn}:*"]
  }

  statement {
    sid       = "Tracing"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"]
    resources = ["*"]
  }
}

# No DeleteItem on purpose: the app never deletes data, and the edit log must
# not be removable through the app.
resource "aws_iam_role_policy" "lambda" {
  name   = "api"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda.json
}

# --- Function -------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "lambda" {
  #checkov:skip=CKV_AWS_158:Logs hold no bill contents; a KMS key adds monthly cost
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = var.log_retention_days
}

data "archive_file" "package" {
  type        = "zip"
  source_dir  = var.source_dir
  output_path = "${path.module}/.build/${local.function_name}.zip"
}

resource "aws_lambda_function" "api" {
  #checkov:skip=CKV_AWS_117:No VPC: the function only talks to AWS public endpoints, and a VPC would need a NAT gateway
  #checkov:skip=CKV_AWS_116:Synchronous API function; a dead-letter queue does not apply
  #checkov:skip=CKV_AWS_115:Reserved concurrency is not available on new accounts with the default limit; API Gateway throttling is used instead
  #checkov:skip=CKV_AWS_173:Environment variables hold only resource names, no secrets
  #checkov:skip=CKV_AWS_272:Code signing is out of scope for v1
  function_name = local.function_name
  role          = aws_iam_role.lambda.arn
  runtime       = "python3.13"
  architectures = ["arm64"]
  handler       = "app.main.handler"
  memory_size   = 512
  timeout       = 15

  filename         = data.archive_file.package.output_path
  source_code_hash = data.archive_file.package.output_base64sha256

  environment {
    variables = {
      TABLE_NAME     = var.table_name
      USER_POOL_ID   = var.user_pool_id
      BUSINESS_PARAM = var.business_param_name

      REQUIRE_ADMIN_MFA = tostring(var.require_admin_mfa)
    }
  }

  tracing_config {
    mode = "Active"
  }

  depends_on = [aws_cloudwatch_log_group.lambda, aws_iam_role_policy.lambda]
}

# --- HTTP API -------------------------------------------------------------------

resource "aws_apigatewayv2_api" "http" {
  name          = "${var.name_prefix}-http"
  protocol_type = "HTTP"

  cors_configuration {
    allow_origins = var.cors_origins
    allow_methods = ["GET", "POST", "PATCH", "OPTIONS"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 3600
  }
}

resource "aws_apigatewayv2_authorizer" "cognito" {
  api_id           = aws_apigatewayv2_api.http.id
  name             = "cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = local.issuer
    audience = [var.user_pool_client_id] # matched against the access token's client_id
  }
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

# The login screen needs the business name before anyone has signed in. The app
# returns only that, the payment modes and the bill title: no customer data.
resource "aws_apigatewayv2_route" "public_config" {
  #checkov:skip=CKV_AWS_309:Intentionally open: the login screen needs the business name before sign-in; returns no customer data
  api_id             = aws_apigatewayv2_api.http.id
  route_key          = "GET /config"
  target             = "integrations/${aws_apigatewayv2_integration.lambda.id}"
  authorization_type = "NONE"
}

# Browsers send a preflight OPTIONS (without the token) before every call that
# carries an Authorization header. Without this open route, the catch-all route
# below would demand a token and every call from the app would fail.
resource "aws_apigatewayv2_route" "preflight" {
  #checkov:skip=CKV_AWS_309:Intentionally open: browser CORS preflight requests cannot carry a token
  api_id             = aws_apigatewayv2_api.http.id
  route_key          = "OPTIONS /{proxy+}"
  target             = "integrations/${aws_apigatewayv2_integration.lambda.id}"
  authorization_type = "NONE"
}

resource "aws_apigatewayv2_route" "proxy" {
  api_id             = aws_apigatewayv2_api.http.id
  route_key          = "ANY /{proxy+}"
  target             = "integrations/${aws_apigatewayv2_integration.lambda.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.cognito.id
}

resource "aws_cloudwatch_log_group" "access" {
  #checkov:skip=CKV_AWS_158:Access logs hold no bill contents; a KMS key adds monthly cost
  name              = "/aws/apigateway/${var.name_prefix}-http"
  retention_in_days = var.log_retention_days
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true

  # Cost and abuse guard: 5 workers will never get near this.
  default_route_settings {
    throttling_burst_limit = 50
    throttling_rate_limit  = 20
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.access.arn
    format = jsonencode({
      requestId = "$context.requestId"
      ip        = "$context.identity.sourceIp"
      time      = "$context.requestTime"
      method    = "$context.httpMethod"
      path      = "$context.path"
      status    = "$context.status"
      latency   = "$context.responseLatency"
      error     = "$context.error.message"
    })
  }
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowHttpApi"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}
