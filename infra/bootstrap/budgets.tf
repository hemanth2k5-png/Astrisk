# Cost guardrail from day one. Budgets are billed in USD; defaults are roughly
# Rs 200 (warning) and Rs 500 (limit).

resource "aws_budgets_budget" "monthly" {
  count        = var.create_account_resources ? 1 : 0
  name         = "${local.name_prefix}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    notification_type          = "ACTUAL"
    threshold                  = var.budget_warning_usd
    threshold_type             = "ABSOLUTE_VALUE"
    subscriber_email_addresses = var.budget_alert_emails
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    notification_type          = "ACTUAL"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    subscriber_email_addresses = var.budget_alert_emails
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    notification_type          = "FORECASTED"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    subscriber_email_addresses = var.budget_alert_emails
  }
}

moved {
  from = aws_budgets_budget.monthly
  to   = aws_budgets_budget.monthly[0]
}
