# Alarms for the API path: API Gateway -> Lambda -> DynamoDB. Every alarm emails the
# alerts topic when it fires and again when it recovers.
#
# An idle stack produces no data, so missing data counts as healthy. Not covered:
# CloudFront (its metrics exist only in us-east-1) and Cognito (no useful alarm metric).
# Nine alarms, inside the 10 free standard alarms.
#
# Send a test email without breaking anything:
#   aws cloudwatch set-alarm-state --alarm-name <name> --state-value ALARM --state-reason test

locals {
  five_minutes = 300

  # One row per simple alarm: a single metric, one statistic, one threshold.
  simple_alarms = {
    lambda-errors = {
      description = "The API Lambda itself failed: timeout, out of memory or a start-up/import error. App bugs are caught by Mangum and show up in app-exceptions and api-5xx, not here."
      namespace   = "AWS/Lambda"
      metric      = "Errors"
      dimensions  = { FunctionName = var.lambda_function_name }
      statistic   = "Sum"
      threshold   = 1
      operator    = "GreaterThanOrEqualToThreshold"
    }
    lambda-throttles = {
      description = "Lambda refused requests because the concurrency limit was reached."
      namespace   = "AWS/Lambda"
      metric      = "Throttles"
      dimensions  = { FunctionName = var.lambda_function_name }
      statistic   = "Sum"
      threshold   = 1
      operator    = "GreaterThanOrEqualToThreshold"
    }
    lambda-slow = {
      description = "A request took more than 80% of the Lambda timeout. Timeouts are next."
      namespace   = "AWS/Lambda"
      metric      = "Duration"
      dimensions  = { FunctionName = var.lambda_function_name }
      statistic   = "Maximum"
      threshold   = var.lambda_timeout_seconds * 1000 * 0.8
      operator    = "GreaterThanThreshold"
    }
    api-5xx = {
      description = "API Gateway returned a server error to a client (Lambda failed or timed out)."
      namespace   = "AWS/ApiGateway"
      metric      = "5xx"
      dimensions  = { ApiId = var.api_id }
      statistic   = "Sum"
      threshold   = 1
      operator    = "GreaterThanOrEqualToThreshold"
    }
    api-4xx-spike = {
      description = "Unusually many client errors (401, 403, 404, 422). Many failed sign-ins or a client that is broken."
      namespace   = "AWS/ApiGateway"
      metric      = "4xx"
      dimensions  = { ApiId = var.api_id }
      statistic   = "Sum"
      threshold   = var.client_error_threshold
      operator    = "GreaterThanOrEqualToThreshold"
    }
    dynamodb-read-throttles = {
      description = "DynamoDB throttled reads on the main table (index throttles are not included)."
      namespace   = "AWS/DynamoDB"
      metric      = "ReadThrottleEvents"
      dimensions  = { TableName = var.table_name }
      statistic   = "Sum"
      threshold   = 1
      operator    = "GreaterThanOrEqualToThreshold"
    }
    dynamodb-write-throttles = {
      description = "DynamoDB throttled writes on the main table (index throttles are not included)."
      namespace   = "AWS/DynamoDB"
      metric      = "WriteThrottleEvents"
      dimensions  = { TableName = var.table_name }
      statistic   = "Sum"
      threshold   = 1
      operator    = "GreaterThanOrEqualToThreshold"
    }
  }

  # SystemErrors is published per operation, so the alarm adds up the operations the app uses.
  ddb_operations = ["GetItem", "PutItem", "UpdateItem", "Query", "TransactWriteItems"]
}

resource "aws_cloudwatch_metric_alarm" "simple" {
  for_each = local.simple_alarms

  alarm_name          = "${var.name_prefix}-${each.key}"
  alarm_description   = each.value.description
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = each.value.statistic
  period              = local.five_minutes
  evaluation_periods  = 1
  threshold           = each.value.threshold
  comparison_operator = each.value.operator
  treat_missing_data  = "notBreaching"

  alarm_actions = [var.alert_topic_arn]
  ok_actions    = [var.alert_topic_arn]
}

resource "aws_cloudwatch_metric_alarm" "dynamodb_system_errors" {
  alarm_name          = "${var.name_prefix}-dynamodb-system-errors"
  alarm_description   = "DynamoDB itself failed a request (a 500 from the service, not our mistake)."
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"

  metric_query {
    id          = "total"
    expression  = join("+", [for i, op in local.ddb_operations : "FILL(m${i},0)"])
    label       = "SystemErrors, all operations"
    return_data = true
  }

  dynamic "metric_query" {
    for_each = local.ddb_operations
    content {
      id = "m${metric_query.key}"
      metric {
        namespace   = "AWS/DynamoDB"
        metric_name = "SystemErrors"
        period      = local.five_minutes
        stat        = "Sum"
        dimensions = {
          TableName = var.table_name
          Operation = metric_query.value
        }
      }
    }
  }

  alarm_actions = [var.alert_topic_arn]
  ok_actions    = [var.alert_topic_arn]
}

# Mangum catches an exception in the app, logs it and returns a 500, so the Lambda "Errors"
# metric stays at 0 for an ordinary bug. This counts the log line it writes.
resource "aws_cloudwatch_log_metric_filter" "app_exceptions" {
  name           = "${var.name_prefix}-app-exceptions"
  log_group_name = "/aws/lambda/${var.lambda_function_name}"
  pattern        = "\"An error occurred running the application\""

  metric_transformation {
    name          = "AppExceptions"
    namespace     = "Astrisk/${var.name_prefix}"
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_metric_alarm" "app_exceptions" {
  alarm_name          = "${var.name_prefix}-app-exceptions"
  alarm_description   = "The app raised an unhandled exception (a bug). The traceback is in the Lambda log group, next to the line 'An error occurred running the application'."
  namespace           = "Astrisk/${var.name_prefix}"
  metric_name         = "AppExceptions"
  statistic           = "Sum"
  period              = local.five_minutes
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"

  alarm_actions = [var.alert_topic_arn]
  ok_actions    = [var.alert_topic_arn]

  depends_on = [aws_cloudwatch_log_metric_filter.app_exceptions]
}
