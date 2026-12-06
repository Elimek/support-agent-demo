"""Lexical retrieval over the fictional FAQ.

Exact order-id hits are assembled by the service. This module only ranks
passages that were written into the demo knowledge base.
"""

from __future__ import annotations

import re

from app.knowledge import Document

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_STOP = frozenset(
    """
    a an the is are do does did i my me you your we our to of and or for on in it
    this that with if can what please just has have been was were be at from by who
    how long still yet am so not no but they them their after before when where
    which will would should could about into than then there here any all some such
    only its it it's
    """.split()
)


def tokens(text: str) -> set[str]:
    return {tok for tok in _TOKEN_RE.findall(text.lower()) if tok not in _STOP and len(tok) > 1}


def rank_documents(docs: list[Document], message: str) -> list[Document]:
    query = tokens(message)
    scored: list[Document] = []
    for doc in docs:
        overlap = query & tokens(f"{doc.title} {doc.snippet} {doc.body}")
        scored.append(doc.scored(float(len(overlap))))
    scored.sort(key=lambda doc: (-doc.score, doc.source_id))
    return scored


def prefer(docs: list[Document], source_id: str | None) -> list[Document]:
    if not source_id:
        return docs
    for index, doc in enumerate(docs):
        if doc.source_id == source_id:
            bumped = doc.scored(max(doc.score, 1.0))
            return [bumped, *docs[:index], *docs[index + 1 :]]
    return docs
