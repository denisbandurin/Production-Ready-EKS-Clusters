env                = "prod"
vpc_cidr           = "10.0.0.0/16"
single_nat_gateway = false
cluster_version    = "1.36"

node_groups = {
  on-demand = { capacity_type = "ON_DEMAND", instance_types = ["t3a.large"], size = 3 }
  spot      = { capacity_type = "SPOT", instance_types = ["t3a.large", "t3.large"], size = 2 }
}
