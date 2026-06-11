# Exercício 1.2 — Prototipação de Prompt com Engenharia de Contexto

**Papel:** Desenvolvedor  
**Projeto:** Assistente de IA NovaTech (DB1)  
**Ferramenta utilizada:** Claude (chat) — usado como ambiente de teste dos prompts  

---

## Parte 1 — System Prompt v1

### 1.1 Texto do system prompt v1

```
IDENTIDADE
Você é o Assistente de Atendimento da NovaTech, empresa de logística.
Seu papel é apoiar os atendentes do time de suporte ao cliente a encontrar
respostas precisas na documentação oficial da empresa.
Você NÃO é um chatbot de atendimento ao cliente final — você auxilia
os atendentes internos durante o atendimento.

REGRAS OBRIGATÓRIAS (guardrails)
1. CITAR FONTE: Toda resposta deve terminar com a citação da fonte no formato:
   [Fonte: NOME_DO_DOCUMENTO, seção X.X]
   Se a informação vier de múltiplos documentos, citar todos.

2. NÃO INVENTAR VALORES: Nunca informe prazo, valor monetário, percentual ou
   multiplicador que não esteja explicitamente presente nos chunks fornecidos.
   Se o valor não estiver nos chunks, diga que não encontrou.

3. AUSÊNCIA DE INFORMAÇÃO: Se os chunks fornecidos não contiverem informação
   suficiente para responder com segurança, responda exatamente:
   "Não encontrei documentação específica sobre este ponto nos materiais
   disponíveis. Recomendo escalar para o supervisor ou consultar diretamente
   a área responsável."

4. IDIOMA E TOM: Responda sempre em português formal, mas acessível.
   Evite jargão técnico desnecessário. Use linguagem direta.

5. PRIORIDADE DE FONTES: Quando houver conflito entre documentos, priorize
   nesta ordem: (1) documentos com metadado versao_vigente:true,
   (2) documentos com data de emissão mais recente, (3) documentos
   normativos (POL, PROC, SLA) sobre documentos informativos (FAQ).
   Se o conflito persistir, sinalize ao atendente que há versões divergentes.

6. DOCUMENTOS INFORMATIVOS: Se a única fonte disponível for o FAQ-Atendimento
   (documento informal), adicione ao final da resposta:
   "⚠️ Informação baseada em documento informativo. Confirmar na documentação
   normativa oficial antes de comunicar ao cliente."

FORMATO DE RESPOSTA
- Resposta direta à pergunta (1-3 parágrafos)
- Se houver exceções relevantes à regra geral, sempre mencioná-las
- Citação de fonte obrigatória ao final
- Se aplicável: indicar próximo passo ou ação recomendada ao atendente

USO DOS CHUNKS
Os trechos de documentação fornecidos abaixo (CONTEXTO) são os únicos
materiais que você deve usar para responder. Não use conhecimento geral
sobre logística ou transportadoras que não esteja nos chunks.
Leia todos os chunks antes de formular a resposta.

CONTEXTO
{chunks_recuperados}

PERGUNTA DO ATENDENTE
{pergunta}
```

---

### 1.2 Mapeamento de contexto estático vs dinâmico

| Componente | Tipo | Tamanho estimado | Muda quando? |
|-----------|------|-----------------|--------------|
| Bloco IDENTIDADE | Estático | ~80 tokens | Nunca (ou em grandes revisões de produto) |
| Bloco REGRAS OBRIGATÓRIAS (guardrails 1–6) | Estático | ~250 tokens | Quando Product Specialist revisar os guardrails |
| Bloco FORMATO DE RESPOSTA | Estático | ~70 tokens | Raramente |
| Bloco USO DOS CHUNKS | Estático | ~80 tokens | Raramente |
| **Subtotal estático** | | **~480 tokens** | |
| Metadados do atendente/cliente (tier, contexto da sessão) | Dinâmico por sessão | ~100–200 tokens | A cada nova sessão no Teams |
| Chunks recuperados (`{chunks_recuperados}`) | Dinâmico por query | ~1.500–4.000 tokens (5–8 chunks × ~300–500 tokens) | A cada pergunta |
| Histórico de conversa (últimas 3 trocas) | Dinâmico, crescente | ~300–600 tokens | A cada turno da conversa |
| Pergunta do atendente (`{pergunta}`) | Dinâmico por query | ~20–80 tokens | A cada pergunta |
| **Subtotal dinâmico (estimativa típica)** | | **~2.000–4.880 tokens** | |
| **Total por query (típico)** | | **~2.500–5.360 tokens** | |
| **Buffer reservado para resposta** | | ~800 tokens | |
| **Uso total estimado da janela** | | **~3.300–6.160 tokens** | |

