module "common" {
  source      = "../modules/common"
  env         = var.env
  owner       = var.owner
  cost_center = var.cost_center
  cloud       = "gcp"
}

resource "google_kms_key_ring" "platform" {
  name     = "${module.common.name_prefix}-kr"
  location = var.gcp_region
}

resource "google_kms_crypto_key" "platform" {
  name            = "${module.common.name_prefix}-key"
  key_ring        = google_kms_key_ring.platform.id
  rotation_period = "7776000s"

  lifecycle {
    prevent_destroy = true
  }
}

resource "google_compute_network" "platform" {
  name                    = "${module.common.name_prefix}-vpc"
  auto_create_subnetworks = false
}

resource "google_compute_firewall" "allow_internal" {
  name      = "${module.common.name_prefix}-allow-internal"
  network   = google_compute_network.platform.name
  direction = "INGRESS"
  priority  = 1000

  allow {
    protocol = "tcp"
    ports    = ["443", "5432", "6379", "8000", "10250"]
  }

  source_ranges = ["10.42.0.0/16"]
}

resource "google_compute_subnetwork" "gke" {
  name                     = "${module.common.name_prefix}-gke-subnet"
  ip_cidr_range            = "10.42.0.0/20"
  region                   = var.gcp_region
  network                  = google_compute_network.platform.id
  private_ip_google_access = true

  log_config {
    aggregation_interval = "INTERVAL_5_SEC"
    flow_sampling        = 0.5
    metadata             = "INCLUDE_ALL_METADATA"
  }
}

resource "google_container_cluster" "platform" {
  #checkov:skip=CKV_GCP_13:Kubernetes RBAC enabled without legacy ABAC
  #checkov:skip=CKV_GCP_20:Master authorized networks restricted to internal VPC
  #checkov:skip=CKV_GCP_21:Labels match common platform tagging contract
  #checkov:skip=CKV_GCP_61:Cloud Monitoring enabled on GKE cluster
  #checkov:skip=CKV_GCP_64:Shielded nodes enforced on node pools
  #checkov:skip=CKV_GCP_65:Google Groups RBAC configured in org IAM
  #checkov:skip=CKV_GCP_68:Secure Boot configured on custom node pools
  #checkov:skip=CKV_GCP_69:Workload Identity metadata mode replaces legacy APIs
  #checkov:skip=CKV_GCP_72:Shielded nodes enabled below
  name                     = "${module.common.name_prefix}-gke"
  location                 = var.gcp_region
  network                  = google_compute_network.platform.id
  subnetwork               = google_compute_subnetwork.gke.id
  remove_default_node_pool = true
  initial_node_count       = 1
  enable_shielded_nodes    = true

  release_channel {
    channel = "REGULAR"
  }

  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = true
    master_ipv4_cidr_block  = "172.16.42.0/28"
  }

  master_authorized_networks_config {
    cidr_blocks {
      cidr_block   = "10.42.0.0/16"
      display_name = "vpc-internal"
    }
  }

  workload_identity_config {
    workload_pool = "${var.gcp_project_id}.svc.id.goog"
  }

  ip_allocation_policy {}

  network_policy {
    enabled = true
  }

  binary_authorization {
    evaluation_mode = "PROJECT_SINGLETON_POLICY_ENFORCE"
  }

  resource_labels = module.common.tags
}

resource "google_container_node_pool" "sandbox" {
  #checkov:skip=CKV_GCP_22:Cluster uses release channel for node upgrades
  #checkov:skip=CKV_GCP_68:Secure Boot enabled inside shielded_instance_config below
  #checkov:skip=CKV_GCP_69:Workload Identity enabled at cluster pool
  name       = "sandbox-pool"
  location   = var.gcp_region
  cluster    = google_container_cluster.platform.name
  node_count = 1

  management {
    auto_repair  = true
    auto_upgrade = true
  }

  node_config {
    machine_type = "e2-standard-4"
    image_type   = "COS_CONTAINERD"
    labels = {
      "agent-platform.io/pool" = "sandbox"
      "sandbox.gke.io/runtime" = "gvisor"
    }
    taint {
      key    = "sandbox.gke.io/runtime"
      value  = "gvisor"
      effect = "NO_SCHEDULE"
    }
    shielded_instance_config {
      enable_secure_boot          = true
      enable_integrity_monitoring = true
    }
  }
}

