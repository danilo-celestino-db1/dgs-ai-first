# Estratégia de Skills — NovaTech Assistant

> Documento de referência da hierarquia de skills do projeto.
> Skills são artefatos `.md` que encapsulam como gerar tipos específicos de outputs.
> A hierarquia Foundation → Domain → Artifact garante que todo agente leia
> os contextos corretos antes de gerar qualquer artefato.
>
> Local no repositório: `/skills/`
> Convenção de nomes: slug em kebab-case, ex: `typescript-conventions.md`

---

## 1. Hierarquia e relação entre níveis

```
Foundation  ──────────────────────────────────────────────────
  Convenções globais que todo agente lê antes de qualquer geração.
  Um agente NUNCA gera código sem ler ao menos uma skill Foundation.
      │
      ▼
Domain  ──────────────────────────────────────────────────────
  Padrões por camada técnica ou tipo de artefato.
  Depende das Foundation relevantes. Lida antes de gerar
  artefatos daquela camada específica.
      │
      ▼
Artifact  ────────────────────────────────────────────────────
  Receitas de geração de artefatos específicos e repetíveis.
  Depende das Foundation e Domain relevantes.
  É o ponto de entrada para o agente ao receber uma tarefa concreta.
```

**Regra de dependência:** uma skill Artifact declara explicitamente quais Foundation e Domain
devem ser lidas antes dela. O agente é responsável por carregar a cadeia completa.

---

## 2. Árvore de skills

### Foundation (3 skills)

| Arquivo | Frase-ativação |
|---|---|
| `typescript-conventions.md` | "Antes de gerar qualquer arquivo TypeScript neste projeto" |
| `error-handling.md` | "Antes de implementar tratamento de erros, exceções ou fallbacks" |
| `project-structure.md` | "Antes de criar um arquivo novo ou decidir onde colocar um módulo" |

### Domain (4 skills)

| Arquivo | Frase-ativação |
|---|---|
| `azure-functions-endpoint.md` | "Ao criar ou modificar um Azure Function HTTP trigger" |
| `azure-ai-search-integration.md` | "Ao implementar busca vetorial ou indexação no Azure AI Search" |
| `react-components.md` | "Ao criar ou modificar componentes React no painel web" |
| `testing-patterns.md` | "Ao escrever ou revisar testes unitários ou de integração" |

### Artifact (3 skills)

| Arquivo | Frase-ativação |
|---|---|
| `create-rag-endpoint.md` | "Ao criar um endpoint que executa o pipeline RAG completo" |
| `create-integration-test.md` | "Ao criar um teste de integração para um endpoint Azure Function" |
| `create-react-card.md` | "Ao criar um card de resposta ou formulário de feedback no painel web" |

---

## 3. Mapeamento completo por skill

---

### Foundation

#### `typescript-conventions.md`

| Campo | Valor |
|---|---|
| **Descrição** | Convenções TypeScript obrigatórias do projeto: strict mode, organização de imports, nomenclatura de tipos, proibição de `any`, padrão de exports. Base para toda geração de código. |
| **Quem cria** | Tech Lead |
| **Quem consome — papel** | Dev (Pleno e Sênior) |
| **Quem consome — agentes** | GitHub Copilot, Claude Code |
| **Dependências** | Nenhuma — é a skill mais fundamental |
| **Frequência de uso** | Alta — lida antes de qualquer geração de arquivo `.ts` |
| **Critério de maturidade** | Copilot gera código que compila com `tsc --strict` sem ajustes manuais em 3 tentativas consecutivas |

#### `error-handling.md`

| Campo | Valor |
|---|---|
| **Descrição** | Hierarquia de custom errors do projeto, padrão de retry com exponential backoff, regras de logging de erros (o que logar, em qual nível), o que nunca expor no response body. |
| **Quem cria** | Tech Lead |
| **Quem consome — papel** | Dev |
| **Quem consome — agentes** | GitHub Copilot, Claude Code |
| **Dependências** | `typescript-conventions.md` |
| **Frequência de uso** | Alta — qualquer módulo que faz I/O externo (Azure, filesystem) |
| **Critério de maturidade** | Código gerado nunca expõe stack trace ou mensagem interna em response body |

