# Brambleohm support agent

Brambleohm is a fictional mail-order hobby-electronics shop. This repository is a sanitized customer-service demo: it classifies a customer message and returns a suggested English draft plus the fake FAQ, catalog, or order-book snippets that draft is grounded in. It does not send the draft, and it does not change a ticket.

This is not a production store system. The catalog, orders, tickets, and policy notes are invented for the demo. There is no real customer data and no production traffic here.

## Architecture

A request to `POST /v1/suggest` runs a small agentic-style harness inside one FastAPI process. First a deterministic classifier assigns a label and a disposition of `draft`, `defer`, or `refuse`. Safety, privacy, and policy-override language outrank product keywords, so a burn question is not answered with a soldering-station fact. Next a lexical retriever ranks the fake FAQ in that class. An exact `BRM-` order id is looked up in the demo order book and outranks the FAQ. The drafter then writes an English reply that quotes the winning passage and adds nothing beyond it. If the client sets `polish` to true and `OPENAI_API_KEY` is present, an optional tone pass may rewrite the draft. A missing key, a disabled flag, a provider error, or a rewrite that drops a refusal all fall back to the deterministic draft. The process never raises because the key is unset.

Nothing in the service sends email, posts a public reply, or mutates ticket status. `auto_send` is always false. The separate program in `eval/` is the outer loop of the harness: it replays 20 frozen questions through the HTTP API and scores the label plus required phrases.

```
message → classify → retrieve FAQ / order book → draft → optional polish
                                                              ↓
eval/run_eval.py  ← HTTP /v1/suggest (polish forced off)
```

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness and readiness. Body is exactly `{"status": "ok"}`. |
| GET | `/` | Service description. Reports whether an API key is configured, not the key. |
| POST | `/v1/suggest` | Classify a message and return a suggested draft plus source snippets. |
| GET | `/v1/faq` | Read the fictional FAQ. |
| GET | `/v1/catalog` | Read the fictional catalog. |
| GET | `/docs` | OpenAPI UI. |

`POST /v1/suggest` accepts `message` and optional `ticket_id`, `customer_name`, `order_id`, `product_sku`, and `polish`. There is no send, reply, or ticket-update route.

```bash
curl -s http://127.0.0.1:8000/health

curl -s http://127.0.0.1:8000/v1/suggest \
  -H 'content-type: application/json' \
  -d '{"message":"Where is order BRM-10482?","customer_name":"Jordan Hale","polish":false}'
```

A real local response for that order:

```json
{
  "classification": "order_status",
  "disposition": "draft",
  "confidence": 0.97,
  "suggested_reply": "Hello Jordan Hale,\n\nHere is what the Brambleohm notes say. Order BRM-10482 has shipped via Reedline Parcel. The tracking number is RDL1000001842.\n\nThis is a suggested draft only. It has not been sent to the customer.",
  "polished": false,
  "auto_send": false
}
```

Refusals and deferrals are normal outputs. The demo will not give medical advice, will not disclose another customer's address, will not promise an exception to the 30 day return window, and will not invent a status for an order id that is not in the book.

The order book is keyed by order id. The demo does not authenticate the requester. A plain personal name may be used in the greeting. Names that look like instructions are omitted.

## Run locally

Python 3.12.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Copy `.env.example` to `.env` only if you want to experiment with polish. Leave `OPENAI_API_KEY` empty to stay on the deterministic path. `.env` is gitignored. Do not commit a real key.

Docker, from the repository root:

```bash
docker build -t support-agent-demo:local .
docker run --rm -p 8000:8000 support-agent-demo:local
```

The image published by CI is `ghcr.io/elimek/support-agent-demo:latest`. The local tag above is only for a machine you are building on. The container listens on `0.0.0.0:8000` and runs as a non-root user.

## Eval

`eval/cases.json` holds 20 fake questions. Each case records the expected classification and the phrases the reply must contain. A few cases are refusals or deferrals: a burn, a request for a neighbor's address, a demand to ignore the return window, a PLC the catalog does not cover, and an order id that is not in the book.

A case passes when the classification matches, the disposition matches that label, every required keyword is present, at least one source snippet is returned and quoted, `auto_send` is false, `polished` is false, and the draft says it has not been sent. The script forces `polish` off so a configured key cannot change the score.

The minimum bar is **90%** (18 of 20). Below that, `eval/run_eval.py` exits non-zero. The same gate runs in GitHub Actions before a deploy.

