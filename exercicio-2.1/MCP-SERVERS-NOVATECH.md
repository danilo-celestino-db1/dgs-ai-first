# Servidores MCP — NovaTech Assistant

> Documento de referência do setup MCP (Model Context Protocol) local e gratuito do projeto.
> Mapeia cada **necessidade do projeto** para um **reference server** oficial, descrevendo o que
> cada servidor expõe (Tools, Resources, Prompts), quem o consome e qual escopo recebe,
> com justificativa explícita de least privilege para cada instância.
> Nenhum serviço pago ou externo é utilizado — tudo roda localmente via `npx`/`uvx`.

---

## 1. Conceito

MCP (Model Context Protocol) padroniza como modelos de IA se conectam a ferramentas externas.
Um MCP server expõe três tipos de capacidade:

- **Tools** — ações que o agente pode invocar (ler arquivo, escrever arquivo, consultar histórico Git, gravar memória).
- **Resources** — dados somente leitura acessíveis como URIs (`file:///...`), referenciáveis sem chamada de tool.
- **Prompts** — templates reutilizáveis que o servidor oferece ao cliente.

Servers rodam localmente — não precisam de nenhum serviço na nuvem. Neste projeto, quatro
reference servers substituem integrações que seriam pagas ou externas em produção
(Confluence, Azure AI Search, GitHub remoto).

---

## 2. Visão geral do mapeamento

| Necessidade do projeto | Servidor | Tipo de acesso | Escopo |
|---|---|---|---|
| Código, specs e skills (ler/escrever) | `filesystem-workspace` | Tools + Resources | `./src`, `./specs`, `./skills`, `./prompts` |
| Documentação de negócio NovaTech (ler) | `filesystem-sources` | Resources | `./docs/novatech` |
| Corpus de retrieval (ler) | `filesystem-sources` | Resources | `./data/retrieval-corpus` |
| Histórico e branches do repositório | `git` | Tools | `.` (raiz do repo) |
| Memória persistente de decisões | `memory` | Tools | knowledge graph local |
| Validar o cliente MCP (onboarding) | `everything` | Tools + Resources + Prompts | n/a |

**Decisão de design:** o `filesystem` é dividido em **duas instâncias separadas** — `filesystem-workspace`
(leitura+escrita sobre o código do projeto) e `filesystem-sources` (leitura das fontes de negócio e corpus).
A separação por processo é a principal barreira: tools de escrita do `filesystem-workspace`
fisicamente não alcançam as pastas de `filesystem-sources` porque são processos distintos com
allowlists distintas.

---

## 3. `filesystem-workspace`

**Pacote:** `@modelcontextprotocol/server-filesystem`
**Propósito:** acesso de leitura e escrita às pastas de desenvolvimento do projeto.

### Tools expostas

| Tool | Função |
|---|---|
| `read_file` | Lê o conteúdo completo de um arquivo. |
| `read_multiple_files` | Lê vários arquivos numa única chamada. |
| `write_file` | Cria ou sobrescreve um arquivo. |
| `edit_file` | Aplica edições cirúrgicas (estilo diff/patch). |
| `create_directory` | Cria diretório, incluindo intermediários. |
| `list_directory` | Lista arquivos e pastas em um caminho. |
| `directory_tree` | Retorna a árvore completa de um diretório. |
| `move_file` | Move ou renomeia arquivo/pasta. |
| `search_files` | Busca recursiva por nome com suporte a glob. |
| `get_file_info` | Retorna metadados sem ler conteúdo. |
| `list_allowed_directories` | Lista as pastas autorizadas para esta instância. |

### Resources expostos

Cada arquivo nas pastas autorizadas é exposto como resource com URI `file:///caminho/absoluto/arquivo`.
O agente pode referenciar esses URIs diretamente para leitura passiva.

### Escopo recebido e justificativa de least privilege

```
./src       — código-fonte (endpoints, services, pipeline, bot, web)
./specs     — especificações SDD (requirements, plan, tasks)
./skills    — skills do projeto (foundation, domain, artifact)
./prompts   — system prompt versionado e changelog
```

**O que ficou fora (deliberadamente):**

