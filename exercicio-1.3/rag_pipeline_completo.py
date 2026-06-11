"""
Pipeline RAG NovaTech — Implementação completa (ambiente offline)
Estratégia de embedding: TF-IDF com sklearn (substituto ao all-MiniLM-L6-v2
em ambiente sem acesso ao HuggingFace Hub).

Nota de implementação: em produção, substituir TfidfVectorizer por
SentenceTransformer('all-MiniLM-L6-v2') — a interface de busca
(buscar_chunks) permanece idêntica.
"""

import re
import json
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# ─── Metadados de documentos ─────────────────────────────────────────────────
DOC_METADATA = {
    "POL-001-politica-devolucao.md": {
        "doc_id": "POL-001", "versao": "3.1",
        "confiabilidade": "normativo", "versao_vigente": True,
    },
    "PROC-042-frete-especial-v1.md": {
        "doc_id": "PROC-042-v1", "versao": "1.0",
        "confiabilidade": "normativo", "versao_vigente": False,
    },
    "PROC-042-v2-frete-especial-revisado.md": {
        "doc_id": "PROC-042-v2", "versao": "2.0",
        "confiabilidade": "normativo", "versao_vigente": True,
    },
    "SLA-2024-tabela-sla-clientes.md": {
        "doc_id": "SLA-2024", "versao": "2024.1",
        "confiabilidade": "normativo", "versao_vigente": True,
    },
    "FAQ-atendimento.md": {
        "doc_id": "FAQ-Atendimento", "versao": "informal",
        "confiabilidade": "informativo", "versao_vigente": True,
    },
}
DOCS_DIR = "C:\DANILO CELESTINO\AI\Teste-Pipeline-Rag\docs"

# ─── Chunking ─────────────────────────────────────────────────────────────────
def chunk_por_secao(texto, meta, arquivo):
    chunks = []
    secoes = re.split(r'\n(?=#{2,4} )', texto)
    for sec in secoes:
        sec = sec.strip()
        if not sec: continue
        titulo = sec.split('\n')[0].lstrip('#').strip()
        chunks.append({"texto": sec, "secao": titulo, **meta, "arquivo": arquivo})
    return chunks

def chunk_faq(texto, meta, arquivo):
    chunks = []
    itens = re.split(r'\n(?=###\s+Item\s+\d+)', texto)
    for item in itens:
        if not item.strip() or 'Item' not in item: continue
        m = re.search(r'Item\s+(\d+)', item)
        num = m.group(1) if m else "?"
        aviso = "\n[ATENÇÃO: Documento informativo — confirmar nas POL/PROC/SLA oficiais]"
        chunks.append({
            "texto": item.strip() + aviso,
            "secao": f"FAQ Item {num}", **meta, "arquivo": arquivo
        })
    return chunks

def processar_docs():
    import os
    todos = []
    for arq, meta in DOC_METADATA.items():
        path = f"{DOCS_DIR}/{arq}"
        if not os.path.exists(path): continue
        with open(path, encoding='utf-8') as f:
            texto = f.read()
        if meta["doc_id"] == "FAQ-Atendimento":
            chunks = chunk_faq(texto, meta, arq)
        else:
            chunks = chunk_por_secao(texto, meta, arq)
        todos.extend(chunks)
    return todos

# ─── Índice TF-IDF ────────────────────────────────────────────────────────────
class IndiceRAG:
    def __init__(self):
        self.chunks = []
        self.vetorizador = None
        self.matriz = None

    def construir(self, chunks):
        self.chunks = chunks
        textos = [c["texto"] for c in chunks]
        self.vetorizador = TfidfVectorizer(
            max_features=3000,
            ngram_range=(1, 2),
            sublinear_tf=True,
            min_df=1,
        )
        self.matriz = self.vetorizador.fit_transform(textos)
        return self

    def buscar(self, pergunta, n=7, apenas_vigente=True):
        vec_q = self.vetorizador.transform([pergunta])
        scores = cosine_similarity(vec_q, self.matriz)[0]

        resultados = []
        for i, score in enumerate(scores):
            c = self.chunks[i]
            resultados.append({
                "score": round(float(score), 4),
                "texto": c["texto"],
                "doc_id": c["doc_id"],
                "secao": c["secao"],
                "versao_vigente": c["versao_vigente"],
                "confiabilidade": c["confiabilidade"],
                "versao": c["versao"],
            })

        # Ordena por score
        resultados.sort(key=lambda x: x["score"], reverse=True)

        # Separa vigentes de não-vigentes
        vigentes = [r for r in resultados if r["versao_vigente"]]
        antigos = [r for r in resultados if not r["versao_vigente"] and r["score"] > 0.05]

        final = vigentes[:n]
        if len(final) < 3:
            final += antigos[:3 - len(final)]

        return final, antigos[:3]

