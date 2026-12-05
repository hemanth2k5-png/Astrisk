output "bucket_name" {
  description = "Bucket holding the static app."
  value       = aws_s3_bucket.web.id
}

output "domain_name" {
  description = "CloudFront domain staff open on their phones."
  value       = aws_cloudfront_distribution.web.domain_name
}

output "distribution_id" {
  description = "CloudFront distribution ID."
  value       = aws_cloudfront_distribution.web.id
}
