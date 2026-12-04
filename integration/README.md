# Integrated demo (P1 + P2 + P3)

One web page that runs a returned medicine pack through the whole framework:

1. **Collect**: record ID, take-back site, units in the lot.
2. **Identify (P1)**: PaddleOCR on a pack photo (sample set, or upload) or a typed name →
   `identification/medicine_matcher.py` catalogue match → `identification/confidence.py` decision
   (accepted / manual_review / rejected, with reasons).
3. **Assess (P2)**: for the chosen catalogue product, `knowledge_base/src/route.py` runs live:
   per-ingredient WHO ATC hazard gate, AHP feasibility score with the per-criterion breakdown,
   both reuse route options, and the chosen route with its status (supported / candidate).
   It also shows the Grade-A/B KB rows behind the decision, each with its quote and DOI.
4. **Ledger (P3)**: builds the shared record (CLAUDE.md contract) and writes
   `collected → identified → gated → tested → recovered → dispatched` (or `disposed`) through the
   ledger REST API. Only the transitions the contract allows are offered. The page shows the
   on-chain timeline (block, gas, tx and record hash) and runs `/verify` (off-chain re-hash vs chain).

A second tab, **Catalogue results**, shows the P2 results across all 253,973 products: the gate
outcome, route × status, the AHP weights, top-50 coverage, the pilot case study with Monte Carlo
robustness, and ranking agreement.

## Run

Requires Node ≥ 20 and Python ≥ 3.10.

```bash
pip install -r integration/requirements.txt
```

```bash
bash integration/run_demo.sh
```

Then open <http://127.0.0.1:8000>. The script starts the ledger (`ledger/`, `npm run dev`, local
EVM on :3000) and this service (:8000). It also builds P1's lookup table on first run if missing.

**Photo OCR (optional).** Install `paddlepaddle paddleocr opencv-python-headless`. The first photo
downloads the PaddleOCR models from Hugging Face (about 1 minute). The service creates PaddleOCR with
`enable_mkldnn=False`, because paddlepaddle 3.3 on CPU otherwise fails inside oneDNN
(`ConvertPirAttribute2RuntimeAttribute not support`). Without PaddleOCR, the typed-name path still works.

## Notes

- The service imports the team modules directly. P2 routing is the same `route_product()` used for
  the full-catalogue run, and its output is byte-identical to `product_routes.csv`.
- `npm run dev` starts a fresh in-memory chain on every launch, so `run_demo.sh` gives each launch
  its own off-chain store (`ledger/data/events-demo-*.jsonl`, gitignored). Reusing one store
  across chains makes `/verify` report a mismatch, which is the correct behaviour.
- The P1 decision is usually `manual_review` because the catalogue never confirms that a
  composition is complete. The demo still lets you pick a match, as an operator would.
- Ledger auth is off in local mode (`AUTH_DISABLED`); set `LEDGER_URL` / `LEDGER_API_KEY` to use a
  persistent ledger deployment.
