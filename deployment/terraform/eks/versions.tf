terraform {
  required_version = ">= 1.10" # native S3 state locking, Terraform and OpenTofu
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # bucket and key come from -backend-config, one key per environment.
  backend "s3" {
    region       = "eu-central-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  # bootstrap/ IAM policies match on Stack: do not rename one without the other.
  default_tags {
    tags = {
      Stack     = local.name
      ManagedBy = "terraform"
    }
  }
}
