output "name_prefix" {
  description = "Prefix used for every resource in this environment."
  value       = local.name_prefix
}

output "workload_boundary_arn" {
  description = "Permissions boundary that every IAM role in this environment must use."
  value       = local.workload_boundary_arn
}

output "table_name" {
  description = "Main DynamoDB table."
  value       = module.data.table_name
}

output "user_pool_id" {
  description = "Cognito user pool ID."
  value       = module.auth.user_pool_id
}

output "web_client_id" {
  description = "Cognito app client ID for the PWA."
  value       = module.auth.web_client_id
}

output "api_url" {
  description = "Base URL of the HTTP API."
  value       = module.api.api_url
}

output "app_url" {
  description = "Open this on a phone."
  value       = "https://${module.frontend.domain_name}"
}

output "alarm_names" {
  description = "Alarms for this environment. Use with aws cloudwatch set-alarm-state to send a test email."
  value       = module.monitoring.alarm_names
}
