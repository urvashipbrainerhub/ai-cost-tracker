variable "resource_group_name" {
  description = "Existing resource group, created by scripts/bootstrap-azure.sh."
  type        = string
  default     = "rg-aicost"
}

variable "prefix" {
  description = "Short lowercase name used in every resource name."
  type        = string
  default     = "aicost"

  validation {
    condition     = can(regex("^[a-z][a-z0-9]{2,11}$", var.prefix))
    error_message = "prefix must be 3-12 lowercase letters/digits, starting with a letter."
  }
}

variable "container_image" {
  description = "Image for the first deploy, e.g. ghcr.io/<owner>/<repo>:latest. Later deploys are done by the Deploy workflow."
  type        = string
}

variable "ghcr_username" {
  description = "GitHub username for pulling a private image from ghcr.io. Leave empty if the package is public."
  type        = string
  default     = ""
}

variable "ghcr_token" {
  description = "GitHub token with read:packages, for a private image."
  type        = string
  default     = ""
  sensitive   = true
}

variable "dashboard_password" {
  description = "Password for the dashboard login (username: admin)."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.dashboard_password) >= 12
    error_message = "Use a dashboard password of at least 12 characters."
  }
}

variable "anthropic_admin_key" {
  description = "Anthropic Admin API key (sk-ant-admin...). Empty = demo data from the mock provider."
  type        = string
  default     = ""
  sensitive   = true
}

variable "slack_webhook_url" {
  description = "Slack incoming webhook for budget alerts. Optional."
  type        = string
  default     = ""
  sensitive   = true
}

variable "daily_budget_usd" {
  description = "Alert when AI spend for one day goes over this amount."
  type        = number
  default     = 10
}

variable "sync_cron" {
  description = "When the sync job runs (UTC cron). Default: every hour."
  type        = string
  default     = "0 * * * *"
}

variable "azure_monthly_budget" {
  description = "Azure budget for this resource group, in your billing currency. Emails you at 50% actual and 100% forecast."
  type        = number
  default     = 5
}

variable "budget_alert_email" {
  description = "Where Azure budget alerts go. Empty = no Azure budget is created."
  type        = string
  default     = ""
}