#### `project-structure.md`

| Campo | Valor |
|---|---|
| **Descrição** | Mapa de diretórios do repositório, regras de onde cada tipo de artefato vive (`src/functions/`, `src/services/`, `specs/`, `skills/`), convenção de nomenclatura de arquivos e pastas. |
| **Quem cria** | Tech Lead |
| **Quem consome — papel** | Dev, QA, Product Specialist |
| **Quem consome — agentes** | GitHub Copilot, Claude Code, Claude (chat) |
| **Dependências** | Nenhuma |
| **Frequência de uso** | Média — lida quando se cria um arquivo novo ou uma nova pasta |
| **Critério de maturidade** | Agente nunca cria arquivo fora da estrutura definida sem justificativa explícita |

---

### Domain

#### `azure-functions-endpoint.md`

| Campo | Valor |
|---|---|
| **Descrição** | Padrão de HTTP trigger com Azure Functions v4: estrutura do handler, separação em validator/response-builder/handler, uso do `InvocationContext`, como registrar a função com `app.http()`. |
| **Quem cria** | Tech Lead |
| **Quem consome — papel** | Dev |
| **Quem consome — agentes** | GitHub Copilot, Claude Code |
| **Dependências** | `typescript-conventions.md`, `error-handling.md`, `project-structure.md` |
| **Frequência de uso** | Alta — 4 endpoints no projeto (query, feedback, health, ingestão) |
| **Critério de maturidade** | Copilot gera handler que segue separação de responsabilidades sem consolidar tudo num único arquivo |

#### `azure-ai-search-integration.md`

| Campo | Valor |
|---|---|
| **Descrição** | Padrão de busca vetorial no Azure AI Search: inicialização do cliente, estrutura da query, tratamento do campo `vigency_date` para desambiguação de documentos contraditórios (ADR-0003), shape do tipo `Chunk`. |
| **Quem cria** | Tech Lead + Dev Sênior |
| **Quem consome — papel** | Dev |
| **Quem consome — agentes** | GitHub Copilot, Claude Code |
| **Dependências** | `typescript-conventions.md`, `error-handling.md` |
| **Frequência de uso** | Média — usada nos módulos de busca e pipeline de ingestão |
| **Critério de maturidade** | Código gerado inclui ordenação por `vigency_date` sem precisar ser solicitado |

#### `react-components.md`

| Campo | Valor |
|---|---|
| **Descrição** | Padrões de componentes React para o painel web: estrutura de arquivo, uso de hooks, nomenclatura de props, como lidar com estados de loading/error, convenção de export. |
| **Quem cria** | Dev Sênior |
| **Quem consome — papel** | Dev |
| **Quem consome — agentes** | GitHub Copilot, Claude Code |
| **Dependências** | `typescript-conventions.md`, `project-structure.md` |
| **Frequência de uso** | Média — painel web é um dos 4 componentes, mas tem vários cards e formulários |
| **Critério de maturidade** | Componente gerado não mistura lógica de negócio com renderização |

#### `testing-patterns.md`

| Campo | Valor |
|---|---|
| **Descrição** | Padrões de teste com Vitest: estrutura `describe/it`, uso obrigatório de arrange/act/assert, mocking com `msw` para HTTP externo, factories para dados de teste, fixtures em `tests/fixtures/`. Proíbe: `toBeDefined()` sozinho, acesso a serviços reais, dependência de ordem entre testes. |
| **Quem cria** | QA |
| **Quem consome — papel** | Dev, QA |
| **Quem consome — agentes** | GitHub Copilot, Claude Code |
| **Dependências** | `typescript-conventions.md`, `project-structure.md` |
| **Frequência de uso** | Alta — todo módulo tem testes correspondentes |
| **Critério de maturidade** | Testes gerados pelo Copilot nunca usam `toBeDefined()` nem `toBeTruthy()` como única assertion |

---

### Artifact

#### `create-rag-endpoint.md`

