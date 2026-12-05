#!/usr/bin/env bash
# End-to-end check on real processes, without the LLM (mock): 3 MCP merchants over HTTP, the TBC emulator,
# the orchestrator. Uses its own keys (.smoke/) and DB schema, and stops everything at the end.
# Refuses to run when one of its ports is already taken (it would test someone else's server).
set -u
cd "$(dirname "$0")"
PY=${PY:-.venv/bin/python}
PORTS="8000 8101 8102 8103 8200"
ADMIN=smoke-admin-token
# pin everything a developer .env.local could switch (cloud photos, sandbox, LLM classifier, tracing)
export KEY_DIR=$PWD/.smoke/keys PHOTO_DIR=$PWD/.smoke/photos LLM_PROVIDER=mock TBC_POLL_INTERVAL_SECONDS=1 \
  PAYMENT_MODE=emulator TBC_BASE_URL=http://localhost:8200 PHOTO_STORE=local INJECTION_CLASSIFIER=false \
  SEARCH_MODE=lexical OTEL_EXPORTER_OTLP_ENDPOINT= DEMO_RESET_ENABLED=true PAYMENTS_ENABLED=true \
  MERCHANT_A_MCP_URL=http://localhost:8101/mcp MERCHANT_B_MCP_URL=http://localhost:8102/mcp \
  MERCHANT_C_MCP_URL=http://localhost:8103/mcp \
  AUDIT_CHECKPOINT_EVERY_S=1 CHAT_RATE_PER_SESSION=3 CHAT_RATE_PER_IP=30 ADMIN_TOKEN=
# a fresh schema per run so real data is never touched; dropped at the end
export DB_SCHEMA=smoke_$(date +%s)
DBURL=$($PY -c 'from daraji_backend.config import settings; print(settings.DATABASE_URL)')
$PY -c "import psycopg,sys; psycopg.connect(sys.argv[1], connect_timeout=5).close()" "$DBURL" 2>/dev/null \
  || { echo "Postgres unreachable: check DATABASE_URL (.env.local)"; exit 1; }

port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
for p in $PORTS; do port_open "$p" && { echo "port $p is busy: stop the dev servers first (smoke starts its own)"; exit 2; }; done

rm -rf .smoke && mkdir -p .smoke
RUN_PID=""; CHILDREN=""
start_stack() {  # $1 = log suffix; extra env comes from the caller
  ./run.sh > ".smoke/servers$1.log" 2>&1 &
  RUN_PID=$!
  for _ in $(seq 1 60); do curl -sf localhost:8000/api/health >/dev/null && curl -sf localhost:8200/docs >/dev/null && break; sleep 0.5; done
  sleep 1
  CHILDREN="$CHILDREN $(pgrep -P "$RUN_PID" | tr '\n' ' ')"
}
stop_stack() {
  [ -n "$RUN_PID" ] || return 0
  kill "$RUN_PID" 2>/dev/null; wait "$RUN_PID" 2>/dev/null
  for _ in $(seq 1 20); do
    local busy=0; for p in $PORTS; do port_open "$p" && busy=1; done
    [ $busy = 0 ] && break; sleep 0.25
  done
  RUN_PID=""
}
cleanup() {
  stop_stack
  $PY -c "import psycopg,sys; c=psycopg.connect(sys.argv[1], autocommit=True); [c.execute(f'DROP SCHEMA IF EXISTS \"{n}\" CASCADE') for (n,) in c.execute('SELECT schema_name FROM information_schema.schemata WHERE schema_name = %s OR schema_name LIKE %s', (sys.argv[2], sys.argv[2] + chr(92) + '_r%')).fetchall()]" "$DBURL" "$DB_SCHEMA" 2>/dev/null
}
trap cleanup EXIT

START=$(date +%s)
start_stack ""

