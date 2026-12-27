variable "env" {
  description = "Environment name"
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.env)
    error_message = "env must be dev or prod."
  }
}

variable "region" {
  description = "AWS region"
  type        = string
  default     = "eu-central-1"
}

variable "vpc_cidr" {
  description = "VPC CIDR (/16)"
  type        = string

  validation {
    condition     = can(cidrnetmask(var.vpc_cidr)) && endswith(var.vpc_cidr, "/16")
    error_message = "vpc_cidr must be a valid IPv4 /16."
  }
}

variable "single_nat_gateway" {
  description = "Share one NAT gateway between AZs"
  type        = bool
}

variable "cluster_version" {
  description = "Kubernetes minor version"
  type        = string
}

variable "node_groups" {
  description = "Managed node groups, keyed by name"
  type = map(object({
    capacity_type  = string
    instance_types = list(string)
    size           = number
  }))
}

# Set through TF_VAR_*: account-specific, so not committed to a public repo.
variable "admin_principal_arns" {
  description = "IAM role/user ARNs granted cluster-admin"
  type        = set(string)

  validation {
    condition     = length(var.admin_principal_arns) > 0
    error_message = "At least one admin ARN is required, otherwise nobody can log in to the cluster."
  }
}

variable "public_access_cidrs" {
  description = "CIDRs allowed to reach the public API endpoint; empty keeps it private-only"
  type        = list(string)
  default     = []
  sensitive   = true # workflow logs of a public repo are public

  validation {
    condition     = alltrue([for c in var.public_access_cidrs : can(cidrnetmask(c)) && !endswith(c, "/0")])
    error_message = "Must be valid IPv4 CIDRs, and the API endpoint must not be open to the whole internet."
  }
}