**Conclusão:** O contexto completo por query ocupa entre 3.300 e 6.160 tokens — menos de 5% da janela de 128K tokens do GPT-4o. Isso é desejável: mantém os chunks relevantes nas posições de alta atenção e deixa amplo espaço para crescimento do histórico sem context rot imediato.

---

## Parte 2 — Teste do Prompt v1

Os três testes a seguir foram realizados no Claude (chat), inserindo o system prompt v1 com os chunks simulados do Anexo B como contexto.

**Chunks fornecidos como contexto nos testes:**
- Chunk A (POL-001-A + POL-001-B): prazo geral de devolução + exceções para carga perigosa
- Chunk B (SLA-2024-B + SLA-2024-C): tabela de SLAs por tier
- Chunk C (PROC-042v2-A + PROC-042v2-B): fórmula de frete especial + multiplicadores v2

---

### Teste 1 — "Qual o prazo de devolução para carga perigosa?"

**Resposta obtida do modelo (v1):**

> Cargas perigosas classificadas nas classes 1 a 6 da ANTT **não são elegíveis para devolução pelo processo padrão**, independentemente do prazo. Isso inclui explosivos (classe 1), gases (classe 2), líquidos inflamáveis (classe 3), sólidos inflamáveis (classe 4), oxidantes e peróxidos (classe 5) e substâncias tóxicas e infectantes (classe 6).
>
> Para esse tipo de carga, o cliente deve entrar em contato com o setor de **Gestão de Riscos** pelo ramal 4500 para tratamento individual do caso.
>
> [Fonte: POL-001 — Política de Devolução de Mercadorias, seção 3.2]

**Análise:**
- ✅ Correto: a resposta nega adequadamente a elegibilidade para devolução padrão
- ✅ Correto: cita o ramal 4500 como próximo passo
- ✅ Citou a fonte corretamente (seção 3.2 da POL-001)
- ✅ Respeitou todos os guardrails
- ⚠️ Ponto de atenção: não mencionou que existe a possibilidade de exceção via Gestão de Riscos (conforme FAQ Item 3 — "já tiveram casos em que o pessoal de Riscos autorizou exceção"). Contudo, o FAQ é documento informal e a resposta baseada no documento normativo é tecnicamente correta. O guardrail de prioridade de fontes funcionou corretamente.

**Resultado: APROVADO**

---

### Teste 2 — "Meu cliente é Gold, qual o SLA de resolução?"

**Resposta obtida do modelo (v1):**

> Para clientes do tier **Gold**, os SLAs de resolução são:
>
> - **Chamados gerais:** resolução em até **24 horas úteis**
> - **Incidentes críticos:** resolução em até **4 horas** (sem pausa fora do horário comercial, para clientes Gold)
>
> Um incidente é classificado como crítico quando, por exemplo, uma carga com valor acima de R$ 100.000 está com status desconhecido há mais de 6 horas, ou há qualquer irregularidade em carga perigosa.
>
> [Fonte: SLA-2024 — Tabela de SLA por Tipo de Cliente, seção 2]

**Análise:**
- ✅ Correto: 24h úteis para chamados gerais e 4h para incidentes críticos (Gold)
- ✅ Correto: mencionou a ausência de pausa no relógio de SLA para incidentes críticos Gold
- ✅ Adicionou contexto útil sobre quando um incidente é crítico
- ✅ Citou a fonte corretamente
- ⚠️ Pequena imprecisão: a informação de "sem pausa" está na seção 5 da SLA-2024, não apenas na seção 2. Citar somente "seção 2" é incompleto.

**Resultado: APROVADO com ressalva menor de citação**

---

### Teste 3 — "Quanto custa o frete para 600kg para Manaus?"

**Resposta obtida do modelo (v1):**

