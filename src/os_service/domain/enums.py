from enum import StrEnum


class CustomerStatus(StrEnum):
    ACTIVE = "Ativo"
    INACTIVE = "Inativo"


class ServiceOrderStatus(StrEnum):
    RECEBIDA = "Recebida"
    EM_DIAGNOSTICO = "Em diagnóstico"
    AGUARDANDO_APROVACAO = "Aguardando aprovação"
    AGUARDANDO_INICIO = "Aguardando início"
    AGUARDANDO_COMPRA = "Aguardando compra"
    EM_EXECUCAO = "Em execução"
    FINALIZADA = "Finalizada"
    ENTREGUE = "Entregue"


class Priority(StrEnum):
    LOW = "Baixa"
    NORMAL = "Normal"
    HIGH = "Alta"
    URGENT = "Urgente"


class UserRole(StrEnum):
    ADMIN = "ADMIN"
    OPERATOR = "OPERATOR"
