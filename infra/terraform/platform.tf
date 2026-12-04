# Contrato publicado pelo k8s-infra (sem ler o state de outro repo).
data "aws_ssm_parameter" "vpc_id" {
  name = "/auto-shop/platform/vpc-id"
}

data "aws_ssm_parameter" "private_subnet_ids" {
  name = "/auto-shop/platform/private-subnet-ids"
}

data "aws_ssm_parameter" "node_security_group_id" {
  name = "/auto-shop/platform/node-security-group-id"
}

data "aws_ssm_parameter" "node_role_name" {
  name = "/auto-shop/platform/node-role-name"
}

data "aws_caller_identity" "current" {}
