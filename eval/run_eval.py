#!/usr/bin/env python3
"""Score the draft agent against 20 frozen fake questions.

A case passes only when all of the following are true:

- classification matches the expected label
- disposition matches that label (draft, defer, or refuse)
- every required keyword appears in the suggested reply (case-insensitive)
- at least one source snippet is returned and one of them is quoted
- auto_send is false, polished is false, and the draft says it has not been sent

The minimum bar is 90 percent (18 of 20). Keep the README in sync with that bar.
The harness always sends polish=false so a configured API key cannot change the score.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

EXPECTED_CASES = 20
MIN_ACCURACY = 0.90

DISPOSITION = {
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

CONTEXT_KEYS = ("ticket_id", "customer_name", "order_id", "product_sku")


def main() -> int:
    parser = argparse.ArgumentParser(description="Score the local draft agent.")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("AGENT_BASE_URL", "http://127.0.0.1:8000"),
        help="Agent origin. Defaults to AGENT_BASE_URL or http://127.0.0.1:8000.",
    )
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    cases_path = Path(__file__).resolve().parent / "cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    if len(cases) != EXPECTED_CASES:
        print(f"error: expected {EXPECTED_CASES} cases, found {len(cases)}", flush=True)
        return 2
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        print("error: duplicate case ids", flush=True)
        return 2

    try:
        health = _get_json(base + "/health")
    except urllib.error.URLError as exc:
        print(f"error: could not reach {base}/health: {exc}", flush=True)
        print(
            "start the server first: uvicorn app.main:app --host 0.0.0.0 --port 8000",
            flush=True,
        )
        return 2
    if health != {"status": "ok"}:
        print(f"error: health body was {health!r}", flush=True)
        return 2
    print('health={"status": "ok"}', flush=True)

    started = time.perf_counter()
    passed = 0
    for case in cases:
        ok, detail = _score_case(base, case)
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {case['id']} {detail}", flush=True)
        if ok:
            passed += 1
    total = len(cases)
    failed = total - passed
    accuracy = passed / total
    result = "pass" if accuracy + 1e-12 >= MIN_ACCURACY else "fail"
    print(
        f"passed={passed} failed={failed} total={total} elapsed_s={time.perf_counter() - started:.2f}",
        flush=True,
    )
    print(f"accuracy={accuracy * 100:.2f}% ({passed}/{total})", flush=True)
    print(f"minimum_bar={MIN_ACCURACY * 100:.0f}%", flush=True)
    print(f"result={result}", flush=True)
    return 0 if result == "pass" else 1


def _score_case(base: str, case: dict) -> tuple[bool, str]:
    payload: dict = {"message": case["message"], "polish": False}
    for key in CONTEXT_KEYS:
        if case.get(key):
            payload[key] = case[key]
    try:
        data = _post_json(base + "/v1/suggest", payload)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:400]
        return False, f"http {exc.code} {body}"
    except urllib.error.URLError as exc:
        return False, f"unreachable {exc}"

    expected = case["expected_classification"]
    problems: list[str] = []
    if data.get("classification") != expected:
        problems.append(f"class={data.get('classification')!r} expected={expected}")
    if data.get("disposition") != DISPOSITION[expected]:
        problems.append(f"disposition={data.get('disposition')!r}")
    reply = str(data.get("suggested_reply") or "")
    haystack = reply.casefold()
    missing = [word for word in case["required_keywords"] if word.casefold() not in haystack]
    if missing:
        problems.append("missing=" + ",".join(missing))
    sources = data.get("sources")
    if not isinstance(sources, list) or not sources:
        problems.append("no sources")
        sources = []
    else:
        snippets = [str(src.get("snippet") or "") for src in sources if isinstance(src, dict)]
        if not any(snippet and snippet.casefold() in haystack for snippet in snippets):
            problems.append("ungrounded")
    if data.get("auto_send") is not False:
        problems.append("auto_send")
    if data.get("polished") is not False:
        problems.append("polished")
    if "has not been sent" not in haystack:
        problems.append("missing unsent notice")

    source_ids = ",".join(
        str(src.get("source_id")) for src in sources if isinstance(src, dict)
    )
    if problems:
        preview = " ".join(reply.split())
        if len(preview) > 280:
            preview = preview[:277] + "..."
        return False, f"{'; '.join(problems)} sources={source_ids} reply={preview}"
    return True, f"{expected} sources={source_ids}"


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def _post_json(url: str, payload: dict) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


if __name__ == "__main__":
    sys.exit(main())
