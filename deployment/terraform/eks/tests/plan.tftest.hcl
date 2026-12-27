# Plans against a mocked AWS, no credentials. Run once per environment:
#   terraform test -var-file=dev.tfvars && terraform test -var-file=prod.tfvars
mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["eu-central-1a", "eu-central-1b", "eu-central-1c"] }
  }
  mock_data "aws_region" {
    defaults = { region = "eu-central-1" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{}" }
  }
}

variables {
  admin_principal_arns = ["arn:aws:iam::111122223333:role/admin"]
}

run "plans_this_environment" {
  command = plan

  assert {
    condition     = module.eks.endpoint_public_access == false
    error_message = "API endpoint must be private unless CIDRs are given."
  }
  assert {
    condition     = module.vpc.nat_gateway_count == (var.env == "prod" ? 3 : 1)
    error_message = "prod needs one NAT gateway per AZ, dev shares one."
  }
}

run "public_api_when_cidrs_are_given" {
  command = plan
  variables {
    public_access_cidrs = ["198.51.100.7/32"]
  }

  assert {
    condition     = module.eks.endpoint_public_access
    error_message = "Giving CIDRs must enable the public endpoint."
  }
}

run "rejects_world_open_api" {
  command = plan
  variables {
    public_access_cidrs = ["0.0.0.0/0"]
  }
  expect_failures = [var.public_access_cidrs]
}

run "rejects_cluster_without_admins" {
  command = plan
  variables {
    admin_principal_arns = []
  }
  expect_failures = [var.admin_principal_arns]
}
