output "app_url" {
  description = "Dashboard URL (login: admin / your dashboard_password)."
  value       = "https://${azurerm_container_app.web.ingress[0].fqdn}"
}

output "container_app_name" {
  value = azurerm_container_app.web.name
}

output "sync_job_name" {
  value = azurerm_container_app_job.sync.name
}

output "postgres_server" {
  value = azurerm_postgresql_flexible_server.main.fqdn
}
