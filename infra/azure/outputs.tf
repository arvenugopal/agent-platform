output "aks_cluster_name" {
  value = azurerm_kubernetes_cluster.platform.name
}

output "acr_login_server" {
  value = azurerm_container_registry.platform.login_server
}

output "workload_identity_client_id" {
  value = azurerm_user_assigned_identity.platform.client_id
}
