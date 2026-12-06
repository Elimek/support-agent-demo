"""Load the fictional FAQ, catalog, and order book."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

from app.labels import LABELS

DATA_DIR = Path(__file__).resolve().parent / "data"

ORDER_STATUSES = {
    "shipped": "shipped",
    "processing": "processing",
    "delivered": "delivered",
    "return_received": "return",
}


@dataclass(frozen=True)
class Document:
    source_id: str
    title: str
    snippet: str
    body: str
    classifications: tuple[str, ...]
    kind: str
    score: float = 0.0
    sku: str | None = None

    def scored(self, score: float) -> Document:
        return replace(self, score=score)


@dataclass(frozen=True)
class Knowledge:
    faq: tuple[Document, ...]
    catalog: dict[str, Document]
    orders: dict[str, Document]

    @classmethod
    def load(cls, data_dir: Path | None = None) -> Knowledge:
        root = data_dir or DATA_DIR
        faq = tuple(_load_faq(root / "faq.json"))
        catalog = _load_catalog(root / "catalog.json")
        orders = _load_orders(root / "orders.json")
        _require_labels(faq)
        return cls(faq=faq, catalog=catalog, orders=orders)


def _read_list(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError(f"{path.name} must be a non-empty list")
    return data


def _classifications(raw: dict, source: str) -> tuple[str, ...]:
    labels = raw.get("classifications")
    if not isinstance(labels, list) or not labels:
        raise ValueError(f"{source} needs classifications")
    cleaned = tuple(str(label) for label in labels)
    unknown = [label for label in cleaned if label not in LABELS]
    if unknown:
        raise ValueError(f"{source} has unknown labels: {unknown}")
    return cleaned


def _load_faq(path: Path) -> list[Document]:
    docs: list[Document] = []
    seen: set[str] = set()
    for raw in _read_list(path):
        source_id = str(raw["id"]).strip()
        if not source_id or source_id in seen:
            raise ValueError(f"duplicate or empty faq id: {source_id!r}")
        seen.add(source_id)
        snippet = str(raw["snippet"]).strip()
        if not snippet:
            raise ValueError(f"{source_id} has an empty snippet")
        body = str(raw.get("body") or snippet).strip()
        docs.append(
            Document(
                source_id=source_id,
                title=str(raw["title"]).strip(),
                snippet=snippet,
                body=body,
                classifications=_classifications(raw, source_id),
                kind="faq",
            )
        )
    return docs


def _load_catalog(path: Path) -> dict[str, Document]:
    catalog: dict[str, Document] = {}
    for raw in _read_list(path):
        sku = str(raw["sku"]).strip().upper()
        if sku in catalog:
            raise ValueError(f"duplicate sku: {sku}")
        summary = str(raw["summary"]).strip()
        catalog[sku] = Document(
            source_id=f"catalog:{sku}",
            title=str(raw["name"]).strip(),
            snippet=summary,
            body=summary,
            classifications=("product",),
            kind="catalog",
            sku=sku,
        )
    return catalog


def _load_orders(path: Path) -> dict[str, Document]:
    orders: dict[str, Document] = {}
    for raw in _read_list(path):
        order_id = str(raw["order_id"]).strip().upper()
        if order_id in orders:
            raise ValueError(f"duplicate order: {order_id}")
        status = str(raw["status"]).strip()
        snippet = str(raw["snippet"]).strip()
        expected = ORDER_STATUSES.get(status)
        if expected is None:
            raise ValueError(f"{order_id} has unknown status {status}")
        if expected not in snippet.lower():
            raise ValueError(f"{order_id} snippet does not mention status {status}")
        tracking = str(raw.get("tracking_number") or "").strip()
        if tracking and tracking not in snippet:
            raise ValueError(f"{order_id} snippet is missing tracking number")
        orders[order_id] = Document(
            source_id=f"order:{order_id}",
            title=f"Order {order_id}",
            snippet=snippet,
            body=snippet,
            classifications=("order_status",),
            kind="order",
            score=10.0,
            sku=str(raw.get("sku") or "").strip().upper() or None,
        )
    return orders


def _require_labels(faq: tuple[Document, ...]) -> None:
    covered: set[str] = set()
    for doc in faq:
        covered.update(doc.classifications)
    missing = LABELS - covered
    if missing:
        raise ValueError(f"faq is missing labels: {sorted(missing)}")