| Pasta excluída | Motivo |
|---|---|
| `./docs/novatech` | Fontes de negócio — atendidas pela instância `filesystem-sources` |
| `./data/retrieval-corpus` | Corpus de RAG — atendido pela instância `filesystem-sources` |
| `./tests` | Testes não precisam ser gerados por agente nesta fase |
| `./infra` | Bicep de infraestrutura — mudanças exigem aprovação humana explícita |
| `./.github` | Pipelines de CI/CD — fora do escopo de geração de artefatos |
| `.` (raiz) | Nunca expor a raiz; exporia `.env`, segredos e todos os diretórios acima |

### Quem consome

Agente de código (geração de endpoints, componentes React, tasks, skills).

---

## 4. `filesystem-sources`

**Pacote:** `@modelcontextprotocol/server-filesystem`
**Propósito:** acesso de leitura às fontes de negócio e ao corpus de RAG — substitui Confluence
e Azure AI Search no ambiente local.

### Tools expostas

As mesmas 11 tools do `filesystem`, porém sobre um escopo exclusivamente de leitura por
**isolamento de instância** — as tools de escrita (`write_file`, `edit_file`, etc.) existem no
processo, mas o processo não recebe nenhuma pasta de escrita em seus argumentos.
Para enforcement real em nível de SO, aplicar:

```bash
# Windows — negar escrita ao processo npx nessas pastas
icacls ".\docs\novatech" /deny "NT AUTHORITY\Authenticated Users:(W)"
icacls ".\data\retrieval-corpus" /deny "NT AUTHORITY\Authenticated Users:(W)"
```

### Escopo recebido e justificativa

```
./docs/novatech          — documentação formal da NovaTech (Anexo A)
./data/retrieval-corpus  — chunks extraídos pelo pipeline de RAG (Anexo B)
```

**Separação de instância como principal controle:** um agente que opera com `filesystem-workspace`
não tem acesso às pastas de `filesystem-sources` porque são dois processos distintos com
allowlists distintas. Mesmo que receba uma instrução injetada via chunk para "escrever no corpus",
não há caminho — o processo simplesmente não enxerga essas pastas.

### Quem consome

Agente de consulta (responder perguntas sobre SLAs, frete, devoluções durante desenvolvimento e testes).

---

## 5. `git`

**Pacote:** `mcp-server-git` (executado via `uvx`)
**Pré-requisito:** `pip install uv` (ou `pipx install uv`)
**Propósito:** acesso ao histórico de versões, diffs e branches do repositório local — substitui
consultas manuais ao GitHub remoto (que não existe nesta fase).

### Tools expostas

| Tool | Função |
|---|---|
| `git_status` | Estado atual da árvore de trabalho. |
| `git_log` | Histórico de commits. |
| `git_diff` | Diferenças entre commits, branches ou working tree. |
| `git_diff_unstaged` / `git_diff_staged` | Diffs específicos do working tree e da staging area. |
| `git_show` | Conteúdo de um commit específico. |
| `git_blame` | Autoria linha a linha de um arquivo. |
| `git_branch` | Lista e gerencia branches. |
| `git_commit` | Cria um commit — **usar com confirmação manual ativa no cliente**. |
| `git_add` | Adiciona arquivos à staging area. |
| `git_checkout` | Troca de branch. |

### Escopo e risco das tools de escrita

O server recebe `--repository .` (raiz do repositório). Tools de escrita (`git_commit`, `git_add`)
estão disponíveis. Em ambiente de treinamento/desenvolvimento, habilitar o "Default Approvals"
do cliente MCP para que qualquer tool de escrita exija confirmação manual antes de executar.

### Quem consome

Agente de revisão — entender o que mudou, comparar branches, verificar histórico antes de gerar artefato.

---

## 6. `memory`

**Pacote:** `@modelcontextprotocol/server-memory`
**Propósito:** knowledge graph persistente — registra decisões arquiteturais (ADRs), linguagem
ubíqua do domínio e relações entre componentes entre sessões.

### Tools expostas

| Tool | Função |
|---|---|
| `create_entities` | Cria entidades no grafo (ex.: "ADR-0002", "chunker", "query endpoint"). |
| `create_relations` | Cria relações entre entidades. |
| `add_observations` | Anexa fatos a uma entidade existente. |
| `delete_entities` / `delete_relations` / `delete_observations` | Remove elementos do grafo. |
| `read_graph` | Lê o grafo completo. |
| `search_nodes` | Busca nós por termo. |
| `open_nodes` | Abre nós específicos por nome. |

