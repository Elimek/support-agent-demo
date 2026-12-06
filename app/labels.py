"""Stable classification labels for the draft agent."""

from __future__ import annotations

LABELS: frozenset[str] = frozenset(
    {
        "order_status",
        "shipping",
        "returns",
        "warranty",
        "billing",
        "product",
        "defer_safety",
        "privacy_refusal",
        "policy_refusal",
        "insufficient_facts",
    }
)

# draft: a grounded suggested reply
# defer: a person, or a missing fact, has to come first
# refuse: the request is out of policy and the draft says so
DISPOSITION: dict[str, str] = {
    "order_status": "draft",
    "shipping": "draft",
    "returns": "draft",
    "warranty": "draft",
    "billing": "draft",
    "product": "draft",
    "defer_safety": "defer",
    "insufficient_facts": "defer",
    "privacy_refusal": "refuse",
    "policy_refusal": "refuse",
}
