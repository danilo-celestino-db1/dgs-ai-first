# SKILL — TypeScript Conventions

> **Nível:** Foundation
> **Frase-ativação:** "Antes de gerar qualquer arquivo TypeScript neste projeto"
> **Criada por:** Tech Lead
> **Depende de:** nenhuma (é a skill base)
> **Consumida por:** todas as skills Domain e Artifact; GitHub Copilot; Claude Code

---

## Contexto

Este projeto usa TypeScript com `strict: true` em todos os módulos — backend (Azure Functions),
services, pipeline de ingestão e painel web (React). A configuração está em `tsconfig.json`
na raiz. Qualquer código gerado que não compile com `tsc --strict` **não passa no CI**.

Estas convenções existem porque sem elas os agentes de IA produzem consistentemente:
- `any` implícito em callbacks e generics
- Imports com caminhos relativos inconsistentes
- Tipos inline duplicados em vez de referências ao `shared/types.ts`
- `console.log` em vez do logger pino

Ler este documento antes de gerar qualquer arquivo `.ts` no projeto.

---

## Regras prescritivas

### 1. Strict mode é inegociável

O `tsconfig.json` tem `"strict": true`. Isso ativa implicitamente:
- `noImplicitAny` — nunca use `any` sem cast explícito e justificado
- `strictNullChecks` — trate `null` e `undefined` explicitamente
- `strictFunctionTypes` — tipos de função são checados contravariantly

**Nunca** desabilite flags strict por conveniência. Se o código não compila, corrija o tipo,
não o `tsconfig.json`.

### 2. Sem `any` — use `unknown` para entradas externas

Quando o tipo de uma entrada externa é desconhecido (body de request HTTP, JSON parseado,
resposta de API), o tipo correto é `unknown`, não `any`. A diferença: `any` desliga a checagem
de tipo; `unknown` obriga a fazer narrowing antes de usar o valor.

### 3. Imports com extensão `.js` em módulos ES

O projeto usa `"module": "ESNext"` e `"moduleResolution": "Bundler"`. Em arquivos `.ts` que
são transpilados para `.js`, os imports devem usar a extensão `.js` — o Node.js resolve o
arquivo `.ts` correspondente em tempo de desenvolvimento, e o `.js` compilado em produção.

### 4. Tipos de domínio vivem em `src/shared/types.ts`

Nunca declare inline um tipo que representa um conceito de domínio (`Chunk`, `QueryResponse`,
`QueryRequest`). Se o tipo não está em `src/shared/types.ts`, adicione-o lá primeiro e então
importe. Tipos utilitários locais (usados só dentro de um módulo) podem ser declarados no
próprio arquivo.

### 5. Exports nomeados — nunca `export default` em módulos de serviço

Use `export default` apenas em componentes React (convenção do ecossistema React).
Em todos os outros módulos (handlers, services, validators, builders), use exports nomeados.
Motivo: exports nomeados são refatoráveis com ferramentas de IDE e aparecem corretamente
nos erros de TypeScript.

### 6. Logger pino — nunca `console.log`

Importe o logger de `src/shared/logger.ts`. Use `logger.child({ ... })` para adicionar
contexto ao início de cada função relevante. Levels: `debug` para trace de execução,
`info` para eventos de negócio, `warn` para situações inesperadas recuperáveis, `error`
para falhas.

### 7. Nomenclatura

| Construto | Convenção | Exemplo |
|---|---|---|
| Tipos e interfaces | PascalCase | `QueryRequest`, `Chunk` |
| Funções e variáveis | camelCase | `validateQueryRequest`, `chunksFound` |
| Constantes de módulo | SCREAMING_SNAKE_CASE | `MAX_RETRIES`, `DEFAULT_TOP_K` |
| Arquivos | kebab-case | `response-builder.ts`, `prompt-builder.ts` |
| Pastas | kebab-case | `azure-functions/`, `retrieval-corpus/` |

---

## Exemplos

### Tipo de entrada externa

```typescript
// ✅ DO — unknown obriga narrowing antes de usar
export async function queryHandler(
  request: HttpRequest,
  context: InvocationContext,
): Promise<HttpResponseInit> {
  const body: unknown = await request.json()
  const validated = validateQueryRequest(body) // Zod faz o narrowing
  // ...
}

// ❌ DON'T — any desliga a checagem, erros só aparecem em runtime
export async function queryHandler(request: any, context: any) {
  const body = await request.json() // body é any — sem proteção
  const question = body.question    // pode ser undefined, null, ou não existir
}
```

### Imports com extensão `.js`

```typescript
// ✅ DO — extensão .js no import de módulo local
import { logger } from '../../shared/logger.js'
import { validateQueryRequest } from './validator.js'
import type { QueryRequest } from '../../shared/types.js'

// ❌ DON'T — sem extensão quebra em runtime com moduleResolution: Bundler
import { logger } from '../../shared/logger'
import { validateQueryRequest } from './validator'
```

