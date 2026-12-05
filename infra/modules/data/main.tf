# Single-table design. See docs/data-model.md for item shapes and access patterns.
#
# Base table : pk, sk
# gsi1       : a worker's own timeline (bills and no-bill calls), newest first
# gsi2       : everything by day (admin lists, filters, summary)
# gsi3       : bills by customer phone

resource "aws_dynamodb_table" "main" {
  #checkov:skip=CKV_AWS_119:Customer-managed KMS key not worth the monthly cost; table is encrypted with an AWS-owned key
  name         = "${var.name_prefix}-main"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  range_key    = "sk"

  deletion_protection_enabled = var.deletion_protection

  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  attribute {
    name = "gsi1pk"
    type = "S"
  }
  attribute {
    name = "gsi1sk"
    type = "S"
  }
  attribute {
    name = "gsi2pk"
    type = "S"
  }
  attribute {
    name = "gsi2sk"
    type = "S"
  }
  attribute {
    name = "gsi3pk"
    type = "S"
  }
  attribute {
    name = "gsi3sk"
    type = "S"
  }

  global_secondary_index {
    name            = "gsi1"
    hash_key        = "gsi1pk"
    range_key       = "gsi1sk"
    projection_type = "ALL"
  }

  global_secondary_index {
    name            = "gsi2"
    hash_key        = "gsi2pk"
    range_key       = "gsi2sk"
    projection_type = "ALL"
  }

  global_secondary_index {
    name            = "gsi3"
    hash_key        = "gsi3pk"
    range_key       = "gsi3sk"
    projection_type = "ALL"
  }

  # Backups: restore to any second in the last 35 days. Test a restore once (Phase 7).
  point_in_time_recovery {
    enabled = true
  }
}
