variable "name_prefix" {
  description = "Resource name prefix, e.g. astrisk-dev."
  type        = string
}

variable "alert_topic_arn" {
  description = "SNS topic that receives every alarm and recovery. Created by infra/bootstrap."
  type        = string
}

variable "lambda_function_name" {
  description = "The API Lambda."
  type        = string
}

variable "lambda_timeout_seconds" {
  description = "The Lambda's timeout. The slow-request alarm fires at 80% of it."
  type        = number
  default     = 15
}

variable "api_id" {
  description = "HTTP API ID."
  type        = string
}

variable "table_name" {
  description = "Main DynamoDB table."
  type        = string
}

variable "client_error_threshold" {
  description = "4xx responses in 5 minutes that count as unusual (a rough sign of abuse or a broken client)."
  type        = number
  default     = 100
}