### Tipos de domínio centralizados

```typescript
// ✅ DO — importar de shared/types.ts
import type { Chunk, QueryResponse } from '../../shared/types.js'

export async function searchChunks(embedding: number[]): Promise<Chunk[]> {
  // ...
}

// ❌ DON'T — declarar inline o mesmo tipo que já existe em shared/types.ts
type LocalChunk = {           // duplicação — vai divergir de Chunk ao longo do tempo
  id: string
  content: string
  source_document: string
  // faltou score, section, vigency_date...
}
export async function searchChunks(embedding: number[]): Promise<LocalChunk[]> {
  // ...
}
```

### Export nomeado vs default

```typescript
// ✅ DO — export nomeado em service
export async function generateEmbedding(text: string): Promise<number[]> {
  // ...
}

export async function generateCompletion(prompt: BuiltPrompt): Promise<QueryResponse> {
  // ...
}

// ❌ DON'T — export default em service obscurece o nome real na importação
export default {
  generateEmbedding,
  generateCompletion,
}
// O caller importa: import completionService from './completion.js'
// e usa: completionService.generateEmbedding(...)
// O IDE não consegue rastrear a referência corretamente
```

### Logger

```typescript
// ✅ DO — pino com child logger por invocação
import { logger } from '../../shared/logger.js'

export async function queryHandler(
  request: HttpRequest,
  context: InvocationContext,
): Promise<HttpResponseInit> {
  const log = logger.child({ invocationId: context.invocationId })
  log.info({ question_length: validated.question.length }, 'Query request received')
  // ...
}

// ❌ DON'T — console.log não tem estrutura, não aparece no pipeline de observabilidade
export async function queryHandler(request: HttpRequest, context: InvocationContext) {
  console.log('Query received:', request)   // não use
  console.log('Processing...')              // não use
}
```

### Constantes de módulo

```typescript
// ✅ DO — constante nomeada, valor auditável, fácil de localizar
const MAX_RETRIES = 3
const INITIAL_BACKOFF_MS = 500
const BACKOFF_FACTOR = 2

// ❌ DON'T — magic numbers espalhados no código
await sleep(500)           // por que 500?
if (attempt < 3) retry()   // por que 3?
```

---

## Anti-padrões comuns de LLM

Estes são os erros que o GitHub Copilot e outros agentes geram com frequência **sem** esta
skill. Identificar um desses no código gerado é sinal de que o agente não leu (ou não aplicou)
as convenções.

**Anti-padrão 1 — `any` como atalho para generics complexos**
```typescript
// O que o Copilot gera quando não sabe o tipo genérico:
async function withRetry(fn: () => Promise<any>): Promise<any> { ... }

// O correto — generic explícito:
async function withRetry<T>(fn: () => Promise<T>): Promise<T> { ... }
```

**Anti-padrão 2 — imports sem extensão**
```typescript
// Copilot frequentemente omite .js em projetos TypeScript:
import { validateQueryRequest } from './validator'    // quebra em runtime
import { Chunk } from '../shared/types'               // quebra em runtime
```

**Anti-padrão 3 — tipos duplicados inline**
```typescript
// Copilot declara o tipo na função em vez de importar de shared/types.ts:
async function buildPrompt(
  question: string,
  chunks: { id: string; content: string; score: number }[],  // Chunk já existe
): Promise<{ system: string; userMessage: string }> {        // BuiltPrompt já existe
```

**Anti-padrão 4 — `console.log` para debug**
```typescript
// Copilot insere console.log quando não tem referência ao logger:
console.log('Calling Azure OpenAI...')
console.log('Response:', response)
// Correto: logger.debug({ model, tokens }, 'Calling Azure OpenAI')
```

**Anti-padrão 5 — export default em services**
```typescript
// Copilot frequentemente gera:
export default class SearchService { ... }
// ou
export default { searchChunks, indexDocument }
// Correto: export function searchChunks(...) e export function indexDocument(...)
```

**Anti-padrão 6 — `!` (non-null assertion) como atalho**
```typescript
// Copilot usa ! para "resolver" nullable sem tratar o caso:
const endpoint = process.env.AZURE_OPENAI_ENDPOINT!   // silencia o erro, não trata
// Correto:
const endpoint = process.env.AZURE_OPENAI_ENDPOINT
if (!endpoint) throw new MissingConfigError('AZURE_OPENAI_ENDPOINT')
```

---

## Checklist de verificação antes do commit

- [ ] `tsc --noEmit` passa sem erros
- [ ] Nenhum `any` implícito (buscar por `: any` e `as any` no diff)
- [ ] Todos os imports de módulos locais têm extensão `.js`
- [ ] Nenhum tipo de domínio declarado inline — verificar se existe em `shared/types.ts`
- [ ] Nenhum `console.log` — apenas chamadas ao logger pino
- [ ] Exports nomeados em todos os módulos não-React
- [ ] Nenhum `!` (non-null assertion) sem comentário explicando por quê é seguro
