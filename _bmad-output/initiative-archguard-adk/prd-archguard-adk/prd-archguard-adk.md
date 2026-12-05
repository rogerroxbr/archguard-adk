---
title: "ArchGuard ADK — Initiative PRD"
template: prd
label: "Initiative PRD"
version: 1.5.0
status: final
created: "2026-12-05"
updated: "2026-12-05"
---

# ArchGuard ADK — Initiative PRD

## Table of Contents

- [Problem and users](#problem-and-users)
- [OKRs](#okrs)
- [Scope and non-goals](#scope-and-non-goals)
- [Invariants](#invariants)
- [Shared nouns and seams](#shared-nouns-and-seams)
- [Journeys](#journeys)
- [Capabilities Matrix](#capabilities-matrix)
- [Epic map](#epic-map)
- [Deferred decisions and risks](#deferred-decisions-and-risks)

## Problem and users

**Leitores:** Destinado a arquitetos, engenheiros e agentes de implementação da iniciativa `archguard-adk`.

Equipes de engenharia e pré-vendas submetem diariamente RFPs, RFCs e desenhos de solução a comitês de Arquitetura, Segurança/LGPD e FinOps. O processo manual gera assimetria de critérios entre revisores, atrasos de dias ou semanas nas aprovações e decisões em reunião que raramente se convertem em *Architecture Decision Records* (ADRs) rastreáveis.

- **Solutions Coordinators / Tech Leads:** Validam viabilidade, riscos e aderência normativa antes de submeter propostas ao comitê ou cliente.
- **Enterprise Architects:** Revisam pareceres padronizados e ADRs já estruturados com evidências, aprovando ou ajustando a publicação final.
- **Security & FinOps Reviewers:** Consomem apontamentos objetivos baseados em normas internas e direcionadores de custo.
- **Não-usuários (v1):** Auditores externos sem acesso ao ambiente interno e equipes buscando análise estática de repositórios completos de código.

## OKRs

**Objetivo 1:** Automatizar a pré-auditoria técnica de propostas com qualidade verificável, rastreabilidade normativa e proteção de dados. `[ASSUMPTION: Aprovadores finais são Enterprise Architecture Lead e Security Lead]`

| ID | Medida | Hoje | Passable (mínimo) | Good (meta v1) | Excellent (horizonte) | Como medir e quando | Épicos |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **OKR-1 — Cobertura de ADR** | % de critérios obrigatórios presentes no `ADRDocument` | Manual / variável | >= 85% `[ASSUMPTION: piso mínimo para ship]` | >= 95% | >= 98% | `adk eval` com *golden dataset* no CI e por release | `E02`, `E03` |
| **OKR-2 — Grounding normativo** | % de citações de normas internas verificáveis (sem alucinação) | N/A | 95% `[ASSUMPTION: piso para evitar bloqueio por falsos positivos]` | 100% (0% alucinação) | 100% com citação de seção exata | Checagem de *grounding* no `quality_gate_critic` + `adk eval` (`tool_trajectory_avg_score >= 0.90`) | `E01`, `E02`, `E03` |
| **OKR-3 — Zero vazamento PII** | Ocorrências de PII/segredos enviados sem redação ao LLM | Manual | 0 ocorrências | 0 ocorrências | 0 ocorrências com auditoria automática | Testes unitários P0 no `before_model_callback` no CI a cada PR | `E01` |
| **OKR-4 — Latência do rascunho** | Tempo médio para gerar `adr_draft` a partir da proposta | Dias (manual) | <= 90 s `[ASSUMPTION: margem para fallback MCP]` | <= 45 s | <= 25 s | Tracing OpenTelemetry / Runner ADK em execução E2E | `E01`, `E02`, `E03` |

**Contra-métricas:**

- Taxa de rejeição humana no gate HITL (`OKR-1`, `OKR-2`): evita que o sistema atinja cobertura alta gerando ADRs genéricos que o arquiteto descarta.
- Taxa de *fallback* externo desnecessário (`OKR-4`): evita que o agente ignore a base interna (`ChromaDB`) e dispare `MCPToolset` sem necessidade.

## Scope and non-goals

- **In now (v1):**
  - Ingestão de propostas em Markdown e PDF extraído para contrato tipado (`ProposalSpec`).
  - Consulta RAG local em `ChromaDB` com avaliação de suficiência e *fallback* via `MCPToolset`.
  - Auditoria paralela por 3 especialistas (Arquitetura, Segurança/LGPD, FinOps).
  - Síntese e refinamento *Evaluator-Optimizer* em até 3 ciclos (`adr_writer` + `quality_gate_critic`).
  - Gate humano obrigatório (*Human-in-the-Loop*) antes de `publish_adr_artifact`.
  - API FastAPI com streaming de eventos, persistência de sessão (`DatabaseSessionService`), `ArtifactService`, Dockerfile e suíte `adk eval`.
- **Later (v2+):**
  - Publicação direta de ADRs no Jira/Confluence (quando a equipe validar o formato e o fluxo de aprovação da v1).
  - Autenticação SSO corporativa completa (quando sair do uso interno controlado para escala multi-área).
- **Never:**
  - Análise estática de código-fonte de repositórios inteiros (o escopo é auditoria de propostas e desenhos de solução).
  - Publicação autônoma de ADRs sem aprovação explícita de um arquiteto humano.

## Invariants

- **INV-1 — Redação de PII:** `redact_pii_before_model` shall redact CPFs, API keys, Bearer tokens, and corporate emails before sending any prompt to an `LlmAgent`.
- **INV-2 — Gate humano (HITL):** IF `tool_context.state["hitl_approved"]` is not `True`, THEN `require_architect_approval` shall block `publish_adr_artifact` execution.
- **INV-3 — Orquestração determinística:** `archguard_orchestrator` shall execute macro stages via `SequentialAgent`, `ParallelAgent`, and `LoopAgent` instead of free LLM routing.
- **INV-4 — Loop limitado:** IF `quality_gate_critic` does not approve `adr_draft` within 3 iterations, THEN `adr_synthesis_loop` shall terminate at `max_iterations=3`.
- **INV-5 — Citação obrigatória:** Every P0 and P1 risk in `adr_draft` shall include a concrete mitigation and cite a retrieved policy or MCP source (`OKR-2`).

## Shared nouns and seams

| Substantivo | O que é | Estados principais | Dono do registro |
| :--- | :--- | :--- | :--- |
| `ProposalSpec` | Especificação estruturada extraída da proposta | `draft` -> `validated` | `intake_and_research_agent` (`Session.state`) |
| `PolicyContext` | Normas internas (`ChromaDB`) e contexto MCP recuperado | `retrieved` -> `sufficient` / `augmented` | `intake_and_research_agent` (`Session.state`) |
| `SpecialistReview` | Parecer tipado de um revisor especialista | `completed` | `parallel_review_squad` (`Session.state`) |
| `ADRDocument` | Rascunho e versão final do ADR auditado | `draft` -> `approved` -> `published` | `adr_writer` / `ArtifactService` |
| `CriticVerdict` | Veredito acionável do crítico no loop de qualidade | `needs_revision` / `approved` | `quality_gate_critic` (`Session.state`) |
| `ReviewSession` | Sessão persistida e retomável de uma auditoria | `running` -> `awaiting_hitl` -> `completed` | `DatabaseSessionService` |

**Costuras externas (seams):**

- **Provedor LLM (Gemini):** recebe prompts já redigidos por `redact_pii_before_model`; retorna saídas estruturadas Pydantic.
- **ChromaDB (RAG local):** armazena políticas internas indexadas; acessado via `retrieve_policy`.
- **MCPToolset:** provedor externo de documentação técnica acionado apenas quando `evaluate_retrieval` indica lacuna.
- **Cliente FastAPI / Arquiteto:** envia proposta, consome streaming de eventos e envia sinal explícito de aprovação (`hitl_approved = True`).

```mermaid
flowchart LR
    Client["Cliente / Arquiteto"] -->|"Proposta MD/PDF"| API["FastAPI + ADK Runner"]
    API -->|"Session + Artifacts"| DB["DatabaseSessionService / ArtifactService"]
    API -->|"Prompt redigido"| LLM["Gemini Models"]
    API -->|"Consulta normas"| Chroma["ChromaDB (RAG)"]
    API -->|"Fallback contexto"| MCP["MCPToolset"]
    API -->|"Pausa HITL"| Client
```

## Journeys

- **UJ-1 — Submissão e pré-auditoria (Tech Lead):** Envia uma proposta Markdown/PDF via API ou CLI -> sistema redige PII, estrutura `ProposalSpec` e consulta normas -> 3 revisores auditam em paralelo -> loop gera e refina `adr_draft`. (`E01`, `E02`)
- **UJ-2 — Revisão e publicação (Enterprise Architect):** Retoma a sessão pausada no gate HITL -> revisa `adr_draft` com riscos P0–P3, mitigações e fontes -> aprova explicitamente -> `publish_adr_artifact` persiste o ADR final versionado. (`E02`, `E03`)
- **UJ-3 — Validação contínua (Engenheiro de Plataforma / QA):** Executa a suíte `adk eval` e testes P0–P3 no CI antes de promover alterações em prompts ou ferramentas. (`E01`, `E03`)

```mermaid
flowchart TD
    S["Proposta MD/PDF"] --> I["E01: Intake + PII Guardrail + RAG/MCP"]
    I --> P["E02: Revisão Paralela (Arch, Sec, FinOps)"]
    P --> L["E02: Síntese + Crítico (máx 3x)"]
    L --> H{"E03: Aprovação Humana (HITL)?"}
    H -->|"Aprovado"| Pub["E03: Publicar ADR Versionado"]
    H -->|"Ajuste"| L
```

## Capabilities Matrix

| ID | Capability | Owning Epics | OKRs Moved |
| :--- | :--- | :--- | :--- |
| **CAP-1 — Ingestão Segura & Grounding** | Estruturar propostas com redação de PII e recuperação normativa (`ChromaDB` + fallback MCP) | `E01` | `OKR-2`, `OKR-3`, `OKR-4` |
| **CAP-2 — Auditoria Multi-Especialista** | Executar revisões paralelas de Arquitetura, Segurança/LGPD e FinOps em contratos tipados | `E02` | `OKR-1`, `OKR-4` |
| **CAP-3 — Síntese & Quality Gate** | Consolidar pareceres em `ADRDocument` e refinar em loop limitado com crítico de grounding | `E02` | `OKR-1`, `OKR-2`, `OKR-4` |
| **CAP-4 — Controle Humano & API** | Pausar publicação via HITL, expor FastAPI com streaming e persistir sessões/artefatos | `E03` | `OKR-1` |
| **CAP-5 — Avaliabilidade Contínua** | Garantir qualidade de trajetória e aderência via `adk eval` e testes P0–P3 no CI | `E03` | `OKR-1`, `OKR-2`, `OKR-3` |

## Epic map

### E01: Core Intake, Guardrails & RAG

- **Capabilities:** `CAP-1`
- **Entrega:** Modelos Pydantic compartilhados, `DatabaseSessionService`, callback `redact_pii_before_model` e `intake_and_research_agent` (`ChromaDB` + fallback `MCPToolset`) para Tech Leads e pipeline.
- **Resultado verificável:** Proposta sintética com PII entra em `intake_and_research_agent`, PII é mascarado antes do LLM e `proposal_spec` + `policy_context` saem tipados no `Session.state`.
- **OKRs:** `OKR-2`, `OKR-3`, `OKR-4`
- **Dependências:** Nenhuma (épico inicial).
- *Saved for this epic:* `retrieve_policy` e `evaluate_retrieval` em `tools/rag_tool.py`; `pii_guardrail.py` cobrindo CPF, API keys, tokens Bearer e e-mails corporativos; `MODEL_FAST = "gemini-2.5-flash"`.

### E02: Parallel Audit & ADR Synthesis

- **Capabilities:** `CAP-2`, `CAP-3`
- **Entrega:** `parallel_review_squad` (`architecture_reviewer`, `security_compliance_reviewer`, `finops_reviewer`) e `adr_synthesis_loop` (`adr_writer` + `quality_gate_critic`, `max_iterations=3`) para arquitetos e revisores.
- **Resultado verificável:** A partir de `proposal_spec` e `policy_context`, o fluxo produz `adr_draft` validado por `ADRDocument` com riscos P0–P3 mitigados e loop encerrando em no máximo 3 iterações.
- **OKRs:** `OKR-1`, `OKR-2`, `OKR-4`
- **Dependências:** `E01` (`ProposalSpec`, `PolicyContext`, `redact_pii_before_model`).
- *Saved for this epic:* `arch_review`, `sec_review`, `finops_review`, `adr_draft`, `critic_feedback` no `Session.state`; `MODEL_REASONING = "gemini-2.5-pro"` para `arch_reviewer`, `sec_reviewer` e `adr_writer`.

### E03: HITL Gate, FastAPI & TEA Evals

- **Capabilities:** `CAP-4`, `CAP-5`
- **Entrega:** Callback `require_architect_approval` bloqueando `publish_adr_artifact`, serviço FastAPI com streaming de eventos e retomada de sessão, Dockerfile e suíte `adk eval` (P0–P3).
- **Resultado verificável:** Chamada a `publish_adr_artifact` bloqueia sem `hitl_approved == True`, publica artefato versionado após aprovação e suíte `adk eval` atinge `>= 0.85` (CI) / `>= 0.90` (trajetória P1).
- **OKRs:** `OKR-1`, `OKR-2`, `OKR-3`, `OKR-4`
- **Dependências:** `E01`, `E02`.
- *Saved for this epic:* `ArtifactService`, retomada por ID de sessão em `DatabaseSessionService`, portabilidade local SQLite/ChromaDB para Vertex AI/PostgreSQL.

**Primeiro épico recomendado:** `E01: Core Intake, Guardrails & RAG` — define os schemas Pydantic, o guardrail P0 de PII e o contrato inicial do `Session.state` dos quais `E02` e `E03` dependem.

## Deferred decisions and risks

| ID | Decisão em aberto ou risco | Dono / Épico | Quando resolver |
| :--- | :--- | :--- | :--- |
| **OQ-1 — Aprovadores finais dos OKRs** | Confirmar quem assina os valores de `Passable` / `Good` / `Excellent` em `OKR-1`–`OKR-4` | Usuário / `initiative-archguard-adk` | Antes do primeiro release v1 |
| **OQ-2 — Fonte e curadoria da base ChromaDB** | Definir quais documentos normativos entram no índice inicial e política de atualização | `E01` (Inception) | Na abertura do `E01` |
| **OQ-3 — Servidores MCP permitidos** | Definir quais ferramentas/servidores MCP compõem `get_mcp_toolset()` e limites de timeout | `E01` / Winston (`arch-spine`) | Na abertura do `E01` |
| **OQ-4 — Formato do payload de aprovação HITL** | Definir se o arquiteto aprova via endpoint REST dedicado ou comando interativo no streaming | `E03` (Inception) | Na abertura do `E03` |

**Riscos da iniciativa:**

- **Falso positivo/negativo na redação de PII:** mitigado com testes P0 sintéticos no `before_model_callback` desde o `E01`.
- **Latência acima de 45 s com fallback MCP:** mitigado executando os 3 revisores em `ParallelAgent` e acionando `MCPToolset` somente quando `evaluate_retrieval` reprovar a busca local.
