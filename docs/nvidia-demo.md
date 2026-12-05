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

## What to ask NVIDIA for

1. Which judge model and settings they recommend for gateway traffic. With Nemotron 3.5
   Lightning, reasoning off, most of our short reasoning tasks scored 0.95 to 1.00.
2. A joint pilot on one F5 internal workload, measured with this bench.
3. The Switchyard 0.4 target restrictions as the joint feature: the gateway's policy says which
   models a request may use, Switchyard chooses among them. Our adapter already builds and
   passes its tests on 0.4.0 (branch `feat/switchyard-0.4`).
4. The upstream items in `docs/UPSTREAM.md`, W3C trace context first.

## If something goes wrong

- `connection reset` on the hosted models: the gateway refuses them in waves of about half a
  minute. The bench re-sends; for a live `sy ask`, wait 30 seconds and send it again. Cause not
  found yet.
- A request that goes to `nv-large` with no `p_solve` in the live view: the judge didn't answer
  within its deadline (4 seconds), and a failed judge call goes to the capable model.
- `HTTP 403` with "Model not allowed for this virtual key" on `auto`: the gateway gave up waiting
  for the decision and sent the request on as model `auto`. Send it again.
