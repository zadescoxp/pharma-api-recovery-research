# Expired-Medicine API Reuse Framework — shared workspace

## What this project is
A framework paper (no lab experiments) for reusing active pharmaceutical ingredients (APIs)
from expired medicines. Pipeline: collect → OCR identify → match dataset → hazard gate →
feasibility score → route to a destination, with every step recorded on a blockchain ledger.
Goal: a journal paper that proves the framework works with measured results against published baselines.

Full audit, literature benchmark and work plan:
https://claude.ai/artifact/FKdVqcbKZzaLMiS6r1g8VL

## Team
- P1: OCR identification, dataset matching, integration, final paper editor
- P2: knowledge base + hazard gate + feasibility score + routing
- **P3 (current assignment): blockchain ledger, REST API, dashboard, load tests**

## Current P3 scope
The implemented P3 module is in `ledger/`. It owns the role-controlled lifecycle contract,
canonical shared-record hashing, REST interface, off-chain integrity verification, dashboard,
10,000-record load test, and traceability/security paper draft. See `ledger/README.md` and
`ledger/ROLE_AND_TEAM_WORKFLOW.md`.

## P2 scope
1. Normalise all 1,710 API names in the India dataset to PubChem CIDs and WHO ATC codes
   (fix spellings: Amoxycillin→Amoxicillin, sulphate→sulfate, etc.).
2. Build the reuse knowledge base for the top 50 APIs (they cover 60.7% of products), graded A/B/C.
3. Hazard gate as exact ATC rules: exclude antimicrobials (J01, J02, J04, J05, P01...), controlled
   substances, cytotoxics (L01), hormones and biologics.
4. Feasibility score (weighted sum, AHP weights) over: stability after expiry, matrix complexity
   (single API + solid form is easiest), expected recovery yield, purity the destination needs,
   volume available, economic value, destination evidence.
5. Route each product to one of the fixed routes (below).
6. Run gate + routing on all 253,973 products; report coverage. Case study on 5 pilot APIs
   (paracetamol, metformin, pregabalin, losartan, gabapentin) with a weight sensitivity analysis.
7. Paper sections: related work (with comparison table vs 6–8 prior works), knowledge base and feasibility method, case study.

## Fixed routes (do not add without team agreement)
`recover_and_purify`, `crude_extract_industrial`, `mineral_agriculture`, `compost`, `safe_disposal`
Agriculture is one route among several, valid mainly for inorganic mineral salts (Ca, Mg, Zn, Fe, K).

## Evidence rules (critical — no lab work, so every number must be traceable)
- Grade A: peer-reviewed experimental study on that exact API → may drive gate, score and route.
- Grade B: peer-reviewed review, pharmacopoeia, regulator document, PubChem, WHO ATC → gate and score; a route needs ≥1 A.
- Grade C: blogs, news, unreviewed preprints → context only, never in the knowledge base.
- Every KB row: DOI or official URL, grade, exact figure taken (yield %, efficiency %, potency %).
- A route without an A-grade source for that API is "candidate", not "supported".
- Record evidence gaps as a result; do not fill them with guesses.
- The existing 19-row medicine_composition_dataset.csv has no sources: rebuild it under these rules.

## Data
- `A_Z_medicines_dataset_of_India.csv`: 253,973 products; columns id, name, price(₹), Is_discontinued,
  manufacturer_name, type, pack_size_label, short_composition1, short_composition2.
  Only two composition slots (3+ ingredient combos look truncated). Strength in brackets, e.g. "Paracetamol (500mg)".
- `indian_medicine_data.csv`: duplicate of the above (line endings differ) — ignore.
- Hugging Face `Ansh99/medicine-dataset`: 256,232 FDA-label rows; for the US cross-walk.

## Shared record (all modules read/write this; P2 fills `assessment`)
```json
{
  "record_id": "uuid",
  "identification": {"apis": [{"name": "metformin", "pubchem_cid": 4091, "atc": "A10BA02", "strength_mg": 500}], "dosage_form": "tablet"},
  "assessment": {"gate": {"passed": true, "reason": null}, "feasibility_score": 0.71,
                 "route": "recover_and_purify", "evidence_ids": ["doi:..."]},
  "quantities": {"units_tested": 5, "units_recovered": 20, "units_left": 5}
}
```

## Key benchmark sources (already verified)
- Yousefi Seyf, Org Process Res Dev 2025, doi:10.1021/acs.oprd.5c00093 — 5 APIs, 47–81% recovery, ~100% purity
- Metformin & losartan recycling, J Pharm Biomed Anal 2025 (S0731708525004315) — membrane + antisolvent crystallisation
- Gabapentin/pregabalin upcycling, Molecules 2024, 29(20):4811
- Vaszilcsin et al., Materials 2023, doi:10.3390/ma16165555 — expired drugs as corrosion inhibitors (review)
- Duca et al., IJERPH 2021, doi:10.3390/ijerph18189476 — expired ceftazidime as electroplating additive
- SLEP evaluation, J Pharm Sci 2006 (PubMed 16721796) — 88% of lots extended ≥1 yr, avg 66 months
- Musamih et al., IEEE Access 2020 (doc 9256263) — blockchain for returned drugs

## Suggested layout
```
knowledge_base/
  data/raw/            # original CSVs (read-only)
  data/processed/      # normalised products, api_map.csv
  kb/reuse_kb.csv      # one row per API × route, with grade + DOI
  src/normalise.py     # API name → PubChem CID + ATC
  src/gate.py          # hazard gate rules
  src/score.py         # feasibility score + AHP weights
  src/route.py         # routing to fixed routes
  notebooks/coverage.ipynb
```
Deadline: full draft by Day 7; week 2 is buffer.
