# Exercício 1.1 — Análise de Viabilidade Técnica com Fundamentos de LLM e Engenharia de Contexto

**Papel:** Desenvolvedor  
**Projeto:** Assistente de IA NovaTech (DB1)  
**Ferramenta utilizada:** Claude (chat) — iteração documentada neste arquivo  

---

## Parte 1 — Análise técnica (versão inicial, pré-revisão)

### 1.1 Desafios por tipo de fonte

#### PDFs com tabelas complexas (ex: tabelas de frete da PROC-042)

**Desafio para o pipeline:** A maioria dos parsers de PDF (PyMuPDF, pdfplumber, Azure Document Intelligence) serializa tabelas como texto linha a linha, destruindo a estrutura relacional. Uma tabela como a de multiplicadores regionais da PROC-042 — com cabeçalho "Região | Multiplicador" e cinco linhas — vira texto corrido `Sul 1.2 Sudeste 1.0 Centro-Oeste 1.3...`. O modelo recebe esse fragmento sem estrutura e pode não identificar corretamente que "1.4" corresponde ao Nordeste quando a pergunta é indireta ("qual o multiplicador mais caro para o Brasil continental?").

**Impacto na qualidade das respostas:** Perguntas que dependem de leitura cruzada de tabelas (ex: "qual região tem o maior multiplicador para frete acima de 3.000kg?") tendem a gerar respostas erradas ou incompletas porque o LLM precisa inferir a estrutura que foi perdida na serialização.

**Estratégia de tratamento:** Usar Azure Document Intelligence (modelo de layout) para extrair tabelas como estrutura JSON antes do chunking. Cada linha da tabela se torna um chunk independente no formato `"Região: Norte | Multiplicador: 1.8 | Fonte: PROC-042-v2, seção 2.1"`. Isso garante que o retriever encontre a linha correta mesmo para perguntas parciais.

---

#### PDFs escaneados (~15% da base, estimativa do Tech Lead)

**Desafio para o pipeline:** Documentos escaneados não têm camada de texto — são imagens de páginas. Parsers padrão retornam páginas em branco. É necessário OCR (Optical Character Recognition) antes de qualquer processamento. A qualidade do OCR varia com a resolução da digitalização, inclinação da página e presença de carimbos ou anotações manuscritas.

**Impacto na qualidade das respostas:** Um documento escaneado com OCR ruim produz texto com erros de caractere (ex: "1.8" lido como "l.8", "Nordeste" como "Nardeste"). Esses erros chegam ao embedding e degradam a busca por similaridade porque o token corrompido ocupa um ponto diferente no espaço vetorial.

**Estratégia de tratamento:** Incluir etapa de OCR com Azure AI Vision ou Tesseract antes da ingestão, com validação de confiança por página (score < 0.85 → marcar para revisão humana). Criar índice separado de "documentos com baixa confiança de OCR" para rastreabilidade. Priorizar a redigitalização dos documentos mais consultados.

---

#### Wiki do Confluence com links internos e macros

**Desafio para o pipeline:** Páginas do Confluence têm links internos do tipo `[Ver PROC-042](pageId:12345)` que, ao serem extraídas como texto, tornam-se referências opacas sem o conteúdo linkado. Macros customizadas (ex: blocos de alerta, tabelas dinâmicas geradas por macro) podem ser exportadas como texto vazio ou HTML ininteligível.

**Impacto na qualidade das respostas:** Um chunk que referencia outra página sem incluir o conteúdo relevante cria resposta incompleta. O modelo pode citar a fonte corretamente mas omitir a informação que estava no link.

**Estratégia de tratamento:** Usar a API do Confluence para exportar páginas com resolução de links inline (expandir o conteúdo linkado no momento da extração). Macros não resolvidas devem ser substituídas por `[CONTEÚDO DINÂMICO — VERIFICAR MANUALMENTE]` no texto extraído, não silenciadas. Isso garante que o atendente saiba quando a resposta pode estar incompleta.

---

#### Planilhas Excel com fórmulas interdependentes (~50 arquivos)

**Desafio para o pipeline:** Planilhas com fórmulas armazenam valores calculados em células que dependem de outras células. Ao exportar como texto, o pipeline captura o *resultado* da fórmula no momento da exportação, não a lógica. Se a planilha de tabela de fretes base é atualizada mensalmente mas o pipeline de ingestão roda semanalmente, haverá dessincronia entre o valor indexado e o valor atual.

