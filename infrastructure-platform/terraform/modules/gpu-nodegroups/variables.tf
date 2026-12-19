variable "cluster_name" {
  description = "Name of the existing EKS cluster"
  type        = string
}

variable "node_role_arn" {
  description = "IAM role ARN used by EKS worker nodes"
  type        = string
}

variable "subnet_ids" {
  description = "Private subnet IDs for GPU worker nodes"
  type        = list(string)
}