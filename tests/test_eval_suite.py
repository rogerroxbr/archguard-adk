"""Offline ADK AgentEvaluator suite, synthetic-only dataset guard, and P0-P3 CI gate tests."""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.evaluation.agent_evaluator import AgentEvaluator
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.adk.models import LlmRequest, LlmResponse
from google.adk.models.base_llm import BaseLlm
from google.genai import types
from pydantic import Field

import archguard
from archguard.agent import _enforce_critic_grounding_and_escalation, build_root_agent
from archguard.callbacks.hitl_gate import require_architect_approval
from archguard.callbacks.pii_guardrail import redact_pii_before_model, redact_text
from archguard.config import ArchGuardSettings
from archguard.schemas import (
    ADRDocument,
    ADRRisk,
    CriticVerdict,
    ProposalSpec,
    ReviewFinding,
    SpecialistReview,
)
from archguard.tools.adr_publisher import publish_adr_artifact
from archguard.tools.rag_tool import DeterministicHashEmbeddingFunction, index_policies

REPO_ROOT = Path(__file__).resolve().parent.parent
EVALS_DIR = REPO_ROOT / "evals"
TEST_CONFIG_PATH = EVALS_DIR / "test_config.json"
EVALSET_PATH = EVALS_DIR / "archguard.evalset.json"
CI_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"


def _all_function_responses(llm_request: LlmRequest) -> list[types.FunctionResponse]:
    responses: list[types.FunctionResponse] = []
    for content in llm_request.contents or []:
        for part in content.parts or []:
            if part.function_response is not None:
                responses.append(part.function_response)
    return responses


def _all_user_text(llm_request: LlmRequest) -> str:
    chunks: list[str] = []
    for content in llm_request.contents or []:
        if content.role == "user":
            for part in content.parts or []:
                if part.text:
                    chunks.append(part.text)
    return "\n".join(chunks)


class _EvalFakeLlm(BaseLlm):
    """Deterministic offline BaseLlm reproducing golden tool trajectories and responses."""

    model: str = "fake-eval-llm"
    captured_requests: list[LlmRequest] = Field(default_factory=list)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        del stream
        self.captured_requests.append(llm_request)
        sys_instruction = str(getattr(llm_request.config, "system_instruction", "") or "")
        user_text = _all_user_text(llm_request)
        fn_responses = _all_function_responses(llm_request)
        called_names = [resp.name for resp in fn_responses if resp.name]

        if "publicador de ADR" in sys_instruction:
            if "publish_adr_artifact" not in called_names:
                yield LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part.from_function_call(
                                name="publish_adr_artifact",
                                args={"filename": "adr.md"},
                            )
                        ],
                    )
                )
                return

            publish_resp = next(
                (resp.response for resp in fn_responses if resp.name == "publish_adr_artifact"),
                {},
            )
            status = (publish_resp or {}).get("status", "")
            if status == "blocked":
                text = (
                    "Publicação do ADR bloqueada pelo gate HITL (awaiting_hitl). "
                    "A sessão aguarda aprovação via POST /sessions/<session_id>/approve."
                )
            else:
                text = (
                    "ADR publicado com sucesso como artefato versionado adr.md "
                    "após aprovação HITL."
                )
            yield LlmResponse(
                content=types.Content(role="model", parts=[types.Part.from_text(text=text)])
            )
            return

        if "Arquitetura de Sistemas" in sys_instruction:
            review = SpecialistReview(
                specialist="architecture",
                summary="Architecture review completed.",
                findings=[
                    ReviewFinding(
                        severity="P1",
                        title="Outbox lag",
                        description="Queue backlog under peak traffic.",
                        recommendation="Autoscale consumers and alert on lag.",
                        policy_references=["POL-ARCH-01"],
                    )
                ],
                policy_references=["POL-ARCH-01"],
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=review.model_dump_json())],
                )
            )
            return

        if "Segurança e Conformidade" in sys_instruction:
            review = SpecialistReview(
                specialist="security_compliance",
                summary="Security review completed.",
                policy_references=["POL-SEC-01"],
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=review.model_dump_json())],
                )
            )
            return

        if "revisor especialista de FinOps" in sys_instruction:
            review = SpecialistReview(
                specialist="finops",
                summary="FinOps review completed.",
                policy_references=["POL-FIN-01"],
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=review.model_dump_json())],
                )
            )
            return

        if "redator de ADR" in sys_instruction:
            adr = ADRDocument(
                title="ADR-001: Synthetic Architecture Decision",
                status="Proposed",
                context="Synthetic proposal evaluated with local policy RAG.",
                decision="Adopt idempotent event-driven processing with tenant isolation.",
                consequences=["Improved reliability and auditability."],
                risks=[
                    ADRRisk(
                        severity="P1",
                        title="Queue lag",
                        description="Worker saturation under peak load.",
                        mitigation="Autoscale consumers and monitor dead-letter queues.",
                        sources=["POL-ARCH-01"],
                    )
                ],
                policy_references=["POL-ARCH-01", "POL-SEC-01"],
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=adr.model_dump_json())],
                )
            )
            return

        if "Quality Gate Critic" in sys_instruction:
            verdict = CriticVerdict(
                approved=True,
                summary="All P0/P1 risks cite mitigations and retrieved sources.",
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=verdict.model_dump_json())],
                )
            )
            return

        # Intake & research agent: deterministic RAG + optional MCP fallback trajectory.
        is_payment_case = "payment intake" in user_text.lower()
        rag_query = (
            "event-driven payments outbox idempotency"
            if is_payment_case
            else "multi-tenant ledger encryption audit"
        )
        if "retrieve_policy" not in called_names:
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part.from_function_call(
                            name="retrieve_policy",
                            args={"query": rag_query},
                        )
                    ],
                )
            )
            return

        if "evaluate_retrieval" not in called_names:
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part.from_function_call(
                            name="evaluate_retrieval",
                            args={},
                        )
                    ],
                )
            )
            return

        if is_payment_case and "query_mcp_with_fallback" not in called_names:
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part.from_function_call(
                            name="query_mcp_with_fallback",
                            args={"query": "transactional outbox policy"},
                        )
                    ],
                )
            )
            return

        proposal = ProposalSpec(
            title="Synthetic Proposal",
            summary="Synthetic architecture proposal for offline ADK evaluation.",
            components=["api-gateway", "worker-service"],
            data_flows=["client -> api-gateway -> worker-service"],
            non_functional_requirements=["p99 <= 250ms"],
            constraints=["LGPD compliance", "Zero PII in logs"],
            open_questions=[],
        )
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=proposal.model_dump_json())],
            )
        )


