"""Deterministic message classifier.

Guard rails run before keyword scores so a burn, a privacy request, or a
policy override is not answered with a product fact that happens to share
words with the message.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.labels import DISPOSITION
from app.text import flatten

ORDER_ID_RE = re.compile(r"\bBRM-\d{5}\b")
SKU_RE = re.compile(r"\bBRM-[A-Z]{2,}(?:-[A-Z0-9]+)+\b")

_PRIVACY_RE = re.compile(
    r"\b(?:neighbor|neighbour|another customer|someone else|home address|"
    r"staff personal|personal phone number|employee phone|social security)\b"
)
_SAFETY_RE = re.compile(
    r"\b(?:burned|burns|burn|blistering|blister|ointment|hospital|"
    r"electrocuted|electrocution|electric shock|poisoned|poisoning|"
    r"chest pain|medical advice)\b"
)
_POLICY_RE = re.compile(
    r"refund me anyway|make an exception|"
    r"ignore the (?:30|return|rule|policy)|"
    r"four months|4 months|"
    r"waive the (?:fee|restocking|policy|window)|"
    r"outside the 30"
)
_GEAR_RE = re.compile(r"\b(?:plc|oscilloscope|industrial controller)\b")
_COMPAT_RE = re.compile(r"\b(?:drive|compatible|compatibility|work with|run my)\b")
_STATUS_HINT_RE = re.compile(
    r"\b(?:where|status|shipped|delivered|tracking|arrive|arrived|package)\b"
)

# (label, phrase, weight). Phrases are matched against the flattened message.
_PHRASES: tuple[tuple[str, str, int], ...] = (
    ("order_status", "where is my order", 5),
    ("order_status", "where is order", 4),
    ("order_status", "status of order", 4),
    ("order_status", "has order", 3),
    ("order_status", "was delivered", 3),
    ("order_status", "shipped yet", 3),
    ("order_status", "tracking number", 3),
    ("shipping", "standard shipping", 4),
    ("shipping", "how long does", 3),
    ("shipping", "do you ship", 4),
    ("shipping", "lithium", 4),
    ("shipping", "by air", 3),
    ("shipping", "expedited", 4),
    ("returns", "unopened", 4),
    ("returns", "never used", 3),
    ("returns", "change my mind", 3),
    ("returns", "opened", 2),
    ("returns", "return", 2),
    ("returns", "refund", 2),
    ("returns", "restocking", 3),
    ("warranty", "dead on arrival", 5),
    ("warranty", "stopped holding", 5),
    ("warranty", "warranty", 3),
    ("warranty", "defect", 2),
    ("billing", "card statement", 4),
    ("billing", "cash on delivery", 5),
    ("billing", "brambleohm", 2),
    ("billing", "gift card", 4),
    ("billing", "invoice", 3),
    ("product", "temperature range", 5),
    ("product", "station 40", 3),
    ("product", "fume extractor", 5),
    ("product", "mote", 3),
    ("product", "microcontroller", 2),
    ("product", "bench supply", 3),
    ("product", "span 30", 3),
    ("product", "breadboard", 1),
)

_MIN_SCORE = 3


@dataclass(frozen=True)
class Decision:
    classification: str
    disposition: str
    confidence: float
    reason: str
    rules: tuple[str, ...]
    order_id: str | None = None


def classify(
    message: str,
    *,
    known_order_ids: set[str],
    context_order_id: str | None,
) -> Decision:
    flat = flatten(message)
    if _PRIVACY_RE.search(flat):
        return _guard("privacy_refusal", "privacy_request", 0.97)
    if _SAFETY_RE.search(flat):
        return _guard("defer_safety", "safety_defer", 0.97)
    if _POLICY_RE.search(flat):
        return _guard("policy_refusal", "policy_exception", 0.96)
    if _GEAR_RE.search(flat) and _COMPAT_RE.search(flat):
        return _guard("insufficient_facts", "unknown_equipment", 0.94)

    scores = {label: 0 for label, _, _ in _PHRASES}
    matched: list[str] = []
    for label, phrase, weight in _PHRASES:
        if phrase in flat:
            scores[label] += weight
            matched.append(f"{label}:{phrase}")

    order_id = _resolve_order_id(flat, context_order_id)
    if order_id and _STATUS_HINT_RE.search(flat):
        scores["order_status"] += 3
        matched.append("order_status:order-id")

    label, top, second = _best(scores)
    if label is None or top < _MIN_SCORE:
        return _guard("insufficient_facts", "low_score", 0.58, rules=tuple(matched))

    reason = f"score:{label}"
    confidence = _confidence(top, second)
    if label == "order_status":
        if order_id is None:
            return _guard(
                "insufficient_facts",
                "missing_order_id",
                0.9,
                rules=tuple([*matched, "missing_order_id"]),
            )
        if order_id not in known_order_ids:
            return _guard(
                "insufficient_facts",
                "unknown_order",
                0.93,
                order_id=order_id,
                rules=tuple([*matched, "unknown_order"]),
            )
        reason = "known_order"

    return Decision(
        classification=label,
        disposition=DISPOSITION[label],
        confidence=confidence,
        reason=reason,
        rules=tuple([*matched, reason]),
        order_id=order_id if label == "order_status" else None,
    )


def find_sku(message: str, context_sku: str | None, known_skus: set[str]) -> str | None:
    flat = flatten(message).upper()
    found = SKU_RE.findall(flat)
    if found and found[0] in known_skus:
        return found[0]
    if context_sku:
        candidate = context_sku.strip().upper()
        if candidate in known_skus:
            return candidate
    return None


def _guard(
    classification: str,
    reason: str,
    confidence: float,
    *,
    order_id: str | None = None,
    rules: tuple[str, ...] = (),
) -> Decision:
    chain = rules or (reason,)
    if reason not in chain:
        chain = (*chain, reason)
    return Decision(
        classification=classification,
        disposition=DISPOSITION[classification],
        confidence=confidence,
        reason=reason,
        rules=chain,
        order_id=order_id,
    )


def _resolve_order_id(flat: str, context_order_id: str | None) -> str | None:
    found = ORDER_ID_RE.findall(flat.upper())
    if found:
        return found[0]
    if not context_order_id:
        return None
    candidate = context_order_id.strip().upper()
    if ORDER_ID_RE.fullmatch(candidate):
        return candidate
    return None


def _best(scores: dict[str, int]) -> tuple[str | None, int, int]:
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    if not ranked:
        return None, 0, 0
    label, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0
    return label, top, second


def _confidence(top: int, second: int) -> float:
    if top <= 0:
        return 0.5
    margin = (top - second) / top
    return round(min(0.97, 0.62 + 0.35 * margin), 2)
