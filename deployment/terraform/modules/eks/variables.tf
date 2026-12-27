variable "name" {
  description = "Cluster name, also the prefix of every IAM role"
  type        = string
}

variable "cluster_version" {
  description = "Kubernetes minor version"
  type        = string
}

variable "subnet_ids" {
  description = "Private subnets for the control plane ENIs and nodes"
  type        = list(string)
}

variable "public_access_cidrs" {
  description = "CIDRs allowed to reach the public API endpoint; empty disables it"
  type        = list(string)
  sensitive   = true
}

variable "admin_principal_arns" {
  description = "IAM principals granted cluster-admin via EKS access entries"
  type        = set(string)
}

variable "node_groups" {
  description = "Managed node groups, keyed by name"
  type = map(object({
    capacity_type  = string
    instance_types = list(string)
    size           = number
  }))
}
