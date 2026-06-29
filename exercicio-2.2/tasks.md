# Tasks — Query Endpoint

> Derivado de: `specs/query-endpoint/plan.md`
> Gerado por: Dev (com apoio de Claude)
> Status: aguardando aprovação do Tech Lead antes do início da implementação (Gate 2)

---

## Convenção

- **ID:** `QE-NNN` (Query Endpoint)
- **Estimativa:** P = até 2h, M = 2–4h, G = 4–8h
- **Critério de aceite:** verificável por teste automatizado ou inspeção direta — sem "funcionar corretamente"
- **Dependência externa:** bloqueio fora do controle do Dev (infra, outro time)

---

## Tasks

---

### QE-001 — Setup do endpoint HTTP com validação de input

**Descrição**
Criar o Azure Function HTTP trigger (`POST /api/query`) com validação de input via Zod.
O handler deve rejeitar requests inválidos com HTTP 400 antes de qualquer chamada externa.
Inclui: estrutura de arquivos em `src/functions/query/`, schema Zod do request, builder de
resposta de erro padronizado e logger pino configurado.

**Critérios de aceite**
- `POST /api/query` com body `{ "question": "" }` retorna HTTP 400 com `{ "error": "validation_error", "details": [...] }`
- `POST /api/query` sem body retorna HTTP 400
- `POST /api/query` com body válido `{ "question": "texto" }` retorna HTTP 200 (stub — sem lógica de RAG ainda)
- Nenhum `console.log` no código — apenas chamadas ao logger pino
- TypeScript compila sem erros com `strict: true`
- Arquivo de testes unitários `tests/unit/query/handler.test.ts` cobre os três cenários acima

**Dependências**
- Nenhuma task anterior

**Estimativa:** P

---

### QE-002 — Integração com Azure OpenAI para geração de embedding

**Descrição**
Implementar `src/services/completion.ts` — função `generateEmbedding(text: string): Promise<number[]>`
que chama o endpoint `text-embedding-ada-002` (ou modelo configurado) via Azure OpenAI SDK.
Inclui retry com exponential backoff (máx. 3 tentativas, delay inicial 500ms, fator 2).

**Critérios de aceite**
- Função retorna array de floats com comprimento igual à dimensão do modelo (ex.: 1536 para ada-002)
- Em caso de falha transitória (HTTP 429, 503), faz retry até 3x antes de lançar `AzureOpenAIError`
- Em caso de falha permanente (HTTP 401, 400), lança imediatamente sem retry
- Todas as chamadas logam `{ attempt, model, tokens }` em nível `debug`
- Teste de integração com `msw` mock valida os cenários de retry e falha permanente

**Dependências**
- QE-001 (estrutura base do endpoint e configuração de ambiente)
- Dependência externa: variável `AZURE_OPENAI_ENDPOINT` configurada no `.env`

**Estimativa:** M

---

### QE-003 — Integração com Azure AI Search para busca de chunks

**Descrição**
Implementar `src/services/search.ts` — função `searchChunks(embedding: number[], topK: number): Promise<Chunk[]>`
que executa busca vetorial no índice do Azure AI Search e retorna os `topK` chunks mais relevantes
com seus metadados (`source_document`, `section`, `vigency_date`).

O tipo `Chunk` deve ser definido em `src/shared/types.ts`.

**Critérios de aceite**
- Função retorna array de `Chunk[]` ordenado por score decrescente
- Campo `source_document` está presente em todos os chunks retornados (validado via Zod)
- Se o índice retornar chunk com `vigency_date` mais antiga que outro chunk do mesmo documento,
  o chunk mais recente aparece primeiro (lógica de desambiguação — ADR-0003)
- Erro de índice indisponível lança `SearchServiceError` (não expõe detalhes internos ao caller)
- Teste de integração com `msw` cobre: busca com resultado, busca sem resultado (array vazio),
  erro de serviço

**Dependências**
- QE-001
- Dependência externa: índice do Azure AI Search populado (pipeline de ingestão — QE-EXT-001)

**Estimativa:** M

---

### QE-004 — Montagem do prompt respeitando context budget

**Descrição**
Implementar `src/services/prompt-builder.ts` — função `buildPrompt(question: string, chunks: Chunk[]): BuiltPrompt`
que monta o prompt final respeitando o context budget da ADR-0002:
- System prompt: lido de `/prompts/system-prompt.md` (máx. ~4K tokens ≈ 16.000 chars)
- Chunks: serialização dos top-5 em formato `[FONTE: doc | seção]\nconteúdo` (máx. ~8K tokens ≈ 32.000 chars)
- Pergunta: texto do atendente (sem truncamento)

Se os chunks ultrapassarem o budget, truncar a partir do menos relevante (último no array).

