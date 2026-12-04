output "cluster_endpoint" {
  description = "Endpoint de escrita do Aurora (tambem em /auto-shop/os-service/db/host)."
  value       = aws_rds_cluster.this.endpoint
}

output "engine_version" {
  description = "Versao do Aurora PostgreSQL criada."
  value       = aws_rds_cluster.this.engine_version
}