**Impacto na qualidade das respostas:** O assistente pode citar um valor de frete base desatualizado com alta confiança porque o chunk foi ingerido corretamente — só que com dado defasado.

**Estratégia de tratamento:** Para planilhas com atualização mensal, configurar trigger de re-ingestão automática vinculado à data de modificação do arquivo no SharePoint. Incluir metadado `data_snapshot` em cada chunk gerado a partir de planilhas, visível na citação de fonte apresentada ao atendente.

---

### 1.2 Estimativa do tamanho da base em tokens

Usando a regra prática de **1 token ≈ 0,75 palavras** (ou ~4 caracteres):

| Fonte | Quantidade | Estimativa de palavras | Tokens estimados |
|-------|-----------|----------------------|-----------------|
| PDFs SharePoint | ~800 docs × 10 páginas × 250 palavras/página | 2.000.000 palavras | **~2,67M tokens** |
| Wiki Confluence | ~400 páginas × 1.500 palavras/página | 600.000 palavras | **~800K tokens** |
| Planilhas XLSX | ~50 arquivos × 500 células com texto × 8 palavras/célula | 200.000 palavras | **~267K tokens** |
| **Total estimado** | | **~2.800.000 palavras** | **~3,73M tokens** |

**Conclusão direta:** A base completa (~3,7M tokens) é **29 vezes maior** que a janela de contexto máxima do GPT-4o (128K tokens). Isso confirma que entregar todos os documentos ao modelo em cada query é tecnicamente impossível. O pipeline de RAG não é uma otimização de desempenho — é uma necessidade arquitetural.

---

### 1.3 Análise de orçamento de contexto por query

**Janela total do GPT-4o:** 128.000 tokens

Estimativa de distribuição por query típica:

| Componente | Tamanho estimado | Tipo |
|-----------|-----------------|------|
| System prompt (identidade + guardrails + instruções de formato) | ~1.500 tokens | Estático |
| Metadados do cliente (tier, número de contrato, histórico resumido) | ~200 tokens | Dinâmico por sessão |
| Histórico de conversa (últimas 3 trocas na sessão do Teams) | ~600 tokens | Dinâmico, crescente |
| Chunks recuperados pelo RAG | a calcular | Dinâmico por query |
| Pergunta do atendente | ~50 tokens | Dinâmico |
| Buffer para resposta gerada | ~800 tokens | Reservado |
| **Subtotal fixo** | **~3.150 tokens** | |
| **Disponível para chunks** | **~124.850 tokens** | |

Com chunks de **500 tokens**, cabem aproximadamente **249 chunks por query**.

**Por que não usar 249 chunks?** O efeito *lost in the middle* (Liu et al., 2023) demonstra que LLMs têm desempenho significativamente inferior ao processar informação posicionada no meio de contextos longos. Em contextos acima de ~16K tokens, a performance de recuperação de informação do modelo cai de forma não-linear. O risco prático: com 249 chunks, o chunk mais relevante pode estar na posição 124 — exatamente onde a atenção do modelo é mais fraca.

**Recomendação de orçamento operacional:** Limitar a **5 a 8 chunks por query** (~2.500–4.000 tokens de contexto documental), com foco em alta precisão de retrieval em vez de alta cobertura. Isso mantém os chunks relevantes nas posições de maior atenção do modelo (início e fim do contexto).

---

### 1.4 Estratégia de chunking recomendada

**Estratégia: chunking semântico por seção, com overlap de 10%**

Justificativa baseada no tipo de pergunta do atendente:

As perguntas do time de atendimento da NovaTech são majoritariamente do tipo "regra + condição" (ex: "qual o prazo de devolução para carga perigosa?"). Esse tipo de pergunta requer que o chunk contenha tanto a regra principal quanto suas exceções — que na documentação NovaTech estão sempre na mesma seção (ex: seção 3.1 + seção 3.2 da POL-001 precisam estar juntas ou conectadas por overlap).

**Chunking fixo de 512 tokens sem overlap** — abordagem mais comum e inadequada aqui — cortaria a seção 3.1 da POL-001 sem incluir as exceções da 3.2, gerando chunks que citam "7 dias úteis" sem mencionar que cargas perigosas estão excluídas. Isso é exatamente o tipo de resposta parcialmente correta que passa nos testes simples mas falha em produção.

**Parâmetros recomendados:**
- Tamanho do chunk: 300–500 tokens (preserva seções completas na maioria dos documentos)
- Overlap entre chunks adjacentes: 50–80 tokens (~10–15%)
- Delimitador primário: cabeçalhos de seção (`##`, `###` no markdown; títulos no PDF)
- Metadados obrigatórios em cada chunk: `doc_id`, `versão`, `data_vigência`, `seção`, `fonte`