**Critérios de aceite**
- Com 5 chunks dentro do budget: todos incluídos no prompt
- Com chunks que ultrapassam 32.000 chars: prompt trunca os excedentes e loga aviso `"chunks_truncated"`
- System prompt ausente (`/prompts/system-prompt.md` não encontrado): lança `MissingSystemPromptError`
- Função é pura (sem I/O externo, exceto leitura do system prompt na inicialização) — testável sem mocks de rede
- Teste unitário cobre truncamento, inclusão completa e ausência do system prompt

**Dependências**
- QE-001 (tipos e estrutura)
- QE-003 (tipo `Chunk`)
- Dependência externa: `prompts/system-prompt.md` finalizado

**Estimativa:** M

---

### QE-005 — Chamada ao GPT-4o e montagem da resposta final

**Descrição**
Implementar chamada ao `gpt-4o` via Azure OpenAI em `src/services/completion.ts` (expandindo
o serviço criado em QE-002) — função `generateCompletion(prompt: BuiltPrompt): Promise<CompletionResult>`.

A resposta final deve ter o shape definido em `src/shared/types.ts`:
```typescript
type QueryResponse = {
  answer: string
  source_document: string       // identificador do chunk de maior relevância
  confidence: 'high' | 'low'    // 'low' se score do top chunk < threshold configurável
  chunks_used: number
}
```

Inclui retry com exponential backoff (mesma política de QE-002).

**Critérios de aceite**
- Response body sempre contém `source_document` — mesmo quando `confidence` é `'low'`
- Quando score do top chunk < `CONFIDENCE_THRESHOLD` (env var, default `0.75`): `confidence` = `'low'`
- Estrutura da resposta validada por schema Zod antes de retornar ao caller
- Nenhum detalhe de implementação Azure (endpoint, deployment name) vaza no response body
- Teste de integração com `msw` cobre: resposta normal, confiança baixa, timeout

**Dependências**
- QE-002 (retry, cliente Azure OpenAI)
- QE-004 (tipo `BuiltPrompt`)

**Estimativa:** M

---

### QE-006 — Integração end-to-end do handler com todos os serviços

**Descrição**
Integrar os serviços (QE-002 a QE-005) no handler principal `src/functions/query/handler.ts`.
O fluxo completo: validação de input → embedding → busca → prompt → completion → resposta.

Inclui tratamento de erros global: qualquer `AzureOpenAIError` ou `SearchServiceError` não
tratado resulta em HTTP 500 com body `{ "error": "internal_error" }` — sem stack trace.

**Critérios de aceite**
- Fluxo completo retorna HTTP 200 com `QueryResponse` válido para pergunta bem-formada
- Erro em qualquer serviço retorna HTTP 500 com `{ "error": "internal_error" }` (sem detalhes internos)
- Log de cada request inclui: `{ requestId, question_length, chunks_found, confidence, latency_ms }`
- Teste de integração executa o fluxo com todos os serviços mockados via `msw`

**Dependências**
- QE-001, QE-002, QE-003, QE-004, QE-005 (todas as anteriores)

**Estimativa:** M

---

### QE-007 — Health check endpoint

**Descrição**
Implementar `src/functions/health/handler.ts` — `GET /api/health` que verifica conectividade
com Azure OpenAI e Azure AI Search e retorna o status de cada dependência.

**Critérios de aceite**
- Quando todas as dependências estão disponíveis: HTTP 200 `{ "status": "ok", "dependencies": { "openai": "ok", "search": "ok" } }`
- Quando alguma dependência falha: HTTP 503 com o nome da dependência com falha
- Health check não consome tokens (não faz chamadas de embedding ou completion — apenas ping)
- Tempo de resposta do health check < 2s em condições normais

**Dependências**
- QE-001 (estrutura base)
- QE-002 (cliente Azure OpenAI configurado)
- QE-003 (cliente Azure AI Search configurado)

**Estimativa:** P

---

## Dependências externas (fora do controle do Dev)

| ID | Descrição | Bloqueio para |
|---|---|---|
| QE-EXT-001 | Índice Azure AI Search populado pelo pipeline de ingestão | QE-003, QE-006 |
| QE-EXT-002 | `prompts/system-prompt.md` finalizado pelo Product Specialist | QE-004, QE-006 |
| QE-EXT-003 | Variáveis de ambiente Azure configuradas (`.env`) | QE-002, QE-003, QE-005 |

---

## Ordem sugerida de implementação

```
QE-001  →  QE-002  →  QE-003  →  QE-004  →  QE-005  →  QE-006
                                                           ↑
QE-007 (pode ser implementada em paralelo após QE-001)   QE-007
```

QE-001 é a única task sem dependências — é a primeira a implementar e a que desbloqueia todas as outras.
