output "user_pool_id" {
  description = "Cognito user pool ID."
  value       = aws_cognito_user_pool.main.id
}

output "user_pool_arn" {
  description = "Cognito user pool ARN."
  value       = aws_cognito_user_pool.main.arn
}

output "web_client_id" {
  description = "App client ID for the PWA."
  value       = aws_cognito_user_pool_client.web.id
}