**Consideração sobre lost in the middle:** Com 5–8 chunks por query e ordenação por score de similaridade decrescente, os chunks mais relevantes ficam nas posições 1 e 2 do contexto — onde o modelo tem maior atenção. Chunks de apoio (contexto adicional, seções relacionadas) ficam nas posições finais. Nunca "enterrar" o chunk principal no meio da lista.

---

## Parte 2 — Revisão pelo Claude (simulação da iteração)

> **Prompt enviado ao Claude (iteração):**
> "Revise a análise técnica acima. Identifique: (1) estimativas otimistas demais, (2) riscos que não foram considerados, (3) pontos onde a argumentação é fraca ou genérica."

**Feedback recebido do Claude (resumo estruturado):**

**Ponto 1 — Estimativa de tokens subestima documentos técnicos**
> A estimativa de 250 palavras/página para PDFs técnicos de logística é conservadora para texto puro, mas PDFs com tabelas densas, cabeçalhos e rodapés repetem muitos tokens estruturais. Uma estimativa mais segura seria 350–400 palavras/página para documentos técnicos com tabelas, elevando o total para ~4,5–5M tokens.

*Incorporado:* A estimativa foi revisada — ver tabela atualizada na versão final.

**Ponto 2 — Risco não mencionado: coexistência de versões no mesmo índice vetorial**
> A análise trata PROC-042 v1 e v2 como problema de "dado desatualizado", mas o risco mais grave é que ambas as versões sejam indexadas simultaneamente e o retriever retorne chunks das duas na mesma query. O modelo não tem como saber qual versão prevalece sem instrução explícita — e pode silenciosamente misturar multiplicadores de versões diferentes na mesma resposta (ex: usar o fator de peso da v1 com o multiplicador regional da v2).

*Incorporado:* Adicionado como Risco 5 na versão final.

**Ponto 3 — Estratégia de chunking não aborda documentos de perguntas-e-respostas (FAQ)**
> O FAQ-Atendimento tem estrutura de pares pergunta-resposta, não de seções hierárquicas. Chunking por seção para esse documento geraria chunks muito pequenos (cada item do FAQ é ~100 palavras) ou chunks com múltiplos itens misturados. FAQ precisa de estratégia própria: um chunk por item, com a pergunta incluída no chunk (não só a resposta) para maximizar a correspondência semântica.

*Incorporado:* Adicionado como nota na seção 1.4 da versão final.

**Ponto 4 — Orçamento de contexto não considera degradação em conversas longas (context rot)**
> A análise calcula o orçamento para uma query isolada. Em sessões do Teams com múltiplas trocas, o histórico de conversa cresce a cada turno. Com 10 trocas de ~150 tokens cada, o histórico consome 1.500 tokens adicionais — reduzindo o espaço para chunks. Não há estratégia documentada para truncar ou sumarizar o histórico.

*Incorporado:* Adicionado como Risco 4 e estratégia de mitigação na versão final.

---

## Parte 3 — Análise técnica revisada (versão final pós-iteração)

### 1.1 Desafios por tipo de fonte (versão revisada)

*[Mantidos os pontos da versão inicial com os seguintes ajustes:]*

**PDFs com tabelas:** Adicionado: para tabelas com 15+ colunas (como tabelas de frete base), considerar representação em formato markdown estruturado (`| col | val |`) em vez de texto corrido, e criar chunks separados por linha de tabela com metadados completos.

**Planilhas:** Adicionado: triggers de re-ingestão devem ser configurados por arquivo individual, não em lote, para evitar que a atualização de uma planilha dispare re-indexação desnecessária de toda a base.

**FAQ:** Adicionado: estrutura de pares pergunta-resposta requer chunking item a item, com a pergunta incluída no texto do chunk. Exemplo de chunk correto: `"Pergunta: Como funciona o frete especial? Resposta: Acima de 500kg, aplica multiplicador regional... [Fonte: FAQ-Atendimento, Item 8, Documento INFORMAL — confirmar na PROC-042-v2]"`.

---

### 1.2 Estimativa revisada do tamanho da base em tokens

