output "name_prefix" {
  description = "Prefix used for every resource in this environment."
  value       = local.name_prefix
}

output "workload_boundary_arn" {
  description = "Permissions boundary that every IAM role in this environment must use."
  value       = local.workload_boundary_arn
}
