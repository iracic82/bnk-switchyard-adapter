---
slug: real-answers
id: iv4miwyutx8w
type: challenge
title: 'Real answers: pinned models against Switchyard'
teaser: One workload on real NVIDIA models, three ways of choosing the model. Compare
  answer quality, cost per request and latency.
notes:
- type: text
  contents: |-
    Everything so far ran on simulated models. The decisions were real and the answers were not,
    so the lab could show where a request goes but not whether the answer was any good.

    This lesson changes that for one workload. Two NVIDIA models on NVIDIA's hosted API sit behind
    the same gateway, and Switchyard chooses between them with NVIDIA Nemotron as the judge.
- type: text
  contents: |-
    Kestrel's gateway team has 26 requests it can mark right or wrong without asking anyone:
    extractions, conversions, and a dozen problems that take several steps of reasoning.

    Today each application pins one model. The team wants to know what changes when the gateway
    picks the model per request instead: how many answers are right, what a request costs, and
    how long it takes.
tabs:
- id: khqzziandkc5
  title: Terminal
  type: terminal
  hostname: lab
- id: lzv83mddkeyp
  title: Topology
  type: service
  hostname: lab
  path: /topology
  port: 8092
- id: sams8a9wt4aj
  title: Switchyard live view
  type: service
  hostname: lab
  path: /live
  port: 8090
- id: ecqnvy50nmio
  title: AI Gateway console
  type: service
  hostname: lab
  port: 3000
difficulty: advanced
timelimit: 1500
enhanced_loading: null
---

Two more models are on the gateway. Neither has a pod in this cluster: their provider is
NVIDIA's hosted API, reached through a proxy that holds the NVIDIA key and counts this lab's
calls.

```bash,run
cat /root/.bnk/aigw/real-models.json
kubectl -n f5-bnk get aimodels.inference.k8s.f5.com nv-small nv-large
```

If the first command finds no file, this lab started without the hosted models (the setup log
says why) and there is nothing to run here. Click **Check** to finish.

Ask each model the same question. `sy` uses a key whose scope is these two models only:

```bash,run
sy ask nv-small "A recursive scheduler costs T(n) = 2*T(n/2) + n with T(1) = 1. What is T(16)?"
sy ask nv-large "A recursive scheduler costs T(n) = 2*T(n/2) + n with T(1) = 1. What is T(16)?"
```

The answer is 80. These are real completions, so read them: the small model may or may not get
there.

Hosted models have no replicas for F5's picker to choose between, so there is no
`x-pool-pick` on these answers. The gateway's part is unchanged. The engineering key from the
earlier lessons has no right to these models:

```bash,run
SY_KEY=eng sy ask nv-large "What is 17 + 26?"
```

## Let Switchyard choose

Route `auto-real` puts `nv-small` and `nv-large` behind the same judge contract as `auto`.
Its judge is always Nemotron, because a stand-in judge would say nothing about real answers.

```bash,run
sy ask auto-real "Which HTTP status code means not found?"
sy ask auto-real "A recursive scheduler costs T(n) = 2*T(n/2) + n with T(1) = 1. What is T(16)?"
```

`x-selected-model` shows what Switchyard chose. Each of these requests cost two hosted calls:
Nemotron's verdict, then the answer. Open the **Switchyard live view** tab: each decision shows
the judge's `p_solve`, its estimate that the small model gets the request right. Below the
route's threshold (0.6) the request goes to `nv-large`.

## One workload, three ways

`bench/real_tasks.py` holds 26 requests, 14 easy and 12 hard, each with one right answer. Every
request asks the model to work the problem out briefly and end with a line `ANSWER: <value>`;
only that line is graded. The bench sends all 26 through the gateway three times: pinned to
`nv-small`, pinned to `nv-large`, and as `auto` on route `auto-real`. Pinning a model per
application is what a gateway without a model router does, so the two pinned runs stand for
current routing.

```bash,run
python3 $SY_ROOT/bench/real_bench.py --json /root/real.json
```

It takes 10 to 20 minutes and prints almost nothing until the table. The bench sends one
request at a time. The gateway refuses these hosted models in waves of half a minute or so
(connection reset), often enough that a run re-sends 20 to 30 requests per model; the bench
waits, sends each one again, and counts them under the table. It uses about 110 of this lab's
1,500 hosted calls.

