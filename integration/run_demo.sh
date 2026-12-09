#!/usr/bin/env bash
# Start the P3 ledger (local EVM + REST, :3000) and the integration app (P1 + P2 + UI, :8000).
# Open http://127.0.0.1:8000 when both are up. Ctrl+C stops both.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LEDGER_PORT="${LEDGER_PORT:-3000}"
APP_PORT="${APP_PORT:-8000}"

if [ ! -d "$ROOT/ledger/node_modules" ]; then (cd "$ROOT/ledger" && npm install --no-audit --no-fund); fi
python3 -c "import fastapi, uvicorn, multipart, rapidfuzz, pandas, numpy, requests" 2>/dev/null || pip install -r "$ROOT/integration/requirements.txt"

# P1 lookup table (gitignored, ~100 MB): build it once from the raw India CSV
if [ ! -f "$ROOT/identification/data/processed/india_products_normalized.csv" ]; then
  (cd "$ROOT" && python3 identification/scripts/prepare_india_lookup.py \
     && git checkout -- identification/data/processed/india_product_apis.csv 2>/dev/null || true)
fi

# P2 outputs the service reads (built by knowledge_base/run_pipeline.sh; api_route_features is committed)
for f in api_map.csv api_gate.csv api_route_features.csv; do
  [ -f "$ROOT/knowledge_base/data/processed/$f" ] || { echo "missing knowledge_base/data/processed/$f — run knowledge_base/run_pipeline.sh"; exit 1; }
done

# npm run dev starts a fresh in-memory chain each time, so give each run its own off-chain store
# (reusing one store across chains makes /verify report a mismatch, correctly).
mkdir -p "$ROOT/ledger/data"
EVENT_STORE="$ROOT/ledger/data/events-demo-$(date +%Y%m%d-%H%M%S).jsonl"
(cd "$ROOT/ledger" && HARDHAT_DISABLE_TELEMETRY_PROMPT=true PORT="$LEDGER_PORT" EVENT_STORE_PATH="$EVENT_STORE" npm run dev) &
LEDGER_PID=$!
trap 'kill $LEDGER_PID 2>/dev/null || true' EXIT

for _ in $(seq 1 60); do curl -sf "http://127.0.0.1:$LEDGER_PORT/api/health" >/dev/null && break; sleep 1; done

cd "$ROOT"
LEDGER_URL="http://127.0.0.1:$LEDGER_PORT" HF_HUB_DISABLE_XET=1 PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
  python3 -m uvicorn integration.service:app --host 0.0.0.0 --port "$APP_PORT"
