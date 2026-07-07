# Revisão manual — feedback-handler.ts (antes do Claude)

> Exercício 3.2, passo 1: revisão feita pelo Desenvolvedor antes de consultar o Claude.
> Classificação por categoria: **AGENTS** (violação do AGENTS.md) · **SEG** (problema de segurança) · **BUG** (bug potencial).

---

## Código sob revisão

```typescript
// feedback-handler.ts — gerado pelo Copilot
import { app, HttpRequest, HttpResponseInit } from '@azure/functions';

export async function feedbackHandler(
  request: HttpRequest
): Promise<HttpResponseInit> {
  const body = await request.json() as any;

  const feedback = {
    queryId: body.queryId,
    rating: body.rating,
    comment: body.comment,
    attendantEmail: body.attendantEmail,
    timestamp: new Date().toISOString()
  };

  console.log('Feedback recebido:', JSON.stringify(feedback));

  const { CosmosClient } = require('@azure/cosmos');
  const client = new CosmosClient(process.env.COSMOS_CONNECTION_STRING);
  const database = client.database('novatech');
  const container = database.container('feedbacks');

  await container.items.create(feedback);

  return { status: 200, body: 'OK' };
}

app.http('feedback', {
  methods: ['POST'],
  handler: feedbackHandler
});
```

---

## Problemas identificados

---

### P1 — `as any` sem validação Zod

**Linha:** `const body = await request.json() as any`
**Categoria:** AGENTS · BUG

O AGENTS.md exige Zod para validação de input. O `as any` é o padrão que o Copilot gera quando não recebe context das convenções do projeto — ele silencia o TypeScript e deixa qualquer estrutura de body passar sem verificação.

Consequências concretas:
- Se o cliente enviar `{ queryId: null, rating: "ótimo" }`, o objeto `feedback` é montado com tipos errados e vai ao Cosmos sem nenhuma verificação.
- Se o body vier totalmente vazio ou malformado, `body.queryId` é `undefined` e a gravação no Cosmos recebe um documento incompleto — sem erro, sem log de aviso.
- O TypeScript strict mode está efetivamente desligado para esse bloco inteiro.

---

### P2 — `console.log` logando dado pessoal

**Linha:** `console.log('Feedback recebido:', JSON.stringify(feedback))`
**Categoria:** AGENTS · SEG

Dois problemas numa linha só:

**a) `console.log` em vez de pino:** violação direta do AGENTS.md. Em produção no Azure Functions, `console.log` não produz logs estruturados e não é indexado corretamente no Application Insights — o time de operações perde rastreabilidade.

**b) `attendantEmail` no payload logado:** o objeto `feedback` inclui `attendantEmail`, e `JSON.stringify(feedback)` serializa tudo. Em produção, isso escreve o e-mail do atendente em texto claro em qualquer sistema de log que consuma o stdout da função. O AGENTS.md é explícito: nunca logar dados pessoais (e-mail, nome). Além de violar a política interna, é uma exposição de dado pessoal que pode ter implicações de LGPD.

---

### P3 — `require()` dinâmico dentro do handler

**Linha:** `const { CosmosClient } = require('@azure/cosmos')`
**Categoria:** AGENTS · BUG

O AGENTS.md exige imports estáticos no topo do arquivo. O `require()` dinâmico dentro do corpo do handler tem dois problemas:

**a) Viola o AGENTS.md** explicitamente — a regra existe justamente porque o Copilot gera esse padrão com frequência ao trabalhar com CommonJS mentalmente em vez de ESM.

**b) Performance:** o `require()` dentro do handler é executado a cada invocação da função. No Azure Functions com cold start, isso força uma resolução de módulo extra a cada chamada. Com import estático no topo, o módulo é carregado uma vez quando o worker inicia.

**c) TypeScript strict perde o tipo:** `require()` retorna `any` em TypeScript sem `@types` configurado corretamente, o que anula a verificação de tipo do `CosmosClient`.

---

### P4 — `CosmosClient` instanciado dentro do handler (sem reutilização de conexão)

**Linha:** `const client = new CosmosClient(process.env.COSMOS_CONNECTION_STRING)`
**Categoria:** BUG

O Azure Functions reutiliza o mesmo worker process entre invocações (execuções "warm"). Instanciar `CosmosClient` dentro do handler cria uma nova conexão HTTP a cada request — o Cosmos SDK tem pool de conexões que só funciona quando o client é instanciado uma vez e reutilizado.

O padrão correto é instanciar fora do handler (module-level), onde a instância é criada uma vez e reutilizada em todas as invocações do mesmo worker.

---

### P5 — `COSMOS_CONNECTION_STRING` sem verificação de presença

**Linha:** `new CosmosClient(process.env.COSMOS_CONNECTION_STRING)`
**Categoria:** BUG

`process.env.COSMOS_CONNECTION_STRING` pode ser `undefined` em ambiente local sem `.env` configurado. `CosmosClient` aceita `undefined` sem lançar erro imediato — o erro só aparece na primeira chamada ao Cosmos, com uma mensagem genérica de conexão recusada que não aponta para a causa raiz.

O padrão correto (estabelecido em QE-002 do exercício 2.2) é verificar a variável no startup e lançar um erro descritivo de configuração se ausente.

---

### P6 — Response body como string `'OK'`

**Linha:** `return { status: 200, body: 'OK' }`
**Categoria:** BUG

O padrão do projeto (estabelecido no `response-builder.ts` do exercício 2.2) é retornar JSON estruturado com `Content-Type: application/json`. Retornar a string `'OK'` quebra a consistência da API e pode causar erro de parse no cliente que espera JSON.

---

### P7 — `InvocationContext` ausente na assinatura do handler

**Linha:** `feedbackHandler(request: HttpRequest)`
**Categoria:** AGENTS · BUG

O Azure Functions v4 passa `InvocationContext` como segundo parâmetro. Sem ele, o handler não tem acesso ao `invocationId` para o logger child — perda de rastreabilidade por request. O padrão do projeto (estabelecido no `handler.ts` do exercício 2.2) é sempre incluir `context: InvocationContext`.

---

### P8 — `authLevel` ausente no registro da função

**Linha:** `app.http('feedback', { methods: ['POST'], handler: feedbackHandler })`
**Categoria:** SEG

O registro não define `authLevel`. O default do Azure Functions é `'function'` (requer function key), mas o código do exercício 2.2 usou `'anonymous'` explicitamente para consistência. A ausência de declaração explícita torna o comportamento dependente da configuração do host — deve ser declarado explicitamente.

---

## Resumo da revisão manual

| # | Problema | Categoria | Severidade |
|---|---|---|---|
| P1 | `as any` sem Zod | AGENTS · BUG | Alta |
| P2a | `console.log` em vez de pino | AGENTS | Média |
| P2b | `attendantEmail` logado | SEG | Alta |
| P3 | `require()` dinâmico | AGENTS · BUG | Média |
| P4 | `CosmosClient` reinstanciado por request | BUG | Média |
| P5 | `COSMOS_CONNECTION_STRING` sem verificação | BUG | Média |
| P6 | Response body como string `'OK'` | BUG | Baixa |
| P7 | `InvocationContext` ausente | AGENTS · BUG | Média |
| P8 | `authLevel` não declarado | SEG | Baixa |

**Problemas obrigatórios para o merge ser bloqueado:** P1, P2b, P3.
Os demais seriam comentários de melhoria no PR.
