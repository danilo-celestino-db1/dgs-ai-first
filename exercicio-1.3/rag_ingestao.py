"""
Pipeline RAG NovaTech — Script de Ingestão
Desenvolvido com assistência do GitHub Copilot

Estratégia de chunking: semântico por seção, com exceção para FAQ (por item)
e exceção para tabelas numéricas (linha a linha).
"""

import re
import json
import os
import chromadb
from sentence_transformers import SentenceTransformer

# ─── Configuração ───────────────────────────────────────────────────────────
DOCS_DIR = "C:\DANILO CELESTINO\AI\Teste-Pipeline-Rag\docs"
CHROMA_DIR = "C:\DANILO CELESTINO\AI\Teste-Pipeline-Rag\chroma_db"
COLLECTION_NAME = "novatech_docs"
EMBED_MODEL = "all-MiniLM-L6-v2"
CHUNK_MAX_TOKENS = 500   # aprox. 375 palavras
CHUNK_OVERLAP = 60       # aprox. 45 palavras de overlap

# Metadados por documento (confiabilidade + vigência)
DOC_METADATA = {
    "POL-001-politica-devolucao.md": {
        "doc_id": "POL-001",
        "versao": "3.1",
        "data_vigencia": "2024-01-15",
        "confiabilidade": "normativo",
        "versao_vigente": True,
        "tipo": "politica",
    },
    "PROC-042-frete-especial-v1.md": {
        "doc_id": "PROC-042-v1",
        "versao": "1.0",
        "data_vigencia": "2023-03-03",
        "confiabilidade": "normativo",
        "versao_vigente": False,  # supersedida pela v2 após 01/12/2023
        "tipo": "procedimento",
    },
    "PROC-042-v2-frete-especial-revisado.md": {
        "doc_id": "PROC-042-v2",
        "versao": "2.0",
        "data_vigencia": "2023-11-10",
        "confiabilidade": "normativo",
        "versao_vigente": True,
        "tipo": "procedimento",
    },
    "SLA-2024-tabela-sla-clientes.md": {
        "doc_id": "SLA-2024",
        "versao": "2024.1",
        "data_vigencia": "2024-01-02",
        "confiabilidade": "normativo",
        "versao_vigente": True,
        "tipo": "sla",
    },
    "FAQ-atendimento.md": {
        "doc_id": "FAQ-Atendimento",
        "versao": "nao-controlada",
        "data_vigencia": "desconhecida",
        "confiabilidade": "informativo",
        "versao_vigente": True,
        "tipo": "faq",
    },
}

DOCS_PARA_INGERIR = list(DOC_METADATA.keys())


# ─── Funções de chunking ─────────────────────────────────────────────────────

def estimar_tokens(texto: str) -> int:
    """Estimativa simples: 1 token ≈ 4 caracteres (aproximação para PT-BR)."""
    return len(texto) // 4


def chunk_por_secao(texto: str, doc_meta: dict, nome_arquivo: str) -> list[dict]:
    """
    Estratégia principal: divide o texto nos cabeçalhos markdown (##, ###).
    Cada seção vira um chunk. Seções muito longas são subdivididas com overlap.
    """
    chunks = []
    # Divide nos cabeçalhos de nível 2 e 3
    secoes = re.split(r'\n(?=#{2,3} )', texto)

    for secao in secoes:
        if not secao.strip():
            continue

        # Extrai o título da seção
        linhas = secao.strip().split('\n')
        titulo_secao = linhas[0].strip('#').strip() if linhas else "Sem título"

        tokens = estimar_tokens(secao)

        if tokens <= CHUNK_MAX_TOKENS:
            # Seção cabe em um único chunk
            chunks.append({
                "texto": secao.strip(),
                "secao": titulo_secao,
                **doc_meta,
                "fonte_arquivo": nome_arquivo,
            })
        else:
            # Seção muito longa: subdividir por parágrafo com overlap
            paragrafos = secao.split('\n\n')
            buffer = ""
            buffer_anterior = ""

            for paragrafo in paragrafos:
                candidato = buffer + "\n\n" + paragrafo if buffer else paragrafo
                if estimar_tokens(candidato) <= CHUNK_MAX_TOKENS:
                    buffer = candidato
                else:
                    if buffer:
                        chunks.append({
                            "texto": buffer.strip(),
                            "secao": titulo_secao,
                            **doc_meta,
                            "fonte_arquivo": nome_arquivo,
                        })
                        # Overlap: começa o próximo chunk com o último parágrafo
                        palavras_overlap = buffer.split()[-CHUNK_OVERLAP:]
                        buffer_anterior = " ".join(palavras_overlap)
                    buffer = buffer_anterior + "\n\n" + paragrafo

            if buffer.strip():
                chunks.append({
                    "texto": buffer.strip(),
                    "secao": titulo_secao,
                    **doc_meta,
                    "fonte_arquivo": nome_arquivo,
                })

    return chunks


