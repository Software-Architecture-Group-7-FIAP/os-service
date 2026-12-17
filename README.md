# os-service

[![Quality gate](https://sonarcloud.io/api/project_badges/measure?project=Software-Architecture-Group-7-FIAP_os-service&metric=alert_status)](https://sonarcloud.io/summary/overall?id=Software-Architecture-Group-7-FIAP_os-service) [![Cobertura](https://sonarcloud.io/api/project_badges/measure?project=Software-Architecture-Group-7-FIAP_os-service&metric=coverage)](https://sonarcloud.io/summary/overall?id=Software-Architecture-Group-7-FIAP_os-service)

Microsserviço de **Ordem de Serviço** do sistema da oficina mecânica (Tech Challenge SOAT, Fase 4).

Responsabilidades: clientes, veículos, abertura e status da OS, histórico, login de funcionário e **orquestração da Saga** (abrir OS -> orçamento -> aprovação -> pagamento -> execução).

Visão geral do sistema: [arquitetura da Fase 4](https://github.com/Software-Architecture-Group-7-FIAP/.github/blob/main/docs/arquitetura.md).

## Arquitetura

Hexagonal: o domínio não conhece FastAPI, banco nem filas. Os casos de uso dependem de interfaces (`ports`), e os adaptadores as implementam.

```mermaid
flowchart LR
    gw([API Gateway]) --> api
    lam([lambda-auth]) --> api
    subgraph svc[os-service]
        api[api<br/>rotas REST] --> app[application<br/>casos de uso e saga]
        msg[messaging<br/>consumidor SQS] --> app
        app --> dom[domain<br/>OS, cliente, veículo, saga]
        app --> ports{{ports}}
        ports --> db[db] & disp[dispatcher<br/>outbox] & ec[execution_client]
    end
    db --> aurora[(Aurora PostgreSQL)]
    disp --> cmd[[filas do billing e do execution]]
    disp --> mail[[fila auto-shop-email]] --> notify([Lambda notify]) --> ses([Amazon SES])
    ec -- REST --> exec([execution-service])
    ev[[fila auto-shop-os]] --> msg
```

| Pasta (`src/os_service`) | Conteúdo |
|---|---|
| `domain` | Entidades imutáveis, regras e transições de status |
| `application` | Casos de uso, mensagens da saga e interfaces (`ports.py`) |
| `adapters` | Implementações: banco, filas, cliente do execution-service, JWT |
| `api` | Rotas, validação de entrada e tradução dos erros |
| `runtime.py`, `server.py`, `telemetry.py` | Montagem das dependências, partida do container e New Relic |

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
| `uv run poe openapi` | Atualiza `docs/openapi.json` |
| `uv run poe check` | lint + formatação + segurança + testes + manifests |
| `uv run poe cluster-local` | Cria o cluster k3d `auto-shop` (uma vez por máquina) |
| `uv run poe deploy-local` | Builda a imagem, importa no k3d e aplica `k8s/overlays/local` |
| `uv run poe undeploy-local` | Remove os recursos do serviço do cluster local |

## Testes e cobertura

`uv run poe test` roda tudo e falha abaixo de 80% de cobertura. A CI repete o teste em todo PR e envia o resultado ao Sonar: [relatório de cobertura](https://sonarcloud.io/component_measures?id=Software-Architecture-Group-7-FIAP_os-service&metric=coverage).

Organização: `tests/unit` (domínio), `tests/api` (rotas), `tests/saga` (orquestrador e mensageria) e `tests/bdd` (fluxo completo em português, `saga.feature`).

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
    Note over OS,E: Falha no reparo
    E-)OS: ExecutionFailed (peças já liberadas)
    OS-)B: CloseBudget (reembolsa)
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

O fluxo completo está em BDD (`tests/bdd/saga.feature`): OS paga e entregue, pagamento recusado e reparo impossível, os dois últimos com compensação. Rodar só ele: `uv run pytest tests/bdd --no-cov -v`.

### ADR: saga orquestrada

- **Contexto**: uma OS passa por 3 bancos independentes, com dinheiro e estoque envolvidos. Não há transação distribuída.
- **Decisão**: saga orquestrada, com o orquestrador dentro do os-service.
- **Por quê**: o os-service já é dono do status da OS; o estado e as compensações ficam num lugar só, fáceis de testar, consultar (`GET /service-orders/{id}/saga`) e demonstrar. Na coreografia, cada serviço precisaria conhecer os eventos dos outros, e a ordem "primeiro a oficina, depois o dinheiro" ficaria espalhada.
- **Custo aceito**: o os-service fora do ar para o avanço das sagas. As mensagens esperam na fila (14 dias) e tudo continua quando ele volta.

Garantias:

- **Nada se perde**: OS, saga e comandos são gravados na mesma transação (outbox) e enviados após o commit. Uma queda no meio é retomada na partida do pod.
- **Nada duplica**: eventos aplicados ficam em `processed_messages`; os comandos são idempotentes nos outros serviços.
- **Ordem por OS**: filas FIFO com grupo = id da OS e trava na linha da OS ao aplicar e ao enviar. Uma reserva atrasada nunca roda depois da liberação.
- **Compensação única**: `CancelExecution` e depois `CloseBudget`. Se a oficina já começou, o cancelamento é recusado e a saga segue. Se ela não consegue concluir, `ExecutionFailed` libera as peças e o `CloseBudget` reembolsa.
- **Falha persistente**: 5 tentativas e DLQ. A saga fica visível em `COMPENSATING` e o redrive conclui.
- **Sem timeout automático**: um timer consultaria o Aurora e impediria a pausa. Pagamento abandonado ou execução que não começa são encerrados pelo admin em `POST /service-orders/{id}/budget/cancel`.
- **Consumidor numa thread da API**, em vez de outro Deployment: economiza pods no nó único. O banco só é tocado quando chega mensagem.

## E-mail ao cliente

Cada mudança de status da OS gera um e-mail, gravado no outbox na mesma transação. O de "Aguardando aprovação" leva o total e o link para aprovar e pagar.

- O serviço só escreve na fila `auto-shop-email-<ambiente>.fifo`. Quem fala com o SES é a Lambda em `infra/notify`, então uma falha no SES não trava a saga. E-mails e comandos usam o mesmo outbox, em ordem: só uma falha do próprio SQS atrasa os dois.
- A conta está no sandbox do SES de propósito: só recebe quem tem o endereço verificado. Destinatário recusado vira aviso no log da Lambda, sem nova tentativa; outras falhas repetem 5 vezes e vão para a DLQ.
- Os logs nunca levam o endereço nem o texto.
- No cluster local a fila existe, mas ninguém a consome.

## Modelo de dados (PostgreSQL)

```mermaid
erDiagram
    customers ||--|{ customer_documents : "CPF ou CNPJ"
    customers ||--o{ vehicles : possui
    customers ||--o{ service_orders : abre
    vehicles ||--o{ service_orders : recebe
    service_orders ||--o{ service_order_status_history : registra
    service_orders ||--o{ sagas : "uma ativa por vez"
    customers {
        int id PK
        string name
        string email
        string status
    }
    customer_documents {
        int id PK
        int customer_id FK
        string document UK
    }
    vehicles {
        int id PK
        int customer_id FK
        string plate UK
    }
    service_orders {
        int id PK
        int customer_id FK
        int vehicle_id FK
        string status
        string priority
        datetime started_at
        datetime finished_at
        json service_ids
        json products
    }
    service_order_status_history {
        int id PK
        int service_order_id FK
        string from_status
        string to_status
        string actor
        datetime occurred_at
    }
    sagas {
        uuid id PK
        int service_order_id FK
        string status
        string stock
        bool paid
        json parts
    }
    outbox {
        int id PK
        int service_order_id
        string destination
        string body
    }
    processed_messages {
        string id PK
        datetime processed_at
    }
    users {
        int id PK
        string username UK
        string role
    }
```

O diagrama mostra as colunas principais. `outbox` guarda os comandos ainda não enviados; `processed_messages`, os eventos já aplicados.

Por que PostgreSQL: cliente, veículo, OS e histórico são relacionados e têm integridade garantida por chaves. A OS, a saga e o outbox mudam na mesma transação. Índices únicos parciais impedem duas sagas ativas na mesma OS e duas OS ativas (status diferente de `Entregue`) no mesmo veículo. O segundo vale para aberturas simultâneas, que passariam juntas pela checagem da aplicação, e responde 409. Por que Aurora Serverless v2: é gerenciado e pausa sem uso.

## Infra (Terraform)

`infra/terraform` provisiona o banco do serviço (state `os-service/fase4/infra.tfstate`), lendo o contrato `/auto-shop/platform/*` do `k8s-infra`:

- **Aurora PostgreSQL 16 Serverless v2**: 0 a 1 ACU, pausa após 5 min sem conexão (computação a custo zero quando pausado). Um cluster para `hml` e `prod`; cada ambiente tem banco e usuário próprios, criados pelo bootstrap da aplicação.
- Subnet group nas subnets privadas da plataforma; SG liberando 5432 só para os nós do k3s.
- Segredos em SSM SecureString (`/auto-shop/os-service/<ambiente>/{db-password,jwt-secret,internal-token,admin-password}` e `db/master-password`), lidos pelos pods via role da EC2. Trocar `admin-password` vale no próximo deploy: a migração regrava o hash do admin quando a senha não confere, e a antiga deixa de valer. Policy anexada à role do nó permite ler `/auto-shop/os-service/*`, `/auto-shop/platform/gateway-url` e o token interno do execution-service (cotação).

- **Mensageria** por ambiente: tópico `auto-shop-events-<ambiente>.fifo`, fila `auto-shop-os-<ambiente>.fifo` e DLQ (retenção de 14 dias, SSE-SQS). O ARN do tópico fica em `/auto-shop/os-service/<ambiente>/events-topic-arn`. Aplicar antes dos outros serviços.

Aplicação pela pipeline: o merge em `develop` que muda o Terraform roda o `plan`, espera aprovação no environment `infra` e aplica exatamente aquele plano.

## Endpoints

Swagger:

- [Sempre disponível](https://petstore.swagger.io/?url=https://raw.githubusercontent.com/Software-Architecture-Group-7-FIAP/os-service/main/docs/openapi.json), só para leitura. Usa o `docs/openapi.json`, e um teste garante que ele acompanha o código.
- [hml](https://api.oficina-workshop.com.br/hml/os-service/docs) e [prod](https://api.oficina-workshop.com.br/prod/os-service/docs), com a plataforma ligada.

| Método | Caminho | Descrição |
|---|---|---|
| GET | `/health/live` | Liveness |
| GET | `/health/ready` | Readiness |
| GET | `/docs` | Swagger UI |
| POST | `/auth/login` | Login do funcionário (JWT) |
| GET | `/customer/service-orders[/{id}]` | OS do próprio cliente (JWT emitido pela `lambda-auth`) |
| GET | `/auth/me` | Funcionário do token |
| POST, GET | `/customers`, `/vehicles` | Cadastrar e listar clientes e veículos |
| GET, PUT, DELETE | `/customers/{id}`, `/vehicles/{id}` | Detalhar, alterar e remover |
| POST | `/customers/by-document` | Buscar cliente por CPF ou CNPJ |
| POST | `/customers/{id}/documents` | Adicionar CPF ou CNPJ |
| PATCH | `/customers/{id}/status` | Ativar ou inativar |
| GET | `/customers/{id}/vehicles` | Veículos do cliente |
| POST, GET | `/service-orders` | Abrir (com serviços e peças opcionais, que viram a base do orçamento) e listar OS. Ordem: em execução, aguardando aprovação, diagnóstico, recebida; mais antigas primeiro. Finalizadas e entregues só com `include_closed=true` |
| GET | `/service-orders/{id}` | Detalhe e histórico |
| GET | `/service-orders/metrics/execution-time` | Quantidade de OS finalizadas e tempo médio de execução |
| PATCH | `/service-orders/{id}/assign-mechanic`, `/priority`, `/status-override` | Gestão da OS (override bloqueado com saga ativa) |
| POST | `/service-orders/{id}/budget` | Cota e inicia a saga |
| GET | `/service-orders/{id}/saga` | Estado da saga e link de aprovação |
| POST | `/service-orders/{id}/budget/cancel` | Cancela antes da execução (compensação) |
| POST | `/service-orders/{id}/deliver` | Entrega da OS finalizada |
| POST | `/internal/customers/lookup` | Consulta da lambda-auth (token interno). Recebe `document`; devolve o cliente com `id` e `status` (`Ativo` ou não). Sem cadastro: 404 com `code: not_found` |

## Decisões e riscos aceitos

- **IAM por nó, não por pod.** No k3s todos os pods usam a role da EC2, então um pod de hml consegue ler os segredos de prod e os dos outros serviços. Nomes e valores são separados por ambiente, mas o acesso não. Aceito porque é um nó único, de estudo, sem dados reais; o isolamento por serviço está no backlog.
- **`/internal` e `/docs` respondem no IP público.** O API Gateway não expõe `/internal`, mas a porta 80 da EC2 é aberta, porque o gateway chega por ela. O que protege `/internal` é o `X-Internal-Token` (aleatório, um por serviço e ambiente). Esse trecho é HTTP: o certificado fica na borda.
- **JWT do funcionário em HS256, com segredo compartilhado pelos 3 serviços.** O authorizer do API Gateway só aceita RSA, então cada serviço valida o token. O token do cliente é RS256, emitido pela `lambda-auth`.
- **Um papel só.** Todo funcionário logado faz tudo; `OPERATOR` existe no modelo, mas nenhuma rota diferencia papéis. O token vale 60 minutos e não é revogado antes disso.
- **O link de aprovação fica em texto na saga** (`sagas.approval_url`), porque o painel mostra e copia o link e o e-mail o envia. O billing-service guarda só o hash. O cliente não recebe o link pela consulta por CPF.
- **Prod sem proteção contra exclusão**: backup de 1 dia, sem snapshot final. O ambiente é de estudo, sem dados reais, e precisa poder ser destruído sem deixar custo.
- **Primeira criação:** o deploy depende do que o Terraform cria. Num PR que muda os dois, o `apply` espera aprovação e o deploy não espera por ele: aplique antes, ou rode o deploy de novo.

## Observabilidade

New Relic em hml e prod (`newrelic.ini`); no k3d o agente não sobe. `python -m os_service.server` lê a license key no SSM e inicia o uvicorn com o agente. Sem a chave, o serviço sobe normalmente.

- **Trace pela mensageria**: cada mensagem leva os cabeçalhos W3C no campo `trace`, gravados junto com o outbox. O consumidor abre uma transação no mesmo trace. Uma saga tem vários traces, um por ação humana; `saga_id` e `service_order_id` juntam todos. Todos os traces são guardados, sem amostragem.
- **Logs JSON** no stdout e no New Relic, com `trace.id` e, durante o consumo de mensagens, `saga_id` (no New Relic, `context.saga_id`).
- **Privacidade**: URL, texto das exceções e corpo das requisições não são enviados.
- **Eventos de negócio**: `SagaStep` (cada mudança da saga) e `ServiceOrderStatus` (cada mudança da OS, com o tempo no status anterior). Alimentam o dashboard "Auto Shop - Saga" (`k8s-infra`).

## CI/CD

Workflow reutilizável `python-service-ci.yml` (repo `.github`):

| Evento | Jobs |
|---|---|
| Pull request | lint, Bandit e pip-audit, testes (gate 80%), render dos manifests, `docker build`, Sonar |
| Push em `develop` | os mesmos + push da imagem `ghcr.io/software-architecture-group-7-fiap/os-service:sha-<commit>` + deploy no environment `hml` |
| Push em `main` | os mesmos + Sonar da `main` + deploy no environment `prod` |

O deploy assume a role AWS `auto-shop-github-deploy` via OIDC (sem secrets), lê o kubeconfig no SSM, aplica `k8s/overlays/<ambiente>` com a imagem do commit, espera o rollout e faz smoke test em `http://<ip-da-plataforma>/<ambiente>/os-service/health/ready`. A plataforma precisa estar ligada (workflow `platform` no `k8s-infra`).

## Fluxo de branches

- `develop`: homologação (deploy automático em `auto-shop-hml`)
- `main`: produção (deploy automático em `auto-shop-prod`)
- As duas são protegidas; toda mudança entra por Pull Request. A `main` só aceita PR vindo da `develop` (check `from develop`), com 1 aprovação. Environment `hml` só aceita `develop`; `prod` só aceita `main`.
