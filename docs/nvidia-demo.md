# Running the demo for NVIDIA

About 20 minutes, in one lab started from track `bnk-switchyard-routing`. Start the lab well
before the call, and run the bench in part 5 before it too. Everything below runs from the lab terminal, and you can
jump straight to any part: lessons 1 to 6 don't have to be done first.

What NVIDIA asked for, in their words: Switchyard inside the F5 AI Gateway, "the library can sit
inside the gateway, so F5 keeps control of traffic and policy", and a comparison of current
routing against Switchyard on answer quality, latency and cost per request. Each part below
answers one piece of that.

## 1. Where Switchyard sits (3 min)

Open the **Topology** tab. One request goes client, TMM, the AI gateway (Polaris), Switchyard,
then F5's endpoint picker, then a pod.

```bash
sy ask auto "Find the root cause of this distributed deadlock between the queue consumer and the lock service."
```

Point at the response headers: `x-selected-model` is Switchyard's choice, `x-pool-pick` is the
pod F5's picker chose. Two decisions, one request, no extra proxy.

- For NVIDIA: Switchyard runs as a library in the gateway's request path, as they proposed.
- For F5: the gateway stays the front door. Switchyard is one step inside it.

## 2. F5 keeps policy (3 min)

```bash
SY_KEY=eng sy ask nv-large "What is 17 + 26?"
```

The engineering key may not use `nv-large`, so the gateway refuses it, whatever any router would
pick. Keys, model scopes, token budgets (lesson 3) and the CalypsoAI guardrail (lesson 3) all sit
before and after Switchyard's choice.

- For NVIDIA: Switchyard doesn't have to solve identity, budgets or safety.
- For F5: routing becomes a feature of the gateway, under its policy, not a reason to put
  another product in front of it.

## 3. The NVIDIA stack behind the gateway (4 min)

```bash
sy ask sy-dynamo "Summarise what an inference router does in one sentence."
```

Lesson 6: an NVIDIA Dynamo pool behind the same F5 picker (`engine: dynamo`). Switchyard picks
the model, F5 picks the Dynamo worker. Nemotron is the judge. NVIDIA's hosted models serve
lesson 7. That makes four NVIDIA pieces in one path: Switchyard, Nemotron, Dynamo, NVIDIA's API.

Say plainly that the Dynamo workers are simulated (no GPUs in the lab), so it shows the wiring,
not GPU performance.

## 4. Watching it decide (3 min)

Open the **Switchyard live view** and send an easy and a hard request:

```bash
sy ask auto-real "Which HTTP status code means not found?"
sy ask auto-real "A client makes up to 4 attempts for each request. Each attempt fails independently with probability 0.5. Out of 1,600 requests, how many are expected to fail on every attempt?"
```

Each line shows Nemotron's `p_solve` and the model chosen. Below 0.6 goes to `nv-large`.

## 5. The comparison NVIDIA asked for (5 min)

Run the bench before the call (it takes 10 to 20 minutes) and show the result:

```bash
python3 $SY_ROOT/bench/real_bench.py --json /root/real.json
```

Three runs of the same 26 requests on real models: pinned to the small model, pinned to the
large one, and Switchyard choosing. Answers are graded against known values, token counts are
real, prices are the lab's. Then the task-by-task view from lesson 7, next to the live view: for
each request kept on the small model, was the small model right?

How to present it:

- It is the method, not the verdict. Twenty-six requests is a small sample.
- Say what it found, including the parts that don't flatter Switchyard. With a very cheap small
  model, the judge's call (about 1,150 prompt tokens) can cost more than the answer it saves.
  The saving depends on the price gap, and on judging once per conversation instead of per
  request (lesson 5, route `auto-session`).
- The real test is the "F5 on F5" pilot: one internal application's traffic through the same
  three runs.

## Results from three lab runs (5 and 7 December 2026)

26 requests, 14 easy and 12 hard, through the gateway. Small model `nvidia/nemotron-3.5-bolt-e4b`,
large model `nvidia/nemotron-3-ultra-550b-a55b`, judge Nemotron 3.5 Lightning, threshold 0.6.
Prices are the lab's (USD per million tokens: 0.10 / 0.40 small, 2.00 / 8.00 large, 0.10 judge).