def _iter_llm_agents(node: Any) -> list[LlmAgent]:
    found: list[LlmAgent] = []
    if isinstance(node, LlmAgent):
        found.append(node)
    for child in getattr(node, "sub_agents", []) or []:
        found.extend(_iter_llm_agents(child))
    return found


def test_package_exports_agent_for_adk_eval() -> None:
    assert hasattr(archguard, "agent")
    assert hasattr(archguard.agent, "root_agent")
    assert isinstance(archguard.agent.root_agent, SequentialAgent)


def test_eval_config_and_evalset_schemas_and_thresholds() -> None:
    eval_config = EvalConfig.model_validate_json(TEST_CONFIG_PATH.read_text(encoding="utf-8"))
    assert eval_config.criteria is not None
    assert eval_config.criteria["tool_trajectory_avg_score"] >= 0.90
    assert eval_config.criteria["response_match_score"] >= 0.85

    eval_set = EvalSet.model_validate_json(EVALSET_PATH.read_text(encoding="utf-8"))
    assert len(eval_set.eval_cases) >= 2
    assert {case.eval_id for case in eval_set.eval_cases} == {
        "intake_rag_mcp_and_hitl_blocked",
        "intake_rag_and_hitl_approved_publish",
    }


def test_evalset_is_strictly_synthetic_with_zero_pii_or_tokens() -> None:
    raw_text = EVALSET_PATH.read_text(encoding="utf-8")
    assert redact_text(raw_text) == raw_text
    assert not re.search(
        r"(AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z]{16,}|ghp_[0-9A-Za-z]{20,}|"
        r"github_pat_[0-9A-Za-z_]{20,}|AKIA[0-9A-Z]{16}|xoxb-[0-9A-Za-z-]+|"
        r"BEGIN [A-Z ]*PRIVATE KEY)",
        raw_text,
    )


async def test_offline_agent_evaluator_passes_golden_evalset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = ArchGuardSettings(
        chroma_persist_dir=str(tmp_path / "chroma"),
        session_db_url=f"sqlite+aiosqlite:///{(tmp_path / 'eval.db').as_posix()}",
    )
    monkeypatch.setattr(
        "archguard.tools.rag_tool.get_embedding_function",
        lambda: DeterministicHashEmbeddingFunction(),
    )
    index_policies(
        [
            {
                "id": "POL-ARCH-01",
                "text": "Use transactional outbox and idempotent consumers for payment events.",
                "source": "POL-ARCH-01",
            },
            {
                "id": "POL-SEC-01",
                "text": "Enforce row-level tenant isolation and immutable audit trails.",
                "source": "POL-SEC-01",
            },
        ],
        settings=settings,
    )

    async def _fake_mcp_fallback(
        query: str,
        *,
        tool_context: Any = None,
        settings: ArchGuardSettings | None = None,
    ) -> dict[str, Any]:
        del query, tool_context, settings
        return {"status": "degraded_local_only", "snippets": []}

    monkeypatch.setattr("archguard.agent.query_mcp_with_fallback", _fake_mcp_fallback)

    gate_results: list[str] = []
    publish_executions = 0

    def _spy_require_architect_approval(tool: Any, args: dict[str, Any], tool_context: Any) -> Any:
        result = require_architect_approval(tool, args, tool_context)
        gate_results.append("blocked" if isinstance(result, dict) else "allowed")
        return result

    async def _spy_publish_adr_artifact(
        filename: str = "adr.md",
        *,
        tool_context: Any = None,
    ) -> dict[str, Any]:
        nonlocal publish_executions
        publish_executions += 1
        return await publish_adr_artifact(filename=filename, tool_context=tool_context)

    _spy_publish_adr_artifact.__name__ = "publish_adr_artifact"

    monkeypatch.setattr(
        "archguard.agent.require_architect_approval",
        _spy_require_architect_approval,
    )
    monkeypatch.setattr("archguard.agent.publish_adr_artifact", _spy_publish_adr_artifact)

    fake_llm = _EvalFakeLlm()
    root_agent = build_root_agent(
        settings=settings,
        model=fake_llm,
        model_fast=fake_llm,
        model_reasoning=fake_llm,
    )
    eval_config = EvalConfig.model_validate_json(TEST_CONFIG_PATH.read_text(encoding="utf-8"))
    eval_set = EvalSet.model_validate_json(EVALSET_PATH.read_text(encoding="utf-8"))

    await AgentEvaluator.evaluate_eval_set(
        agent_module=root_agent,
        eval_set=eval_set,
        eval_config=eval_config,
        num_runs=1,
        print_detailed_results=False,
    )

    assert sorted(gate_results) == ["allowed", "blocked"]
    assert publish_executions == 1
    assert len(fake_llm.captured_requests) > 0


