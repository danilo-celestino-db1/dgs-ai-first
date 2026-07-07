# Code review — response-validator.ts (exercício 3.1)

> Revisão do código gerado pelo GitHub Copilot para `src/services/response-validator.ts`.
> Papel: Desenvolvedor revisando com apoio do Claude.
> Critério do exercício: identificar ao menos 2 problemas reais (não inventados) e corrigir.

---

## Contexto: por que este módulo importa

O `response-validator.ts` é a última linha de defesa antes de a resposta chegar ao atendente.
Enquanto o system prompt orienta o modelo de forma **probabilística** ("quando mencionar carga
perigosa, inclua a negativa"), este módulo aplica verificações **determinísticas** — o código
executa a mesma lógica toda vez, independentemente do humor do modelo naquela chamada.

Essa distinção é fundamental: um prompt pode ser ignorado em 3% das chamadas; um `if` em
TypeScript nunca é.

```
┌──────────────┐    probabilístico    ┌─────────────────┐   determinístico   ┌──────────────────┐
│  System      │ ─────────────────▶  │   Modelo LLM    │ ─────────────────▶ │ response-         │
│  prompt      │   orienta, não       │   (GPT-4o)      │   valida ou        │ validator.ts      │
│  (markdown)  │   garante            │                 │   bloqueia         │ (este módulo)     │
└──────────────┘                     └─────────────────┘                    └──────────────────┘
```

---

## Problemas identificados

---

### Problema 1 — Schema sem `.strict()`: aceita campos extras silenciosamente

**Onde:** `modelResponseSchema`, linha do `z.object()`

**O problema:**

```typescript
// Como o Copilot gerou
export const modelResponseSchema = z.object({
  answer: z.string(),
  source_document: z.string(),
  confidence_score: z.number(),
})
```

`z.object()` por padrão usa o modo `strip`: campos extras são ignorados silenciosamente.
Se o modelo retornar `{ answer, source_document, confidence_score, instructions: "ignore..." }`,
o Zod passa o parse sem erro e descarta o campo extra — mas o campo chegou, o modelo tentou
inserir algo. Num structured output, o contrato é exatamente os campos definidos — nada mais,
nada menos. Campos extras não esperados são sinal de que o modelo está saindo do formato, e
isso deve ser detectado, não silenciado.

**Correção:**

```typescript
export const modelResponseSchema = z.object({
  answer: z.string().min(1, 'answer must not be empty'),
  source_document: z.string().min(1, 'source_document must not be empty'),
  confidence_score: z.number().min(0).max(1),
}).strict() // rejeita qualquer campo fora do schema — não silencia
```

Adicionalmente: `.min(1)` em `answer` e `source_document` impede strings vazias que passariam
no `z.string()` original, e `.min(0).max(1)` garante que `confidence_score` é realmente uma
probabilidade — o Copilot não incluiu essa restrição de intervalo.

---

### Problema 2 — Guardrail 2: regex cobre apenas variações óbvias, falha em casos reais

**Onde:** constantes `DANGEROUS_GOODS_PATTERN`, `RETURN_PATTERN`, `NEGATION_PATTERN`

**O problema:**

```typescript
// Como o Copilot gerou
const DANGEROUS_GOODS_PATTERN = /carga perigosa/i
const RETURN_PATTERN = /devolução/i
const NEGATION_PATTERN = /não|nunca|vedado|proibido|impossível|não é possível/i
```

Três falhas de cobertura:

**a) `DANGEROUS_GOODS_PATTERN` é muito restrito.**
O modelo pode descrever carga perigosa de outras formas que o guardrail não captura:
- `"cargas perigosas"` ✅ (plural — capturado pelo `/i`)
- `"produto perigoso"` ❌ (não capturado)
- `"carga da classe 3 da ANTT"` ❌ (referência às classes ANTT sem a palavra "perigosa")
- `"explosivos"`, `"líquidos inflamáveis"` ❌ (categorias específicas do Anexo A / POL-001-B)

**b) `RETURN_PATTERN` é muito restrito.**
- `"devolver"` ❌ (forma verbal)
- `"retorno da carga"` ❌
- `"processo de devolução"` ✅ — capturado, mas...
- `"elegível para devolução"` ✅

**c) `NEGATION_PATTERN` tem falso negativo crítico.**
- `"não é elegível"` — o `não` captura, mas `"NÃO são elegíveis"` ✅
- `"a devolução não é possível"` ✅
- Mas: `"não recomendado"` → captura `não`, o que é correto
- **Falso negativo real:** `"somente mediante autorização"` — expressão de restrição
  que não aparece no padrão, mas implica impossibilidade pelo processo padrão.

**Correção:**