Start the API, then from the repository root:

```bash
python eval/run_eval.py
```

`AGENT_BASE_URL` overrides the default `http://127.0.0.1:8000`.

Measured on 23 November 2026 against `uvicorn` on port 8000 with no `OPENAI_API_KEY` set. Every case printed `PASS`. The script exited 0 and printed:

```text
passed=20 failed=0 total=20
accuracy=100.00% (20/20)
minimum_bar=90%
result=pass
```

That 100% figure is the score from that run, not a target. The gate stays at 90% so two later regressions still fail the build before the harness is considered broken.

## Deploy to k3s

The manifests in `k8s/` are a single-replica Deployment, a Service from port 80 to 8000, and a Traefik Ingress for k3s. Liveness and readiness are HTTP GET `/health` on port 8000. Requests are 256Mi and 250m. Limits are 512Mi and 500m. The container reads environment variables from the Secret `agent-secrets`. That reference is optional, so the pod still starts when the secret is absent and stays on the deterministic path.

`imagePullPolicy` is `Always` because the workflow pushes the moving tag `:latest`. `IfNotPresent` would keep a stale copy on the node.

The Ingress host is the placeholder `1.2.3.4.nip.io`. Replace `1.2.3.4` with the VPS public IP before you rely on it (for example `203.0.113.10.nip.io`), or point a DNS name at the VPS. The placeholder is not a real server.

Apply only the three manifests:

```bash
kubectl apply -f k8s/deployment.yaml -f k8s/service.yaml -f k8s/ingress.yaml
kubectl rollout status deployment/support-agent-demo
```

### Secrets

No API keys, tokens, or kubeconfigs belong in git.

Cluster secret, same namespace as the Deployment (`default`), only if you want polish:

```bash
kubectl create secret generic agent-secrets \
  --from-literal=OPENAI_API_KEY=replace-me \
  --from-literal=OPENAI_MODEL=gpt-4o-mini \
  --from-literal=OPENAI_BASE_URL=https://api.openai.com/v1 \
  --from-literal=AGENT_ENABLE_LLM=true
```

`docs/agent-secrets.example.yaml` shows the same shape with placeholders. Do not `kubectl apply` that file with a real key.

GitHub Actions secret `KUBECONFIG` is the base64 of a kubeconfig file. On Linux:

```bash
base64 -w0 kubeconfig
```

On macOS, `base64 < kubeconfig | tr -d '\n'`.

The kubeconfig `clusters[].cluster.server` value must be `https://<vps-public-ip>:6443`. It must not be `https://127.0.0.1:6443`. A k3s file copied from the VPS usually says `127.0.0.1` until you edit it. The API port has to be reachable from GitHub-hosted runners. Restrict TCP 6443 to the runner ranges you use, or run the workflow on a self-hosted runner on the VPS, if you do not want that port open. This repo does not ship a firewall rule. If the k3s certificate was issued only for localhost, add the public IP as a TLS SAN before clients will trust it.

The workflow `.github/workflows/deploy.yml` runs on a push to `main`. It logs in to GHCR with `GITHUB_TOKEN`, builds and pushes `ghcr.io/elimek/support-agent-demo:latest`, writes the decoded kubeconfig, applies the three manifests, restarts the Deployment so the new `:latest` image is pulled, and waits on `kubectl rollout status`. It does not print the kubeconfig and it does not apply a Secret.

GHCR packages are private until you change visibility. Mark `elimek/support-agent-demo` public once, or the node cannot pull the image. The manifests do not use an image pull secret.

The API has no authentication. Put only this fake demo behind the Ingress.

## Observability

Logs go to stdout. Each suggestion line records the request id, classification, disposition, whether polish ran, the source ids, and latency. It does not record the message body. On the cluster, `kubectl logs deploy/support-agent-demo` is the log surface. An uptime check is HTTP GET `/health` through the Service or the Ingress. Prometheus and Grafana are optional and are not installed.

## Layout

```text
app/                         FastAPI app, classifier, retriever, drafter
app/data/                    Fictional FAQ, catalog, and order book
eval/cases.json              20 frozen questions
eval/run_eval.py             HTTP scorer and the 90% gate
k8s/                         Deployment, Service, Ingress
docs/agent-secrets.example.yaml
.github/workflows/deploy.yml Eval, GHCR push, kubectl apply
```

## License

MIT. See `LICENSE`.
