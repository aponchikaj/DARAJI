#!/usr/bin/env bash
# End-to-end check on real processes, without the LLM (mock).
# Uses its own keys (.smoke/) and DB schema, and stops everything at the end.
set -u
cd "$(dirname "$0")"
PY=${PY:-.venv/bin/python}
export KEY_DIR=$PWD/.smoke/keys PHOTO_DIR=$PWD/.smoke/photos LLM_PROVIDER=mock TBC_POLL_INTERVAL_SECONDS=1
# a fresh schema per run so real data is never touched; dropped at the end
export DB_SCHEMA=smoke_$(date +%s)
DBURL=$($PY -c 'from daraji_backend.config import settings; print(settings.DATABASE_URL)')
$PY -c "import psycopg,sys; psycopg.connect(sys.argv[1], connect_timeout=5).close()" "$DBURL" 2>/dev/null \
  || { echo "Postgres unreachable: check DATABASE_URL (.env.local)"; exit 1; }
rm -rf .smoke && mkdir -p .smoke
LLM_PROVIDER=mock ./run.sh > .smoke/servers.log 2>&1 &
RUN_PID=$!
cleanup() {
  kill $RUN_PID 2>/dev/null; wait $RUN_PID 2>/dev/null
  $PY -c "import psycopg,sys; c=psycopg.connect(sys.argv[1], autocommit=True); [c.execute(f'DROP SCHEMA IF EXISTS \"{n}\" CASCADE') for (n,) in c.execute('SELECT schema_name FROM information_schema.schemata WHERE schema_name = %s OR schema_name LIKE %s', (sys.argv[2], sys.argv[2] + chr(92) + '_r%')).fetchall()]" "$DBURL" "$DB_SCHEMA" 2>/dev/null
}
trap cleanup EXIT

for _ in $(seq 1 40); do curl -sf localhost:8000/api/health >/dev/null && curl -sf localhost:8200/docs >/dev/null && break; sleep 0.5; done
sleep 1

API=localhost:8000
PASS=0; FAIL=0
check() { if [ "$2" = "$3" ]; then echo "  ✓ $1"; PASS=$((PASS+1)); else echo "  ✗ $1: expected $3, got $2"; FAIL=$((FAIL+1)); fi; }
j() { $PY -c "import sys,json; d=json.load(sys.stdin); print($1)"; }
post() { local body='{}'; [ $# -ge 2 ] && body=$2; curl -s -XPOST "$API$1" -H 'content-type: application/json' -d "$body"; }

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
post /api/demo/orders/$OID/deliver '{"damaged":true}' >/dev/null
R=$(curl -s -XPOST $API/api/orders/$OID/photos -F "files=@demo_assets/mock_broken.jpg;type=image/jpeg")
check "photo -> RELEASED" "$(echo "$R" | j 'd["order"]["state"]')" "RELEASED"
check "evidence bundle verifies" "$(curl -s $API/api/orders/$OID/bundle | j 'd["verification"]["ok"]')" "True"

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

echo "8. audit log"
check "hash chain intact" "$(curl -s $API/api/audit | j 'd["chain_ok"]')" "True"

echo "9. demo reset"
R=$(post /api/demo/reset)
check "orders cleared" "$(curl -s $API/api/orders | j 'len(d)')" "0"
check "numbering restarts at 1001" "$(buy "$(mandate)" merchant_a A-101 | j 'd["order_id"]')" "ORD-1001"
PREV=$(echo "$R" | j 'd["previous_last_hash"]'); FIRST=$(curl -s $API/api/audit | j 'd["entries"][0]["detail"]["previous_last_hash"]')
check "new audit chain anchored to the old last hash" "$FIRST" "$PREV"

echo; echo "passed: $PASS, failed: $FAIL  (server log: .smoke/servers.log)"
[ "$FAIL" -eq 0 ]
