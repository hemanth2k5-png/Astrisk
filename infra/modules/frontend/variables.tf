variable "name_prefix" {
  description = "Resource name prefix, e.g. astrisk-dev."
  type        = string
}

variable "source_dir" {
  description = "Directory holding the static app (the repo's frontend/ folder)."
  type        = string
}

variable "api_connect_sources" {
  description = "Origins the app may call (Content-Security-Policy connect-src), besides itself."
  type        = list(string)
}

variable "price_class" {
  description = "CloudFront price class. PriceClass_200 includes edge locations in India."
  type        = string
  default     = "PriceClass_200"
}
