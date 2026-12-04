variable "project_id" {
  description = "GCP project id"
  type        = string
}

variable "region" {
  description = "Primary region (India first)"
  type        = string
  default     = "asia-south1"
}

variable "environment" {
  description = "development | staging | production"
  type        = string
  validation {
    condition     = contains(["development", "staging", "production"], var.environment)
    error_message = "environment must be development, staging or production"
  }
}

variable "app_name" {
  type    = string
  default = "robinx"
}

variable "image_tag" {
  description = "Container image tag for api and gateway"
  type        = string
  default     = "latest"
}

variable "db_tier" {
  type    = string
  default = "db-custom-1-3840"
}

variable "redis_memory_gb" {
  type    = number
  default = 1
}

variable "gateway_min_instances" {
  description = "Voice gateway must keep at least one warm instance for WebSocket sessions"
  type        = number
  default     = 1
}

variable "api_min_instances" {
  type    = number
  default = 0
}

variable "telephony_provider" {
  type    = string
  default = "sandbox"
}

variable "github_repo" {
  description = "owner/repo allowed to deploy via Workload Identity Federation"
  type        = string
  default     = ""
}
