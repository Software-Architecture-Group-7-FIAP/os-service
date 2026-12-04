# Segredos no SSM (SecureString, gratis). Os pods leem pela role da EC2 (IMDS).
locals {
  prefix = "/auto-shop/os-service"
}

resource "random_password" "env" {
  for_each = toset(flatten([
    for env in var.environments : [
      "${env}/db-password",
      "${env}/jwt-secret",
      "${env}/internal-token",
      "${env}/admin-password",
    ]
  ]))

  length  = 40
  special = false
}

resource "aws_ssm_parameter" "env_secret" {
  for_each = random_password.env

  name  = "${local.prefix}/${each.key}"
  type  = "SecureString"
  value = each.value.result
}

resource "aws_ssm_parameter" "master_password" {
  name  = "${local.prefix}/db/master-password"
  type  = "SecureString"
  value = random_password.master.result
}

resource "aws_ssm_parameter" "db_plain" {
  for_each = {
    "db/host"            = aws_rds_cluster.this.endpoint
    "db/port"            = tostring(aws_rds_cluster.this.port)
    "db/master-username" = aws_rds_cluster.this.master_username
  }

  name  = "${local.prefix}/${each.key}"
  type  = "String"
  value = each.value
}
