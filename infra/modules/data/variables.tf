variable "name_prefix" {
  description = "Resource name prefix, e.g. astrisk-dev. The CI deploy role can only manage names starting with it."
  type        = string
}

variable "deletion_protection" {
  description = "Block table deletion. Keep true outside throwaway environments."
  type        = bool
  default     = false
}
