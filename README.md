# os-service

Microsserviço de **Ordem de Serviço** do sistema da oficina mecânica (Tech Challenge SOAT, Fase 4).

Responsabilidades: clientes, veículos, abertura e status da OS, histórico, login de funcionário e **orquestração da Saga** (abrir OS -> orçamento -> aprovação -> pagamento -> execução).

## Stack

| Item | Escolha |
|---|---|
| Linguagem | Python 3.12 |
| Framework | FastAPI + Uvicorn |
| Ambiente e dependências | [uv](https://docs.astral.sh/uv/) (`uv.lock`) |
| Tarefas | [poethepoet](https://poethepoet.natn.io/): os mesmos comandos rodam local e na CI |
| Qualidade | ruff, pytest + pytest-cov (gate de 80%) |
| Banco | Aurora PostgreSQL Serverless v2 |
| Mensageria | Amazon SQS e SNS FIFO ([moto](https://docs.getmoto.org/) no ambiente local) |

## Executar localmente

Pré-requisitos: `uv` e Docker.

```bash
uv sync                  # cria .venv com Python 3.12 e as dependências
uv run poe check         # lint + formatação + testes com cobertura
uv run uvicorn os_service.main:app --reload   # API em http://localhost:8000/docs
```

## Tarefas

| Comando | O que faz |
|---|---|
| `uv run poe lint` | `ruff check` |
| `uv run poe format-check` | Confere a formatação |
| `uv run poe format` | Formata o código |
| `uv run poe test` | pytest com cobertura (falha abaixo de 80%) |
| `uv run poe manifests` | Valida a renderização dos overlays Kustomize |
| `uv run poe security` | Bandit e pip-audit |
| `uv run poe check` | lint + formatação + segurança + testes + manifests |
| `uv run poe cluster-local` | Cria o cluster k3d `auto-shop` (uma vez por máquina) |
| `uv run poe deploy-local` | Builda a imagem, importa no k3d e aplica `k8s/overlays/local` |
| `uv run poe undeploy-local` | Remove os recursos do serviço do cluster local |

## Imagem Docker

```bash
docker build -t os-service:local .
docker run --rm -p 8000:8000 os-service:local
```

Imagem multi-stage, roda com usuário não-root (UID 10001) e tem healthcheck em `/health/live`.

## Kubernetes

```
k8s/
  base/                 Deployment, Service, HPA (comuns a todos os ambientes)
  overlays/local/       namespace auto-shop-local, imagem os-service:local (k3d), ingress /local/os-service,
                        Postgres efêmero e SQS/SNS emulados (usados pelos 3 serviços)
  overlays/hml/         namespace auto-shop-hml, ingress /hml/os-service (imagem injetada pelo CD)
  overlays/prod/        namespace auto-shop-prod, ingress /prod/os-service (imagem injetada pelo CD)
```

- **Deployment**: sem `replicas` (o HPA é a única fonte de escala), probes de liveness/readiness, `requests`/`limits`, usuário não-root, sistema de arquivos somente leitura (`/tmp` em `emptyDir`), sem token de ServiceAccount.
- **Service**: ClusterIP, porta 80 -> 8000. Outros serviços chamam `http://os-service`.
- **HPA**: 1 a 3 pods, alvo de 70% de CPU (o k3s já inclui o metrics-server).
- **Ingress** (Traefik): `/<ambiente>/os-service/*` vai para o Service. Um Middleware remove o prefixo, e o ConfigMap define `UVICORN_ROOT_PATH` para o Swagger funcionar atrás dele.
- **ConfigMap**: gerado por overlay (`configMapGenerator`); o hash no nome reinicia os pods quando a configuração muda.

Ambiente local com [k3d](https://k3d.io) (k3s dentro do Docker, a mesma distribuição usada na AWS):

```bash
uv run poe cluster-local    # uma vez por máquina
uv run poe deploy-local
kubectl --context k3d-auto-shop -n auto-shop-local get pods,svc,hpa,ingress
curl http://localhost:8080/local/os-service/health/ready
```

As tarefas fixam `--context k3d-auto-shop`, então nunca atingem outro cluster configurado no `kubectl`.

## Saga

```mermaid
sequenceDiagram
    actor Admin
    actor Cliente
    participant OS as os-service (orquestrador)
    participant B as billing-service
    participant E as execution-service
    Admin->>OS: POST /service-orders/{id}/budget
    OS->>E: POST /internal/quote (REST)
    OS-)B: CreateBudget
    B-)OS: BudgetCreated (link)
    Cliente->>B: aprova e paga
    B-)OS: BudgetApproved
    OS-)E: ReserveStock
    E-)OS: StockReserved
    B-)OS: BudgetPaid
    OS-)E: EnqueueExecution
    E-)OS: ExecutionStarted
    E-)OS: ExecutionFinished
    Note over OS,E: Falha antes da execução (pagamento recusado ou cancelamento)
    OS-)E: CancelExecution (fila + estoque)
    E-)OS: ExecutionCancelled
    OS-)B: CloseBudget (cancela ou reembolsa)
    B-)OS: BudgetClosed
```

Comandos vão direto para a fila de cada serviço; eventos voltam por um tópico SNS que alimenta a fila do os-service.

| Estado da saga | Significado |
|---|---|
| `STARTED` | Orçamento pedido ao billing |
| `AWAITING_APPROVAL` | Link de aprovação disponível |
| `PREPARING` | Aprovado; pagamento e estoque em paralelo. Sem estoque, a OS fica em "Aguardando compra" até a reposição |
| `QUEUED` | Pago e reservado; na fila da oficina |
| `EXECUTING` / `COMPLETED` | Reparo iniciado / finalizado |
| `COMPENSATING` / `COMPENSATED` | Desfazendo / desfeito; a OS volta a "Em diagnóstico" e aceita novo orçamento |

O fluxo completo está em BDD (`tests/bdd/saga.feature`): OS paga e entregue, e pagamento recusado com compensação. Rodar só ele: `uv run pytest tests/bdd --no-cov -v`.

### ADR: saga orquestrada

- **Contexto**: uma OS passa por 3 bancos independentes, com dinheiro e estoque envolvidos. Não há transação distribuída.
- **Decisão**: saga orquestrada, com o orquestrador dentro do os-service.
- **Por quê**: o os-service já é dono do status da OS; o estado e as compensações ficam num lugar só, fáceis de testar, consultar (`GET /service-orders/{id}/saga`) e demonstrar. Na coreografia, cada serviço precisaria conhecer os eventos dos outros, e a ordem "primeiro a oficina, depois o dinheiro" ficaria espalhada.
- **Custo aceito**: o os-service fora do ar para o avanço das sagas. As mensagens esperam na fila (14 dias) e tudo continua quando ele volta.

Garantias:

- **Nada se perde**: OS, saga e comandos são gravados na mesma transação (outbox) e enviados após o commit. Uma queda no meio é retomada na partida do pod.
- **Nada duplica**: eventos aplicados ficam em `processed_messages`; os comandos são idempotentes nos outros serviços.
- **Ordem por OS**: filas FIFO com grupo = id da OS e trava na linha da OS ao aplicar e ao enviar. Uma reserva atrasada nunca roda depois da liberação.
- **Compensação única**: `CancelExecution` e depois `CloseBudget`. Se a oficina já começou, o cancelamento é recusado e a saga segue, sem reembolso.
- **Falha persistente**: 5 tentativas e DLQ. A saga fica visível em `COMPENSATING` e o redrive conclui.
- **Sem timeout automático**: um timer consultaria o Aurora e impediria a pausa. Pagamento abandonado ou execução que não começa são encerrados pelo admin em `POST /service-orders/{id}/budget/cancel`.
- **Consumidor numa thread da API**, em vez de outro Deployment: economiza pods no nó único. O banco só é tocado quando chega mensagem.

## Infra (Terraform)

`infra/terraform` provisiona o banco do serviço (state `os-service/fase4/infra.tfstate`), lendo o contrato `/auto-shop/platform/*` do `k8s-infra`:

- **Aurora PostgreSQL 16 Serverless v2**: 0 a 1 ACU, pausa após 5 min sem conexão (computação a custo zero quando pausado). Um cluster para `hml` e `prod`; cada ambiente tem banco e usuário próprios, criados pelo bootstrap da aplicação.
- Subnet group nas subnets privadas da plataforma; SG liberando 5432 só para os nós do k3s.
- Segredos em SSM SecureString (`/auto-shop/os-service/<ambiente>/{db-password,jwt-secret,internal-token,admin-password}` e `db/master-password`), lidos pelos pods via role da EC2. Policy anexada à role do nó permite ler só `/auto-shop/os-service/*`.

- **Mensageria** por ambiente: tópico `auto-shop-events-<ambiente>.fifo`, fila `auto-shop-os-<ambiente>.fifo` e DLQ (retenção de 14 dias, SSE-SQS). O ARN do tópico fica em `/auto-shop/os-service/<ambiente>/events-topic-arn`. Aplicar antes dos outros serviços.

Aplicação manual (CloudShell): `terraform -chdir=infra/terraform init && terraform -chdir=infra/terraform apply`.

## Endpoints

| Método | Caminho | Descrição |
|---|---|---|
| GET | `/health/live` | Liveness |
| GET | `/health/ready` | Readiness |
| GET | `/docs` | Swagger UI |
| POST | `/auth/login` | Login do funcionário (JWT) |
| GET | `/customer/service-orders[/{id}]` | OS do próprio cliente (JWT emitido pela `lambda-auth`) |
| POST, GET | `/customers`, `/vehicles` | Cadastro de clientes e veículos |
| POST, GET | `/service-orders` | Abrir e listar OS |
| GET | `/service-orders/metrics/execution-time` | Quantidade de OS finalizadas e tempo médio de execução |
| PATCH | `/service-orders/{id}/assign-mechanic`, `/priority`, `/status-override` | Gestão da OS (override bloqueado com saga ativa) |
| POST | `/service-orders/{id}/budget` | Cota e inicia a saga |
| GET | `/service-orders/{id}/saga` | Estado da saga e link de aprovação |
| POST | `/service-orders/{id}/budget/cancel` | Cancela antes da execução (compensação) |
| POST | `/service-orders/{id}/deliver` | Entrega da OS finalizada |
| POST | `/internal/customers/lookup` | Consulta da lambda-auth (token interno) |

## Observabilidade

New Relic em hml e prod (`newrelic.ini`); no k3d o agente não sobe. `python -m os_service.server` lê a license key no SSM e inicia o uvicorn com o agente. Sem a chave, o serviço sobe normalmente.

- **Trace pela mensageria**: cada mensagem leva os cabeçalhos W3C no campo `trace`, gravados junto com o outbox. O consumidor abre uma transação no mesmo trace. Uma saga tem vários traces, um por ação humana; `saga_id` e `service_order_id` juntam todos.
- **Logs JSON** no stdout e no New Relic, com `trace.id` e, durante o consumo de mensagens, `saga_id`.
- **Privacidade**: URL, texto das exceções e corpo das requisições não são enviados.
- **Eventos de negócio**: `SagaStep` (cada mudança da saga) e `ServiceOrderStatus` (cada mudança da OS, com o tempo no status anterior). Alimentam o dashboard "Auto Shop - Saga" (`k8s-infra`).

## CI/CD

Workflow reutilizável `python-service-ci.yml` (repo `.github`):

| Evento | Jobs |
|---|---|
| Pull request | lint, testes (gate 80%), render dos manifests, `docker build`, Sonar |
| Push em `develop` | os mesmos + push da imagem `ghcr.io/software-architecture-group-7-fiap/os-service:sha-<commit>` + deploy no environment `hml` |
| Push em `main` | os mesmos + Sonar da `main` + deploy no environment `prod` |

O deploy assume a role AWS `auto-shop-github-deploy` via OIDC (sem secrets), lê o kubeconfig no SSM, aplica `k8s/overlays/<ambiente>` com a imagem do commit, espera o rollout e faz smoke test em `http://<ip-da-plataforma>/<ambiente>/os-service/health/ready`. A plataforma precisa estar ligada (workflow `platform` no `k8s-infra`).

## Fluxo de branches

- `develop`: homologação (deploy automático em `auto-shop-hml`)
- `main`: produção (deploy automático em `auto-shop-prod`)
- As duas são protegidas; toda mudança entra por Pull Request. Environment `hml` só aceita `develop`; `prod` só aceita `main`.
