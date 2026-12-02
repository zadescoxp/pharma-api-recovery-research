#!/usr/bin/env bash
# Rebuild every P2 output from the raw data and cached evidence, in order.
# Network is needed only for cache misses (PubChem, Crossref/OpenAlex/Europe PMC).
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f identification/data/processed/india_products_normalized.csv ] || python3 identification/scripts/prepare_india_lookup.py
git checkout -- identification/data/processed/india_product_apis.csv 2>/dev/null || true  # P1's committed copy
python3 knowledge_base/src/normalise.py --offline  # api_map.csv (drop --offline to refresh PubChem)
python3 knowledge_base/src/gate.py                 # api_gate.csv, product_gate.csv, gate_summary.json
python3 knowledge_base/scripts/extract_corrosion_review.py
python3 knowledge_base/src/build_kb.py             # kb/reuse_kb.csv (fails if any quote is not in its source)
python3 knowledge_base/src/route.py && gzip -kf knowledge_base/data/processed/product_routes.csv
python3 knowledge_base/src/evaluate.py             # case study + sensitivity (data/processed/eval/)
python3 -m pytest -q knowledge_base/tests
