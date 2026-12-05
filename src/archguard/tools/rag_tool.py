"""Embedded ChromaDB policy indexing, retrieval, and sufficiency evaluation (E01-REQ-06)."""

import hashlib
import math
import re
from typing import Any

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings, Space
from google.adk.tools import ToolContext

from archguard.callbacks.pii_guardrail import redact_text
from archguard.config import ArchGuardSettings, get_settings
from archguard.schemas import PolicyContext

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class DeterministicHashEmbeddingFunction(EmbeddingFunction[Documents]):
    """Offline deterministic token-hash embedding function for local/test ChromaDB usage."""

    def __init__(self, dimensions: int = 64) -> None:
        if dimensions <= 0:
            raise ValueError("dimensions must be a positive integer.")
        self.dimensions = dimensions

    def __call__(self, input: Documents) -> Embeddings:
        embeddings: Embeddings = []
        for text in input:
            vector = [0.0] * self.dimensions
            tokens = _TOKEN_RE.findall(text.lower())
            for token in tokens:
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                index = int.from_bytes(digest[:4], "big") % self.dimensions
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                vector[index] += sign
            norm = math.sqrt(sum(val * val for val in vector))
            if norm > 0.0:
                vector = [val / norm for val in vector]
            embeddings.append(vector)
        return embeddings

    @staticmethod
    def name() -> str:
        return "archguard_deterministic_hash"

    def default_space(self) -> Space:
        return "cosine"

    def get_config(self) -> dict[str, Any]:
        return {"dimensions": self.dimensions}

    @staticmethod
    def build_from_config(config: dict[str, Any]) -> "DeterministicHashEmbeddingFunction":
        return DeterministicHashEmbeddingFunction(dimensions=int(config.get("dimensions", 64)))


def get_embedding_function() -> EmbeddingFunction[Documents] | None:
    """Return the embedding function for ChromaDB collections (None uses Chroma default)."""
    return None


def _get_collection(
    settings: ArchGuardSettings,
    *,
    embedding_function: EmbeddingFunction[Documents] | None = None,
) -> chromadb.Collection:
    client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
    resolved_ef = embedding_function if embedding_function is not None else get_embedding_function()
    kwargs: dict[str, Any] = {
        "name": settings.chroma_collection_name,
        "metadata": {"hnsw:space": "cosine"},
    }
    if resolved_ef is not None:
        kwargs["embedding_function"] = resolved_ef
    return client.get_or_create_collection(**kwargs)


def _merge_unique(existing: list[str], additions: list[str]) -> list[str]:
    merged = list(existing)
    seen = set(existing)
    for item in additions:
        if item and item not in seen:
            seen.add(item)
            merged.append(item)
    return merged


def _load_policy_context(tool_context: ToolContext | None) -> PolicyContext:
    if tool_context is None:
        return PolicyContext()
    raw = tool_context.state.get("policy_context")
    if raw is None:
        return PolicyContext()
    return PolicyContext.model_validate(raw)


def index_policies(
    documents: list[dict[str, str]],
    *,
    settings: ArchGuardSettings | None = None,
    embedding_function: EmbeddingFunction[Documents] | None = None,
) -> int:
    """Upsert normative policy documents into the embedded ChromaDB collection."""
    if not documents:
        return 0
    resolved_settings = settings or get_settings()
    collection = _get_collection(resolved_settings, embedding_function=embedding_function)

    ids: list[str] = []
    texts: list[str] = []
    metadatas: list[dict[str, str]] = []
    for doc in documents:
        doc_id = str(doc.get("id") or "").strip()
        text = str(doc.get("text") or doc.get("content") or "").strip()
        source = str(doc.get("source") or "").strip() or doc_id
        if not doc_id or not text:
            raise ValueError("Each policy document must include non-empty 'id' and 'text'.")
        ids.append(doc_id)
        texts.append(text)
        metadatas.append({"source": source})

    collection.upsert(ids=ids, documents=texts, metadatas=metadatas)
    return len(ids)


