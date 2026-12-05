variable "name_prefix" {
  description = "Resource name prefix, e.g. astrisk-dev."
  type        = string
}

variable "deletion_protection" {
  description = "Block user pool deletion. Keep true outside throwaway environments."
  type        = bool
  default     = false
}

variable "access_token_minutes" {
  description = "Access/ID token lifetime. Cognito minimum is 5. Revocation also happens via the per-request active check."
  type        = number
  default     = 15
}

variable "refresh_token_days" {
  description = "How long a phone stays logged in without re-entering the password."
  type        = number
  default     = 30
}
