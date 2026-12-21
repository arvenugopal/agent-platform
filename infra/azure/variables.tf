variable "azure_location" {
  type    = string
  default = "southeastasia"
}

variable "env" {
  type    = string
  default = "prod"
}

variable "owner" {
  type    = string
  default = "platform-team"
}

variable "cost_center" {
  type    = string
  default = "cc-agentic-001"
}

variable "enable_gpu_pool" {
  type    = bool
  default = false
}

variable "aks_oidc_issuer_url" {
  type    = string
  default = "https://oidc.prod-aks.example.org/"
}
