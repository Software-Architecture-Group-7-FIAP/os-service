variable "region" {
  description = "Regiao AWS."
  type        = string
  default     = "us-east-1"
}

variable "name" {
  description = "Prefixo dos recursos do servico."
  type        = string
  default     = "auto-shop-os"
}

variable "environments" {
  description = "Ambientes que compartilham o cluster (um banco e um usuario por ambiente)."
  type        = list(string)
  default     = ["hml", "prod"]
}

variable "max_capacity" {
  description = "Teto de ACUs do Aurora Serverless v2 (limita o custo por hora)."
  type        = number
  default     = 1
}

variable "seconds_until_auto_pause" {
  description = "Segundos sem conexao ate o Aurora pausar (custo zero de computacao pausado)."
  type        = number
  default     = 300
}

variable "domain" {
  description = "Dominio do remetente dos e-mails."
  type        = string
  default     = "oficina-workshop.com.br"
}
