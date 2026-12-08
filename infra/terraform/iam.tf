# Os pods do k3s usam a role da EC2. O servico anexa so a permissao dos proprios segredos.
# (Isolamento de IAM por servico no k3s esta no backlog.)
data "aws_iam_policy_document" "read_own_parameters" {
  statement {
    actions   = ["ssm:GetParameter", "ssm:GetParameters"]
    resources = ["arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${local.prefix}/*"]
  }

  # Emissor do token do cliente (lambda-auth).
  statement {
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter/auto-shop/platform/gateway-url"]
  }
}

resource "aws_iam_role_policy" "read_own_parameters" {
  name   = "os-service-parameters"
  role   = data.aws_ssm_parameter.node_role_name.value
  policy = data.aws_iam_policy_document.read_own_parameters.json
}
