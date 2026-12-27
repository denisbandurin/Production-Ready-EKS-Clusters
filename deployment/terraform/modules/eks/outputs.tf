output "cluster_name" {
  description = "EKS cluster name"
  value       = aws_eks_cluster.this.name
}

output "endpoint_public_access" {
  description = "Whether the API endpoint is reachable from outside the VPC"
  value       = aws_eks_cluster.this.vpc_config[0].endpoint_public_access
}
