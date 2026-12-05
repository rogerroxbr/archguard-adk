---
title: "ArchGuard ADK — Architecture Spine"
template: arch-spine
label: "Architecture Spine"
version: 1.0.0
category: delivery
status: final
created: "2026-12-05"
updated: "2026-12-05"
sources:
  - ../prd-archguard-adk/prd-archguard-adk.md
---

# ArchGuard ADK — Architecture Spine

## Table of Contents

- [Context and inherited invariants](#context-and-inherited-invariants)
- [Coupling radar](#coupling-radar)
- [Design paradigm and boundaries](#design-paradigm-and-boundaries)
- [AI and probabilistic boundaries](#ai-and-probabilistic-boundaries)
- [Invariants and decisions](#invariants-and-decisions)
- [Consistency conventions](#consistency-conventions)
- [Stack](#stack)
- [Structural seed and operations](#structural-seed-and-operations)
- [Contract index](#contract-index)
- [Capability map](#capability-map)
- [Explicitly deferred decisions](#explicitly-deferred-decisions)
- [Open questions](#open-questions)

## Context and inherited invariants

Baseado em [prd-archguard-adk.md](../prd-archguard-adk/prd-archguard-adk.md) (repositório *greenfield*, sem código em `src/` ainda).

- **OKRs herdados:** Cobertura de ADR (`OKR-1`: Passable `>= 85%`, Good `>= 95%`), Grounding normativo (`OKR-2`: Passable `95%`, Good `100%`), Zero vazamento PII (`OKR-3`: Passable/Good `0 ocorrências`), Latência do rascunho (`OKR-4`: Passable `<= 90 s`, Good `<= 45 s`).
- **Invariantes herdadas:** Redação de PII (`INV-1`), Gate humano HITL (`INV-2`), Orquestração determinística (`INV-3`), Loop limitado `max_iterations=3` (`INV-4`) e Citação obrigatória (`INV-5`).
- **Substantivos compartilhados:** `ProposalSpec`, `PolicyContext`, `SpecialistReview`, `ADRDocument`, `CriticVerdict` e `ReviewSession`.

## Coupling radar

Varredura dos detalhes em `Saved for this epic` no [PRD](../prd-archguard-adk/prd-archguard-adk.md):
- **Contratos no `Session.state`:** `E01` produz `proposal_spec` e `policy_context`; `E02` consome ambos e produz `arch_review`, `sec_review`, `finops_review`, `adr_draft` e `critic_feedback`; `E03` consome `adr_draft` e `hitl_approved`.
- **Callback transversal de PII:** `redact_pii_before_model` nasce em `E01`, mas vincula todos os `LlmAgent`s de `E01` e `E02` (`INV-1`, `OKR-3`).
- **Configuração de modelos:** `MODEL_FAST` e `MODEL_REASONING` atravessam `E01` e `E02`, exigindo fonte única de configuração.
- **Persistência retomável:** `DatabaseSessionService` e `ArtifactService` nascem como infraestrutura base em `E01`/`E03` para suportar pausa e retomada no gate HITL (`E03`).

## Design paradigm and boundaries

Monólito modular em Python (`src/archguard/`) orientado a eventos via `Runner` do Google ADK, separando claramente camada HTTP/CLI, orquestração determinística de agentes, callbacks de segurança/governança, ferramentas de recuperação e persistência.

- **Fronteira de entrada (`api/`):** FastAPI expõe submissão de proposta, streaming de eventos (SSE) e aprovação HITL; nunca contém lógica de prompt ou regras de negócio de auditoria.
- **Orquestração (`agent.py`):** Compõe `SequentialAgent`, `ParallelAgent` e `LoopAgent` (`INV-3`); agentes permanecem *stateless* entre requisições.
- **Telemetria (`OKR-4`):** Tracing OpenTelemetry instrumentado no `Runner` ADK para medir latência por etapa (`intake`, `parallel_review_squad`, `adr_synthesis_loop`) sem registrar PII em spans (`INV-1`).

```mermaid
flowchart TD
    API["api/ (FastAPI + SSE + HITL REST)"] --> Runner["ADK Runner + OpenTelemetry"]
    Runner --> Orch["agent.py (Sequential / Parallel / Loop)"]
    Orch --> Callbacks["callbacks/ (PII Redaction + HITL Gate)"]
    Orch --> Tools["tools/ (RAG ChromaDB + MCPToolset)"]
    Orch --> Schemas["schemas/ (Pydantic Contracts)"]
    Runner --> Persistence["DatabaseSessionService + ArtifactService"]
```

## AI and probabilistic boundaries

- **Código determinístico no controle:** Redação de PII (`INV-1`), validação de schema Pydantic, limite de iterações `max_iterations=3` (`INV-4`), persistência de sessão/artefatos e bloqueio HITL (`INV-2`) são código Python determinístico, nunca decisões de prompt.
- **Roteamento por capability-tier:** Agentes usam *tiers* lógicos (`fast` para extração, FinOps e crítica; `reasoning` para arquitetura, segurança e síntese de ADR) resolvidos via `ArchGuardSettings` (variáveis de ambiente), nunca IDs hardcoded no código.
- **Fallback não-IA / degradação graciosa:** Se `MCPToolset` falhar ou exceder timeout, `intake_and_research_agent` prossegue apenas com `PolicyContext` local do `ChromaDB` e registra a lacuna em `open_questions` do `ADRDocument` (nunca inventa norma para compensar).
- **Menor privilégio e proteção contra prompt injection:** `MCPToolset` opera estritamente *read-only* contra fontes permitidas; qualquer efeito colateral de escrita (`publish_adr_artifact`) exige `tool_context.state["hitl_approved"] == True` (`INV-2`).
- **Circuit breakers e gates:** `max_iterations=3` no `LoopAgent`, timeout explícito em chamadas MCP, redação prévia no `before_model_callback` e gate de CI com `adk eval` (`>= 0.85` geral; `>= 0.90` trajetória P1).

## Invariants and decisions

### AD-1 — Google ADK como Runtime Determinístico [ADOPTED]
- **Binds:** `all`
- **Prevents:** Roteamento livre não-determinístico entre macro etapas e acoplamento direto a SDKs de provedores sem contrato de eventos.
- **Rule:** Toda orquestração macro deve usar `SequentialAgent`, `ParallelAgent` e `LoopAgent` executados pelo `Runner` do Google ADK (`INV-3`).
- **Why:** Garante execução paralela (`OKR-4 <= 45 s`), parada determinística (`INV-4`) e compatibilidade nativa com `adk eval` (`OKR-1`, `OKR-2`).

### AD-2 — Persistência Desacoplada com DatabaseSessionService e ArtifactService [ADOPTED]
- **Binds:** `E01`, `E03`
- **Prevents:** Estado em memória de processo que impede retomar sessões após pausa HITL ou escalar para produção.
- **Rule:** Sessões e artefatos devem ser persistidos exclusivamente via `DatabaseSessionService` (SQLite em dev, PostgreSQL em prod) e `ArtifactService`.
- **Why:** Permite pausa/retomada por `session_id` no gate HITL (`INV-2`) e portabilidade para Vertex AI/PostgreSQL sem alterar agentes.

### AD-3 — Contratos Tipados no Session.state [ADOPTED]
- **Binds:** `all`
- **Prevents:** Parsing frágil de texto livre entre agentes e perda silenciosa de campos obrigatórios (`OKR-1`).
- **Rule:** Todo `LlmAgent` deve declarar `output_schema` Pydantic e gravar em sua `output_key` dedicada (`proposal_spec`, `policy_context`, `arch_review`, `sec_review`, `finops_review`, `adr_draft`, `critic_feedback`).
- **Why:** Garante validação estrutural automática antes de avançar na cadeia e rastreabilidade clara no `ADRDocument`.

### AD-4 — Roteamento por Capability-Tier em Configuração
- **Binds:** `E01`, `E02`
- **Prevents:** Snapshots de modelos hardcoded no código que exigem alteração de fonte para atualização ou ajuste de custo/latência.
- **Rule:** `agent.py` deve resolver `MODEL_FAST` e `MODEL_REASONING` a partir de `ArchGuardSettings` (variáveis de ambiente, padrão `gemini-2.5-flash` e `gemini-2.5-pro`). `[ASSUMPTION: substitui constantes literais de architecture.md]`
- **Why:** Equilibra custo e latência (`OKR-4 <= 45 s`) sem engessar evolução de modelos.

### AD-5 — ChromaDB Embutido em Dev com Fallback Degradado de MCP
- **Binds:** `E01`
- **Prevents:** Complexidade operacional prematura de cluster vetorial no MVP e falha total do pipeline quando fontes externas estiverem indisponíveis.
- **Rule:** Em dev/MVP, `ChromaDB` deve rodar embutido com persistência local em disco; `MCPToolset` atua apenas como fallback *read-only* com timeout, degradando para contexto local + registro de lacuna em caso de falha. `[ASSUMPTION: padrão recomendado para MVP]`
- **Why:** Mantém setup local simples e protege a latência (`OKR-4`) e o *grounding* (`OKR-2`).

### AD-6 — Gate HITL via Endpoint REST Explícito + Retomada de Sessão
- **Binds:** `E03`
- **Prevents:** Bloqueio indefinido de conexões de streaming esperando decisão humana e dificuldade de auditoria/teste automatizado do gate.
- **Rule:** Quando `require_architect_approval` bloquear `publish_adr_artifact`, a sessão é persistida em estado `awaiting_hitl` e retomada exclusivamente via endpoint REST dedicado (`POST /sessions/{id}/approve`) que grava `hitl_approved = True` no `Session.state`. `[ASSUMPTION: padrão recomendado para OQ-4]`
- **Why:** Desacopla tempo de revisão humana da requisição HTTP e simplifica testes de integração P0 (`INV-2`).

## Consistency conventions

| Preocupação | Convenção |
| :--- | :--- |
| **Idioma de código vs prompts** | Código, identificadores, docstrings e commits em inglês; instruções de agentes e ADRs gerados em português. |
| **Anexação de PII guardrail** | Todo `LlmAgent` que recebe entrada de usuário ou proposta deve declarar `before_model_callback=redact_pii_before_model` (`INV-1`). |
| **Schemas & `Session.state`** | Modelos Pydantic v2 em `src/archguard/schemas/`; chaves em `snake_case` conforme tabela de contratos. |
| **Configuração** | `pydantic-settings` / env vars tipadas em `src/archguard/config.py`; zero segredos ou tokens em código/git. |
| **Erros de API** | Envelope JSON padronizado (`code`, `message`, `session_id`, `details`) nas rotas FastAPI. |
| **Logs e Tracing** | Logs estruturados e spans OpenTelemetry nunca registram texto bruto de proposta antes da redação de PII. |

## Stack

Versões verificadas em PyPI / Python.org em 2026-12-05:

| Componente | Versão verificada | Papel |
| :--- | :--- | :--- |
| **Python** | `>=3.13` (`3.13.18`) | Runtime principal gerenciado via `uv` |
| **google-adk** | `2.15.1` | Orquestração de agentes (`Runner`, `SequentialAgent`, `ParallelAgent`, `LoopAgent`, `MCPToolset`, `adk eval`) |
| **fastapi** | `0.165.1` | API REST, streaming SSE e endpoint de aprovação HITL |
| **pydantic** | `2.14.3` | Contratos `output_schema` no `Session.state` e validação |
| **chromadb** | `1.5.9` | Base vetorial local para políticas internas (RAG) |

## Structural seed and operations

- **Ambientes e Deploy:** Container Docker único para API + ChromaDB embutido + SQLite em dev/staging; em produção, promove `DatabaseSessionService` para PostgreSQL gerenciado e LLM para Vertex AI via variáveis de ambiente (`AD-2`).
- **Envelope operacional e custos:** Meta de latência `<= 45 s` (`OKR-4` Good) / `<= 90 s` (`Passable`); teto de 3 iterações no `LoopAgent` (`INV-4`) e limite de chamadas MCP por execução como trava de custo de tokens.
- **Gates pré-ship:** CI executa `ruff`, testes unitários/integração P0–P3 via `uv run pytest` (100% de bloqueio em PII e HITL sem aprovação) e `adk eval` (`>= 0.85` geral, `>= 0.90` trajetória P1).
- **Esqueleto de diretórios planejado:**
  - `src/archguard/` (`agent.py`, `config.py`, `api/`, `callbacks/`, `tools/`, `schemas/`)
  - `tests/` (unitários P0/P2/P3 e integração HITL)
  - `evals/` (*golden datasets* para `adk eval`)

```mermaid
erDiagram
    REVIEW_SESSION ||--o| PROPOSAL_SPEC : "captures"
    REVIEW_SESSION ||--o| POLICY_CONTEXT : "retrieves"
    REVIEW_SESSION ||--|{ SPECIALIST_REVIEW : "collects"
    REVIEW_SESSION ||--o| ADR_DOCUMENT : "produces"
    ADR_DOCUMENT ||--o{ CRITIC_VERDICT : "refined_by"
```

## Contract index

| Contrato | Status | Épico dono | Caminho canônico |
| :--- | :--- | :--- | :--- |
| `ProposalSpec` & `PolicyContext` | Planejado | `E01` | `src/archguard/schemas/` (a detalhar no `arch-epic` de `E01`) |
| `SpecialistReview`, `ADRDocument`, `CriticVerdict` | Planejado | `E02` | `src/archguard/schemas/` (a detalhar no `arch-epic` de `E02`) |
| API FastAPI & Payload HITL (`POST /sessions/{id}/approve`) | Planejado | `E03` | `src/archguard/api/` (a detalhar no `arch-epic` de `E03`) |

## Capability map

| Épico | Capabilities (`PRD`) | Módulos alvo | ADs / Convenções aplicáveis |
| :--- | :--- | :--- | :--- |
| `E01` | `CAP-1` | `src/archguard/schemas/`, `callbacks/pii_guardrail.py`, `tools/rag_tool.py`, `tools/mcp_tools.py`, `agent.py` (intake) | `AD-1`, `AD-2`, `AD-3`, `AD-4`, `AD-5` |
| `E02` | `CAP-2`, `CAP-3` | `src/archguard/agent.py` (`parallel_review_squad`, `adr_synthesis_loop`), `schemas/` | `AD-1`, `AD-3`, `AD-4` |
| `E03` | `CAP-4`, `CAP-5` | `src/archguard/callbacks/hitl_gate.py`, `api/`, `tests/`, `evals/`, `Dockerfile` | `AD-2`, `AD-6` |

## Explicitly deferred decisions

- **Chunking, embeddings e curadoria inicial do ChromaDB (`OQ-2`):** Definido no `arch-epic` / inception de `E01` ao indexar o corpus normativo real.
- **Lista exata de servidores MCP permitidos e timeouts (`OQ-3`):** Definido no `arch-epic` de `E01` ao configurar `get_mcp_toolset()`.
- **Critério de pontuação e texto dos prompts de `adr_writer` / `quality_gate_critic`:** Definido no `arch-epic` de `E02`.
- **Schema exato de SSE, autenticação interna e manifestos de deploy:** Definido no `arch-epic` de `E03`.

## Open questions

- Confirmar se há preferência por provedor específico de embeddings local no `ChromaDB` ou padrão `default` do `chromadb` para o `E01` (usuário / `E01`).