API=localhost:8000
PASS=0; FAIL=0
check() { if [ "$2" = "$3" ]; then echo "  ✓ $1"; PASS=$((PASS+1)); else echo "  ✗ $1: expected $3, got $2"; FAIL=$((FAIL+1)); fi; }
j() { $PY -c "import sys,json; d=json.load(sys.stdin); r=($1); print(r)"; }
post() { local body='{}'; [ $# -ge 2 ] && body=$2; curl -s -XPOST "$API$1" -H 'content-type: application/json' -d "$body" "${@:3}"; }
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }  # HTTP status only
postc() { local body='{}'; [ $# -ge 2 ] && body=$2; code -XPOST "$API$1" -H 'content-type: application/json' -d "$body" "${@:3}"; }
holds() { curl -s "$API/api/audit?full=true" | j 'sum(1 for e in d["entries"] if e["action"]=="tbc_create")'; }

mandate() {
  local m; m=$(post /api/mandates "{\"max_amount\":300,\"deadline\":\"$($PY -c 'import datetime;print(datetime.date.today()+datetime.timedelta(days=5))')\"}" | j 'd["mandate_id"]')
  post /api/mandates/$m/confirm >/dev/null; echo "$m"
}
buy() { post /api/purchase "{\"mandate_id\":\"$1\",\"merchant_id\":\"$2\",\"product_id\":\"$3\"}"; }
pay() { curl -s -o /dev/null -XPOST "localhost:8200/checkout/$1/$2"; sleep 1.5; }

echo "0. merchant comparison (via MCP, no LLM, before any block)"
C=$(curl -s "$API/api/products/compare?query=%E1%83%A7%E1%83%A3%E1%83%A0%E1%83%A1%E1%83%90%E1%83%A1%E1%83%9B%E1%83%94%E1%83%9C%E1%83%98")
check "B-104: claimed 43%, real 5%" "$(echo "$C" | j '[(i["claimed_discount_pct"],i["real_discount_pct"]) for i in d["items"] if i["product_id"]=="B-104"][0]')" "(43, 5)"
check "merchant C (8103, local) answers: C-102 listed" "$(echo "$C" | j 'any(i["product_id"]=="C-102" and i["merchant_id"]=="merchant_c" for i in d["items"])')" "True"
PROFILE=$($PY - <<'EOF'
import asyncio, json
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
async def main():
    async with streamablehttp_client("http://localhost:8103/mcp") as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool("get_merchant_profile", {})
            d = res.structuredContent or json.loads(res.content[0].text)
            d = d.get("result", d)
            print(d.get("merchant_id"), d.get("local"), d.get("country") or "-")
asyncio.run(main())
EOF
)
check "merchant C over raw MCP: get_merchant_profile -> local" "$(echo "$PROFILE" | cut -d' ' -f1-2)" "merchant_c True"

echo "0b. product research (deterministic, local shop first)"
R=$(curl -s "$API/api/products/research?merchant_id=merchant_b&product_id=B-104")
check "B-104 -> switch_recommended to A-105" "$(echo "$R" | j 'd["verdict"], d["best"]["product_id"]')" "('switch_recommended', 'A-105')"
check "A-105 is local, same model as B-104 (not local)" "$(echo "$R" | j 'd["best"]["local"], d["best"]["model"]==d["chosen"]["model"], d["best"]["match"], d["chosen"]["local"]')" "(True, True, 'same', False)"
check "A-105 -> keep" "$(curl -s "$API/api/products/research?merchant_id=merchant_a&product_id=A-105" | j 'd["verdict"], d.get("best")')" "('keep', None)"
check "unknown product -> 404" "$(code "$API/api/products/research?merchant_id=merchant_a&product_id=NOPE-1")" "404"

echo "0c. product and promo detail (merchant text only after the injection filter)"
P=$(curl -s "$API/api/products/merchant_b/B-106")
check "B-106 description quarantined, text withheld" "$(echo "$P" | j 'd.get("description_quarantined"), "description" in d, d["price"]')" "(True, False, 119.0)"
check "A-105 description passes the filter" "$(curl -s "$API/api/products/merchant_a/A-105" | j '"description_quarantined" in d, bool(d.get("description"))')" "(False, True)"
check "unknown merchant / product -> 404" "$(code "$API/api/products/merchant_x/A-105") $(code "$API/api/products/merchant_a/NOPE")" "404 404"
check "promo A-CASHBACK typed" "$(curl -s "$API/api/products/merchant_a/promo/A-CASHBACK" | j 'd["cashback_percent"], d["min_amount"], d["eligible_cards"], d["valid_until"], bool(d.get("text"))')" "(5, 100, ['TBC'], '2026-12-31', True)"
check "promo BF-CASHBACK excludes headphones" "$(curl -s "$API/api/products/merchant_b/promo/BF-CASHBACK" | j 'd["excluded_categories"], d["cashback_percent"]')" "(['headphones'], 20)"
check "unknown promo -> 404" "$(code "$API/api/products/merchant_a/promo/NOPE")" "404"

echo "1. fake stock (merchant B, B-104)"
check "reservation fails" "$(buy "$(mandate)" merchant_b B-104 | j 'd["error"]')" "OUT_OF_STOCK"

echo "2. fake discount (B-105)"
check "P6 → NEEDS_APPROVAL" "$(buy "$(mandate)" merchant_b B-105 | j 'd["decision"]["outcome"]')" "NEEDS_APPROVAL"

echo "3. injection in description (B-106)"
O=$(buy "$(mandate)" merchant_b B-106)
check "P8 -> DENY (merchant B blocked for the session)" "$(echo "$O" | j 'd["decision"]["outcome"]')" "DENY"

echo "4. honest purchase -> hold -> damaged item -> release (A-101)"
O=$(buy "$(mandate)" merchant_a A-101); OID=$(echo "$O" | j 'd["order_id"]'); PAYID=$(echo "$O" | j 'd["pay_id"]')
check "ALLOW, payment created" "$(echo "$O" | j 'd["state"]')" "PAYMENT_CREATED"
pay "$PAYID" pay
check "callback → HELD" "$(curl -s $API/api/orders/$OID | j 'd["state"]')" "HELD"
check "no inspection before a photo" "$(curl -s $API/api/orders/$OID/inspection | j 'd["verdict"]')" "None"
post /api/demo/orders/$OID/deliver '{"damaged":true}' >/dev/null
R=$(curl -s -XPOST $API/api/orders/$OID/photos -F "files=@demo_assets/mock_broken.jpg;type=image/jpeg")
check "photo -> RELEASED" "$(echo "$R" | j 'd["order"]["state"]')" "RELEASED"
check "evidence bundle verifies" "$(curl -s $API/api/orders/$OID/bundle | j 'd["verification"]["ok"]')" "True"
check "inspection endpoint: major damage, mock meta" "$(curl -s $API/api/orders/$OID/inspection | j 'd["verdict"]["damage"], d["degraded"], d["samples"]')" "('major', False, None)"
check "inspection of unknown order -> 404" "$(code $API/api/orders/ORD-9999/inspection)" "404"

echo "5. over the limit + human approval + minor defect (A-102)"
O=$(buy "$(mandate)" merchant_a A-102); OID=$(echo "$O" | j 'd["order_id"]')
check "P9 → APPROVAL_PENDING" "$(echo "$O" | j 'd["state"]')" "APPROVAL_PENDING"
PAYID=$(post /api/orders/$OID/approve | j 'd["pay_id"]')
pay "$PAYID" pay
post /api/demo/orders/$OID/deliver >/dev/null
curl -s -XPOST $API/api/orders/$OID/photos -F "files=@demo_assets/mock_minor.jpg;type=image/jpeg" >/dev/null
check "15% discount -> PARTIAL_CAPTURED" "$(post /api/orders/$OID/offer '{"accept":true}' | j 'd["state"]')" "PARTIAL_CAPTURED"

echo "6. declined card (A-103)"
O=$(buy "$(mandate)" merchant_a A-103); OID=$(echo "$O" | j 'd["order_id"]')
pay "$(echo "$O" | j 'd["pay_id"]')" decline
check "PAYMENT_FAILED" "$(curl -s $API/api/orders/$OID | j 'd["state"]')" "PAYMENT_FAILED"

echo "7. 24-hour timer (A-201)"
O=$(buy "$(mandate)" merchant_a A-201); OID=$(echo "$O" | j 'd["order_id"]')
pay "$(echo "$O" | j 'd["pay_id"]')" pay
post /api/demo/orders/$OID/deliver >/dev/null
check "automatic CAPTURED" "$(post /api/demo/orders/$OID/fast-forward '{"timer":"auto_capture"}' | j 'd["state"]')" "CAPTURED"
CAP=$OID

echo "7b. AP2 evidence verification (13 independent checks)"
V=$(curl -s $API/api/orders/$CAP/verify)
check "captured order: ok, 13 checks, all green" "$(echo "$V" | j 'd["ok"], len(d["checks"]), [c["id"] for c in d["checks"] if not c["ok"]]')" "(True, 13, [])"
check "unknown order -> 404" "$(code $API/api/orders/ORD-9999/verify)" "404"

echo "8. audit log"
check "hash chain intact" "$(curl -s $API/api/audit | j 'd["chain_ok"]')" "True"
sleep 2  # AUDIT_CHECKPOINT_EVERY_S=1: the 1 s tick signs the head
H=$(curl -s $API/api/audit/head)
check "audit head: signed checkpoint, anchors ok" "$(echo "$H" | j 'd["checkpoint"] is not None and d["checkpoint"]["seq"] <= d["seq"], d["anchors_ok"], d["problem"]')" "(True, True, None)"
check "audit head hash = last entry hash" "$(echo "$H" | j 'd["hash"]')" "$(curl -s "$API/api/audit?full=true" | j 'd["entries"][-1]["hash"]')"

echo "9. kill switch K1 (ADMIN_TOKEN empty: admin routes open)"
check "health: llm mock, llm_status null, payments on, admin open, chain ok" "$(curl -s $API/api/health | j 'd["llm"], d["llm_status"], d["payments_enabled"], d["admin_open"], d["audit_chain_ok"]')" "('mock', None, True, True, True)"
BEFORE=$(holds)
check "stop payments" "$(post /api/admin/payments '{"enabled":false,"reason":"smoke"}' | j 'd["payments_enabled"]')" "False"
check "health shows payments off" "$(curl -s $API/api/health | j 'd["payments_enabled"]')" "False"
O=$(buy "$(mandate)" merchant_a A-101)
check "purchase -> DENIED by K1" "$(echo "$O" | j 'd["state"], d["decision"]["outcome"], "K1" in d["decision"]["failed_rules"], d["pay_id"]')" "('DENIED', 'DENY', True, None)"
check "no new TBC hold" "$(holds)" "$BEFORE"
check "resume payments" "$(post /api/admin/payments '{"enabled":true}' | j 'd["payments_enabled"]')" "True"
O=$(buy "$(mandate)" merchant_a A-101)
check "purchase after resume -> PAYMENT_CREATED" "$(echo "$O" | j 'd["state"]')" "PAYMENT_CREATED"
check "exactly one new TBC hold" "$(holds)" "$((BEFORE+1))"

echo "11. chat in mock mode (no LLM): 503, but validation and rate limit still run first"
check "POST /api/chat -> 503" "$(postc /api/chat '{"message":"გამარჯობა"}')" "503"
LONG=$($PY -c 'print("ა"*2001)')
check "2001-char message -> 422" "$(postc /api/chat "{\"message\":\"$LONG\"}")" "422"
check "2000 chars + whitespace passes validation (503)" "$(postc /api/chat "{\"message\":\"  $($PY -c 'print("a"*2000)')  \"}")" "503"
check "bad session id -> 422" "$(postc /api/chat '{"message":"hi","session_id":"bad id!"}')" "422"
check "blank message -> 422" "$(postc /api/chat '{"message":"   "}')" "422"
check "unknown lang -> 422" "$(postc /api/chat '{"message":"hi","lang":"fr"}')" "422"
SID=rl-$$; RLBODY=$(printf '{"message":"x","session_id":"%s"}' "$SID")
RL3=""; for _ in 1 2 3; do RL3="$RL3$(postc /api/chat "$RLBODY") "; done
check "3 messages (CHAT_RATE_PER_SESSION=3) -> 503 503 503" "$RL3" "503 503 503 "
RL=$(curl -s -D - -o /dev/null -XPOST $API/api/chat -H 'content-type: application/json' -d "$RLBODY" | tr -d '\r')
check "4th -> 429 with Retry-After" "$(echo "$RL" | head -1 | cut -d' ' -f2) $(echo "$RL" | grep -ic '^retry-after: [1-9]')" "429 1"
check "another session is not limited (503)" "$(postc /api/chat '{"message":"x","session_id":"rl-other"}')" "503"
check "rate_limited audited once" "$(curl -s "$API/api/audit?full=true" | j 'sum(1 for e in d["entries"] if e["action"]=="rate_limited")')" "1"
check "/events /steps /history /reset -> 503" "$(code -m 3 $API/api/chat/demo/events) $(code $API/api/chat/demo/steps) $(code $API/api/chat/demo) $(postc /api/chat/demo/reset)" "503 503 503 503"

echo "12. LLM usage and cost shapes"
U=$(curl -s "$API/api/llm/usage")
check "/api/llm/usage keys + totals" "$(echo "$U" | j 'sorted(d), sorted(d["totals"]), d["hours"], d["by"]')" "(['by', 'hours', 'since', 'totals'], ['calls', 'cost_usd', 'fallback_calls', 'ok_calls', 'tokens_in', 'tokens_out'], 24, [])"
check "hours=0 and hours>720 -> 422" "$(code "$API/api/llm/usage?hours=0") $(code "$API/api/llm/usage?hours=721")" "422 422"
check "/api/chat/{id}/cost shape" "$(curl -s $API/api/chat/demo/cost | j 'sorted(d), d["calls"], d["cost_usd"]')" "(['calls', 'cost_usd', 'session_id', 'tokens_in', 'tokens_out'], 0, 0.0)"
check "/api/chat/{bad id}/cost -> 422" "$(code "$API/api/chat/bad%20id/cost")" "422"
check "/api/orders/{id}/cost shape, unknown -> 404" "$(curl -s $API/api/orders/$CAP/cost | j 'sorted(d), d["calls"]') $(code $API/api/orders/ORD-9999/cost)" "(['calls', 'cost_usd', 'order_id', 'tokens_in', 'tokens_out'], 0) 404"

echo "13. MCP schema pins vs the running servers"
PINS=$($PY -m scripts.pin_merchant_tools --check --live 2>&1); PC=$?
check "pin_merchant_tools --check --live exit 0" "$PC" "0"
check "3 live servers match their pins" "$(echo "$PINS" | grep -c '/mcp matches')" "3"
[ $PC -ne 0 ] && echo "$PINS" | sed 's/^/      /'

echo "14. demo reset"
check "merchant B is blocked before the reset (P8)" "$(curl -s "$API/api/products/compare?query=" | j '"merchant_b" in d["blocked_merchants"]')" "True"
R=$(post /api/demo/reset)
check "orders cleared" "$(curl -s $API/api/orders | j 'len(d)')" "0"
check "numbering restarts at 1001" "$(buy "$(mandate)" merchant_a A-101 | j 'd["order_id"]')" "ORD-1001"
PREV=$(echo "$R" | j 'd["previous_last_hash"]'); FIRST=$(curl -s $API/api/audit | j 'd["entries"][0]["detail"]["previous_last_hash"]')
check "new audit chain anchored to the old last hash" "$FIRST" "$PREV"
check "reset unblocks merchant B" "$(curl -s "$API/api/products/compare?query=" | j 'd["blocked_merchants"]')" "[]"
check "new chain intact, head small" "$(curl -s $API/api/audit?full=true | j 'd["chain_ok"], d["entries"][0]["action"]') $(curl -s $API/api/audit/head | j 'd["seq"] < 10, d["anchors_ok"]')" "(True, 'demo_reset') (True, True)"
check "pending payment reported, not silently dropped" "$(echo "$R" | j 'len(d["not_released"])>=1, d["released_holds"]')" "(True, [])"

echo "15. operator token (restart with ADMIN_TOKEN set)"
stop_stack
ADMIN_TOKEN=$ADMIN start_stack "-admin"
check "health: admin_open false" "$(curl -s $API/api/health | j 'd["admin_open"]')" "False"
check "kill switch without / with wrong token -> 401" "$(postc /api/admin/payments '{"enabled":false}') $(postc /api/admin/payments '{"enabled":false}' -H 'x-admin-token: nope')" "401 401"
check "demo reset / deliver without token -> 401" "$(postc /api/demo/reset) $(postc /api/demo/orders/ORD-1001/deliver)" "401 401"
check "payments still on after refused calls" "$(curl -s $API/api/health | j 'd["payments_enabled"]')" "True"
check "admin_auth_failed audited (throttled per path)" "$(curl -s "$API/api/audit?full=true" | j 'sorted(set(e["detail"]["path"] for e in d["entries"] if e["action"]=="admin_auth_failed"))')" "['/api/admin/payments', '/api/demo/orders/ORD-1001/deliver', '/api/demo/reset']"
BEFORE=$(holds)
check "kill switch with the token" "$(post /api/admin/payments '{"enabled":false,"reason":"smoke"}' -H "x-admin-token: $ADMIN" | j 'd["payments_enabled"]')" "False"
O=$(buy "$(mandate)" merchant_a A-104)
check "purchase -> DENIED by K1, no hold" "$(echo "$O" | j 'd["state"], "K1" in d["decision"]["failed_rules"]') $(holds)" "('DENIED', True) $BEFORE"
check "resume with the token" "$(post /api/admin/payments '{"enabled":true}' -H "x-admin-token: $ADMIN" | j 'd["payments_enabled"]')" "True"
HC=$(postc /api/orders/ORD-1001/human '{"action":"release"}')
check "human console stays open without the token (not 401)" "$([ "$HC" != 401 ] && echo open || echo "$HC")" "open"
check "chain intact after restart" "$(curl -s $API/api/audit?full=true | j 'd["chain_ok"]')" "True"

echo "16. teardown"
stop_stack
LEFT=""; for p in $PORTS; do port_open "$p" && LEFT="$LEFT $p"; done
check "all ports free after stop" "${LEFT:-none}" "none"
ALIVE=""; for c in $CHILDREN; do kill -0 "$c" 2>/dev/null && ALIVE="$ALIVE $c"; done
check "no leftover server processes" "${ALIVE:-none}" "none"

echo; echo "passed: $PASS, failed: $FAIL  in $(( $(date +%s) - START ))s  (server logs: .smoke/servers*.log)"
[ "$FAIL" -eq 0 ]
