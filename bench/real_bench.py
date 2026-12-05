#!/usr/bin/env python3
"""One workload, real models, three ways of choosing the model, through BNK's AI gateway.

  nv-small   every request pinned to the small model
  nv-large   every request pinned to the large model
  auto       Switchyard decides per request (route auto-real, judged by NVIDIA Nemotron)

Pinning one model per application is how a gateway without a model router is used, so the two
pinned runs are the comparison for "current routing". Every request carries a virtual key and
goes client -> gateway (key, scope, budget) -> Switchyard for "auto" -> NVIDIA's hosted API.

What is real here: the answers, whether each is right (bench/real_tasks.py checks an exact
value), the token counts, and Switchyard's decisions. What is not: the prices are the lab's
(USD per million tokens, below), and latency is the hosted API's as seen from this lab, which
says nothing about a GPU pool. The judge's own call is not in the response usage; it is
estimated from the classifier prompt size and listed apart.

  python3 bench/real_bench.py --json /root/real.json
"""

import argparse
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(__file__))
from real_tasks import grade, tasks  # noqa: E402

# USD per million tokens (input, output): the prices the lab sets on the gateway's models.
PRICES = {"nv-small": (0.10, 0.40), "nv-large": (2.00, 8.00)}
JUDGE_PROMPT_TOKENS = 1150  # the capability classifier's prompt, about this size per decision
JUDGE_PRICE = 0.10          # the judge model's input price in the router config
ROUTE = "auto-real"
# room to work a hard task out: at 400 the small model was cut off before its answer on 6 of 12
MAX_TOKENS = 1024


def tier(served, ids):
    """The gateway names the model it used; a provider may answer with its own model ID."""
    if served in PRICES:
        return served
    return {ids.get("small"): "nv-small", ids.get("large"): "nv-large"}.get(served, served)


