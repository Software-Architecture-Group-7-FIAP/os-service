# E-mails ao cliente: o os-service grava na fila e a Lambda envia pelo SES. Uma falha no SES nao
# trava a saga. A identidade do dominio no SES e do k8s-infra.
locals {
  email_name = "auto-shop-email"
  sender     = "oficina@${var.domain}"
}

resource "aws_sqs_queue" "email_dlq" {
  for_each = toset(var.environments)

  name                      = "${local.email_name}-${each.key}-dlq.fifo"
  fifo_queue                = true
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "email" {
  for_each = toset(var.environments)

  name                       = "${local.email_name}-${each.key}.fifo"
  fifo_queue                 = true
  visibility_timeout_seconds = 60 # 6x o timeout da Lambda
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.email_dlq[each.key].arn
    maxReceiveCount     = 5
  })
}

data "aws_iam_policy_document" "notify_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "notify" {
  for_each = toset(var.environments)

  name               = "${local.email_name}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.notify_assume.json
}

resource "aws_cloudwatch_log_group" "notify" {
  for_each = toset(var.environments)

  name              = "/aws/lambda/${local.email_name}-${each.key}"
  retention_in_days = 14
}

data "aws_iam_policy_document" "notify" {
  for_each = toset(var.environments)

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.notify[each.key].arn}:*"]
  }

  statement {
    sid       = "ReadQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.email[each.key].arn]
  }

  # No sandbox o SES tambem confere a permissao sobre a identidade do destinatario.
  statement {
    sid       = "SendAsWorkshop"
    actions   = ["ses:SendEmail"]
    resources = ["arn:aws:ses:${var.region}:${data.aws_caller_identity.current.account_id}:identity/*"]

    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [local.sender]
    }
  }
}

resource "aws_iam_role_policy" "notify" {
  for_each = toset(var.environments)

  name   = "send-email"
  role   = aws_iam_role.notify[each.key].id
  policy = data.aws_iam_policy_document.notify[each.key].json
}

data "archive_file" "notify" {
  type        = "zip"
  source_file = "${path.module}/../notify/notify.py"
  output_path = "${path.module}/notify.zip"
}

resource "aws_lambda_function" "notify" {
  for_each = toset(var.environments)

  function_name    = "${local.email_name}-${each.key}"
  description      = "Envia os e-mails da OS pelo SES (${each.key})"
  role             = aws_iam_role.notify[each.key].arn
  runtime          = "python3.12"
  handler          = "notify.handler"
  filename         = data.archive_file.notify.output_path
  source_code_hash = data.archive_file.notify.output_base64sha256
  memory_size      = 256
  timeout          = 10

  environment {
    variables = { SENDER = local.sender }
  }

  depends_on = [aws_cloudwatch_log_group.notify, aws_iam_role_policy.notify]
}

resource "aws_lambda_event_source_mapping" "notify" {
  for_each = toset(var.environments)

  event_source_arn = aws_sqs_queue.email[each.key].arn
  function_name    = aws_lambda_function.notify[each.key].arn
  batch_size       = 1

  # Menor valor aceito. O sandbox do SES envia 1 e-mail por segundo.
  scaling_config {
    maximum_concurrency = 2
  }
}
