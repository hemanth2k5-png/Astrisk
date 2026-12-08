# Static hosting for the PWA: private S3 bucket behind CloudFront (origin access
# control). The default *.cloudfront.net domain is used on purpose; only staff
# ever see the URL. The files are uploaded by Terraform, so one apply ships both
# infrastructure and app. config.json (API and Cognito IDs) is added by the
# caller, because those values come from other modules.

data "aws_caller_identity" "current" {}

locals {
  bucket_name = "${var.name_prefix}-web-${data.aws_caller_identity.current.account_id}"

  content_types = {
    html        = "text/html; charset=utf-8"
    js          = "text/javascript; charset=utf-8"
    css         = "text/css; charset=utf-8"
    json        = "application/json"
    webmanifest = "application/manifest+json"
    svg         = "image/svg+xml"
    png         = "image/png"
  }

  # Everything in the folder except tests and notes.
  files = [
    for f in fileset(var.source_dir, "**") : f
    if f != "config.json" && !endswith(f, ".test.mjs") && !endswith(f, ".md")
  ]
}

# --- Bucket -----------------------------------------------------------------------

resource "aws_s3_bucket" "web" {
  #checkov:skip=CKV_AWS_18:Access logging for a static app bucket is not worth the cost; CloudFront logs would be the place
  #checkov:skip=CKV_AWS_21:Versioning off: content is rebuilt from git on every apply
  #checkov:skip=CKV2_AWS_62:No event notifications needed
  #checkov:skip=CKV_AWS_144:Cross-region replication not needed for a rebuildable static app
  #checkov:skip=CKV_AWS_145:SSE-S3 is enough; a KMS key adds cost and complicates CloudFront access
  bucket        = local.bucket_name
  force_destroy = true # content is regenerated from the repo
}

resource "aws_s3_bucket_public_access_block" "web" {
  bucket                  = aws_s3_bucket.web.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "web" {
  bucket = aws_s3_bucket.web.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "web" {
  bucket = aws_s3_bucket.web.id
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

data "aws_iam_policy_document" "bucket" {
  statement {
    sid       = "CloudFrontRead"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.web.arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.web.arn]
    }
  }

  statement {
    sid       = "TlsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.web.arn, "${aws_s3_bucket.web.arn}/*"]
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

resource "aws_s3_bucket_policy" "web" {
  bucket     = aws_s3_bucket.web.id
  policy     = data.aws_iam_policy_document.bucket.json
  depends_on = [aws_s3_bucket_public_access_block.web]
}

# --- App files ----------------------------------------------------------------------

resource "aws_s3_object" "files" {
  for_each = toset(local.files)

  bucket       = aws_s3_bucket.web.id
  key          = each.value
  source       = "${var.source_dir}/${each.value}"
  etag         = filemd5("${var.source_dir}/${each.value}")
  content_type = lookup(local.content_types, reverse(split(".", each.value))[0], "application/octet-stream")
  # Browsers must check for a new release on every load (a cheap 304 when nothing changed).
  # Without this they guess a cache lifetime and can mix old CSS/JS with a new index.html.
  cache_control = "no-cache"
}

# --- CloudFront ---------------------------------------------------------------------

resource "aws_cloudfront_origin_access_control" "web" {
  name                              = "${var.name_prefix}-web"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

data "aws_cloudfront_cache_policy" "disabled" {
  name = "Managed-CachingDisabled" # tiny traffic; always serve the latest release
}

resource "aws_cloudfront_response_headers_policy" "security" {
  name = "${var.name_prefix}-security"

  security_headers_config {
    content_security_policy {
      override = true
      content_security_policy = join("; ", [
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self' https://fonts.googleapis.com",
        "font-src https://fonts.gstatic.com",
        "img-src 'self' data: blob:",
        "connect-src ${join(" ", concat(["'self'"], var.api_connect_sources))}",
        "frame-src blob:",
        "object-src blob:",
        "manifest-src 'self'",
        "worker-src 'self'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
      ])
    }
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = true
      preload                    = true
      override                   = true
    }
    content_type_options {
      override = true
    }
    frame_options {
      frame_option = "DENY"
      override     = true
    }
    referrer_policy {
      referrer_policy = "no-referrer"
      override        = true
    }
  }
}

resource "aws_cloudfront_distribution" "web" {
  #checkov:skip=CKV2_AWS_42:Default CloudFront certificate on purpose; only staff see the URL, no custom domain
  #checkov:skip=CKV_AWS_174:The default CloudFront certificate cannot enforce TLS 1.2; a custom domain is out of scope
  #checkov:skip=CKV_AWS_86:Access logging not needed at this scale
  #checkov:skip=CKV_AWS_310:Single origin; failover does not apply
  #checkov:skip=CKV2_AWS_47:WAF costs several dollars a month; the app has no public data and every API call needs a login
  #checkov:skip=CKV_AWS_68:WAF costs several dollars a month; see above
  #checkov:skip=CKV_AWS_374:Geo restriction not needed
  enabled             = true
  is_ipv6_enabled     = true
  http_version        = "http2and3"
  default_root_object = "index.html"
  price_class         = var.price_class
  comment             = "${var.name_prefix} web app"

  origin {
    domain_name              = aws_s3_bucket.web.bucket_regional_domain_name
    origin_id                = "web"
    origin_access_control_id = aws_cloudfront_origin_access_control.web.id
  }

  default_cache_behavior {
    target_origin_id           = "web"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.disabled.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}
