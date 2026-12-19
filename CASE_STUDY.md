# Case study: a support-draft agent that is allowed to be wrong — but never allowed to send

**TL;DR.** A customer-support agent for ecommerce that drafts replies for human review.
It classifies each message, grounds every draft in a retrieved fact pack, and refuses or
defers anything it cannot source. It has **no send path at all**: `auto_send` is hard-false,
there is no reply or ticket-update route, and a fabricated fact vetoes the whole draft.
Public eval: **20/20** frozen cases, with the pass bar deliberately kept at 90%.

> De-sensitisation note: the runnable demo in this repository runs against a fictional
> shop (Brambleohm) with invented catalog, orders and tickets. This case study describes
> the *method* generalised from production work. No employer, no customer data, no real
> tickets, no internal volumes or financials appear anywhere in it.

---

## 1. The problem

Support replies look like a writing task. In production they are a **facts task**:

- A reply that says "your order has shipped" is a claim about a database, not a sentence.
- The cost of a wrong claim is not a bad grade — it is a refund argument, a chargeback,
  or a customer quoting your own words back at you.
- Humans reviewing drafts are busy. If the agent is *usually* right, reviewers stop
  checking — which is exactly when the one fabricated tracking number gets through.

So the design goal was never "write nicely". It was: **make it structurally hard for
an unsourced fact to reach a human's clipboard.**

## 2. The system

```text
message → classify → retrieve FAQ / order book → draft → optional tone polish
                                                    ↓
eval/run_eval.py  ← HTTP /v1/suggest (polish forced off)
```

- **Deterministic classifier first.** Each message gets a label and a disposition:
  `draft`, `defer`, or `refuse`. Safety, privacy and policy-override language outrank
  product keywords — a question about a burn is never answered with a product fact.
- **Fact pack before drafting.** An exact order id is looked up in the order book and
  outranks the FAQ. The drafter may only quote the winning passage and add nothing
  beyond it.
- **Refusals are normal outputs.** The agent will not give medical advice, will not
  disclose another customer's address, will not promise an exception to the return
  window, and will not invent a status for an order id that is not in the book.
- **Polish is untrusted.** An optional LLM tone pass may rewrite a draft — but a
  missing key, a provider error, or a rewrite that drops a refusal all fall back to
  the deterministic draft. The process never raises because a key is unset.

## 3. The eval is the product

`eval/cases.json` holds 20 frozen questions. A case passes only when **all** of these hold:

- classification and disposition match the expected label,
- every required phrase is present,
- at least one source snippet is returned **and quoted** in the draft,
- `auto_send` is false, `polished` is false,
- and the draft states it has not been sent.

Measured run (23 Nov 2026, deterministic path, no API key): **20/20, accuracy 100%**,
script exit 0. Re-run 18 Dec 2026: 20/20 again.

The pass bar stays at **90% (18/20)**, not 100%. That is deliberate: a bar set at the
best observed score teaches the team to fear the eval instead of using it. Two
regressions must be able to fail the build *before* anyone calls the harness broken.

Beyond the frozen set, my production evaluation method separates two kinds of fact
failure that most scorecards merge:

- **Fabricated** — the draft states something the source records contradict.
  One occurrence vetoes the entire batch.
- **Unsourced** — the draft states something no source record can confirm.
  That draft fails, and the batch cannot be rated fully passing.

Adoption rate and average human edit distance are measured too — but
**measure-first**: baselines come from the first weeks of real drafts, never from
targets invented in advance.

## 4. The failure the eval could not see: stale drafts

Every eval above tests the draft **at generation time**. Production taught a
different failure:

> A draft is written while an order is still unshipped, and correctly says so.
> The order then ships. A colleague, trusting the draft, adopts it an hour later —
> and sends a reply that was true when written and false when used.

The draft did not hallucinate. **The world changed between check and use** — the
classic time-of-check/time-of-use (TOCTOU) problem, wearing a customer-service hat.

The guard design that came out of it has three layers, because no single one is reliable:

1. **Event-driven invalidation.** When an underlying fact changes (fulfilment,
   refund, cancellation), every un-adopted draft that cited the old fact is
   withdrawn and replaced with a colleague-only warning.
2. **Just-in-time recheck.** Immediately before a human adopts a draft, its cited
   facts are re-read from the source systems and compared with the snapshot the
   draft was built on. Events get lost and arrive out of order; this is the last gate.
3. **TTL + reconciliation.** Drafts older than their freshness window are demoted
   to "needs recheck", and a periodic sweep reconciles drafts against current facts
   as a backstop.

And the eval grows three new metrics: **stale rate** (how many drafts went stale),
**catch latency** (how fast staleness was caught), and **stale escapes** (stale
drafts that still reached a human as usable — the only one that must be zero).

## 5. What I took from this

- A demo agent answers questions. A production agent survives **reviewers, delays,
  and facts that move**.
- The most dangerous output is not the obviously wrong one; it is the one that was
  right an hour ago.
- If your eval only tests generation time, you have tested the easy half.

*Interview version: "I built a support agent that cannot send anything — and then
had to defend it against time itself. The draft was correct; the world moved.
That is when I stopped treating eval as a score and started treating it as a
guard system: fabrication vetoes, freshness windows, and a recheck at the exact
moment a human acts."*

---

Runnable code and eval: this repository.
Companion fixtures: [synthetic-cs-draft-checks](https://github.com/Elimek/synthetic-cs-draft-checks) ·
[harness-sensitivity-audit](https://github.com/Elimek/harness-sensitivity-audit) ·
[ticket-queue-harness](https://github.com/Elimek/ticket-queue-harness) ·
[idempotent-returns-guard](https://github.com/Elimek/idempotent-returns-guard)
