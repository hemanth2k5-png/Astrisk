variable "project" {
  description = "Project name, used as a prefix for every resource."
  type        = string
  default     = "astrisk"
}

variable "environment" {
  description = "Environment this stack is for. An account can host both: apply the same code twice, with separate state."
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be \"dev\" or \"prod\"."
  }
}

variable "aws_region" {
  description = "AWS region for all regional resources."
  type        = string
  default     = "ap-south-1"
}

variable "github_repository" {
  description = "GitHub repository allowed to assume the CI roles, as owner/name."
  type        = string
  default     = "hemanth2k5-png/Astrisk"
}

variable "github_subject_prefix" {
  description = "How GitHub writes this repo in OIDC tokens, up to the colon before the event. Leave null for repos with the default format (repo:owner/name). For repos using immutable subjects, read it with: gh api repos/<owner>/<name>/actions/oidc/customization/sub (sub_claim_prefix)."
  type        = string
  default     = null
}

variable "create_github_oidc_provider" {
  description = "Set false if this account already has the GitHub OIDC provider (only one is allowed per account)."
  type        = bool
  default     = true
}

variable "budget_alert_emails" {
  description = "Email addresses that receive budget alerts. Keep in terraform.tfvars (git-ignored)."
  type        = list(string)

  validation {
    condition     = length(var.budget_alert_emails) > 0
    error_message = "Provide at least one budget alert email."
  }
}

variable "budget_warning_usd" {
  description = "Actual monthly spend that triggers a warning email (about Rs 200)."
  type        = number
  default     = 2.5
}

variable "budget_limit_usd" {
  description = "Monthly budget limit (about Rs 500). Alerts on actual and forecast spend."
  type        = number
  default     = 6
}

variable "alert_emails" {
  description = "Email addresses that receive alarm emails. Empty means the budget_alert_emails get them too. Keep in terraform.tfvars (git-ignored)."
  type        = list(string)
  default     = []
}

variable "create_cloudtrail" {
  description = "Create the account's audit trail. Set false if the account already has one (the first copy of management events is free, a second trail is billed)."
  type        = bool
  default     = true
}

variable "cloudtrail_retention_days" {
  description = "How long audit logs are kept."
  type        = number
  default     = 365
}

variable "create_account_resources" {
  description = "Account-level resources (state bucket, budget) exist once per account. True for the first environment; false when adding another environment (prod) to the same account."
  type        = bool
  default     = true
}

variable "audited_environments" {
  description = "Environments whose app table gets its writes recorded by CloudTrail. Used only where the trail is created."
  type        = list(string)
  default     = ["dev"]
}