| Fonte | Quantidade | Estimativa revisada | Tokens estimados |
|-------|-----------|----------------------|-----------------|
| PDFs técnicos (com tabelas) | ~600 docs × 10p × 350 palavras/p | 2.100.000 palavras | **~2,80M tokens** |
| PDFs simples (texto corrido) | ~200 docs × 10p × 250 palavras/p | 500.000 palavras | **~667K tokens** |
| Wiki Confluence | ~400 páginas × 1.500 palavras/p | 600.000 palavras | **~800K tokens** |
| Planilhas XLSX | ~50 arquivos × 500 células × 8 palavras | 200.000 palavras | **~267K tokens** |
| **Total estimado (revisado)** | | **~3.400.000 palavras** | **~4,53M tokens** |

A base revisada (~4,5M tokens) é **35 vezes maior** que a janela do GPT-4o. A necessidade de RAG é ainda mais crítica do que a estimativa inicial indicava.

---

### 1.3 Riscos técnicos identificados

#### Risco 1 — Coexistência de versões conflitantes no mesmo índice
**Descrição:** PROC-042 v1 e PROC-042-v2 têm multiplicadores regionais e fatores de peso diferentes. Ambas coexistem no SharePoint sem marcação de obsolescência. Se forem indexadas no mesmo índice vetorial sem distinção, o retriever pode retornar chunks das duas versões para a mesma query (ex: "qual o frete para 1.500kg para o Norte?"). O modelo pode misturar multiplicador da v2 (1.8) com fator de peso da v1 (1.2), gerando um cálculo incorreto com aparência de confiança alta.

**Probabilidade:** Alta (as duas versões já coexistem; o pipeline padrão indexaria ambas sem diferenciação).  
**Impacto:** Alto — erros de cálculo de frete afetam diretamente clientes e receita.  
**Mitigação:** Implementar campo `versao_vigente: true/false` nos metadados de cada documento durante a ingestão. O system prompt deve instruir o modelo a priorizar explicitamente chunks com `versao_vigente: true`. Estabelecer processo de governança: quando um novo documento é publicado, a versão anterior deve ser marcada como obsoleta no SharePoint antes da próxima execução do pipeline.

---

#### Risco 2 — Alucinação por gap de cobertura documental
**Descrição:** Existem tópicos frequentes no atendimento sem documento formal na base: política de carga danificada em trânsito (coberta apenas pelo FAQ informal), tabela de fretes padrão para cargas abaixo de 500kg, processo formal da Gestão de Riscos para cargas perigosas. Quando o retriever não encontra chunks relevantes, o modelo tem dois comportamentos possíveis: dizer "não encontrei" (correto) ou inferir uma resposta plausível com base no treinamento geral (alucinação). O segundo comportamento é comum em modelos sem instrução explícita sobre o que fazer com gaps.

**Probabilidade:** Alta — gaps documentais são a norma em bases corporativas.  
**Impacto:** Alto — respostas inventadas sobre procedimentos de logística podem gerar comprometimento operacional ou legal.  
**Mitigação:** Instrução explícita no system prompt: "Se os chunks recuperados não contiverem informação suficiente para responder com segurança, responda: 'Não encontrei documentação específica sobre este ponto. Recomendo escalar para o supervisor ou consultar diretamente [área responsável].'" Medir a taxa de "não encontrei" em produção — se muito alta, indica gap de cobertura que precisa ser endereçado com novos documentos.

---

#### Risco 3 — Degradação de qualidade por tabelas com OCR defeituoso
**Descrição:** Aproximadamente 15% da base (~120 documentos) são PDFs escaneados. OCR com erros de caractere corrompem valores numéricos críticos (multiplicadores de frete, prazos em dias, valores de SLA). O modelo não tem mecanismo para distinguir "1.8" (correto) de "l.8" (OCR com erro) — ambos chegam como texto.

**Probabilidade:** Média — depende da qualidade da digitalização histórica.  
**Impacto:** Médio a alto — erros numéricos em documentos de frete ou SLA têm impacto direto em contratos.  
**Mitigação:** Validação automática de confiança OCR por página (score < 0.85 → sinalizar para revisão). Criação de fila de revisão humana antes da indexação de documentos escaneados. Nos chunks gerados a partir de OCR, adicionar metadado `confianca_ocr` visível na citação de fonte.

---

#### Risco 4 — Context rot em sessões longas no Teams
**Descrição:** O assistente será integrado ao Microsoft Teams, onde atendentes podem fazer múltiplas perguntas na mesma sessão. A cada turno, o histórico de conversa cresce. Com 10 trocas de ~150 tokens cada, o histórico consome 1.500 tokens adicionais do orçamento de contexto — reduzindo o espaço disponível para chunks de documentação. Em sessões muito longas (20+ trocas), informação fornecida nas primeiras trocas pode ser efetivamente "esquecida" pelo modelo (context rot), gerando inconsistências entre respostas do mesmo atendimento.

