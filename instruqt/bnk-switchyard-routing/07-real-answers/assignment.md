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
Nemotron's verdict, then the answer.

## One workload, three ways

`bench/real_tasks.py` holds 26 requests, 14 easy and 12 hard, each with one right answer. The
bench sends all of them through the gateway three times: pinned to `nv-small`, pinned to
`nv-large`, and as `auto` on route `auto-real`. Pinning a model per application is what a
gateway without a model router does, so the two pinned runs stand for current routing.

```bash,run
python3 $SY_ROOT/bench/real_bench.py --json /root/real.json
```

It takes 10 to 15 minutes and is quiet for long stretches. The bench sends one request at a time,
and the gateway still refuses these models for half a minute or so when they come quickly: the
bench waits and sends a refused request again, and says how many it re-sent under the table. It
uses about 105 of this lab's 1,500 hosted calls.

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
model is where `auto` loses answers.

Twenty-six requests is a small sample. One answer is four points of quality, so read the table
as a direction and not as a measurement. `sy threshold 0.8` and a second run show how the result
moves with the judge's threshold (put it back with `sy threshold 0.6`).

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
