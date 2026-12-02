#!/usr/bin/env python3
"""Feasibility score: weighted sum of seven criteria (each scaled to [0, 1]); weights by AHP.

Scored only for products that pass the hazard gate, once per candidate reuse route, because the
purity a destination needs and the evidence for a destination differ by route.

Criteria (key: source; how a missing value is treated)
  S stability after expiry   KB route="stability" Grade-A retained potency for the API; else the
                             SLEP programme figure (88% of lots extended >=1 yr, Grade B) as a
                             class prior for solid oral forms; non-solid forms get no prior (0).
  M matrix complexity        India table: dosage form class x number of APIs (rule table below).
  Y expected recovery yield  KB Grade-A recovery_yield_pct (mean of rows; range midpoint if only a
                             range). For crude_extract_industrial no isolation step -> yield is not a
                             limiting factor: Y = 1. No evidence -> 0 (gap, never imputed).
  P purity the destination   recover_and_purify: reference/teaching use needs >=98%; 1.0 if a
    needs                    Grade-A study reports high/near-100% purity for the API, else 0.5.
                             crude_extract_industrial: crude extract tested as-is -> 1.0.
  V volume available         log(1 + products containing the API) / log(1 + max over APIs).
  E economic value           PROXY: median retail price (INR) per pack of single-API products of
                             the API, log-scaled. Retail price != bulk API value (audit); E is
                             reported separately and set to weight 0 in a sensitivity scenario.
  D destination evidence     Grade-A studies for API x route: min(1, n_A / 3); B-only: 0.25; none: 0.

Run: python knowledge_base/src/score.py  -> prints AHP weights + consistency ratio
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

KB = Path(__file__).resolve().parents[1]
CRITERIA = ["S", "M", "Y", "P", "V", "E", "D"]
NAMES = {"S": "stability after expiry", "M": "matrix complexity", "Y": "expected recovery yield",
         "P": "purity the destination needs", "V": "volume available", "E": "economic value",
         "D": "destination evidence"}

# AHP pairwise judgments (Saaty 1-9 scale), upper triangle: PAIRWISE[(a, b)] = importance of a over b.
# Rationale: evidence for the destination (D) and stability (S) are preconditions for any reuse;
# yield (Y) sets output per kg; matrix (M) and purity (P) set process cost; volume (V) matters at
# scale; economic value (E) is the weakest because only a retail-price proxy is available.
# PROPOSED by P2 — to be confirmed by the team; the sensitivity analysis tests alternatives.
PAIRWISE = {
    ("S", "M"): 3, ("S", "Y"): 2, ("S", "P"): 3, ("S", "V"): 4, ("S", "E"): 5, ("S", "D"): 1,
    ("M", "Y"): 1 / 2, ("M", "P"): 1, ("M", "V"): 2, ("M", "E"): 3, ("M", "D"): 1 / 3,
    ("Y", "P"): 2, ("Y", "V"): 3, ("Y", "E"): 4, ("Y", "D"): 1 / 2,
    ("P", "V"): 2, ("P", "E"): 3, ("P", "D"): 1 / 3,
    ("V", "E"): 2, ("V", "D"): 1 / 4,
    ("E", "D"): 1 / 5,
}
RANDOM_INDEX = {1: 0, 2: 0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45}  # Saaty


def ahp_weights(pairwise=PAIRWISE, criteria=CRITERIA):
    n = len(criteria)
    A = np.ones((n, n))
    for (a, b), v in pairwise.items():
        i, j = criteria.index(a), criteria.index(b)
        A[i, j], A[j, i] = v, 1 / v
    vals, vecs = np.linalg.eig(A)
    k = int(np.argmax(vals.real))
    w = np.abs(vecs[:, k].real)
    w = w / w.sum()
    lam = vals[k].real
    ci = (lam - n) / (n - 1)
    cr = ci / RANDOM_INDEX[n]
    return dict(zip(criteria, w.round(4))), {"lambda_max": round(lam, 4), "CI": round(ci, 4), "CR": round(cr, 4)}


# --- matrix complexity rule table -------------------------------------------------------------
SOLID = {"tablet", "capsule", "powder", "lozenge", "strip", "film", "gum", "gummy", "bar", "dry syrup"}
ORAL_LIQUID = {"syrup", "oral suspension", "suspension", "solution", "oral solution", "drops", "elixir",
               "liquid", "emulsion"}
SEMI_SOLID = {"cream", "ointment", "gel", "lotion", "paste", "suppository", "soap", "shampoo", "foam",
              "serum", "rinse", "paint", "spray"}
# everything else (injection, infusion, inhalation, device, patch, kit, unknown ...) -> 0.2


def form_score(form: str) -> float:
    return 1.0 if form in SOLID else 0.6 if form in ORAL_LIQUID else 0.4 if form in SEMI_SOLID else 0.2


def matrix_score(form: str, n_api: int) -> float:
    return round(form_score(form) / max(1, n_api), 4)


def is_solid(form: str) -> bool:
    return form in SOLID


SLEP_PRIOR = 0.88


def api_features(kb: pd.DataFrame, api_products: pd.Series, single_api_price: pd.Series) -> pd.DataFrame:
    """Per-API, per-route criteria that do not depend on the individual product."""
    a = kb[kb.grade == "A"]
    rows = []
    vmax = math.log1p(api_products.max())
    pmax = math.log1p(single_api_price.max()) if len(single_api_price) else 1
    for api in api_products.index:
        st = a[(a.api == api) & (a.route == "stability") & (a.metric == "retained_potency_pct")]
        s_val, s_src = (st.value.astype(float).mean() / 100, "A") if len(st) else (None, "SLEP_prior")
        rec = a[(a.api == api) & (a.route == "recover_and_purify") & (a.metric == "recovery_yield_pct")]
        ys = [float(r.value) if str(r.value) not in ("", "nan") else (float(r.value_low) + float(r.value_high)) / 2
              for r in rec.itertuples()]
        y_rp = round(sum(ys) / len(ys) / 100, 4) if ys else 0.0
        purity_hi = bool(len(a[(a.api == api) & (a.route == "recover_and_purify")
                               & a.use.str.contains("purity|polymorph", case=False)]))
        for route in ("recover_and_purify", "crude_extract_industrial"):
            rr = kb[(kb.api == api) & (kb.route == route)]
            n_a = int(((rr.grade == "A") & rr.supports_route).sum())
            d = min(1.0, n_a / 3) if n_a else (0.25 if len(rr) else 0.0)
            rows.append({
                "api": api, "route": route,
                "S_api": s_val, "S_source": s_src,
                "Y": y_rp if route == "recover_and_purify" else 1.0,
                "P": (1.0 if purity_hi else 0.5) if route == "recover_and_purify" else 1.0,
                "V": round(math.log1p(api_products[api]) / vmax, 4),
                "E": round(math.log1p(single_api_price.get(api, 0)) / pmax, 4) if api in single_api_price else 0.0,
                "D": round(d, 4), "n_grade_A": n_a, "n_rows": len(rr),
                "status": "supported" if n_a else ("candidate" if len(rr) else "none"),
            })
    return pd.DataFrame(rows)


def score(crit: dict, weights: dict) -> float:
    return round(sum(weights[c] * crit[c] for c in CRITERIA), 4)


if __name__ == "__main__":
    w, cons = ahp_weights()
    print(json.dumps({"weights": {f"{k} ({NAMES[k]})": float(v) for k, v in w.items()}, **cons}, indent=2))
