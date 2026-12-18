data "aws_rds_engine_version" "postgres" {
  engine  = "aurora-postgresql"
  version = "16"
  latest  = true
}

resource "aws_db_subnet_group" "this" {
  name       = var.name
  subnet_ids = split(",", data.aws_ssm_parameter.private_subnet_ids.value)
}

resource "aws_security_group" "db" {
  name        = "${var.name}-db"
  description = "Aurora do os-service: PostgreSQL so a partir da EC2 do k3s."
  vpc_id      = data.aws_ssm_parameter.vpc_id.value
}

resource "aws_vpc_security_group_ingress_rule" "postgres_from_nodes" {
  security_group_id            = aws_security_group.db.id
  description                  = "PostgreSQL a partir dos nos do k3s"
  referenced_security_group_id = data.aws_ssm_parameter.node_security_group_id.value
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "random_password" "master" {
  length  = 32
  special = false
}

# Um cluster para hml e prod (decisao de custo); cada ambiente tem banco e usuario proprios,
# criados pelo bootstrap da aplicacao (initContainer) com o usuario master.
resource "aws_rds_cluster" "this" {
  cluster_identifier     = var.name
  engine                 = data.aws_rds_engine_version.postgres.engine
  engine_mode            = "provisioned"
  engine_version         = data.aws_rds_engine_version.postgres.version_actual
  master_username        = "os_admin"
  master_password        = random_password.master.result
  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [aws_security_group.db.id]

  storage_encrypted       = true
  backup_retention_period = 1
  skip_final_snapshot     = true
  deletion_protection     = false
  apply_immediately       = true

  serverlessv2_scaling_configuration {
    min_capacity             = 0
    max_capacity             = var.max_capacity
    seconds_until_auto_pause = var.seconds_until_auto_pause
  }

  lifecycle {
    # Versao menor nova nao deve disparar upgrade sem decisao explicita.
    ignore_changes = [engine_version]
  }
}

resource "aws_rds_cluster_instance" "this" {
  identifier          = "${var.name}-1"
  cluster_identifier  = aws_rds_cluster.this.id
  instance_class      = "db.serverless"
  engine              = aws_rds_cluster.this.engine
  engine_version      = aws_rds_cluster.this.engine_version
  publicly_accessible = false
}
