output "gke_cluster_name" {
  value = google_container_cluster.platform.name
}

output "artifact_registry_repo" {
  value = google_artifact_registry_repository.platform.repository_id
}

output "workload_identity_email" {
  value = google_service_account.platform.email
}