| Campo | Valor |
|---|---|
| **Descrição** | Receita completa para criar um endpoint RAG: checklist de arquivos a criar, ordem de implementação (validator → response-builder → services → handler), como conectar embedding + busca + prompt-builder + completion, campos obrigatórios no response. |
| **Quem cria** | Dev Sênior |
| **Quem consome — papel** | Dev |
| **Quem consome — agentes** | GitHub Copilot, Claude Code |
| **Dependências** | `typescript-conventions.md`, `error-handling.md`, `azure-functions-endpoint.md`, `azure-ai-search-integration.md` |
| **Frequência de uso** | Baixa — usada poucas vezes, mas cada uso é de alto impacto |
| **Critério de maturidade** | Endpoint gerado inclui `source_document` no response sem precisar ser lembrado |

#### `create-integration-test.md`

| Campo | Valor |
|---|---|
| **Descrição** | Receita para criar teste de integração de endpoint Azure Function: template com `msw` handlers, estrutura de fixtures, cenários obrigatórios (happy path, validation error, service error), como nomear o arquivo e onde colocar. |
| **Quem cria** | QA |
| **Quem consome — papel** | Dev, QA |
| **Quem consome — agentes** | GitHub Copilot, Claude Code |
| **Dependências** | `typescript-conventions.md`, `testing-patterns.md`, `azure-functions-endpoint.md` |
| **Frequência de uso** | Alta — todo endpoint tem pelo menos um teste de integração |
| **Critério de maturidade** | Teste gerado cobre os três cenários obrigatórios sem ser solicitado explicitamente |

#### `create-react-card.md`

| Campo | Valor |
|---|---|
| **Descrição** | Receita para criar um card de resposta ou formulário no painel web: estrutura de props, estados obrigatórios (loading, error, success), como chamar a API do query endpoint, onde colocar o componente no diretório. |
| **Quem cria** | Dev Sênior |
| **Quem consome — papel** | Dev |
| **Quem consome — agentes** | GitHub Copilot, Claude Code |
| **Dependências** | `typescript-conventions.md`, `react-components.md` |
| **Frequência de uso** | Baixa-Média — painel web tem 3–5 cards estimados |
| **Critério de maturidade** | Componente gerado trata os três estados (loading/error/success) sem omitir nenhum |

---

## 4. Visão por papel — quem cria o quê

| Papel | Skills que cria |
|---|---|
| Tech Lead | `typescript-conventions`, `error-handling`, `project-structure`, `azure-functions-endpoint` |
| Tech Lead + Dev Sênior | `azure-ai-search-integration` |
| Dev Sênior | `react-components`, `create-rag-endpoint`, `create-react-card` |
| QA | `testing-patterns`, `create-integration-test` |

> A atribuição reflete responsabilidade de criação e manutenção — qualquer membro do time
> pode abrir PR para corrigir uma skill, mas o papel responsável faz o code review.

---

## 5. Cadeia de dependências — o que ler antes de cada tarefa comum

| Tarefa | Skills a carregar (em ordem) |
|---|---|
| Criar endpoint RAG do zero | `typescript-conventions` → `error-handling` → `project-structure` → `azure-functions-endpoint` → `azure-ai-search-integration` → `create-rag-endpoint` |
| Criar teste de integração | `typescript-conventions` → `project-structure` → `testing-patterns` → `azure-functions-endpoint` → `create-integration-test` |
| Criar componente React | `typescript-conventions` → `project-structure` → `react-components` → `create-react-card` |
| Corrigir tratamento de erro num service | `typescript-conventions` → `error-handling` |
| Criar um módulo novo (onde colocar) | `project-structure` |

---

## 6. Ciclo de vida de uma skill

```
Rascunho (papel responsável)
    ↓
Revisão (Tech Lead aprova para Foundation/Domain; Dev Sênior para Artifact)
    ↓
Ativa — usada pelo time e pelos agentes
    ↓
Iteração — skill é atualizada quando:
  (a) agente gera output incorreto 3x seguidas apesar da skill
  (b) decisão técnica muda (ex: nova versão do Azure Functions SDK)
  (c) padrão é identificado como insuficiente em code review
    ↓
Depreciada — skill substituída por versão nova; arquivo mantido com header DEPRECATED
```

Toda atualização de skill deve ser registrada com: data, autor, motivo da mudança, e qual
comportamento incorreto do agente motivou a iteração.
