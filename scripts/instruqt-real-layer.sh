#!/usr/bin/env bash
# Real models for one comparison: two NVIDIA models on NVIDIA's hosted API (build.nvidia.com) as gateway
# models nv-small and nv-large, and a Switchyard route between them judged by NVIDIA Nemotron. Run as root
# on the lab VM after scripts/instruqt-judge.sh: it uses the credential that script set up (through the
# judge proxy, a token for this sandbox; the NVIDIA key stays in AWS).
#
#   REAL_SMALL_MODEL  default nvidia/nemotron-3.5-bolt-e4b
#   REAL_LARGE_MODEL  default nvidia/nemotron-3-ultra-550b-a55b
# Both must be in the proxy's MODELS list (deploy/judge-proxy). A lab without the judge credential, or a
# proxy that refuses either model, is left as it was and says so: lesson 7 then has nothing to run.
#
# What it adds, without changing the three pools:
#   router    models nv-small and nv-large, and route auto-real (efficient nv-small, capable nv-large,
#             judge nemotron). The route keeps the real judge whatever `sy judge` is set to.
#   Polaris   provider switchyard-nvidia (the hosted API), models nv-small and nv-large with the lab's
#             prices, and key switchyard-real-key whose scope is those two models only
#   $SECRETS_DIR/aigw/real-models.json   the two model IDs, for bench/real_bench.py and the checks
#
# These models have no pods in the cluster, so nothing here goes through the pool bridge or F5's picker.
# The gateway still checks the key, its scope and its budget, and Switchyard still decides.
set -uo pipefail
LAB_ROOT=${LAB_ROOT:-/root/lab}; SECRETS_DIR=${SECRETS_DIR:-/root/.bnk}
export KUBECONFIG=${KUBECONFIG:-$LAB_ROOT/clab/kubeconfig}
# shellcheck disable=SC1091
source "$LAB_ROOT/install/lib/common.sh"   # turns errexit on: every pipeline below that may fail is guarded
NS=f5-bnk; T=switchyard; CM=switchyard-router-config; ROUTE_VIP=172.16.100.19
SMALL=${REAL_SMALL_MODEL:-nvidia/nemotron-3.5-bolt-e4b}
LARGE=${REAL_LARGE_MODEL:-nvidia/nemotron-3-ultra-550b-a55b}

step "Real models: $SMALL and $LARGE on NVIDIA's API"
cfg=$(kubectl -n $NS get cm $CM -o jsonpath='{.data.adapter\.toml}')
if ! grep -q '^\[models.nemotron\]' <<<"$cfg"; then
  warn "this lab has no Nemotron judge (scripts/instruqt-judge.sh), so no credential for real models: lesson 7 has nothing to run"
  exit 0
fi
NVAPI=$(awk '/^\[models.nemotron\]/{f=1} f && /^base_url/ {gsub(/"/,"",$3); print $3; exit}' <<<"$cfg")
# The credential goes to curl, jq and kubectl from a 0600 file, never on a command line (ps shows those).
umask 077; WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
kubectl -n $NS get secret switchyard-judge -o jsonpath='{.data.NVIDIA_API_KEY}' | base64 -d > "$WORK/key"
[ -s "$WORK/key" ] || { warn "Secret switchyard-judge holds no credential: lesson 7 has nothing to run"; exit 0; }
printf 'Authorization: Bearer %s\n' "$(cat "$WORK/key")" > "$WORK/hdr"
umask 022

probe() { # model: 200 with a non-empty answer
  local code
  code=$(curl -sS -m 60 -o "$WORK/probe.json" -w '%{http_code}' "$NVAPI/chat/completions" -H @"$WORK/hdr" \
    -H 'Content-Type: application/json' \
    -d "$(jq -n --arg m "$1" '{model:$m,max_tokens:40,temperature:0,messages:[{role:"user",content:"What is 2 + 3? Reply with the number only."}]}')" \
    2>/dev/null || echo 000)
  [ "$code" = 200 ] && [ -n "$(jq -r '.choices[0].message.content // empty' "$WORK/probe.json" 2>/dev/null)" ] && return 0
  echo "   $1 answered $code: $(head -c 240 "$WORK/probe.json" 2>/dev/null | tr '\n' ' ')"
  return 1
}
for m in "$SMALL" "$LARGE"; do
  if ! probe "$m"; then
    warn "$m is not available with this lab's credential (is it in the judge proxy's MODELS?): lesson 7 has nothing to run"
    exit 0
  fi
done
ok "both models answer through $NVAPI"

step "Real models: the router learns nv-small, nv-large and route \"auto-real\""
if ! grep -q '^\[models.nv-small\]' <<<"$cfg"; then
  # the ext_proc tenant may choose them: add both to its list, whatever is on it already
  cfg=$(sed -E '/^allowed_models = \[/ s/\]$/, "nv-small", "nv-large"]/' <<<"$cfg")
  grep -q '"nv-large"\]' <<<"$cfg" || fail "could not add the real models to the tenant's models"
  cfg="$cfg