Router on Switchyard 0.4.0, no failed requests:

| Run | Right | Hard right | USD per request | p50 s | p95 s |
|---|---|---|---|---|---|
| small only | 25 of 26 | 11 of 12 | 0.00005 | 1.06 | 3.76 |
| large only | 25 of 26 | 11 of 12 | 0.00113 | 2.34 | 7.77 |
| Switchyard | 25 of 26 | 11 of 12 | 0.00020 | 2.09 | 4.52 |

The run before it, on 0.3 (images `0.3.7`), had the same shape: 24, 25 and 24 of 26 right
(one request in each of the last two timed out at NVIDIA's API), 0.00005, 0.00081 and 0.00020
USD per request. At temperature 0 the hosted models still vary by an answer or so between runs.

A third run on 7 December, in a lab started fresh from the track on 0.4.0, no failed requests:

| Run | Right | Hard right | USD per request | p50 s | p95 s |
|---|---|---|---|---|---|
| small only | 25 of 26 | 11 of 12 | 0.00005 | 0.90 | 3.66 |
| large only | 25 of 26 | 11 of 12 | 0.00112 | 3.24 | 10.03 |
| Switchyard | 26 of 26 | 12 of 12 | 0.00016 | 2.40 | 4.89 |

Two things to read correctly in it. Switchyard kept all 26 requests on the small model, so its
26 of 26 is the small model answering again and getting the hard task it missed in its own run:
variation between runs, not Switchyard doing better than the small model. And the large model's
one miss (task h9) ran into the 1,024-token output limit before its answer line, so it was cut
off rather than wrong. Neither changes the result: against pinning the large model, Switchyard
cost 86 percent less and halved p95 latency for the same quality. The gateway refused 87
attempts across the three runs (connection reset), and the bench sent each one again.

What it says:

- On this workload the small model is as good as the large one, and Switchyard saw that: it kept
  25 of 26 requests on the small model and matched the large model's quality.
- Against pinning the large model, the usual safe choice, Switchyard cost 80 to 86 percent less
  per request and cut p95 latency by 40 to 50 percent, for the same number of right answers.
- Against pinning the small model, Switchyard cost four times as much for the same quality. The
  judge's call costs more than a small model's answer. That is the honest weak spot, and the
  reason to judge once per conversation, or to use a cheaper judge.
- The judge escalated one request (score 0.06) in the first 0.4.0 run and none in the third,
  and the small model answers that one right anyway. It has not yet had to rescue a request the
  small model would get wrong, because this workload has almost none. A workload where the small
  model fails more often is the real test.
- To show an escalation live, use `sy ask auto-real` with a hard question (part 4). In the third run
  the same probability question went to `nv-large` when asked plainly, but stayed small inside
  the bench, whose prompt adds the instruction to work it out and end with an answer line.

An earlier run with a 400-token output limit cut the small model off before its answer on six
hard tasks, and the large model, told to give only the answer line, guessed. Both are fixed;
compare runs only with the same prompt and limit.

## What to ask NVIDIA for

1. Which judge model and settings they recommend for gateway traffic. With Nemotron 3.5
   Lightning, reasoning off, most of our short reasoning tasks scored 0.95 to 1.00.
2. A joint pilot on one F5 internal workload, measured with this bench.
3. The Switchyard 0.4 target restrictions as the joint feature: the gateway's policy says which
   models a request may use, Switchyard chooses among them. Our adapter already builds and
   passes its tests on 0.4.0 (image `bnk-switchyard-adapter:0.4.0`).
4. The upstream items in `docs/UPSTREAM.md`, W3C trace context first.

## If something goes wrong

- `connection reset` on the hosted models: the gateway refuses them in waves of about half a
  minute. The bench re-sends; for a live `sy ask`, wait 30 seconds and send it again. Cause not
  found yet.
- A request that goes to `nv-large` with no `p_solve` in the live view: the judge didn't answer
  within its deadline (4 seconds), and a failed judge call goes to the capable model.
- `HTTP 403` with "Model not allowed for this virtual key" on `auto`: the gateway gave up waiting
  for the decision and sent the request on as model `auto`. Send it again.
