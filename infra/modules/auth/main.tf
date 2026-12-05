# Cognito user pool. Users are created by admins only; there is no sign-up and
# no self-service reset (an admin sets a new password).
#
# MFA: Cognito's MFA setting is pool-wide, so it is OPTIONAL here (workers have
# none). Admins are enrolled in TOTP when created, and from then on Cognito
# demands the code at every login. The API additionally refuses admin
# endpoints unless the caller's account has TOTP enabled.

resource "aws_cognito_user_pool" "main" {
  name                = "${var.name_prefix}-users"
  user_pool_tier      = "ESSENTIALS"
  deletion_protection = var.deletion_protection ? "ACTIVE" : "INACTIVE"
  mfa_configuration   = "OPTIONAL"

  username_configuration {
    case_sensitive = false
  }

  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  password_policy {
    minimum_length                   = 10
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = false
    temporary_password_validity_days = 7
  }

  software_token_mfa_configuration {
    enabled = true
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "admin_only"
      priority = 1
    }
  }
}

resource "aws_cognito_user_group" "admin" {
  user_pool_id = aws_cognito_user_pool.main.id
  name         = "admin"
  description  = "Sees every bill and call; manages workers. TOTP MFA required."
}

resource "aws_cognito_user_group" "worker" {
  user_pool_id = aws_cognito_user_pool.main.id
  name         = "worker"
  description  = "Creates and edits own bills only."
}

# Public client for the PWA (no secret: it runs in the browser).
# O3 (hosted login vs custom login) is still open; this supports the custom
# login screen from the design. USER_PASSWORD_AUTH is used over TLS; SRP is
# also enabled in case a JS SRP library is adopted later.
resource "aws_cognito_user_pool_client" "web" {
  name         = "${var.name_prefix}-web"
  user_pool_id = aws_cognito_user_pool.main.id

  generate_secret = false

  explicit_auth_flows = [
    "ALLOW_USER_PASSWORD_AUTH",
    "ALLOW_USER_SRP_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
  ]

  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  access_token_validity  = var.access_token_minutes
  id_token_validity      = var.access_token_minutes
  refresh_token_validity = var.refresh_token_days

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}
