variable "project" {
  description = "Project name, used as a prefix for every resource."
  type        = string
  default     = "astrisk"
}

variable "environment" {
  description = "Environment name."
  type        = string
  default     = "dev"
}

variable "aws_region" {
  description = "AWS region for all regional resources."
  type        = string
  default     = "ap-south-1"
}
