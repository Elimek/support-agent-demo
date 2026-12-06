"""Turn a grounded snippet into a suggested reply. The reply is never sent."""

from __future__ import annotations

_LEADS = {
    "draft": "Here is what the Brambleohm notes say.",
    "defer": "I don't have a confirmed answer for that yet.",
    "refuse": "I can't help with that request.",
}

_CLOSING = "This is a suggested draft only. It has not been sent to the customer."


def render(
    customer_name: str | None,
    disposition: str,
    classification: str,
    evidence: str,
) -> str:
    greeting = f"Hello {customer_name}," if customer_name else "Hello,"
    if classification == "defer_safety":
        lead = "Please don't wait on us for this."
    else:
        lead = _LEADS[disposition]
    return f"{greeting}\n\n{lead} {evidence}\n\n{_CLOSING}"