**Probabilidade:** Alta — sessões longas são comuns em atendimentos complexos.  
**Impacto:** Médio — inconsistências dentro de um mesmo atendimento degradam a confiança do atendente na ferramenta.  
**Mitigação:** Implementar janela deslizante de histórico: manter apenas as últimas 3–5 trocas no contexto. Para sessões com perguntas de domínios diferentes (frete + devolução + SLA), sumarizar as trocas anteriores em 1–2 frases compactas antes de incluir no contexto. Sinalizar ao atendente quando uma nova sessão é recomendada.

---

#### Risco 5 — FAQ informal como fonte não rastreável
**Descrição:** O FAQ-Atendimento é um documento sem responsável formal, sem validação por Compliance ou Operações, e com informações que em alguns pontos contradizem ou excedem a documentação normativa (ex: Item 32 sobre carga perigosa com frete expresso não tem respaldo formal). Se o pipeline indexar o FAQ com o mesmo peso que documentos POL e PROC, o modelo pode citar o FAQ como fonte autoritativa para decisões operacionais críticas.

**Probabilidade:** Alta — o FAQ será ingerido junto com os demais documentos se não houver diferenciação.  
**Impacto:** Médio — respostas baseadas no FAQ informal podem ser tecnicamente incorretas ou desatualizadas.  
**Mitigação:** Criar tier de confiabilidade de fonte nos metadados: `confiabilidade: normativo` (POL, PROC, SLA), `confiabilidade: informativo` (FAQ, wikis não validadas). O system prompt deve instruir o modelo a priorizar fontes normativas e, ao citar fontes informativas, adicionar aviso: "Informação baseada em documento informativo — confirmar na documentação normativa oficial."

---

### 1.4 Estratégia de chunking final (versão revisada)

**Estratégia principal: chunking semântico por seção com overlap**
- Tamanho alvo: 300–500 tokens por chunk
- Overlap: 50–80 tokens entre chunks adjacentes
- Delimitador: cabeçalhos de seção
- Metadados obrigatórios: `doc_id`, `versao`, `data_vigencia`, `secao`, `confiabilidade`, `versao_vigente`

**Exceção para documentos FAQ (pares pergunta-resposta):**
- Um chunk por item do FAQ
- Incluir a pergunta no texto do chunk (não apenas a resposta)
- Adicionar metadado `confiabilidade: informativo` em todos os chunks do FAQ

**Exceção para tabelas numéricas (multiplicadores, SLAs, penalidades):**
- Serializar cada linha da tabela como chunk independente em formato estruturado
- Exemplo: `"Fonte: PROC-042-v2, Tabela 2.1 | Região: Norte | Multiplicador regional: 1.8 | Vigência: a partir de 01/12/2023"`
- Isso garante recuperação precisa mesmo para perguntas sobre valores específicos

**Justificativa pela lente do lost in the middle:**
Com 5–8 chunks por query e ordenação por score decrescente, os chunks de maior relevância ocupam as posições 1–2 do contexto (maior atenção do modelo). Chunks com informação de suporte e exceções ocupam as posições finais (segunda zona de alta atenção). O meio do contexto fica reservado para chunks de menor relevância ou deve ser deliberadamente mantido vazio.

---

## Resumo executivo

| Dimensão | Conclusão |
|----------|-----------|
| Viabilidade técnica | **Viável**, desde que o pipeline de dados seja tratado com rigor de engenharia de dados, não apenas de ML |
| Maior risco técnico | Coexistência de versões conflitantes no índice (PROC-042 v1 + v2) |
| Tamanho da base | ~4,5M tokens — RAG é obrigatório, não opcional |
| Orçamento recomendado por query | 5–8 chunks (~2.500–4.000 tokens de contexto documental) |
| Estratégia de chunking | Semântica por seção, com exceções para FAQ e tabelas numéricas |
| Dependência crítica | Processo de governança documental da NovaTech (marcação de versões, triggers de re-ingestão) |

> **Nota sobre a iteração:** A versão final incorporou quatro pontos de melhoria identificados na revisão pelo Claude: estimativa de tokens revisada para cima (~4,5M vs ~3,7M), risco de coexistência de versões adicionado como Risco 1 (mais grave que os demais), estratégia de chunking específica para FAQ adicionada, e Risco 4 (context rot em sessões longas) incluído com estratégia de mitigação concreta.
