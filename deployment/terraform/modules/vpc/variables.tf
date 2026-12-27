variable "name" {
  description = "Name prefix for all network resources"
  type        = string
}

variable "cidr" {
  description = "VPC CIDR, expected to be a /16"
  type        = string
}

variable "single_nat_gateway" {
  description = "One shared NAT gateway (cheap) instead of one per AZ (highly available)"
  type        = bool
}
