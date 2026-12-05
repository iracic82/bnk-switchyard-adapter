# Instruqt track: bnk-switchyard-routing

Seven challenges on one VM (`lab`, image `f5/aibnk`, n2-standard-32). `track_scripts/setup-lab`
runs the base install of bnk-ai-factory-clab at a pinned commit (fabric, kind, BNK 2.4.2 with
the AI gateway), then two layers from this repository:

- `scripts/instruqt-kind-layer.sh`: the small and large pools with their F5 pickers, the
  Switchyard router (model router and pool bridge), and the Polaris tenant `switchyard` with
  models `sy-small` and `sy-large`, two keys and a route on 172.16.100.19.
- `scripts/instruqt-dynamo-layer.sh`: NVIDIA Dynamo with NATS, two Mocker workers, the fake
  GPU operator and KAI, F5's picker with `engine: dynamo`, and model `sy-dynamo`. Its first
  stage runs while BNK installs. If it fails, the lab starts without challenge 6's pool.
- `scripts/instruqt-real-layer.sh`: two real NVIDIA models on NVIDIA's hosted API as gateway models
  `nv-small` and `nv-large`, Switchyard route `auto-real` judged by Nemotron, and a key for them. It
  uses the judge proxy's credential, so both model IDs (`REAL_SMALL_MODEL`, `REAL_LARGE_MODEL` in
  `config.yml`) must be in the proxy's `MODELS`. If it fails, the lab starts without challenge 7's models.

| Challenge | Shows | Check |
|---|---|---|
| 01 two-decisions | Switchyard picks the model, F5's picker picks the pod | `auto` reached both models, a pick by the picker |
| 02 model-to-pool | gateway, provider, pool bridge, InferencePool, pods; load spread | two or more small-pool pods picked |
| 03 tenant-governance | model scope, the pilot key's token budget | the pilot key is refused |
| 04 cost-of-a-decision | sy-small vs sy-large vs auto through the gateway | `/root/bench.json` with three rows |
| 05 tune-the-judge | the judge's threshold, swept through the gateway: escalations, success, cost per completed task | `/root/sweep.json` with three thresholds, escalations rising with the threshold |
| 06 dynamo-pool | Dynamo behind F5's picker, `auto-dynamo` | a step routed to `sy-dynamo`, a picker choice in the Dynamo pool |
| 07 real-answers | real NVIDIA models: pinned small, pinned large and `auto-real` on 26 gradable requests | `/root/real.json` with the three runs, `auto` using both models |

Model servers: `mock-llm` (small pool, also the judge), llm-d's vLLM simulator (large pool),
Dynamo's Mocker (Dynamo pool). None is a real model. Challenge 7's two models are real, on NVIDIA's
hosted API; they have no pods, so F5's picker has no part in that challenge.

Setup reads this repository's `main` when the lab starts, so a push to `main` changes the next
play, not a running one. Images come from Docker Hub (`SY_IMAGE_REPO`, `SY_IMAGE_TAG` in
`config.yml`).
