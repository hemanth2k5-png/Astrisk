# Where alarms send their emails. Lives here (not in the environment stack) because
# the environment stack is planned by CI and its plan is posted on pull requests: an
# email address in a subscription would end up in a public comment.
#
# Topic: <project>-<env>-alerts. The environment stack builds this ARN from the account,
# region and name, so it needs no variable and no remote state.

locals {
  # Alerts go to the budget addresses unless alert_emails says otherwise.
  alert_emails = length(var.alert_emails) > 0 ? var.alert_emails : var.budget_alert_emails
}

resource "aws_sns_topic" "alerts" {
  #checkov:skip=CKV_AWS_26:CloudWatch alarms cannot publish to a topic encrypted with the AWS-managed SNS key, and a customer-managed key costs about $1 a month. The messages hold alarm names, not customer data
  name = "${local.name_prefix}-alerts"
}

data "aws_iam_policy_document" "alerts" {
  statement {
    sid       = "CloudWatchAlarmsPublish"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]

    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = data.aws_iam_policy_document.alerts.json
}

# Each address gets a confirmation email; alerts flow only after the link is clicked.
resource "aws_sns_topic_subscription" "alerts_email" {
  for_each = toset(local.alert_emails)

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = each.value
}
