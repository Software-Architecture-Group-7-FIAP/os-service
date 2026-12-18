# language: pt
Funcionalidade: Saga do orçamento, pagamento e execução da OS
  O os-service coordena o billing-service e o execution-service por mensagens.
  Se um passo falha, inclusive o reparo, os anteriores são desfeitos.

  Contexto:
    Dado uma OS em diagnóstico com mecânico atribuído
    E que o atendente pediu o orçamento
    E que o billing-service criou o orçamento
    E que o cliente aprovou o orçamento

  Cenário: OS paga, executada e entregue
    Quando o estoque é reservado
    E o pagamento é aprovado
    Então a OS entra na fila da oficina
    Quando a oficina inicia e finaliza o reparo
    Então a OS fica "Finalizada" e a saga "COMPLETED"
    Quando o atendente entrega o veículo
    Então a OS fica "Entregue" e a saga "COMPLETED"

  Cenário: Pagamento recusado desfaz a reserva e o orçamento
    Dado que o estoque foi reservado
    Quando o pagamento é recusado
    Então a oficina recebe a ordem de liberar o estoque
    Quando a oficina confirma a liberação
    Então o billing-service recebe a ordem de encerrar o orçamento
    Quando o billing-service confirma o encerramento
    Então a OS fica "Em diagnóstico" e a saga "COMPENSATED"
    E o atendente pode pedir um novo orçamento

  Cenário: Reparo impossível reembolsa o cliente
    Dado que o estoque foi reservado
    E que o pagamento foi aprovado
    Quando a oficina inicia o reparo e não consegue concluir
    Então o billing-service recebe a ordem de encerrar o orçamento
    Quando o billing-service confirma o encerramento
    Então a OS fica "Em diagnóstico" e a saga "COMPENSATED"
    E o atendente pode pedir um novo orçamento