# ─── Montagem de prompt ───────────────────────────────────────────────────────
SYSTEM_PROMPT = """IDENTIDADE
Você é o Assistente de Atendimento da NovaTech. Seu papel é apoiar
atendentes internos a encontrar respostas precisas na documentação oficial.

GUARDRAILS
1. Citar fonte: [Fonte: DOC, seção X.X]
2. Nunca inventar prazos, valores ou multiplicadores
3. Se não encontrar: "Não encontrei documentação específica sobre este ponto."
4. Português formal
5. Prioridade: versao_vigente:true > mais recente > normativo > informativo
6. FAQ: adicionar aviso de documento informativo
7. SLA: sempre apresentar chamados gerais + incidentes críticos + definição

INSTRUÇÕES: Leia todos os chunks antes de responder. Mencione exceções relevantes."""

def montar_prompt(pergunta, chunks):
    ctx = ""
    for i, c in enumerate(chunks, 1):
        vig = "VIGENTE" if c["versao_vigente"] else "VERSÃO ANTIGA"
        conf = c["confiabilidade"].upper()
        ctx += (f"\n--- Chunk {i} [{vig}|{conf}] ---\n"
                f"Fonte: {c['doc_id']} | Seção: {c['secao']} | Score:{c['score']}\n"
                f"{c['texto'][:600]}\n")
    return f"{SYSTEM_PROMPT}\n\nCONTEXTO\n{ctx}\nPERGUNTA DO ATENDENTE\n{pergunta}"

# ─── Testes ───────────────────────────────────────────────────────────────────
CASOS_TESTE = [
    {
        "id": "T01", "pergunta": "Qual o prazo de devolução?",
        "doc_ids_esperados": ["POL-001"],
        "descricao": "Prazo geral — POL-001 seções 3.1 e 3.2",
        "resposta_esperada_contem": ["7 dias úteis", "perigosa"],
    },
    {
        "id": "T02", "pergunta": "Posso devolver carga perigosa?",
        "doc_ids_esperados": ["POL-001"],
        "descricao": "Exceção carga perigosa — resposta correta: NÃO pelo processo padrão",
        "resposta_esperada_contem": ["não", "perigosa", "4500"],
    },
    {
        "id": "T03", "pergunta": "Qual o SLA do cliente Gold?",
        "doc_ids_esperados": ["SLA-2024"],
        "descricao": "SLA Gold — 2h/24h geral, 30min/4h crítico",
        "resposta_esperada_contem": ["Gold", "24", "4h"],
    },
    {
        "id": "T04", "pergunta": "Qual o multiplicador de frete para o Sudeste?",
        "doc_ids_esperados": ["PROC-042-v2"],
        "descricao": "Multiplicador Sudeste — correto: 1.1 (v2), incorreto: 1.0 (v1)",
        "resposta_esperada_contem": ["Sudeste", "1.1"],
    },
    {
        "id": "T05", "pergunta": "Frete para 600kg para Manaus região Norte",
        "doc_ids_esperados": ["PROC-042-v2"],
        "descricao": "Frete especial Norte 600kg — mult 1.8, fator peso 1.0 (v2)",
        "resposta_esperada_contem": ["Norte", "1.8", "1.0"],
    },
]