def chunk_faq_por_item(texto: str, doc_meta: dict, nome_arquivo: str) -> list[dict]:
    """
    Estratégia FAQ: um chunk por item (### Item N).
    Inclui a pergunta no texto do chunk para maximizar correspondência semântica.
    Adiciona aviso de documento informal no texto.
    """
    chunks = []
    # Divide nos itens do FAQ (### Item N ou **Item N**)
    itens = re.split(r'\n(?=###\s+Item\s+\d+)', texto)

    for item in itens:
        if not item.strip() or not re.search(r'Item\s+\d+', item):
            continue

        texto_com_aviso = item.strip() + \
            "\n\n[ATENÇÃO: Este item é do FAQ informal. " \
            "Confirmar nas políticas e procedimentos oficiais (POL/PROC/SLA).]"

        # Extrai número do item
        match = re.search(r'Item\s+(\d+)', item)
        num_item = match.group(1) if match else "?"

        chunks.append({
            "texto": texto_com_aviso,
            "secao": f"FAQ Item {num_item}",
            **doc_meta,
            "fonte_arquivo": nome_arquivo,
        })

    return chunks


def chunk_tabela_linha_a_linha(secao_texto: str, doc_meta: dict,
                               nome_arquivo: str, secao_nome: str) -> list[dict]:
    """
    Estratégia de tabelas numéricas: cada linha da tabela vira um chunk próprio.
    Garante recuperação precisa para perguntas sobre valores específicos.
    """
    chunks = []
    linhas = secao_texto.strip().split('\n')
    cabecalho = None

    for linha in linhas:
        if '|' not in linha:
            continue
        if re.match(r'\s*\|[-\s|]+\|', linha):
            # Linha separadora da tabela markdown
            continue

        colunas = [c.strip() for c in linha.split('|') if c.strip()]

        if cabecalho is None:
            cabecalho = colunas
            continue

        # Monta o texto do chunk: "Coluna1: Valor1 | Coluna2: Valor2 ..."
        pares = []
        for i, val in enumerate(colunas):
            if i < len(cabecalho):
                pares.append(f"{cabecalho[i]}: {val}")

        texto_chunk = " | ".join(pares) + f" | Fonte: {doc_meta['doc_id']}, {secao_nome}"

        chunks.append({
            "texto": texto_chunk,
            "secao": secao_nome,
            **doc_meta,
            "fonte_arquivo": nome_arquivo,
            "tipo_chunk": "linha_tabela",
        })

    return chunks


def processar_documento(caminho: str, nome_arquivo: str) -> list[dict]:
    """Lê um documento e aplica a estratégia de chunking correta para seu tipo."""
    with open(caminho, 'r', encoding='utf-8') as f:
        texto = f.read()

    doc_meta = DOC_METADATA[nome_arquivo]

    if doc_meta["tipo"] == "faq":
        return chunk_faq_por_item(texto, doc_meta, nome_arquivo)

    # Para documentos normativos: chunking por seção + tratamento especial de tabelas
    chunks_secao = chunk_por_secao(texto, doc_meta, nome_arquivo)
    chunks_finais = []

    for chunk in chunks_secao:
        # Verifica se o chunk contém uma tabela com dados numéricos relevantes
        tem_tabela_numerica = (
            '|' in chunk["texto"] and
            any(c in chunk["texto"] for c in ['1.', '2.', '3.', '4.', '5.', '6.', '7.', '8.', '9.'])
        )

        if tem_tabela_numerica and doc_meta["tipo"] in ("procedimento", "sla"):
            # Adiciona o chunk de seção completo E os chunks de linha
            chunks_finais.append(chunk)
            chunks_linha = chunk_tabela_linha_a_linha(
                chunk["texto"], doc_meta, nome_arquivo, chunk["secao"]
            )
            chunks_finais.extend(chunks_linha)
        else:
            chunks_finais.append(chunk)

    return chunks_finais


