output "private_subnet_ids" {
  description = "Private subnet IDs, one per AZ"
  value       = [for s in aws_subnet.private : s.id]

  # Nodes need the NAT routes to join, so consumers must wait for them.
  depends_on = [aws_route_table_association.private, aws_route_table_association.public]
}

output "nat_gateway_count" {
  description = "Number of NAT gateways (the main network cost driver)"
  value       = length(aws_nat_gateway.this)
}
