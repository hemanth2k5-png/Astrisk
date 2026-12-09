# Audit trail for the account: who did what in AWS, kept 365 days.
#
# Records management events (console, CLI, Terraform, IAM changes) and, because the app
# promises that direct tampering with the database leaves a trace (CLAUDE.md 6.3), the WRITES
# to the app table: PutItem, UpdateItem, DeleteItem and transactions. That includes the app's
# own writes: a few thousand events a month, a few cents.
#
# Cost: the first copy of management events in an account is free. A second trail is billed,
# so set create_cloudtrail = false if the account already has one (an organization trail,
# for example) and check that it records the data events above.

locals {
  trail_name = "${local.name_prefix}-trail"
  # Deliberately NOT "<project>-<env>-...": the CI deploy role manages that prefix, and it must not
  # be able to delete audit logs or change this bucket's policy. The state bucket does the same.
  trail_bucket = "${var.project}-audit-${local.account_id}-${var.aws_region}"
  trail_arn    = "arn:${local.partition}:cloudtrail:${var.aws_region}:${local.account_id}:trail/${local.trail_name}"
}

resource "aws_s3_bucket" "trail" {
  #checkov:skip=CKV2_AWS_62:No event notifications needed for a log bucket
  #checkov:skip=CKV_AWS_144:Cross-region replication not needed; the logs are an audit aid, not the only copy of business data
  #checkov:skip=CKV_AWS_18:Access logging for the log bucket would need another bucket; CloudTrail itself records access to AWS
  #checkov:skip=CKV_AWS_145:SSE-S3 is enough; a KMS key adds monthly cost and a key policy to maintain
  count  = var.create_cloudtrail ? 1 : 0
  bucket = local.trail_bucket
}

resource "aws_s3_bucket_public_access_block" "trail" {
  count  = var.create_cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "trail" {
  count  = var.create_cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "trail" {
  count  = var.create_cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "trail" {
  count  = var.create_cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "trail" {
  count  = var.create_cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id

  rule {
    id     = "expire-old-logs"
    status = "Enabled"

    filter {}

    expiration {
      days = var.cloudtrail_retention_days
    }

    noncurrent_version_expiration {
      noncurrent_days = 30
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

data "aws_iam_policy_document" "trail_bucket" {
  count = var.create_cloudtrail ? 1 : 0

  statement {
    sid       = "CloudTrailAclCheck"
    actions   = ["s3:GetBucketAcl"]
    resources = [aws_s3_bucket.trail[0].arn]

    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }

  statement {
    sid       = "CloudTrailWrite"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.trail[0].arn}/AWSLogs/${local.account_id}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "s3:x-amz-acl"
      values   = ["bucket-owner-full-control"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }

  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      aws_s3_bucket.trail[0].arn,
      "${aws_s3_bucket.trail[0].arn}/*",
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

resource "aws_s3_bucket_policy" "trail" {
  count  = var.create_cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id
  policy = data.aws_iam_policy_document.trail_bucket[0].json

  depends_on = [aws_s3_bucket_public_access_block.trail]
}

resource "aws_cloudtrail" "main" {
  #checkov:skip=CKV_AWS_35:SSE-S3 on the bucket is enough; log encryption with KMS adds monthly cost
  #checkov:skip=CKV_AWS_252:The trail is read from the bucket; an SNS topic per log file adds nothing for a team this size
  #checkov:skip=CKV2_AWS_10:Streaming the trail into CloudWatch Logs costs ingestion fees; the S3 copy is enough for after-the-fact review
  count = var.create_cloudtrail ? 1 : 0

  name                          = local.trail_name
  s3_bucket_name                = aws_s3_bucket.trail[0].id
  is_multi_region_trail         = true # so IAM and sign-in events (recorded in us-east-1) are included
  include_global_service_events = true
  enable_log_file_validation    = true

  advanced_event_selector {
    name = "Management events"

    field_selector {
      field  = "eventCategory"
      equals = ["Management"]
    }
  }

  advanced_event_selector {
    name = "Writes to the app table"

    field_selector {
      field  = "eventCategory"
      equals = ["Data"]
    }
    field_selector {
      field  = "resources.type"
      equals = ["AWS::DynamoDB::Table"]
    }
    field_selector {
      field  = "readOnly"
      equals = ["false"]
    }
    field_selector {
      field       = "resources.ARN"
      starts_with = [for e in var.audited_environments : "arn:${local.partition}:dynamodb:${var.aws_region}:${local.account_id}:table/${var.project}-${e}-main"]
    }
  }

  depends_on = [aws_s3_bucket_policy.trail]
}
