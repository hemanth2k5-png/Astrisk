# Remote state bucket for every stack in this account (bootstrap and environment).
# Account ID in the name keeps it globally unique without hard-coding anything.
# Created once per account (create_account_resources); a second environment in the same
# account (prod) only refers to it by name.

locals {
  state_bucket_name = "${var.project}-tfstate-${local.account_id}-${var.aws_region}"
  state_bucket_arn  = "arn:${local.partition}:s3:::${local.state_bucket_name}"
}

resource "aws_s3_bucket" "tfstate" {
  count = var.create_account_resources ? 1 : 0

  #checkov:skip=CKV2_AWS_62:No event notifications needed for a state bucket
  #checkov:skip=CKV_AWS_144:Cross-region replication not needed; state is small and versioned
  #checkov:skip=CKV_AWS_18:Access logging is covered by CloudTrail data events if enabled; extra bucket not worth it here
  #checkov:skip=CKV_AWS_145:SSE-S3 is enough for state; a KMS key adds cost and a dependency for CI roles
  bucket = local.state_bucket_name

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "tfstate" {
  count = var.create_account_resources ? 1 : 0

  bucket = aws_s3_bucket.tfstate[0].id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "tfstate" {
  count = var.create_account_resources ? 1 : 0

  bucket = aws_s3_bucket.tfstate[0].id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "tfstate" {
  count = var.create_account_resources ? 1 : 0

  bucket = aws_s3_bucket.tfstate[0].id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "tfstate" {
  count = var.create_account_resources ? 1 : 0

  bucket = aws_s3_bucket.tfstate[0].id

  rule {
    apply_server_side_encryption_by_default {
      # SSE-S3: free. A customer-managed KMS key would add ~$1/month per key.
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "tfstate" {
  count = var.create_account_resources ? 1 : 0

  bucket = aws_s3_bucket.tfstate[0].id

  rule {
    id     = "expire-old-state-versions"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days           = 90
      newer_noncurrent_versions = 10
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

data "aws_iam_policy_document" "tfstate_bucket" {
  count = var.create_account_resources ? 1 : 0

  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      aws_s3_bucket.tfstate[0].arn,
      "${aws_s3_bucket.tfstate[0].arn}/*",
    ]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "tfstate" {
  count = var.create_account_resources ? 1 : 0

  bucket = aws_s3_bucket.tfstate[0].id
  policy = data.aws_iam_policy_document.tfstate_bucket[0].json

  depends_on = [aws_s3_bucket_public_access_block.tfstate[0]]
}

moved {
  from = aws_s3_bucket.tfstate
  to   = aws_s3_bucket.tfstate[0]
}

moved {
  from = aws_s3_bucket_public_access_block.tfstate
  to   = aws_s3_bucket_public_access_block.tfstate[0]
}

moved {
  from = aws_s3_bucket_ownership_controls.tfstate
  to   = aws_s3_bucket_ownership_controls.tfstate[0]
}

moved {
  from = aws_s3_bucket_versioning.tfstate
  to   = aws_s3_bucket_versioning.tfstate[0]
}

moved {
  from = aws_s3_bucket_server_side_encryption_configuration.tfstate
  to   = aws_s3_bucket_server_side_encryption_configuration.tfstate[0]
}

moved {
  from = aws_s3_bucket_lifecycle_configuration.tfstate
  to   = aws_s3_bucket_lifecycle_configuration.tfstate[0]
}

moved {
  from = aws_s3_bucket_policy.tfstate
  to   = aws_s3_bucket_policy.tfstate[0]
}

moved {
  from = data.aws_iam_policy_document.tfstate_bucket
  to   = data.aws_iam_policy_document.tfstate_bucket[0]
}