def executar_testes(indice):
    print("=" * 70)
    print("PIPELINE RAG NOVATECH — 5 TESTES CONTRA GABARITO (ANEXO B)")
    print("=" * 70)

    relatorio = []

    for caso in CASOS_TESTE:
        print(f"\n{'─'*70}")
        print(f"[{caso['id']}] {caso['pergunta']}")
        print(f"    → {caso['descricao']}")

        chunks_rec, antigos = indice.buscar(caso["pergunta"], n=6)

        # Chunks recuperados
        print(f"\n  Chunks recuperados (top {len(chunks_rec)}):")
        for i, c in enumerate(chunks_rec, 1):
            vig = "✅" if c["versao_vigente"] else "⚠️ANTIGA"
            conf = "norm" if c["confiabilidade"] == "normativo" else "info"
            secao_curta = c["secao"][:52]
            print(f"    {i}. [{c['score']:.3f}] {vig}[{conf}] {c['doc_id']} | {secao_curta}")

        # Avaliação de retrieval
        doc_ids_rec = list(dict.fromkeys(c["doc_id"] for c in chunks_rec))
        esperados = caso["doc_ids_esperados"]
        acertos = [d for d in esperados if d in doc_ids_rec]
        retrieval_ok = len(acertos) == len(esperados)

        # Contaminação: versão antiga com score relevante
        contaminacao = [a for a in antigos if a["score"] > 0.08]
        tem_contaminacao = len(contaminacao) > 0

        print(f"\n  Doc IDs esperados : {esperados}")
        print(f"  Doc IDs recuperados: {doc_ids_rec}")
        print(f"  Retrieval correto  : {'✅' if retrieval_ok else '❌'}")
        if tem_contaminacao:
            nomes = [f"{c['doc_id']}(score={c['score']:.3f})" for c in contaminacao]
            print(f"  ⚠️  Contaminação versão antiga: {nomes}")
        else:
            print(f"  Contaminação      : ✅ Nenhuma")

        # Monta e exibe o prompt
        prompt = montar_prompt(caso["pergunta"], chunks_rec[:5])
        tokens_est = len(prompt) // 4
        print(f"\n  Tokens estimados do prompt: ~{tokens_est}")
        print(f"  [Prompt montado — a ser enviado ao LLM via Claude chat]")

        # Status final
        status = "✅ APROVADO" if (retrieval_ok and not tem_contaminacao) else "❌ ATENÇÃO"
        print(f"  Status: {status}")

        relatorio.append({
            "id": caso["id"],
            "pergunta": caso["pergunta"],
            "doc_ids_esperados": esperados,
            "doc_ids_recuperados": doc_ids_rec,
            "retrieval_correto": retrieval_ok,
            "tem_contaminacao": tem_contaminacao,
            "contaminacao_detalhes": [f"{c['doc_id']} score={c['score']:.3f}" for c in contaminacao],
            "top3": [{"doc_id": c["doc_id"], "score": c["score"], "secao": c["secao"]}
                     for c in chunks_rec[:3]],
            "tokens_prompt": tokens_est,
            "status": status,
        })

    # Resumo
    aprovados = sum(1 for r in relatorio if r["retrieval_correto"] and not r["tem_contaminacao"])
    print(f"\n{'='*70}")
    print(f"RESULTADO GERAL: {aprovados}/{len(CASOS_TESTE)} testes aprovados")
    print("=" * 70)
    return relatorio


# ─── Main ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Processando documentos...")
    chunks = processar_docs()
    print(f"Total de chunks gerados: {len(chunks)}")

    # Distribuição por documento
    from collections import Counter
    dist = Counter(c["doc_id"] for c in chunks)
    for doc_id, qtd in sorted(dist.items()):
        vigente = next((c["versao_vigente"] for c in chunks if c["doc_id"] == doc_id), None)
        tag = "✅" if vigente else "⚠️"
        print(f"  {tag} {doc_id}: {qtd} chunks")

    print("\nConstruindo índice TF-IDF...")
    indice = IndiceRAG().construir(chunks)
    print("Índice construído.")

    relatorio = executar_testes(indice)

    # Salva relatorio JSON
    with open(os.path.join(os.path.dirname(__file__), "chunks_sumario.json"), "w", encoding="utf-8") as f:
        json.dump(relatorio, f, ensure_ascii=False, indent=2)

    print(f"\n📄 Relatório salvo")
