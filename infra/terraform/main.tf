# Everything here is sized for the Azure free account:
# - Container Apps (consumption): monthly free grant; the web app scales to zero.
# - PostgreSQL Flexible Server B1ms + 32 GB: free for the first 12 months.
# - Log Analytics: first 5 GB/month free; a daily cap keeps us under it.

data "azurerm_resource_group" "main" {
  name = var.resource_group_name
}

resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}

resource "random_password" "db" {
  length  = 32
  special = false
}

locals {
  name     = var.prefix
  location = data.azurerm_resource_group.main.location
  rg       = data.azurerm_resource_group.main.name
  tags = {
    app        = "ai-cost-tracker"
    managed_by = "terraform"
  }

  db_user      = "trackeradmin"
  database_url = "postgresql+psycopg://${local.db_user}:${random_password.db.result}@${azurerm_postgresql_flexible_server.main.fqdn}:5432/${azurerm_postgresql_flexible_server_database.app.name}?sslmode=require"

  # nonsensitive() is safe here: it only reveals whether a value was given.
  has_anthropic = nonsensitive(var.anthropic_admin_key != "")
  has_slack     = nonsensitive(var.slack_webhook_url != "")
  has_ghcr      = nonsensitive(var.ghcr_token != "")

  # Container App secrets, shared by the web app and the sync job.
  secret_values = {
    "database-url"        = local.database_url
    "dashboard-password"  = var.dashboard_password
    "anthropic-admin-key" = var.anthropic_admin_key
    "slack-webhook-url"   = var.slack_webhook_url
    "ghcr-token"          = var.ghcr_token
  }
  secret_names = concat(
    ["database-url", "dashboard-password"],
    local.has_anthropic ? ["anthropic-admin-key"] : [],
    local.has_slack ? ["slack-webhook-url"] : [],
    local.has_ghcr ? ["ghcr-token"] : [],
  )

  # env var name => secret name
  secret_env = merge(
    { DATABASE_URL = "database-url", DASHBOARD_PASSWORD = "dashboard-password" },
    local.has_anthropic ? { ANTHROPIC_ADMIN_KEY = "anthropic-admin-key" } : {},
    local.has_slack ? { SLACK_WEBHOOK_URL = "slack-webhook-url" } : {},
  )
  plain_env = {
    COST_PROVIDER      = local.has_anthropic ? "anthropic" : "mock"
    DASHBOARD_USERNAME = "admin"
    DAILY_BUDGET_USD   = tostring(var.daily_budget_usd)
    SYNC_DAYS          = "7"
  }
}

# ---------------------------------------------------------------- Logging
resource "azurerm_log_analytics_workspace" "main" {
  name                = "${local.name}-logs"
  location            = local.location
  resource_group_name = local.rg
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.15 # ~4.5 GB/month, inside the 5 GB free allowance
  tags                = local.tags
}

# --------------------------------------------------------------- Database
resource "azurerm_postgresql_flexible_server" "main" {
  name                          = "${local.name}-pg-${random_string.suffix.result}"
  location                      = local.location
  resource_group_name           = local.rg
  version                       = "16"
  sku_name                      = "B_Standard_B1ms"
  storage_mb                    = 32768
  storage_tier                  = "P4"
  backup_retention_days         = 7
  geo_redundant_backup_enabled  = false
  administrator_login           = local.db_user
  administrator_password        = random_password.db.result
  public_network_access_enabled = true
  tags                          = local.tags

  lifecycle {
    # Azure picks the zone; don't fight it on later plans.
    ignore_changes = [zone]
  }
}

resource "azurerm_postgresql_flexible_server_database" "app" {
  name      = "tracker"
  server_id = azurerm_postgresql_flexible_server.main.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# "0.0.0.0" is Azure's special rule meaning "allow Azure services". It lets the
# Container App reach the DB without a paid VNet setup. See README > Security.
resource "azurerm_postgresql_flexible_server_firewall_rule" "azure_services" {
  name             = "AllowAzureServices"
  server_id        = azurerm_postgresql_flexible_server.main.id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "0.0.0.0"
}

# ---------------------------------------------------- Container Apps env
resource "azurerm_container_app_environment" "main" {
  name                       = "${local.name}-env"
  location                   = local.location
  resource_group_name        = local.rg
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  tags                       = local.tags
}

# ---------------------------------------------------------------- Web app
resource "azurerm_container_app" "web" {
  name                         = "${local.name}-web"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = local.rg
  revision_mode                = "Single"
  tags                         = local.tags

  dynamic "secret" {
    for_each = toset(local.secret_names)
    content {
      name  = secret.value
      value = local.secret_values[secret.value]
    }
  }

  dynamic "registry" {
    for_each = local.has_ghcr ? [1] : []
    content {
      server               = "ghcr.io"
      username             = var.ghcr_username
      password_secret_name = "ghcr-token"
    }
  }

  ingress {
    external_enabled = true
    target_port      = 8000
    transport        = "auto"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 0 # scale to zero when idle: stays inside the free grant
    max_replicas = 1

    container {
      name   = "app"
      image  = var.container_image
      cpu    = 0.25
      memory = "0.5Gi"

      dynamic "env" {
        for_each = local.plain_env
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.secret_env
        content {
          name        = env.key
          secret_name = env.value
        }
      }

      readiness_probe {
        transport = "HTTP"
        port      = 8000
        path      = "/healthz"
      }
    }
  }

  lifecycle {
    # After the first apply, the Deploy workflow owns the image tag.
    ignore_changes = [template[0].container[0].image]
  }
}

# --------------------------------------------------------- Scheduled sync
resource "azurerm_container_app_job" "sync" {
  name                         = "${local.name}-sync"
  location                     = local.location
  resource_group_name          = local.rg
  container_app_environment_id = azurerm_container_app_environment.main.id
  replica_timeout_in_seconds   = 600
  replica_retry_limit          = 1
  tags                         = local.tags

  schedule_trigger_config {
    cron_expression          = var.sync_cron
    parallelism              = 1
    replica_completion_count = 1
  }

  dynamic "secret" {
    for_each = toset(local.secret_names)
    content {
      name  = secret.value
      value = local.secret_values[secret.value]
    }
  }

  dynamic "registry" {
    for_each = local.has_ghcr ? [1] : []
    content {
      server               = "ghcr.io"
      username             = var.ghcr_username
      password_secret_name = "ghcr-token"
    }
  }

  template {
    container {
      name    = "sync"
      image   = var.container_image
      cpu     = 0.25
      memory  = "0.5Gi"
      command = ["python", "-m", "app.sync"]

      dynamic "env" {
        for_each = local.plain_env
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.secret_env
        content {
          name        = env.key
          secret_name = env.value
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }
}

# ------------------------------------------------------ Azure cost guard
# Dogfooding: the cost tracker gets its own budget alert.
resource "azurerm_consumption_budget_resource_group" "main" {
  count             = var.budget_alert_email != "" ? 1 : 0
  name              = "${local.name}-monthly-budget"
  resource_group_id = data.azurerm_resource_group.main.id
  amount            = var.azure_monthly_budget
  time_grain        = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", plantimestamp())
  }

  notification {
    enabled        = true
    threshold      = 50
    operator       = "GreaterThan"
    threshold_type = "Actual"
    contact_emails = [var.budget_alert_email]
  }

  notification {
    enabled        = true
    threshold      = 100
    operator       = "GreaterThan"
    threshold_type = "Forecasted"
    contact_emails = [var.budget_alert_email]
  }

  lifecycle {
    ignore_changes = [time_period]
  }
}