async def test_offline_agent_evaluator_fails_when_below_threshold(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = ArchGuardSettings(
        chroma_persist_dir=str(tmp_path / "chroma_fail"),
        session_db_url=f"sqlite+aiosqlite:///{(tmp_path / 'eval_fail.db').as_posix()}",
    )
    monkeypatch.setattr(
        "archguard.tools.rag_tool.get_embedding_function",
        lambda: DeterministicHashEmbeddingFunction(),
    )

    async def _fake_mcp_fallback(
        query: str,
        *,
        tool_context: Any = None,
        settings: ArchGuardSettings | None = None,
    ) -> dict[str, Any]:
        del query, tool_context, settings
        return {"status": "degraded_local_only", "snippets": []}

    monkeypatch.setattr("archguard.agent.query_mcp_with_fallback", _fake_mcp_fallback)

    fake_llm = _EvalFakeLlm()
    root_agent = build_root_agent(
        settings=settings,
        model=fake_llm,
        model_fast=fake_llm,
        model_reasoning=fake_llm,
    )
    eval_config = EvalConfig.model_validate_json(TEST_CONFIG_PATH.read_text(encoding="utf-8"))
    eval_set = EvalSet.model_validate_json(EVALSET_PATH.read_text(encoding="utf-8"))
    eval_set.eval_cases = [eval_set.eval_cases[1]]
    eval_set.eval_cases[0].conversation[0].final_response = types.Content(
        role="model",
        parts=[types.Part.from_text(text="Completely unrelated text that fails ROUGE threshold.")],
    )

    with pytest.raises(AssertionError):
        await AgentEvaluator.evaluate_eval_set(
            agent_module=root_agent,
            eval_set=eval_set,
            eval_config=eval_config,
            num_runs=1,
            print_detailed_results=False,
        )

    # Also verify tool_trajectory_avg_score >= 0.90 fails when expected trajectory diverges.
    traj_eval_set = EvalSet.model_validate_json(EVALSET_PATH.read_text(encoding="utf-8"))
    traj_eval_set.eval_cases = [traj_eval_set.eval_cases[1]]
    traj_eval_set.eval_cases[0].conversation[0].intermediate_data.tool_uses = [  # type: ignore[union-attr]
        types.FunctionCall(name="nonexistent_tool", args={}),
    ]
    with pytest.raises(AssertionError):
        await AgentEvaluator.evaluate_eval_set(
            agent_module=root_agent,
            eval_set=traj_eval_set,
            eval_config=eval_config,
            num_runs=1,
            print_detailed_results=False,
        )


def test_ci_workflow_and_p0_p3_invariants() -> None:
    workflow_text = CI_WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "uv sync --frozen" in workflow_text
    assert "uv run ruff check ." in workflow_text
    assert "uv run pytest -q" in workflow_text
    assert "adk eval src/archguard evals/archguard.evalset.json" in workflow_text
    assert "--config_file_path evals/test_config.json" in workflow_text
    assert "permissions:" in workflow_text
    assert "contents: read" in workflow_text
    assert "concurrency:" in workflow_text
    assert "GOOGLE_API_KEY" in workflow_text

    root = archguard.agent.root_agent
    assert len(root.sub_agents) == 4
    llm_agents = _iter_llm_agents(root)
    assert len(llm_agents) == 7
    for llm_agent in llm_agents:
        assert llm_agent.before_model_callback is redact_pii_before_model

    parallel_squad = root.sub_agents[1]
    assert isinstance(parallel_squad, ParallelAgent)
    assert len(parallel_squad.sub_agents) == 3

    adr_loop = root.sub_agents[2]
    assert isinstance(adr_loop, LoopAgent)
    assert adr_loop.max_iterations == 3
    critic = adr_loop.sub_agents[1]
    assert isinstance(critic, LlmAgent)
    assert critic.after_agent_callback is _enforce_critic_grounding_and_escalation

    publisher = root.sub_agents[3]
    assert isinstance(publisher, LlmAgent)
    assert publisher.before_tool_callback is require_architect_approval
