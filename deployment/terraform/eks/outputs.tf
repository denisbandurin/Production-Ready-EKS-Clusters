output "configure_kubectl" {
  description = "Command that writes the kubeconfig entry"
  value       = "aws eks update-kubeconfig --region ${var.region} --name ${module.eks.cluster_name}"
}
