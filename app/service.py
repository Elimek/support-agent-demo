"""Orchestrate classify → retrieve → draft → optional polish."""

from __future__ import annotations

from app.classify import Decision, classify, find_sku
from app.draft import render
from app.knowledge import Document, Knowledge
from app.polish import maybe_polish
from app.retrieve import prefer, rank_documents
from app.schemas import SuggestRequest, SuggestResponse, SourceHit, safe_customer_name

# Guard-rail decisions quote a specific passage even if another passage
# shares a few words with the message.
PREFERRED: dict[str, str] = {
    "safety_defer": "faq-safety",
    "privacy_request": "faq-privacy",
    "policy_exception": "faq-policy-exception",
    "unknown_equipment": "faq-compat",
    "missing_order_id": "faq-missing-order",
    "unknown_order": "faq-unknown-order",
    "low_score": "faq-general",
}


def validate_knowledge(knowledge: Knowledge) -> None:
    ids = {doc.source_id for doc in knowledge.faq}
    missing = sorted(set(PREFERRED.values()) - ids)
    if missing:
        raise RuntimeError(f"faq is missing required ids: {missing}")


async def build_suggestion(payload: SuggestRequest, knowledge: Knowledge) -> SuggestResponse:
    decision = classify(
        payload.message,
        known_order_ids=set(knowledge.orders),
        context_order_id=payload.order_id,
    )
    sku = find_sku(payload.message, payload.product_sku, set(knowledge.catalog))
    sources = _sources(knowledge, decision, payload.message, sku)
    reply = render(
        safe_customer_name(payload.customer_name),
        decision.disposition,
        decision.classification,
        _evidence(sources),
    )
    reply, polished = await maybe_polish(reply, enabled=payload.polish)
    return SuggestResponse(
        classification=decision.classification,
        disposition=decision.disposition,
        confidence=decision.confidence,
        suggested_reply=reply,
        sources=[_hit(src) for src in sources],
        rules=list(decision.rules),
        polished=polished,
        auto_send=False,
    )


def _sources(
    knowledge: Knowledge,
    decision: Decision,
    message: str,
    sku: str | None,
) -> list[Document]:
    head: list[Document] = []
    if decision.reason == "unknown_order" and decision.order_id:
        head.append(_missing_order(decision.order_id))
    elif decision.classification == "order_status" and decision.order_id in knowledge.orders:
        head.append(knowledge.orders[decision.order_id])

    pool = [doc for doc in knowledge.faq if decision.classification in doc.classifications]
    ranked = prefer(rank_documents(pool, message), PREFERRED.get(decision.reason))
    catalog = _catalog_hit(knowledge, sku, message)

    sources: list[Document] = []
    seen: set[str] = set()

    def add(doc: Document | None) -> None:
        if doc is None or doc.source_id in seen or len(sources) >= 3:
            return
        sources.append(doc)
        seen.add(doc.source_id)

    for doc in head:
        add(doc)
    if ranked:
        add(ranked[0])
    add(catalog)
    for doc in ranked[1:]:
        # Extra passages have to actually overlap the message. A zero score
        # would only pad the source list.
        if doc.score < 2:
            continue
        add(doc)
    if not sources and ranked:
        add(ranked[0])
    return sources


def _catalog_hit(knowledge: Knowledge, sku: str | None, message: str) -> Document | None:
    if not sku or sku not in knowledge.catalog:
        return None
    scored = rank_documents([knowledge.catalog[sku]], message)[0]
    if scored.score == 0:
        return knowledge.catalog[sku].scored(1.0)
    return scored


def _missing_order(order_id: str) -> Document:
    snippet = f"We could not find order {order_id} in the demo order book."
    return Document(
        source_id=f"order:{order_id}",
        title=f"Order {order_id}",
        snippet=snippet,
        body=snippet,
        classifications=("insufficient_facts",),
        kind="order_miss",
        score=10.0,
    )


def _evidence(sources: list[Document]) -> str:
    for kind in ("order", "order_miss"):
        for src in sources:
            if src.kind == kind:
                return src.snippet
    for src in sources:
        if src.kind == "faq":
            return src.snippet
    if sources:
        return sources[0].snippet
    return "We do not have a grounded note for that yet."


def _hit(src: Document) -> SourceHit:
    return SourceHit(
        source_id=src.source_id,
        title=src.title,
        snippet=src.snippet,
        score=round(src.score, 2),
    )
