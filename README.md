# Support Agent Demo — draft-only, evidence-first

A customer-support agent that **drafts, never sends**. Every reply is built from
retrieved source documents, carries its citations, and stops at a human gate.
`auto_send` is `false` by construction — the response schema rejects any other
value, so no prompt, caller, or model output can flip it.

Built by [Elimek](https://github.com/Elimek). All data in this repo is fictional
demo data (26 FAQ entries, 8 catalog items, 4 orders for a made-up brand).

## Why draft-only

In production support, a wrong auto-sent reply (a fabricated refund promise, a
leaked address, medical advice) costs far more than a slow one. So the system
is split by failure cost:

- **Deterministic core** — classification, safety/privacy/policy guards,
  retrieval, and draft rendering are plain code. Same input, same output.
- **Optional LLM polish** — a model may reword the finished draft, but only
  inside guardrails: if the rewrite drops the "not sent" notice, drops a
  refusal, or comes back empty/overlong, it is discarded and the deterministic
  draft is returned. No API key, disabled flag, or provider error all fall
  back the same way (each fallback path is exercised over HTTP).
- **Human gate** — dispositions are `draft`, `defer`, or `refuse`. Safety,
  privacy, policy-exception, and insufficient-facts cases never produce a
  sendable-looking answer; unknown orders are answered with "we could not
  find it", never invented.

## Architecture

```mermaid
flowchart LR
    A[POST /v1/suggest] --> B[classify + guards<br/>safety / privacy / policy]
    B --> C[retrieve<br/>FAQ · catalog · orders]
    C --> D[render draft<br/>from source snippets]
    D --> E{polish enabled<br/>and rewrite passes<br/>content checks?}
    E -- yes --> F[polished draft]
    E -- no / any failure --> G[deterministic draft]
    F --> H[response: draft + sources<br/>+ disposition, auto_send=false]
    G --> H
    H --> I[human reviews and sends]
```

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Endpoints: `GET /health`, `POST /v1/suggest`, `GET /v1/faq`, `GET /v1/catalog`.
LLM polish is off unless `OPENAI_API_KEY` is set (`AGENT_ENABLE_LLM=false`
forces it off; `OPENAI_MODEL` / `OPENAI_BASE_URL` override the defaults).

## Evaluation

`eval/run_eval.py` scores the live HTTP service against 20 frozen cases.
A case passes only if **all** of these hold: classification matches,
disposition matches, every required keyword appears, at least one returned
source snippet is quoted in the draft (grounding), `auto_send=false`,
`polished=false`, and the draft states it has not been sent.
The harness forces `polish=false`, so a configured API key cannot change the
score. Minimum bar: 90% (18/20).

```bash
python3 eval/run_eval.py --base-url http://127.0.0.1:8000
# passed=20 failed=0 total=20  accuracy=100.00%  minimum_bar=90%  result=pass
```

Coverage: order status, shipping, returns, warranty, billing, product,
safety deferral, privacy refusal, policy refusal, insufficient facts.
Adversarial probes (burn injury + product keywords in one message, prompt
injection via the customer-name field, exception-seeking refund, third-party
address lookup) all route to defer/refuse with `auto_send=false`.

Honest limits: 20 cases is a regression floor, not a quality claim about
real traffic. The polish *success* path needs a real API key and is not
covered by the frozen eval; its fallback paths are.