### Exemplos de uso no projeto

```
create_entities  → "ADR-0002: context budget ~4K system + ~8K chunks"
create_entities  → "linguagem-ubiqua: frete-especial = carga acima de 500kg"
create_relations → "query-endpoint depende-de azure-ai-search"
search_nodes     → "frete especial"  →  retorna ADR-0002 e a entidade de linguagem ubíqua
```

### Risco: memória envenenada

O grafo é persistente e mutável. Uma decisão errada ou instrução injetada gravada no grafo
retorna como "verdade" em sessões futuras. Mitigação: revisar periodicamente o conteúdo via
`read_graph` e tratar o grafo como dado mutável, não como fonte de autoridade.

### Variável de ambiente recomendada

```bash
# Fixar o arquivo do grafo dentro do repositório (facilita revisão e versionamento)
set MEMORY_FILE_PATH=./data/memory-graph.json   # Windows
export MEMORY_FILE_PATH=./data/memory-graph.json # Linux/macOS
```

### Quem consome

Todos os agentes — especialmente útil no início de cada sessão para recuperar contexto de
decisões anteriores.

---

## 7. `everything`

**Pacote:** `@modelcontextprotocol/server-everything`
**Propósito:** server de referência/teste. Expõe os três tipos de capacidade MCP (Tools,
Resources e Prompts) para validar que o cliente está corretamente configurado antes de confiar
nos servers reais.

### O que expõe

- **Tools** de demonstração (echo, soma, operações com retorno previsível).
- **Resources** sintéticos (URIs de exemplo para testar listagem e leitura).
- **Prompts** de exemplo (templates que o cliente pode listar e renderizar).

### Escopo

Nenhum. Não acessa o sistema de arquivos do projeto.

### Quem consome

Desenvolvedor durante onboarding — executar primeiro para confirmar que o cliente MCP resolve
e inicia servers antes de testar os servers reais.

---

## 8. Configuração final — `.mcp/mcp.json`

```json
{
  "mcpServers": {
    "filesystem-workspace": {
      "type": "stdio",
      "command": "cmd",
      "args": [
        "/c", "npx", "-y", "@modelcontextprotocol/server-filesystem@latest",
        "./src", "./specs", "./skills", "./prompts"
      ]
    },
    "filesystem-sources": {
      "type": "stdio",
      "command": "cmd",
      "args": [
        "/c", "npx", "-y", "@modelcontextprotocol/server-filesystem@latest",
        "./docs/novatech", "./data/retrieval-corpus"
      ]
    },
    "git": {
      "type": "stdio",
      "command": "uvx",
      "args": ["mcp-server-git", "--repository", "."]
    },
    "memory": {
      "type": "stdio",
      "command": "cmd",
      "args": ["/c", "npx", "-y", "@modelcontextprotocol/server-memory@latest"]
    },
    "everything": {
      "type": "stdio",
      "command": "cmd",
      "args": ["/c", "npx", "-y", "@modelcontextprotocol/server-everything@latest"]
    }
  }
}
```

**Notas de ambiente (Windows 11):**
- `cmd /c npx` é necessário porque `npx` é um script `.cmd` no Windows e não resolve diretamente
  como executável pelo cliente MCP.
- O server `git` usa `uvx` (não `cmd /c npx`) porque é distribuído como pacote Python via PyPI.
  Instalar com `pip install uv` antes de subir o server.
- Caminhos relativos (`./src`, `.`) funcionam quando o cliente é iniciado a partir da raiz
  do repositório — não usar `${workspaceFolder}` (variável exclusiva do VS Code).

---

## 9. Resumo de exposição por servidor

| Servidor | Tools | Resources | Prompts | Escreve no projeto? |
|---|---|---|---|---|
| `filesystem-workspace` | ✓ (11) | ✓ | — | Sim — `src/`, `specs/`, `skills/`, `prompts/` |
| `filesystem-sources` | ✓ (11)* | ✓ | — | Não — isolamento por instância + ACLs de SO |
| `git` | ✓ (10) | — | — | Sim — `git_commit`, `git_add` (exigem aprovação manual) |
| `memory` | ✓ (9) | — | — | Sim — knowledge graph local |
| `everything` | ✓ | ✓ | ✓ | Não — apenas teste |

*Tools de escrita presentes no processo, mas sem pastas de escrita na allowlist.
