resource "aws_eks_node_group" "gpu" {
  cluster_name    = var.cluster_name
  node_group_name = "${var.cluster_name}-gpu"
  node_role_arn   = var.node_role_arn
  subnet_ids      = var.subnet_ids

  ami_type       = "AL2023_x86_64_NVIDIA"
  capacity_type  = "ON_DEMAND"
  instance_types = ["g4dn.xlarge"]
  disk_size      = 100

  scaling_config {
    min_size     = 0
    desired_size = 0
    max_size     = 1
  }

  update_config {
    max_unavailable = 1
  }

  labels = {
    workload = "gpu"
    project  = "ai-infrastructure"
  }

  tags = {
    Name        = "${var.cluster_name}-gpu"
    Project     = "ai-infrastructure"
    Environment = "dev"
    ManagedBy   = "terraform"
  }
}