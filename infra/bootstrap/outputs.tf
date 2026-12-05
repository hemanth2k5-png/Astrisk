output "state_bucket" {
  description = "Put this in backend.hcl for every stack in this account."
  value       = aws_s3_bucket.tfstate.id
}

output "github_plan_role_arn" {
  description = "Read-only role for terraform plan on pull requests."
  value       = aws_iam_role.github_plan.arn
}

output "github_deploy_role_arn" {
  description = "Deploy role, assumable only from the matching GitHub environment."
  value       = aws_iam_role.github_deploy.arn
}

output "workload_boundary_arn" {
  description = "Permissions boundary every role created by the deploy role must carry."
  value       = aws_iam_policy.workload_boundary.arn
}
