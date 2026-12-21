output "eks_cluster_name" {
  value = aws_eks_cluster.platform.name
}

output "ecr_repository_url" {
  value = aws_ecr_repository.platform.repository_url
}

output "pod_identity_role_arn" {
  value = aws_iam_role.pod_identity.arn
}