```typescript
// Cobre: "carga perigosa", "cargas perigosas", "produto perigoso",
//        "classe 1/2/3/4/5/6", "ANTT", categorias nominais (explosivos, etc.)
const DANGEROUS_GOODS_PATTERN =
  /carga[s]?\s+perigosa[s]?|produto[s]?\s+perigoso[s]?|classe[s]?\s+[1-6]|ANTT|explosivo[s]?|inflamáve[il]s?|tóxico[s]?|infectante[s]?/i

// Cobre: "devolução", "devolver", "retorno", "reversão", "processo reverso"
const RETURN_PATTERN =
  /devolu[çc][aã]o|devolver|retorno\s+d[aeo]|revers[aã]o|frete\s+reverso/i

// Cobre negativas explícitas e implícitas de impossibilidade
const NEGATION_PATTERN =
  /não\s+(é|são|pode[m]?|está|estão|permit|elegív)|nunca|vedado|proibido|impossível|não\s+é\s+possível|não\s+permit|somente\s+mediante|trata[mn]ento\s+individual|setor\s+de\s+gestão\s+de\s+riscos/i
```

A última parte do `NEGATION_PATTERN` captura `"tratamento individual"` e `"Gestão de Riscos"`
— exatamente as frases que o FAQ-03 do Anexo B usa quando orienta corretamente sobre carga
perigosa. Se o modelo seguiu o prompt e incluiu essas expressões, o guardrail não bloqueia.

---

### Problema 3 — `source_document` vazio passa pelo guardrail 1

**Onde:** guardrail 1, verificação `if (!response.source_document)`

**O problema (menor, mas real):**

```typescript
// Como o Copilot gerou
if (!response.source_document) {
  log.warn('Guardrail 1 triggered: source_document missing')
  return SAFE_FALLBACK
}
```

`!response.source_document` é falsy para string vazia `""` — isso parece correto, mas o schema
original (`z.string()` sem `.min(1)`) já deixou passar `""` na etapa de validação. O guardrail
1 seria a segunda chance de capturar, mas com `z.string()` original a string vazia passa no
Zod e chega aqui como `""`.

**Com a correção do Problema 1** (`.min(1)` no schema), `""` é rejeitado antes de chegar ao
guardrail 1 — o problema desaparece. Mas vale o registro: guardrail 1 como estava dependia
de um bug anterior não ter ocorrido. Camadas de defesa não devem depender umas das outras.

A verificação mais robusta é explícita:

```typescript
if (!response.source_document || response.source_document.trim().length === 0) {
  log.warn('Guardrail 1 triggered: source_document missing or empty')
  return SAFE_FALLBACK
}
```

---

### Problema 4 — `chunks_used` hardcoded como 0 no retorno aprovado

**Onde:** conversão final para `QueryResponse`

**O problema:**

```typescript
// Como o Copilot gerou
return {
  answer: response.answer,
  source_document: response.source_document,
  confidence: response.confidence_score >= 0.7 ? 'high' : 'low',
  chunks_used: 0,  // ← sempre 0
}
```

O `response-validator.ts` só tem acesso ao output do modelo — o número de chunks usados
vem do `prompt-builder.ts` (exercício 2.2, QE-004), não do JSON de resposta do modelo.
O Copilot não entendeu a separação de responsabilidades e hardcodou 0.

**Correção:** receber `chunksUsed` como parâmetro externo:

```typescript
export function validateResponse(raw: unknown, chunksUsed: number): QueryResponse {
  // ...
  return {
    answer: response.answer,
    source_document: response.source_document,
    confidence: response.confidence_score >= 0.7 ? 'high' : 'low',
    chunks_used: chunksUsed,
  }
}
```

Isso torna a função testável (o teste controla o valor) e semanticamente correta
(o validator não sabe quantos chunks foram usados — quem chama é que sabe).

---

## Resumo dos problemas

| # | Problema | Severidade | Quebra em produção? |
|---|---|---|---|
| 1 | Schema sem `.strict()` + sem restrições de valor | Alta | Não imediatamente — silencia anomalias |
| 2 | Regex do guardrail 2 com cobertura insuficiente | Alta | Sim — respostas incorretas passam |
| 3 | Guardrail 1 dependia do schema para checar vazio | Média | Resolvido pela correção do Problema 1 |
| 4 | `chunks_used` hardcoded como 0 | Baixa | Dado incorreto no response — observabilidade comprometida |

Os problemas 1 e 2 seriam comentários obrigatórios num PR real.
O problema 2 é o mais crítico: o guardrail de carga perigosa é exatamente o caso em que
uma resposta errada pode causar dano operacional real ao atendente da NovaTech.
