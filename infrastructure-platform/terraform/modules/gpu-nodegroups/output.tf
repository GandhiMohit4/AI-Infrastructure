output "gpu_node_group_name" {
  description = "GPU managed node group name"
  value       = aws_eks_node_group.gpu.node_group_name
}

output "gpu_node_group_arn" {
  description = "GPU managed node group ARN"
  value       = aws_eks_node_group.gpu.arn
}

output "gpu_node_group_status" {
  description = "GPU managed node group status"
  value       = aws_eks_node_group.gpu.status
}