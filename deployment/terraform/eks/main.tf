locals {
  name = "eks-${var.env}"
}

module "vpc" {
  source = "../modules/vpc"

  name               = local.name
  cidr               = var.vpc_cidr
  single_nat_gateway = var.single_nat_gateway
}

module "eks" {
  source = "../modules/eks"

  name                 = local.name
  cluster_version      = var.cluster_version
  subnet_ids           = module.vpc.private_subnet_ids
  public_access_cidrs  = var.public_access_cidrs
  admin_principal_arns = var.admin_principal_arns
  node_groups          = var.node_groups
}