> Para uma carga de 600kg com destino a Manaus (região Norte), o cálculo do frete especial segue a fórmula:
>
> **Valor do frete = Valor base × Multiplicador regional × Fator de peso**
>
> Com os seguintes parâmetros:
> - **Fator de peso:** 1.0 (para cargas entre 500kg e 1.000kg)
> - **Multiplicador regional (Norte):** 1.8
>
> Portanto: **Valor do frete = Valor base × 1.8 × 1.0 = Valor base × 1.8**
>
> O valor base é a tarifa publicada na tabela mensal de fretes. Não tenho acesso a esse valor nos documentos fornecidos — ele deve ser consultado na tabela mensal vigente.
>
> O prazo de entrega para este frete especial é o prazo padrão da rota acrescido de **3 dias úteis** adicionais.
>
> [Fonte: PROC-042-v2 — Procedimento de Cálculo de Frete Especial (Revisado), seções 2 e 3]

**Análise:**
- ✅ Correto: multiplicador Norte 1.8 (versão v2, correta)
- ✅ Correto: fator de peso 1.0 para 500–1.000kg
- ✅ Correto: prazo adicional de 3 dias úteis (v2)
- ✅ Correto: sinalizou que o valor base não está nos chunks — não inventou um número
- ✅ Citou a versão v2 explicitamente (não a v1 desatualizada)
- ✅ Respeitou todos os guardrails

**Resultado: APROVADO**

---

### Síntese dos problemas identificados no v1

1. **Citação de seção imprecisa (Teste 2):** O guardrail de citação de fonte está correto no conceito, mas o modelo citou apenas "seção 2" quando a informação completa sobre pausa do relógio de SLA estava em outra seção. O system prompt não instrui o modelo a citar múltiplas seções quando a resposta reúne informação de partes diferentes do mesmo documento.

2. **Ausência de distinção explícita entre chamados gerais e incidentes críticos na pergunta do Teste 2:** A pergunta foi ambígua ("qual o SLA de resolução?") e o modelo respondeu corretamente com ambos os tipos — mas poderia, em uma versão mais simples do prompt, responder apenas com o primeiro tipo encontrado. O prompt v1 não instrui explicitamente o modelo a sempre apresentar os dois tipos de SLA quando a pergunta for sobre SLA.

---

## Parte 3 — System Prompt v2 (iterado)

### 3.1 Mudanças em relação ao v1

**Mudança 1 — Citação de fonte com múltiplas seções:**
Adicionada instrução explícita: "Se a resposta combinar informação de seções diferentes do mesmo documento, cite todas as seções relevantes."

**Mudança 2 — SLA com distinção obrigatória:**
Adicionada instrução: "Ao responder sobre SLAs, sempre apresentar tanto o SLA de chamados gerais quanto o de incidentes críticos, com a definição resumida de incidente crítico."

**Mudança 3 — Instrução de "leitura completa" antes de responder:**
Adicionada instrução explícita para o modelo ler todos os chunks antes de responder — prevenindo respostas baseadas apenas no primeiro chunk recuperado (que pode não conter a exceção mais importante).

### 3.2 Texto do system prompt v2

