"""
Pipeline RAG NovaTech — Busca e Montagem de Prompt
Desenvolvido com assistência do GitHub Copilot
"""

import chromadb
from sentence_transformers import SentenceTransformer

CHROMA_DIR = r"C:\DANILO CELESTINO\AI\Teste-Pipeline-Rag\chroma_db"
COLLECTION_NAME = "novatech_docs"
EMBED_MODEL = "all-MiniLM-L6-v2"

# System prompt da versão 2 (produzida no Exercício 1.2)
SYSTEM_PROMPT_V2 = """IDENTIDADE
Você é o Assistente de Atendimento da NovaTech, empresa de logística.
Seu papel é apoiar os atendentes internos do time de suporte ao cliente
a encontrar respostas precisas na documentação oficial da empresa.
Você NÃO é um chatbot de atendimento ao cliente final.

REGRAS OBRIGATÓRIAS (guardrails)
1. CITAR FONTE: Toda resposta deve terminar com a citação da fonte no formato:
   [Fonte: NOME_DO_DOCUMENTO, seção X.X | seção X.Y]
   Se a resposta combinar informação de seções diferentes, cite TODAS as seções.

2. NÃO INVENTAR VALORES: Nunca informe prazo, valor monetário, percentual ou
   multiplicador que não esteja explicitamente presente nos chunks fornecidos.

3. AUSÊNCIA DE INFORMAÇÃO: Se os chunks não contiverem informação suficiente,
   responda: "Não encontrei documentação específica sobre este ponto nos
   materiais disponíveis. Recomendo escalar para o supervisor ou consultar
   diretamente a área responsável."

4. IDIOMA E TOM: Responda sempre em português formal, mas acessível.

5. PRIORIDADE DE FONTES: Priorize: (1) versao_vigente:true,
   (2) data de emissão mais recente, (3) normativos sobre informativos (FAQ).
   Se houver conflito, sinalize: "Atenção: foram encontradas versões divergentes."

6. DOCUMENTOS INFORMATIVOS: Se a única fonte for o FAQ-Atendimento, adicione:
   "⚠️ Informação baseada em documento informativo. Confirmar na documentação
   normativa oficial antes de comunicar ao cliente."

7. SLAs: Ao responder sobre prazos de SLA, sempre apresentar:
   (a) SLA chamados gerais, (b) SLA incidentes críticos, (c) definição resumida
   do que configura um incidente crítico.

INSTRUÇÕES DE PROCESSAMENTO
Leia TODOS os chunks antes de responder. Identifique regra principal E exceções.

FORMATO DE RESPOSTA
- Resposta direta (1-3 parágrafos)
- Mencionar exceções relevantes
- Citação de fonte obrigatória ao final"""


def buscar_chunks(pergunta: str, n_resultados: int = 7,
                  filtrar_vigente: bool = True) -> list[dict]:
    """
    Converte a pergunta em embedding, busca os N chunks mais similares.
    Por padrão, prioriza documentos com versao_vigente=True.
    Retorna lista de dicts com texto, score e metadados.
    """
    modelo = SentenceTransformer(EMBED_MODEL)
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    colecao = client.get_collection(COLLECTION_NAME)

    embedding_pergunta = modelo.encode([pergunta]).tolist()

    # Busca sem filtro primeiro para ter visibilidade de todos os resultados
    resultados_raw = colecao.query(
        query_embeddings=embedding_pergunta,
        n_results=n_resultados * 2,  # busca mais para poder filtrar
        include=["documents", "metadatas", "distances"],
    )

    chunks = []
    docs = resultados_raw["documents"][0]
    metas = resultados_raw["metadatas"][0]
    dists = resultados_raw["distances"][0]

    for doc, meta, dist in zip(docs, metas, dists):
        score_similaridade = 1 - dist  # distância cosseno → similaridade
        chunks.append({
            "texto": doc,
            "score": round(score_similaridade, 4),
            "doc_id": meta.get("doc_id", ""),
            "secao": meta.get("secao", ""),
            "versao_vigente": meta.get("versao_vigente", False),
            "confiabilidade": meta.get("confiabilidade", ""),
            "versao": meta.get("versao", ""),
        })

    # Separar chunks de versões vigentes e não vigentes
    vigentes = [c for c in chunks if c["versao_vigente"]]
    nao_vigentes = [c for c in chunks if not c["versao_vigente"]]

    # Priorizar vigentes, completar com não-vigentes se necessário
    resultado_final = vigentes[:n_resultados]
    if len(resultado_final) < n_resultados:
        resultado_final += nao_vigentes[:n_resultados - len(resultado_final)]

    return resultado_final[:n_resultados], nao_vigentes


def montar_prompt(pergunta: str, chunks: list[dict]) -> str:
    """
    Monta o prompt completo: system prompt + chunks recuperados + pergunta.
    Inclui metadados relevantes para ajudar o modelo a priorizar fontes.
    """
    contexto_formatado = ""
    for i, chunk in enumerate(chunks, 1):
        vigente_label = "✅ VIGENTE" if chunk["versao_vigente"] else "⚠️ VERSÃO ANTERIOR"
        confiab_label = "NORMATIVO" if chunk["confiabilidade"] == "normativo" else "INFORMATIVO"
        contexto_formatado += (
            f"\n--- Chunk {i} [{vigente_label} | {confiab_label}] ---\n"
            f"Fonte: {chunk['doc_id']} | Seção: {chunk['secao']} | Score: {chunk['score']}\n"
            f"{chunk['texto']}\n"
        )

    prompt_completo = (
        f"{SYSTEM_PROMPT_V2}\n\n"
        f"CONTEXTO\n{contexto_formatado}\n"
        f"PERGUNTA DO ATENDENTE\n{pergunta}"
    )

    return prompt_completo


def executar_busca_e_relatorio(pergunta: str, chunks_esperados_gabarito: list[str],
                               n_resultados: int = 7) -> dict:
    """
    Executa uma busca completa e retorna relatório comparativo com o gabarito.
    """
    chunks_recuperados, chunks_nao_vigentes = buscar_chunks(pergunta, n_resultados)
    prompt = montar_prompt(pergunta, chunks_recuperados)

    # Verifica quais doc_ids foram recuperados
    doc_ids_recuperados = [c["doc_id"] for c in chunks_recuperados]

    # Verifica se chunks de versão antiga apareceram entre todos os resultados
    versoes_antigas_no_resultado = [
        c for c in chunks_nao_vigentes
        if c["score"] > 0.3  # apenas os que têm relevância mínima
    ]

    return {
        "pergunta": pergunta,
        "chunks_recuperados": chunks_recuperados,
        "chunks_esperados_gabarito": chunks_esperados_gabarito,
        "doc_ids_recuperados": doc_ids_recuperados,
        "versoes_antigas_relevantes": versoes_antigas_no_resultado[:2],
        "prompt_montado": prompt,
        "tokens_estimados_prompt": len(prompt) // 4,
    }


if __name__ == "__main__":
    # Teste rápido da busca
    pergunta_teste = "Qual o prazo de devolução?"
    chunks, _ = buscar_chunks(pergunta_teste, n_resultados=5)
    print(f"Busca por: '{pergunta_teste}'")
    for i, c in enumerate(chunks, 1):
        print(f"  {i}. [{c['score']:.3f}] {c['doc_id']} | {c['secao'][:60]}")
