output "alarm_names" {
  description = "Every alarm in this module, for the runbook and for test emails."
  value = sort(concat(
    [for a in aws_cloudwatch_metric_alarm.simple : a.alarm_name],
    [aws_cloudwatch_metric_alarm.dynamodb_system_errors.alarm_name],
    [aws_cloudwatch_metric_alarm.app_exceptions.alarm_name],
  ))
}
