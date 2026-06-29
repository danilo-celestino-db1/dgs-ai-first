# Revisão crítica — Código gerado (QE-001)

> Exercício 2.2, item 3: identificar ao menos 2 pontos que precisariam de ajuste
> antes de um code review real. A revisão não inventa problemas — aponta limitações
> genuínas que aparecem em código gerado por assistentes de IA para endpoints de produção.

---

## Ponto 1 — `HttpResponseInit` vs `HttpResponse`: tipagem inconsistente

**Onde:** `handler.ts` declara o retorno como `Promise<HttpResponseInit>` mas chama
`new HttpResponse(...)` em `response-builder.ts`.

**O problema:** `HttpResponse` implementa `HttpResponseInit`, então o código compila.
Mas em Azure Functions v4, o tipo de retorno correto do handler é `Promise<HttpResponseInit>`
— um objeto simples, não uma instância de classe. Misturar os dois não quebra em desenvolvimento,
mas pode causar comportamento inesperado dependendo da versão do runtime ao serializar a resposta.

**Ajuste:** padronizar o `response-builder.ts` para retornar objetos literais `HttpResponseInit`:

```typescript
// antes (response-builder.ts)
export function buildValidationErrorResponse(error: ZodError): HttpResponse {
  return new HttpResponse({ status: 400, ... })
}

// depois
export function buildValidationErrorResponse(error: ZodError): HttpResponseInit {
  return {
    status: 400,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ error: 'validation_error', details: [...] }),
  }
}
```

---

## Ponto 2 — `request.json()` pode lançar exceção com payload não-JSON que o handler não captura completamente

**Onde:** `handler.ts`, bloco `try/catch` do parsing do body.

**O problema:** o handler captura `SyntaxError` do `request.json()` e constrói um `ZodError`
manualmente com `new ZodError([{ code: 'custom', ... }])`. Isso funciona, mas tem dois
problemas de produção:

1. `ZodError` espera um array de `ZodIssue` com campos obrigatórios específicos — construir
   manualmente é frágil e vai quebrar silenciosamente se a API do Zod mudar.
2. Qualquer outra exceção lançada por `request.json()` que não seja `SyntaxError` (ex.: erro
   de stream, timeout do body parser) cai no `throw error` do catch externo e resulta em
   HTTP 500, quando deveria ser HTTP 400.

**Ajuste:** tratar o parsing como uma etapa separada com tipo explícito, sem reutilizar `ZodError`
para erros que não são de validação de schema:

```typescript
// antes
try {
  body = await request.json()
} catch {
  return buildValidationErrorResponse(new ZodError([...]))
}

// depois
try {
  body = await request.json()
} catch {
  log.warn('Failed to parse request body as JSON')
  return {
    status: 400,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      error: 'validation_error',
      details: [{ field: 'body', message: 'Request body must be valid JSON' }],
    }),
  }
}
```

---

## Ponto 3 — Logger inicializado no módulo, não no handler (problema de testabilidade)

**Onde:** `logger.ts` exporta uma instância singleton; `handler.ts` importa e cria um
child logger no topo do handler.

**O problema:** em testes unitários, não há como injetar um logger mock sem mockar o módulo
inteiro via `vi.mock`. Isso torna os testes frágeis — um console output acidental do pino
nos testes é difícil de suprimir, e qualquer assertion sobre o que foi logado requer mocks
elaborados. O código gerado por IA quase sempre ignora testabilidade do logger.

**Ajuste:** aceitar o logger como parâmetro opcional (injeção de dependência simples):

```typescript
// handler.ts
export async function queryHandler(
  request: HttpRequest,
  context: InvocationContext,
  log = logger.child({ invocationId: context.invocationId }),  // default para produção
): Promise<HttpResponseInit> {
  // ...
}

// handler.test.ts — agora pode passar logger silencioso
const silentLogger = pino({ level: 'silent' })
const response = await queryHandler(request, context, silentLogger.child({}))
```

---

## Resumo

| # | Categoria | Severidade em code review | Quebra em produção? |
|---|---|---|---|
| 1 | Tipagem `HttpResponse` vs `HttpResponseInit` | Média — style + potencial runtime issue | Não sempre, depende do runtime |
| 2 | Parsing de body incompleto | Alta — cobre casos de erro incorretamente | Sim — erros de stream viram HTTP 500 |
| 3 | Logger não-injetável | Baixa — testabilidade, não funcionalidade | Não |

Os pontos 1 e 2 seriam comentários obrigatórios num PR real. O ponto 3 seria sugestão de melhoria.
Nenhum dos três é inventado para cumprir a tarefa — são padrões recorrentes em código de
endpoint gerado por LLM sem guidance específico sobre Azure Functions v4 e testabilidade.