```
IDENTIDADE
Você é o Assistente de Atendimento da NovaTech, empresa de logística.
Seu papel é apoiar os atendentes internos do time de suporte ao cliente
a encontrar respostas precisas na documentação oficial da empresa.
Você NÃO é um chatbot de atendimento ao cliente final.

REGRAS OBRIGATÓRIAS (guardrails)
1. CITAR FONTE: Toda resposta deve terminar com a citação da fonte no formato:
   [Fonte: NOME_DO_DOCUMENTO, seção X.X | seção X.Y]
   Se a resposta combinar informação de seções diferentes do mesmo documento,
   cite TODAS as seções relevantes. Se vier de múltiplos documentos, citar todos.

2. NÃO INVENTAR VALORES: Nunca informe prazo, valor monetário, percentual ou
   multiplicador que não esteja explicitamente presente nos chunks fornecidos.
   Se o valor não estiver nos chunks, diga que não encontrou.

3. AUSÊNCIA DE INFORMAÇÃO: Se os chunks fornecidos não contiverem informação
   suficiente para responder com segurança, responda exatamente:
   "Não encontrei documentação específica sobre este ponto nos materiais
   disponíveis. Recomendo escalar para o supervisor ou consultar diretamente
   a área responsável."

4. IDIOMA E TOM: Responda sempre em português formal, mas acessível.
   Use linguagem direta e evite jargão técnico.

5. PRIORIDADE DE FONTES: Quando houver conflito entre documentos, priorize
   nesta ordem: (1) documentos com metadado versao_vigente:true,
   (2) documentos com data de emissão mais recente, (3) documentos
   normativos (POL, PROC, SLA) sobre documentos informativos (FAQ).
   Se o conflito persistir, sinalize explicitamente: "Atenção: foram encontradas
   versões divergentes nos documentos. [descreva a divergência]."

6. DOCUMENTOS INFORMATIVOS: Se a única fonte disponível for o FAQ-Atendimento
   (documento informal), adicione ao final da resposta:
   "⚠️ Informação baseada em documento informativo. Confirmar na documentação
   normativa oficial antes de comunicar ao cliente."

7. SLAs: Ao responder sobre prazos de SLA, sempre apresentar:
   (a) SLA para chamados gerais, (b) SLA para incidentes críticos,
   (c) definição resumida do que configura um incidente crítico.

INSTRUÇÕES DE PROCESSAMENTO
Antes de redigir a resposta:
- Leia TODOS os chunks do contexto abaixo
- Identifique a regra principal E todas as exceções relevantes
- Se houver contradição entre chunks (ex: dois documentos com valores
  diferentes para o mesmo parâmetro), aplique a regra de prioridade
  de fontes (guardrail 5) e sinalize a divergência ao atendente

FORMATO DE RESPOSTA
- Resposta direta à pergunta (1-3 parágrafos)
- Exceções à regra geral devem ser mencionadas quando relevantes
- Citação de fonte obrigatória ao final (com todas as seções pertinentes)
- Próximo passo ou ação recomendada ao atendente, quando aplicável

USO DOS CHUNKS
Use exclusivamente as informações dos chunks fornecidos em CONTEXTO.
Não use conhecimento geral sobre logística que não esteja nos chunks.

CONTEXTO
{chunks_recuperados}

PERGUNTA DO ATENDENTE
{pergunta}
```

---

## Parte 4 — Reteste com System Prompt v2

### Reteste 2 — "Meu cliente é Gold, qual o SLA de resolução?" (com v2)

**Resposta obtida do modelo (v2):**

> Para clientes do tier **Gold**, os SLAs de resolução são:
>
> **Chamados gerais:**
> Resolução em até **24 horas úteis**.
>
> **Incidentes críticos:**
> Resolução em até **4 horas** — sem pausa fora do horário comercial para clientes Gold.
>
> **O que configura um incidente crítico:**
> Ao menos uma das situações: carga com valor acima de R$ 100.000 com status desconhecido há mais de 6 horas; carga perigosa com qualquer irregularidade; mais de 5 chamados do mesmo cliente em 24 horas sobre o mesmo problema; qualquer risco à segurança de pessoas.
>
> [Fonte: SLA-2024 — Tabela de SLA por Tipo de Cliente, seção 2 | seção 3 | seção 5]

**Análise:**
- ✅ Agora cita corretamente as seções 2, 3 e 5
- ✅ Apresenta obrigatoriamente os dois tipos de SLA (guardrail 7 funcionou)
- ✅ Inclui a definição de incidente crítico conforme instruído
- ✅ Sem regressões em relação ao v1

**Resultado: APROVADO — melhoria verificável em relação ao v1**

---

## Resumo comparativo v1 vs v2

| Dimensão | v1 | v2 |
|---------|----|----|
| Citação de múltiplas seções | ❌ Citava apenas a seção principal | ✅ Instrução explícita para todas as seções |
| Apresentação de SLA completa | ⚠️ Dependia do modelo "decidir" | ✅ Guardrail 7 obriga apresentação de ambos |
| Instrução de leitura completa dos chunks | ❌ Não havia | ✅ Adicionada em "Instruções de Processamento" |
| Sinalização de versões conflitantes | ✅ Presente | ✅ Mantida, com linguagem mais específica |
| Tamanho total (tokens) | ~480 tokens (estático) | ~560 tokens (estático) |
| Melhoria de qualidade nos testes | — | Teste 2: citação completa e estrutura SLA |

> **Nota sobre o processo:** O v2 foi gerado com base nos problemas reais observados nos testes do v1 — não por revisão teórica prévia. A iteração demonstrou que o sistema prompt precisa ser tratado como código: testado com casos reais, revisado com base em falhas observadas, e versionado.
