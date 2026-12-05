terraform {
  # 1.11+ for S3-native state locking (use_lockfile); no DynamoDB lock table needed.
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Partial config: values come from backend.hcl (git-ignored).
  # First run uses local state via local_override.tf; see infra/README.md.
  backend "s3" {}
}