# ─── Ingestão no ChromaDB ────────────────────────────────────────────────────

def ingerir_documentos():
    print("=== Pipeline RAG NovaTech — Ingestão ===\n")

    # Inicializa modelo de embedding
    print(f"Carregando modelo de embedding: {EMBED_MODEL}")
    modelo = SentenceTransformer(EMBED_MODEL)

    # Inicializa ChromaDB
    client = chromadb.PersistentClient(path=CHROMA_DIR)

    # Remove coleção anterior se existir (re-ingestão limpa)
    try:
        client.delete_collection(COLLECTION_NAME)
        print(f"Coleção '{COLLECTION_NAME}' anterior removida.")
    except Exception:
        pass

    colecao = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"}
    )

    todos_chunks = []

    for nome_arquivo in DOCS_PARA_INGERIR:
        caminho = os.path.join(DOCS_DIR, nome_arquivo)
        if not os.path.exists(caminho):
            print(f"  ⚠️  Arquivo não encontrado: {nome_arquivo}")
            continue

        chunks = processar_documento(caminho, nome_arquivo)
        todos_chunks.extend(chunks)
        print(f"  ✅ {nome_arquivo}: {len(chunks)} chunks gerados")

    print(f"\nTotal de chunks: {len(todos_chunks)}")

    # Gera embeddings e insere no ChromaDB em lotes
    LOTE = 50
    for i in range(0, len(todos_chunks), LOTE):
        lote = todos_chunks[i:i + LOTE]
        textos = [c["texto"] for c in lote]
        ids = [f"chunk_{i + j:04d}" for j in range(len(lote))]

        embeddings = modelo.encode(textos, show_progress_bar=False).tolist()

        # ChromaDB aceita metadados como strings/ints/bools
        metadados = []
        for c in lote:
            meta = {
                "doc_id": c.get("doc_id", ""),
                "versao": str(c.get("versao", "")),
                "data_vigencia": str(c.get("data_vigencia", "")),
                "confiabilidade": c.get("confiabilidade", ""),
                "versao_vigente": bool(c.get("versao_vigente", False)),
                "tipo": c.get("tipo", ""),
                "secao": c.get("secao", ""),
                "fonte_arquivo": c.get("fonte_arquivo", ""),
            }
            metadados.append(meta)

        colecao.add(
            ids=ids,
            embeddings=embeddings,
            documents=textos,
            metadatas=metadados,
        )

    print(f"\n✅ Ingestão concluída. {len(todos_chunks)} chunks indexados no ChromaDB.")
    print(f"   Localização do índice: {CHROMA_DIR}\n")

    # Salva sumário dos chunks para auditoria
    sumario = []
    for i, c in enumerate(todos_chunks):
        sumario.append({
            "id": f"chunk_{i:04d}",
            "doc_id": c.get("doc_id"),
            "secao": c.get("secao"),
            "versao_vigente": c.get("versao_vigente"),
            "confiabilidade": c.get("confiabilidade"),
            "tokens_aprox": estimar_tokens(c["texto"]),
            "preview": c["texto"][:120].replace('\n', ' '),
        })

    with open(os.path.join(os.path.dirname(__file__), "chunks_sumario.json"), "w", encoding="utf-8") as f:
        json.dump(sumario, f, ensure_ascii=False, indent=2)

    print(f"📄 Sumário de chunks salvo")
    return todos_chunks


if __name__ == "__main__":
    ingerir_documentos()
