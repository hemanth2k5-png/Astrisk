output "table_name" {
  description = "Name of the main DynamoDB table."
  value       = aws_dynamodb_table.main.name
}

output "table_arn" {
  description = "ARN of the main table."
  value       = aws_dynamodb_table.main.arn
}

output "table_and_index_arns" {
  description = "Table plus all index ARNs, for least-privilege IAM policies."
  value       = [aws_dynamodb_table.main.arn, "${aws_dynamodb_table.main.arn}/index/*"]
}
