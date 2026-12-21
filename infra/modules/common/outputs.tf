locals {
  name_prefix = "agent-platform-${var.cloud}-${var.env}"
  tags = {
    app         = "agent-platform"
    env         = var.env
    owner       = var.owner
    cost_center = var.cost_center
    managed_by  = "terraform"
  }
}

output "name_prefix" {
  value = local.name_prefix
}

output "tags" {
  value = local.tags
}