# --- Appended by scripts/instruqt-real-layer.sh: two real models on NVIDIA's hosted API. ---
# The gateway reaches them through its own provider; base_url here is used only if one of them judges.
[models.nv-small]
provider_model = \"$SMALL\"
gateway_model = \"nv-small\"
base_url = \"$NVAPI\"
api_key_env = \"NVIDIA_API_KEY\"
timeout_secs = 60
cost = { input_per_1m_usd = 0.10, output_per_1m_usd = 0.40 }

[models.nv-large]
provider_model = \"$LARGE\"
gateway_model = \"nv-large\"
base_url = \"$NVAPI\"
api_key_env = \"NVIDIA_API_KEY\"
timeout_secs = 60
cost = { input_per_1m_usd = 2.00, output_per_1m_usd = 8.00 }

# Real answers need a real judge: this route asks Nemotron whatever \`sy judge\` is set to for the others.
[routes.auto-real]
algorithm = \"task_classifier\"
efficient = [\"nv-small\"]
capable = [\"nv-large\"]
judge = \"nemotron\"
classifier = { base_threshold = 0.6, response_format_type = \"json_schema\", judge_deadline_ms = 8000 }
"
  kubectl -n $NS patch cm $CM --type merge -p "$(jq -n --arg v "$cfg" '{data:{"adapter.toml":$v}}')" >/dev/null \
    || fail "router config"
  kubectl -n $NS rollout restart deploy/switchyard-router >/dev/null
fi
kubectl -n $NS rollout status deploy/switchyard-router --timeout=300s >/dev/null || fail "router not ready with the real models"
ok "route auto-real: nv-small or nv-large, judged by Nemotron"

step "Real models: Polaris provider, models nv-small and nv-large, and a key for them"
API=http://127.0.0.1:18443
curl -fsS -o /dev/null "$API/api/v1/admin/ready" || fail "the management API is not on $API (run instruqt-kind-layer.sh first)"
TOK=$(jq -n --arg u "$(kubectl -n $NS get secret f5-aigateway-admin -o jsonpath='{.data.username}' | base64 -d)" \
            --arg p "$(kubectl -n $NS get secret f5-aigateway-admin -o jsonpath='{.data.password}' | base64 -d)" '{username:$u,password:$p}' \
      | curl -sS "$API/api/v1/auth/login" -H 'Content-Type: application/json' --data-binary @- | jq -er .access_token) || fail "admin login failed"
j() { curl -sS "$@" -H "Authorization: Bearer $TOK" -H 'Content-Type: application/json'; }
TA="$API/api/v1/tenants/$T"
pk_ref() { j "$TA/provider-keys" | jq -r --arg n "$1" '(.data // .items)[]? | select(.name==$n) | .ref' | head -1; }
PN="$T-nvidia"
[ -n "$(pk_ref "$PN")" ] || jq -n --arg n "$PN" --arg u "$NVAPI" --rawfile v "$WORK/key" \
  '{name:$n,vendor:"Generic",value:$v,enabled:true,generic:{baseURL:$u}}' | j "$TA/provider-keys" --data-binary @- >/dev/null
NREF=$(pk_ref "$PN")
[ -n "$NREF" ] || fail "provider key $PN not created"
has_model() { j "$TA/models" | jq -e --arg n "$1" '(.data // .items)[]? | select(.name==$n)' >/dev/null 2>&1; }
for spec in "nv-small|$SMALL|100000|400000" "nv-large|$LARGE|2000000|8000000"; do
  IFS='|' read -r name up in out <<<"$spec"
  if ! has_model "$name"; then
    jq -n --arg n "$name" --arg p "$NREF" --arg u "$up" '{name:$n,deployments:[{providerRef:$p,upstream:$u,dialects:["openai"]}]}' \
      | j "$TA/models" --data-binary @- >/dev/null
    for _ in $(seq 1 30); do has_model "$name" && break; sleep 2; done
  fi
  has_model "$name" || fail "model $name not created"
  for _ in $(seq 1 30); do kubectl -n $NS get aimodels.inference.k8s.f5.com "$name" >/dev/null 2>&1 && break; sleep 2; done
  kubectl -n $NS patch aimodels.inference.k8s.f5.com "$name" --type merge -p "$(jq -n --arg p "${NREF##*/}" --arg u "$up" --argjson i "$in" --argjson o "$out" \
    '{spec:{deployments:[{providerRef:{name:$p},upstream:$u,dialects:["openai"],weight:100,state:"Active",pricing:{inputPerMtok:$i,outputPerMtok:$o}}]}}')" >/dev/null \
    || warn "could not price $name"
done
# A key is bound to the providers and scope it is made with: a new org, team, principal and key whose
# scope is the two real models and nothing else, so no other key can spend this lab's hosted calls.
SCOPE='["nv-small","nv-large"]'
PKEYS=$(jq -nc --arg r "$NREF" '[$r]')
O="$T-real-org"
j "$TA/governance/orgs" | jq -e --arg i "$O" '(.data // .items)[]? | select(.id==$i)' >/dev/null 2>&1 \
  || jq -n --arg i "$O" --argjson s "$SCOPE" '{id:$i,name:$i,displayName:"Switchyard with real models",modelScope:$s}' | j "$TA/governance/orgs" --data-binary @- >/dev/null
team_id() { j "$TA/governance/teams" | jq -r --arg n "$T-real-apps" --arg o "$O" '(.data // .items)[]? | select(.name==$n and .orgId==$o) | .id' | head -1; }
TEAM=$(team_id)
[ -n "$TEAM" ] || { jq -n --arg n "$T-real-apps" --arg o "$O" --argjson s "$SCOPE" '{name:$n,displayName:"Switchyard apps with real models",orgId:$o,modelScope:$s}' | j "$TA/governance/teams" --data-binary @- >/dev/null; TEAM=$(team_id); }
[ -n "$TEAM" ] || fail "team not created"
WHO="$T-real"; KN="$T-real-key"
j "$TA/governance/principals" | jq -e --arg i "$WHO" '(.data // .items)[]? | select(.id==$i)' >/dev/null 2>&1 \
  || jq -n --arg i "$WHO" --arg t "$TEAM" --argjson s "$SCOPE" '{id:$i,name:$i,kind:"service",teamId:$t,role:"member",active:true,modelScope:$s}' | j "$TA/governance/principals" --data-binary @- >/dev/null
mkdir -p "$SECRETS_DIR/aigw"
if [ ! -s "$SECRETS_DIR/aigw/$KN.key" ]; then
  for id in $(j "$TA/virtual-keys" | jq -r --arg n "$KN" '(.data // .items)[]? | select(.name==$n) | (.id // .ref // empty)'); do j -X DELETE "$TA/virtual-keys/$id" >/dev/null 2>&1 || true; done
  jq -n --arg n "$KN" --arg p "$WHO" --argjson k "$PKEYS" --argjson s "$SCOPE" '{name:$n,principalId:$p,providerKeys:$k,modelScope:$s}' \
    | j "$TA/virtual-keys" --data-binary @- | jq -r '.data.token // .token // empty' > "$SECRETS_DIR/aigw/$KN.key"
  chmod 600 "$SECRETS_DIR/aigw/$KN.key"
fi
[ -s "$SECRETS_DIR/aigw/$KN.key" ] || fail "virtual key $KN not created"
unset TOK
ok "models nv-small and nv-large on NVIDIA's API; key in $SECRETS_DIR/aigw/$KN.key (sy key real)"

step "Real models: end-to-end check from the client"
RK=$(cat "$SECRETS_DIR/aigw/$KN.key"); OUT=/tmp/sy-real-check.json
ask() { # model prompt [switchyard route]
  docker exec client curl -s -m 90 -o /dev/stdout -w '\n%{http_code}' "http://$ROUTE_VIP/v1/chat/completions" \
    ${3:+-H "x-switchyard-use-route: $3"} \
    -H "Authorization: Bearer $RK" -H 'Content-Type: application/json' \
    -d "$(jq -nc --arg m "$1" --arg p "$2" '{model:$m,max_tokens:60,messages:[{role:"user",content:$p}]}')" \
    > "$OUT" 2>/dev/null || true; tail -1 "$OUT"; }
# Polaris takes a while to push new models and keys to the data plane: retry before judging
code=000
for _ in $(seq 1 36); do code=$(ask nv-small "What is 2 + 3? Reply with the number only."); [ "$code" = 200 ] && break; sleep 5; done
if [ "$code" != 200 ]; then
  echo "   last answer: $(head -c 300 "$OUT" | tr '\n' ' ')"
  fail "nv-small answered $code through Polaris"
fi
code=000
for _ in $(seq 1 12); do code=$(ask auto "Find the root cause of this distributed deadlock between the queue consumer and the lock service." auto-real); [ "$code" = 200 ] && break; sleep 5; done
[ "$code" = 200 ] || fail "auto-real answered $code through Polaris (nv-small works; check the router log)"
# written last: its presence says the whole chain answered, and lesson 7's check and the bench read it
jq -n --arg s "$SMALL" --arg l "$LARGE" '{small:$s,large:$l}' > "$SECRETS_DIR/aigw/real-models.json"
ok "nv-small and auto-real answered 200: real answers, chosen by Switchyard, through the gateway"