def call(url, key, model, task, ids, timeout, retries=40):
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if model == "auto":
        headers["x-switchyard-use-route"] = ROUTE
    body = json.dumps({"model": model, "temperature": 0, "max_tokens": MAX_TOKENS,
                       "messages": [{"role": "user", "content": task["prompt"]}]}).encode()
    req = urllib.request.Request(f"{url}/v1/chat/completions", data=body, method="POST", headers=headers)
    # The gateway refuses these models for stretches of half a minute or so (connection reset within
    # milliseconds, before anything is sent upstream). A refused request is sent again after a pause;
    # the time reported is the attempt that was answered.
    refused = 0
    while True:
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                doc = json.load(r)
            break
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:200].replace("\n", " ")
            return {"id": task["id"], "hard": task["hard"], "error": f"HTTP {e.code}", "seconds": time.monotonic() - t0, "refused": refused,
                    "detail": f"{e.code} {e.headers.get('x-switchyard-model') or ''} {body}".strip()}
        except Exception as e:  # timeouts, resets
            reset = isinstance(e, ConnectionResetError) or isinstance(getattr(e, "reason", None), ConnectionResetError)
            # no answer at all: the request is sent again (for "auto" the judge has then run twice)
            if reset and refused < retries:
                refused += 1
                time.sleep(5)
                continue
            return {"id": task["id"], "hard": task["hard"], "error": type(e).__name__, "seconds": time.monotonic() - t0, "refused": refused}
    usage = doc.get("usage") or {}
    served = tier(doc.get("model", ""), ids)
    pin, pout = PRICES.get(served, (0.0, 0.0))
    text = ((doc.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    return {"id": task["id"], "hard": task["hard"], "error": None, "seconds": time.monotonic() - t0,
            "refused": refused, "served": served, "correct": grade(text, task["answer"]),
            "finish": (doc.get("choices") or [{}])[0].get("finish_reason"), "tokens_out": usage.get("completion_tokens"),
            "tail": text[-120:].replace("\n", " "),
            "cost": usage.get("prompt_tokens", 0) * pin / 1e6 + usage.get("completion_tokens", 0) * pout / 1e6}


def run(url, key, model, work, ids, args):
    with ThreadPoolExecutor(args.concurrency) as pool:
        done = list(pool.map(lambda t: call(url, key, model, t, ids, args.timeout), work))
    good = [d for d in done if d["error"] is None]
    lat = sorted(d["seconds"] for d in good)
    right = [d for d in good if d["correct"]]
    cost = sum(d["cost"] for d in good)
    judge = len(done) * JUDGE_PROMPT_TOKENS * JUDGE_PRICE / 1e6 if model == "auto" else 0.0
    large = sum(d["served"] == "nv-large" for d in good)
    return {
        "model": model, "requests": len(done), "errors": len(done) - len(good),
        "error_kinds": sorted({d["error"] for d in done if d["error"]}),
        "correct": len(right), "quality": len(right) / len(done) if done else 0.0,
        "easy_correct": sum(not d["hard"] for d in right), "easy": sum(not t["hard"] for t in work),
        "hard_correct": sum(d["hard"] for d in right), "hard": sum(t["hard"] for t in work),
        "to_large": large / len(good) if good else 0.0,
        # of the requests sent to the large model, how many this file labels hard
        "hard_to_large": sum(d["hard"] and d["served"] == "nv-large" for d in good),
        "easy_to_large": sum(not d["hard"] and d["served"] == "nv-large" for d in good),
        "cost_usd": cost, "judge_usd_estimated": judge,
        "usd_per_request": (cost + judge) / len(done) if done else None,
        "usd_per_correct_answer": (cost + judge) / len(right) if right else None,
        "p50_s": statistics.median(lat) if lat else None,
        "p95_s": lat[int(0.95 * (len(lat) - 1))] if lat else None,
        "wrong": sorted(d["id"] for d in good if not d["correct"]),
        "refused_then_resent": sum(d["refused"] for d in done),
        "cut_off": sorted(d["id"] for d in good if d.get("finish") == "length"),
        "per_task": done,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    keys = os.path.join(os.environ.get("SECRETS_DIR", "/root/.bnk"), "aigw")
    p.add_argument("--url", default="http://172.16.100.19")
    p.add_argument("--key-file", default=os.path.join(keys, "switchyard-real-key.key"))
    p.add_argument("--models-file", default=os.path.join(keys, "real-models.json"),
                   help="the hosted model IDs behind nv-small and nv-large, written by the lab's setup")
    p.add_argument("--models", default="nv-small,nv-large,auto")
    # one at a time: the gateway refuses these models in waves when requests come quickly
    p.add_argument("--concurrency", type=int, default=1)
    p.add_argument("--timeout", type=float, default=90)
    p.add_argument("--json", help="also write the results here")
    args = p.parse_args()
    try:
        key = open(args.key_file).read().strip()
    except OSError:
        sys.exit(f"no key in {args.key_file}: this lab has no real models (see the setup log)")
    try:
        ids = json.load(open(args.models_file))
    except (OSError, ValueError):
        ids = {}
    work = tasks()
    print(f"{len(work)} requests each run ({sum(not t['hard'] for t in work)} easy, {sum(t['hard'] for t in work)} hard), "
          f"through {args.url}")
    print(f"Real models on NVIDIA's hosted API: nv-small = {ids.get('small', '?')}, nv-large = {ids.get('large', '?')}.")
    print("Answers and token counts are real. Prices are the lab's. Latency is the hosted API's.\n")
    results = []
    for m in args.models.split(","):
        print(f"  running {m} ...", flush=True)
        results.append(run(args.url, key, m, work, ids, args))
    print()
    print(f"{'model':<9} {'correct':>8} {'easy':>6} {'hard':>6} {'errors':>6} {'to large':>8} "
          f"{'cost USD':>9} {'+judge':>7} {'USD/request':>11} {'USD/correct':>11} {'p50 s':>6} {'p95 s':>6}")
    for r in results:
        per = lambda v: f"{v:.5f}" if v is not None else "-"  # noqa: E731
        print(f"{r['model']:<9} {r['quality']:>8.0%} {r['easy_correct']:>3}/{r['easy']:<2} {r['hard_correct']:>3}/{r['hard']:<2} "
              f"{r['errors']:>6} {r['to_large']:>8.0%} {r['cost_usd']:>9.5f} {r['judge_usd_estimated']:>7.5f} "
              f"{per(r['usd_per_request']):>11} {per(r['usd_per_correct_answer']):>11} "
              f"{r['p50_s'] or 0:>6.2f} {r['p95_s'] or 0:>6.2f}")
    auto = next((r for r in results if r["model"] == "auto"), None)
    if auto:
        print(f"\nauto sent {auto['hard_to_large']} of {auto['hard']} hard requests and "
              f"{auto['easy_to_large']} of {auto['easy']} easy ones to the large model.")
    for r in results:
        if r["refused_then_resent"]:
            print(f"{r['model']}: the gateway refused {r['refused_then_resent']} attempts (connection reset); each was sent again.")
        if r["cut_off"]:
            print(f"{r['model']}: {len(r['cut_off'])} answers were cut off at the output limit: {' '.join(r['cut_off'])}")
        if r["errors"]:
            print(f"{r['model']}: {r['errors']} requests failed ({', '.join(r['error_kinds'])}); they count as not correct.")
    if args.json:
        with open(args.json, "w") as f:
            json.dump(results, f, indent=2)


if __name__ == "__main__":
    main()
