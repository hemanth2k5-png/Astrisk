variable "name_prefix" {
  description = "Resource name prefix, e.g. astrisk-dev."
  type        = string
}

variable "source_dir" {
  description = "Directory with the built Lambda package (run backend/build.sh first)."
  type        = string
}

variable "workload_boundary_arn" {
  description = "Permissions boundary for the Lambda execution role."
  type        = string
}

variable "table_name" {
  description = "Main DynamoDB table name."
  type        = string
}

variable "table_and_index_arns" {
  description = "Table and index ARNs the function may use."
  type        = list(string)
}

variable "user_pool_id" {
  description = "Cognito user pool ID (token issuer)."
  type        = string
}

variable "user_pool_arn" {
  description = "Cognito user pool ARN. The function may manage users in this pool only."
  type        = string
}

variable "user_pool_client_id" {
  description = "Cognito app client ID (token audience)."
  type        = string
}

variable "require_admin_mfa" {
  description = "Refuse admin routes until the admin has an authenticator app. On by default so a new environment is safe; dev turns it off while developing."
  type        = bool
  default     = true
}

variable "cors_origins" {
  description = "Browser origins allowed to call the API. Tokens go in a header (no cookies), but tighten this to the CloudFront domain once it exists."
  type        = list(string)
  default     = ["*"]
}

variable "log_retention_days" {
  description = "CloudWatch log retention."
  type        = number
  default     = 365
}