def retrieve_policy(
    query: str,
    tool_context: ToolContext | None = None,
    *,
    settings: ArchGuardSettings | None = None,
) -> dict[str, Any]:
    """Query embedded ChromaDB for internal policies and update Session.state['policy_context']."""
    resolved_settings = settings or get_settings()
    cleaned_query = redact_text(query.strip()) if isinstance(query, str) and query.strip() else ""
    policy_ctx = _load_policy_context(tool_context)

    if not cleaned_query:
        if tool_context is not None:
            tool_context.state["policy_context"] = policy_ctx.model_dump()
            tool_context.state["_rag_last_scores"] = []
        return {
            "matches": [],
            "sources": [],
            "scores": [],
            "top_score": 0.0,
            "sufficient": False,
        }

    collection = _get_collection(resolved_settings)
    count = collection.count()
    if count == 0:
        if tool_context is not None:
            tool_context.state["policy_context"] = policy_ctx.model_dump()
            tool_context.state["_rag_last_scores"] = []
        return {
            "matches": [],
            "sources": [],
            "scores": [],
            "top_score": 0.0,
            "sufficient": False,
        }

    results = collection.query(
        query_texts=[cleaned_query],
        n_results=min(resolved_settings.rag_top_k, count),
        include=["documents", "metadatas", "distances"],
    )

    raw_docs = (results.get("documents") or [[]])[0]
    raw_metas = (results.get("metadatas") or [[]])[0]
    raw_distances = (results.get("distances") or [[]])[0]
    raw_ids = (results.get("ids") or [[]])[0]

    matches: list[str] = []
    sources: list[str] = []
    scores: list[float] = []

    for idx, doc_text in enumerate(raw_docs):
        if not doc_text:
            continue
        meta = raw_metas[idx] if idx < len(raw_metas) and raw_metas[idx] else {}
        fallback_id = str(raw_ids[idx]) if idx < len(raw_ids) else f"policy-{idx}"
        source = str(meta.get("source") or fallback_id)
        raw_dist = raw_distances[idx] if idx < len(raw_distances) else None
        if raw_dist is None:
            distance = 1.0
        else:
            distance = float(raw_dist)
            if math.isnan(distance):
                distance = 1.0
        score = round(max(0.0, min(1.0, 1.0 - distance)), 4)

        scores.append(score)
        if score >= resolved_settings.rag_min_score:
            matches.append(doc_text)
            sources.append(source)

    top_score = max(scores) if scores else 0.0
    sufficient = bool(matches) and top_score >= resolved_settings.rag_min_score

    updated_ctx = PolicyContext(
        matched_policies=_merge_unique(policy_ctx.matched_policies, matches),
        sources=_merge_unique(policy_ctx.sources, sources),
        mcp_fallback_used=policy_ctx.mcp_fallback_used,
        open_questions=list(policy_ctx.open_questions),
    )

    if tool_context is not None:
        tool_context.state["policy_context"] = updated_ctx.model_dump()
        tool_context.state["_rag_last_scores"] = scores

    return {
        "matches": matches,
        "sources": sources,
        "scores": scores,
        "top_score": top_score,
        "sufficient": sufficient,
    }


def evaluate_retrieval(
    tool_context: ToolContext | None = None,
    min_score: float | None = None,
    scores: list[float] | None = None,
    *,
    settings: ArchGuardSettings | None = None,
) -> dict[str, Any]:
    """Evaluate whether local RAG retrieval meets the sufficiency threshold."""
    resolved_settings = settings or get_settings()
    threshold = resolved_settings.rag_min_score if min_score is None else float(min_score)
    policy_ctx = _load_policy_context(tool_context)

    if scores is not None:
        effective_scores = [float(s) for s in scores]
    elif tool_context is not None:
        raw_scores = tool_context.state.get("_rag_last_scores") or []
        effective_scores = [float(s) for s in raw_scores]
    else:
        effective_scores = []

    top_score = max(effective_scores) if effective_scores else 0.0
    sufficient = bool(policy_ctx.matched_policies) and top_score >= threshold

    return {
        "sufficient": sufficient,
        "top_score": top_score,
        "min_score": threshold,
        "matched_count": len(policy_ctx.matched_policies),
        "sources": list(policy_ctx.sources),
    }
