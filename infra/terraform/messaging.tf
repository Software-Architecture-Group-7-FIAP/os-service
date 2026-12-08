# Saga: topico dos eventos (billing e execution publicam) e a fila deste servico.
# FIFO: ordem por OS. As filas de comandos sao dos servicos que as consomem.
resource "aws_sns_topic" "events" {
  for_each = toset(var.environments)

  name       = "auto-shop-events-${each.key}.fifo"
  fifo_topic = true
}

resource "aws_sqs_queue" "dlq" {
  for_each = toset(var.environments)

  name                      = "${var.name}-${each.key}-dlq.fifo"
  fifo_queue                = true
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "events" {
  for_each = toset(var.environments)

  name       = "${var.name}-${each.key}.fifo"
  fifo_queue = true
  # 14 dias: a plataforma passa a maior parte do tempo desligada.
  message_retention_seconds  = 1209600
  visibility_timeout_seconds = 60
  receive_wait_time_seconds  = 20
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq[each.key].arn
    maxReceiveCount     = 5
  })
}

data "aws_iam_policy_document" "events_queue" {
  for_each = toset(var.environments)

  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.events[each.key].arn]

    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_sns_topic.events[each.key].arn]
    }
  }
}

resource "aws_sqs_queue_policy" "events" {
  for_each = toset(var.environments)

  queue_url = aws_sqs_queue.events[each.key].id
  policy    = data.aws_iam_policy_document.events_queue[each.key].json
}

resource "aws_sns_topic_subscription" "events" {
  for_each = toset(var.environments)

  topic_arn            = aws_sns_topic.events[each.key].arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.events[each.key].arn
  raw_message_delivery = true
}

resource "aws_ssm_parameter" "events_topic_arn" {
  for_each = toset(var.environments)

  name  = "${local.prefix}/${each.key}/events-topic-arn"
  type  = "String"
  value = aws_sns_topic.events[each.key].arn
}

# Politica separada: a dos segredos (iam.tf) continua como esta.
data "aws_iam_policy_document" "messaging" {
  statement {
    sid       = "OwnQueue"
    actions   = ["sqs:GetQueueUrl", "sqs:ReceiveMessage", "sqs:DeleteMessage"]
    resources = [for queue in aws_sqs_queue.events : queue.arn]
  }

  # Por convencao de nome: as filas sao criadas pelo Terraform dos outros servicos.
  statement {
    sid     = "SendCommands"
    actions = ["sqs:GetQueueUrl", "sqs:SendMessage"]
    resources = [
      for pair in setproduct(["billing", "execution", "email"], var.environments) :
      "arn:aws:sqs:${var.region}:${data.aws_caller_identity.current.account_id}:auto-shop-${pair[0]}-${pair[1]}.fifo"
    ]
  }

  # Cotacao sincrona (POST /internal/quote).
  statement {
    sid     = "ExecutionToken"
    actions = ["ssm:GetParameter"]
    resources = [
      for env in var.environments :
      "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter/auto-shop/execution-service/${env}/internal-token"
    ]
  }
}

resource "aws_iam_role_policy" "messaging" {
  name   = "os-service-messaging"
  role   = data.aws_ssm_parameter.node_role_name.value
  policy = data.aws_iam_policy_document.messaging.json
}