The live view stays empty for the first two runs. A pinned request names its model, so the
gateway sends it straight to the provider and Switchyard never sees it. When the bench reaches
`auto`, a line appears for each request: that is Switchyard deciding, request by request.

Read the table by column:

- **correct** is answer quality: the share of requests whose final answer matched. The **easy**
  and **hard** columns show where each run lost answers.
- **USD/request** is what one request cost, with the judge's call added for `auto`. Token counts
  are real. The prices are the lab's: 0.10 and 0.40 USD per million tokens for the small model,
  2.00 and 8.00 for the large one.
- **USD/correct** divides the same cost by the right answers only.
- **p50 s** and **p95 s** are latency as this lab saw it from NVIDIA's hosted API. For `auto`
  they include the judge. They say nothing about a GPU pool; that needs GPUs.

The line under the table says how many hard and easy requests `auto` sent to the large model.
An easy request sent to the large model is money spent for nothing. A hard one kept on the small
model is where `auto` loses answers. If a line says answers were cut off at the output limit, the
model ran out of tokens before its `ANSWER:` line, and those count as wrong.

Nemotron may well keep all 26 on `nv-small`. Then the `auto` run is the small model answering a
second time, and if it scores a point above or below the `nv-small` run, that is the hosted
model varying between runs, not Switchyard.

## Task by task

The table is an average. This shows each hard task, and any request that failed, per run: the
model that answered, right or wrong, why the answer ended (`stop`, or `length` when it was cut
off), the output tokens, and the end of the answer:

```bash,run
jq -r '.[] | .model as $m | .per_task[] | select(.hard or .error) |
  [$m, .id, (.served // "-"), (if .error then .error else (if .correct then "right" else "wrong" end) end),
   (.finish // "-"), (.tokens_out // "-"), ((.detail // .tail // "")[0:70])] | @tsv' /root/real.json
```

Put it next to the live view. For each hard task Switchyard kept on `nv-small`, the live view
has the judge's `p_solve` and the `nv-small` run says whether the small model got it right. A
high `p_solve` on a task the small model got wrong is the judge's mistake, and that is the
number to watch on any workload: Switchyard's choice is only as good as its judge.

Three things to take from it:

- **Cost.** The judge reads a classifier prompt of about 1,150 tokens for every request. With a
  small model as cheap as this one, the judge's call can cost more than the small model's
  answer. This bench is the worst case for that: 26 unrelated requests, each judged. An agent
  conversation can be judged once and keep its model (route `auto-session`, lesson 5), and the
  saving grows with the price gap between the two models.
- **Policy stays with the gateway.** Switchyard chooses the model; the gateway still checks that
  the key may use it, and refuses with 403 if not, whatever Switchyard chose.
- **Sample size.** Twenty-six requests is small. One answer is four points of quality, so read
  the table as a direction and not as a measurement. `sy threshold 0.8` and a second run show
  how the result moves with the threshold (put it back with `sy threshold 0.6`).

## What the lab adds up to

Seven lessons, one request path. Switchyard chooses the model for each request from the
gateway's own routing hook, so there is no second proxy in front of the gateway. The gateway keeps what it already owns: who may call,
which models a key may use, token budgets, guardrails. F5's endpoint picker then chooses the
replica, for an InferencePool or a Dynamo pool alike. Each layer decides one thing and the next
one checks it.

This bench is also how to try the same on real traffic. Replace the 26 tasks with requests from
one application, keep the three runs, and compare answer quality, latency and cost per request
before any routing changes in production.

Click **Check** when `/root/real.json` holds the three runs.

## Logins for this lab

The **AI Gateway console** tab asks for these. Each box has a copy button.

**Username**

```text
[[ Instruqt-Var key="AIGW_USER" hostname="lab" ]]
```

**Password**

```text
[[ Instruqt-Var key="AIGW_PASSWORD" hostname="lab" ]]
```

The `sy` helper picks the right virtual key for you. To call the gateway yourself, this is the
engineering key (model scope `sy-small`, `sy-large`):

**Engineering key**

```text
[[ Instruqt-Var key="SY_ENG_KEY" hostname="lab" ]]
```

If a box above says `undefined`, this lab started before it could store them. This prints the same logins:

```bash,run
sy logins
```