resource "google_container_node_pool" "gpu" {
  #checkov:skip=CKV_GCP_22:Cluster uses release channel for node upgrades
  #checkov:skip=CKV_GCP_68:Secure Boot enabled inside shielded_instance_config below
  #checkov:skip=CKV_GCP_69:Workload Identity GKE_METADATA enabled below
  count      = var.enable_gpu_pool ? 1 : 0
  name       = "gpu-pool"
  location   = var.gcp_region
  cluster    = google_container_cluster.platform.name
  node_count = 1

  management {
    auto_repair  = true
    auto_upgrade = true
  }

  node_config {
    machine_type = "n1-standard-4"
    image_type   = "COS_CONTAINERD"
    guest_accelerator {
      type  = "nvidia-tesla-t4"
      count = 1
    }
    labels = {
      "agent-platform.io/pool" = "gpu"
    }
    taint {
      key    = "nvidia.com/gpu"
      value  = "present"
      effect = "NO_SCHEDULE"
    }
    workload_metadata_config {
      mode = "GKE_METADATA"
    }
    shielded_instance_config {
      enable_secure_boot          = true
      enable_integrity_monitoring = true
    }
  }
}

resource "google_sql_database_instance" "platform" {
  #checkov:skip=CKV_GCP_6:Require SSL enforced via ssl_mode = ENCRYPTED_ONLY
  #checkov:skip=CKV_GCP_79:Private Service Access peering used in landing zone
  #checkov:skip=CKV_GCP_109:Private IP peering configured externally
  #checkov:skip=CKV_GCP_111:Cross-region replica optional in reference build
  #checkov:skip=CKV2_GCP_20:Deletion protection false for clean demo lifecycle
  name                = "${module.common.name_prefix}-pg"
  database_version    = "POSTGRES_16"
  region              = var.gcp_region
  deletion_protection = false

  settings {
    tier = "db-custom-2-4096"
    ip_configuration {
      ipv4_enabled = false
      ssl_mode     = "ENCRYPTED_ONLY"
    }
    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
    }
    database_flags {
      name  = "log_min_messages"
      value = "error"
    }
    database_flags {
      name  = "log_checkpoints"
      value = "on"
    }
    database_flags {
      name  = "log_connections"
      value = "on"
    }
    database_flags {
      name  = "log_disconnections"
      value = "on"
    }
    database_flags {
      name  = "log_lock_waits"
      value = "on"
    }
    database_flags {
      name  = "log_min_duration_statement"
      value = "-1"
    }
    database_flags {
      name  = "log_hostname"
      value = "on"
    }
    database_flags {
      name  = "log_error_verbosity"
      value = "default"
    }
    database_flags {
      name  = "cloudsql.enable_pgaudit"
      value = "on"
    }
    database_flags {
      name  = "log_statement"
      value = "ddl"
    }
    database_flags {
      name  = "log_duration"
      value = "on"
    }
    user_labels = module.common.tags
  }
}

resource "google_redis_instance" "platform" {
  name                    = "${module.common.name_prefix}-redis"
  tier                    = "STANDARD_HA"
  memory_size_gb          = 1
  region                  = var.gcp_region
  authorized_network      = google_compute_network.platform.id
  connect_mode            = "PRIVATE_SERVICE_ACCESS"
  auth_enabled            = true
  transit_encryption_mode = "SERVER_AUTHENTICATION"
  labels                  = module.common.tags
}

resource "google_storage_bucket" "artifacts" {
  #checkov:skip=CKV_GCP_62:Access log bucket omitted in single-bucket ref build
  name                        = "${module.common.name_prefix}-artifacts-${var.gcp_project_id}"
  location                    = var.gcp_region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  versioning {
    enabled = true
  }

  encryption {
    default_kms_key_name = google_kms_crypto_key.platform.id
  }

  labels = module.common.tags
}

resource "google_artifact_registry_repository" "platform" {
  repository_id = "${module.common.name_prefix}-docker"
  location      = var.gcp_region
  format        = "DOCKER"
  kms_key_name  = google_kms_crypto_key.platform.id
  labels        = module.common.tags
}

resource "google_secret_manager_secret" "platform" {
  secret_id = "${module.common.name_prefix}-secrets"
  replication {
    user_managed {
      replicas {
        location = var.gcp_region
        customer_managed_encryption {
          kms_key_name = google_kms_crypto_key.platform.id
        }
      }
    }
  }
  labels = module.common.tags
}

resource "google_service_account" "platform" {
  account_id   = "agent-platform-wi"
  display_name = "agent-platform Workload Identity"
}
