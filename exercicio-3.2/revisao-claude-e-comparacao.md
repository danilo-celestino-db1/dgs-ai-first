# Revisão do Claude + Comparação com revisão manual

> Exercício 3.2, passos 2 e 3.
> O Claude foi consultado após a revisão manual com o seguinte prompt:
>
> *"Revise o feedback-handler.ts gerado pelo Copilot. Classifique cada problema como:
> violação do AGENTS.md, problema de segurança, ou bug potencial.
> AGENTS.md resumido: TypeScript strict mode, Zod para validação de input,
> pino (nunca console.log), nunca logar dados pessoais (e-mail, nome),
> imports estáticos no topo (nunca require dinâmico)."*

---

## Revisão do Claude

### C1 — `as any` bypassa TypeScript e ausência de validação Zod
**Categoria:** AGENTS · BUG

`const body = await request.json() as any` desativa completamente a checagem de tipos para
o body. Sem um schema Zod, qualquer payload — malformado, com campos faltando, com tipos
errados — passa direto para a construção do objeto `feedback` e daí para o Cosmos. Campos
como `rating` poderiam chegar como string `"5"` em vez de número, ou `queryId` como `null`.
O AGENTS.md exige Zod explicitamente para esse cenário.

### C2 — `console.log` com dado pessoal
**Categoria:** AGENTS · SEG

`console.log('Feedback recebido:', JSON.stringify(feedback))` serializa o objeto completo,
incluindo `attendantEmail`. O AGENTS.md proíbe tanto `console.log` (usar pino) quanto
logging de dados pessoais. São dois problemas sobrepostos na mesma linha:
(a) canal de log errado e (b) PII exposta em texto claro no output do processo.

### C3 — `require()` dinâmico dentro do handler
**Categoria:** AGENTS

`require('@azure/cosmos')` dentro do corpo da função viola a regra de imports estáticos
do AGENTS.md. Em módulos ESM com `"module": "ESNext"` (configuração do projeto), `require`
não é nativamente disponível — dependendo da configuração do bundler, isso pode falhar em
runtime com `require is not defined`. O import deve estar no topo do arquivo.

### C4 — `CosmosClient` instanciado por invocação
**Categoria:** BUG

Criar `new CosmosClient(...)` dentro do handler significa uma nova instância TCP por request.
O Cosmos SDK gerencia internamente um pool de conexões HTTP/2, mas apenas quando o client
é compartilhado entre invocações. Mover para module-level resolve.

### C5 — Variável de ambiente sem guard
**Categoria:** BUG

`process.env.COSMOS_CONNECTION_STRING` é `string | undefined`. Passar `undefined` ao
`CosmosClient` não lança erro imediatamente — o erro aparece apenas na primeira operação
de I/O, com mensagem pouco descritiva. O padrão do projeto é fail-fast com erro de
configuração descritivo na inicialização do módulo.

### C6 — Response body não-JSON quebra contrato da API
**Categoria:** BUG

`body: 'OK'` retorna texto plain. Clientes que esperam JSON e chamam `.json()` na resposta
recebem um `SyntaxError`. O padrão do projeto é `JSON.stringify({ status: 'ok' })` com
header `Content-Type: application/json`.

### C7 — `InvocationContext` ausente
**Categoria:** AGENTS · BUG

Segundo parâmetro obrigatório no padrão Azure Functions v4 do projeto. Sem ele, o logger
não tem `invocationId` para correlacionar logs de uma mesma execução.

### C8 — `authLevel` não declarado
**Categoria:** SEG

Ausência de `authLevel` explícito deixa o comportamento dependente do host config.
Deve ser declarado explicitamente conforme padrão do projeto.

### C9 — `attendantEmail` no documento Cosmos
**Categoria:** SEG *(ponto adicional não presente na revisão manual)*

Além de ser logado, `attendantEmail` é **gravado no Cosmos**. O objeto `feedback`
inclui o campo e é persistido via `container.items.create(feedback)`. Mesmo que o
logging seja corrigido, o dado pessoal continuaria sendo armazenado. A pergunta de
produto é: o e-mail do atendente precisa ser gravado? Se a resposta for não, o campo
deve ser removido do objeto antes da persistência. Se sim, precisa de justificativa
e documentação de retenção (LGPD).

---

## Comparação: revisão manual vs Claude

### Concordâncias totais (ambos identificaram)

| # | Problema |
|---|---|
| P1 / C1 | `as any` sem Zod |
| P2 / C2 | `console.log` + PII logada |
| P3 / C3 | `require()` dinâmico |
| P4 / C4 | `CosmosClient` reinstanciado |
| P5 / C5 | `COSMOS_CONNECTION_STRING` sem guard |
| P6 / C6 | Response body não-JSON |
| P7 / C7 | `InvocationContext` ausente |
| P8 / C8 | `authLevel` não declarado |

**8 de 9 problemas identificados por ambos.** A concordância alta é esperada — os
problemas são visíveis e bem definidos pelo AGENTS.md.

---

### O que o Claude encontrou que a revisão manual não tinha

**C9 — `attendantEmail` gravado no Cosmos (não apenas logado)**

A revisão manual focou no problema de logging (P2b) mas não rastreou o dado pessoal
até a persistência no banco. O Claude identificou que o mesmo campo que é logado
também é persistido — são dois problemas distintos que exigem correções distintas:
remover do log *e* decidir sobre o armazenamento.

Esse é o tipo de problema que uma revisão de linha-a-linha tende a perder: a linha do
`console.log` chama atenção pela palavra "email", mas o `container.items.create(feedback)`
três linhas depois passa despercebido porque o eye-tracking já marcou o problema como
"visto".

---

### O que a revisão manual encontrou que o Claude não destacou

Nenhum ponto exclusivo da revisão manual que o Claude tenha omitido. O Claude cobriu
todos os pontos da revisão manual e acrescentou C9.

---

### Avaliação honesta da comparação

A revisão manual identificou os mesmos problemas estruturais que o Claude, com
classificações equivalentes. O único delta real foi C9 — que é genuinamente um
problema adicional, não uma reformulação do P2b.

**O que isso ensina sobre o uso do Claude como co-reviewer:**

- Para problemas que violam regras explícitas (AGENTS.md), humano e Claude performam
  de forma equivalente quando o humano leu o AGENTS.md antes.
- O Claude tem vantagem em rastrear um dado através do fluxo inteiro do código
  (logging → persistência) sem perder o fio por fadiga visual.
- A sequência correta é humano-primeiro: produz uma revisão sem âncora no output do
  Claude, o que torna a comparação honesta e o ponto de divergência (C9) mais valioso
  do que seria se o desenvolvedor tivesse lido a revisão do Claude primeiro.
