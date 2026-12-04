#!/usr/bin/env python3
"""Route every product in the India catalogue to one of the five fixed routes.

Decision rules (in order), per product:
  1. Hazard gate fails (any ingredient)                       -> safe_disposal   (status "gate")
  2. All ingredients are inorganic mineral salts of Ca, Mg, Zn, Fe or K (no carbon in the
     PubChem formula)                                          -> mineral_agriculture
  3. All ingredients are vitamins (WHO ATC A11)                -> compost
  4. Otherwise score recover_and_purify and crude_extract_industrial (score.py) for each ingredient
     with that product's matrix complexity; the product takes its best (route, ingredient) pair:
       - prefer routes whose status is "supported" (>= 1 Grade-A source for that API x route),
         then "candidate"; within a status the higher feasibility score wins;
       - if the best score < THRESHOLD                          -> safe_disposal  ("below_threshold")
       - if no reuse evidence of any grade                      -> safe_disposal  ("no_reuse_evidence")
Route status is reported for every product so "candidate" routes are never presented as supported.

Output: data/processed/product_routes.csv, data/processed/route_summary.json
        assessment_for(product_id) -> the shared-record `assessment` block (for P1 integration)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gate import classify_ingredient, gate_product  # noqa: E402
from normalise import strip_salt  # noqa: E402
from score import CRITERIA, SLEP_PRIOR, ahp_weights, api_features, is_solid, matrix_score, score  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
KB = REPO / "knowledge_base"
P1 = REPO / "identification" / "data" / "processed"
OUT = KB / "data" / "processed"
THRESHOLD = 0.5
MINERAL_CATIONS = {"Ca", "Mg", "Zn", "Fe", "K"}


def elements(formula: str) -> set[str]:
    return set(re.findall(r"[A-Z][a-z]?", formula or ""))


def is_inorganic_mineral(formula: str) -> bool:
    el = elements(formula)
    return bool(el) and "C" not in el and bool(el & MINERAL_CATIONS)


def kb_api_key(api_map: pd.DataFrame, kb_apis: set[str]) -> dict[str, str]:
    """Map each dataset API name to the KB API it is evidence for (same name, salt-stripped name,
    or same PubChem parent compound title)."""
    out = {}
    for r in api_map.itertuples():
        for cand in (r.api_name_clean, strip_salt(r.api_name_clean) or "", str(r.parent_title).casefold(),
                     str(r.pubchem_title).casefold()):
            if cand in kb_apis:
                out[r.api_name_raw] = cand
                break
    return out


def load():
    api_map = pd.read_csv(OUT / "api_map.csv", dtype=str, keep_default_na=False)
    apis = pd.read_csv(P1 / "india_product_apis.csv", dtype=str, keep_default_na=False,
                       usecols=["product_id", "api_name_normalized"])
    prods = pd.read_csv(P1 / "india_products_normalized.csv", dtype=str, keep_default_na=False,
                        usecols=["product_id", "product_name", "price_inr", "dosage_form", "api_count",
                                 "is_discontinued"])
    kb = pd.read_csv(KB / "kb" / "reuse_kb.csv", dtype=str, keep_default_na=False)
    kb["supports_route"] = kb.supports_route.eq("True")
    return api_map, apis, prods, kb


def build_features(api_map, apis, prods, kb):
    kb_apis = set(kb.api) - {"(multiple)"}
    key = kb_api_key(api_map, kb_apis)
    apis = apis.assign(kb_api=apis.api_name_normalized.map(key))
    # volume and price proxy per KB API, computed on the whole catalogue
    vol = apis.dropna(subset=["kb_api"]).groupby("kb_api").product_id.nunique()
    single = prods[prods.api_count == "1"].merge(apis[["product_id", "kb_api"]], on="product_id")
    single = single[single.kb_api.notna() & single.price_inr.ne("")]
    price = single.assign(p=single.price_inr.astype(float)).groupby("kb_api").p.median()
    feats = api_features(kb, vol, price)
    return key, feats


def make_context(api_map, kb, key, feats, weights, threshold=THRESHOLD) -> dict:
    """Everything route_product needs, built once (reused by the integration service)."""
    amap = api_map.set_index("api_name_raw")
    return {
        "fidx": {(r.api, r.route): r for r in feats.itertuples()},
        "ev": kb[kb.supports_route | kb.grade.eq("B")],
        "amap": amap,
        "verdict": {n: classify_ingredient(r.api_name_clean, r.atc_codes.split(";"),
                                           r.atc_who_combination.split(";"))
                    for n, r in amap.iterrows()},
        "key": key, "weights": weights, "threshold": threshold,
    }


def route_product(pid, names: list[str], form: str, ctx: dict) -> dict:
    """Gate, score and route one product given its dataset ingredient names and dosage form."""
    fidx, ev, amap, verdict = ctx["fidx"], ctx["ev"], ctx["amap"], ctx["verdict"]
    key, weights, threshold = ctx["key"], ctx["weights"], ctx["threshold"]
    n_api = len(names)
    g = gate_product([verdict[n] for n in names])
    rec = {"product_id": pid, "dosage_form": form, "n_api": n_api, "gate_passed": g["passed"],
           "gate_reason": g["reason"] or "", "route": "", "route_status": "", "route_reason": "",
           "feasibility_score": "", "anchor_api": "", "evidence_ids": "",
           **{c: "" for c in CRITERIA}}
    if not g["passed"]:
        rec.update(route="safe_disposal", route_status="gate", route_reason=g["reason"])
        return rec
    atcs = [amap.loc[n, "atc_codes"].split(";") for n in names]
    formulas = [amap.loc[n, "molecular_formula"] for n in names]
    if all(is_inorganic_mineral(f) for f in formulas):
        rec.update(route="mineral_agriculture", route_status="candidate",
                   route_reason="inorganic Ca/Mg/Zn/Fe/K salt; no Grade-A agronomic study in KB")
        return rec
    if all(any(c.startswith("A11") for c in a) for a in atcs):
        rec.update(route="compost", route_status="candidate",
                   route_reason="vitamins only (ATC A11); low recovery value; no Grade-A study in KB")
        return rec
    M = matrix_score(form, n_api)
    best = None
    for n in names:
        kapi = key.get(n)
        if not kapi:
            continue
        for route in ("recover_and_purify", "crude_extract_industrial"):
            f = fidx.get((kapi, route))
            if f is None or f.status == "none":
                continue
            S = f.S_api if pd.notna(f.S_api) else (SLEP_PRIOR if is_solid(form) else 0.0)
            crit = {"S": S, "M": M, "Y": f.Y, "P": f.P, "V": f.V, "E": f.E, "D": f.D}
            sc = score(crit, weights)
            rank = (f.status == "supported", sc)
            if best is None or rank > best[0]:
                best = (rank, route, kapi, f.status, sc, crit)
    if best is None:
        rec.update(route="safe_disposal", route_status="no_evidence", route_reason="no_reuse_evidence")
        return rec
    _, route, kapi, status, sc, crit = best
    ids = ev[(ev.api == kapi) & (ev.route == route)].evidence_id.unique().tolist()
    rec.update(feasibility_score=sc, anchor_api=kapi, evidence_ids=";".join(ids),
               **{c: round(v, 4) for c, v in crit.items()})
    if sc < threshold:
        rec.update(route="safe_disposal", route_status="below_threshold",
                   route_reason=f"best option {route} ({status}) scored {sc} < {threshold}")
    else:
        rec.update(route=route, route_status=status, route_reason="")
    return rec


def main():
    run(write=True)


def run(weights: dict | None = None, threshold: float = THRESHOLD, write: bool = False, data=None):
    """Route all products. `weights`/`threshold` override the AHP defaults (sensitivity analysis).
    `data` = load() result, passed in to avoid re-reading files across scenarios."""
    api_map, apis, prods, kb = data or load()
    cons = ahp_weights()[1]
    weights = weights or ahp_weights()[0]
    key, feats = build_features(api_map, apis, prods, kb)
    if write:
        feats.to_csv(OUT / "api_route_features.csv", index=False)
    ctx = make_context(api_map, kb, key, feats, weights, threshold)
    prods = prods.set_index("product_id", drop=False)
    rows = [route_product(pid, list(names), prods.loc[pid].dosage_form, ctx)
            for pid, names in apis.groupby("product_id", sort=False)["api_name_normalized"]]

    out = pd.DataFrame(rows)
    if not write:
        return out
    out.to_csv(OUT / "product_routes.csv", index=False)
    n = len(out)
    by = out.groupby(["route", "route_status"]).size().rename("products").reset_index()
    by["pct"] = (100 * by.products / n).round(2)
    summary = {
        "products": n, "threshold": threshold, "ahp_weights": {k: float(v) for k, v in weights.items()},
        "ahp_consistency": cons,
        "gate_passed": int(out.gate_passed.sum()), "gate_passed_pct": round(100 * out.gate_passed.mean(), 2),
        "route_x_status": by.to_dict(orient="records"),
        "reuse_route_supported": int(((out.route_status == "supported")).sum()),
        "reuse_route_supported_pct": round(100 * (out.route_status == "supported").mean(), 2),
        "reuse_route_candidate": int(((out.route_status == "candidate")).sum()),
        "reuse_route_candidate_pct": round(100 * (out.route_status == "candidate").mean(), 2),
    }
    (OUT / "route_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return out


def assessment_for(row: pd.Series) -> dict:
    """Shared-record `assessment` block (CLAUDE.md contract) from a product_routes.csv row."""
    return {
        "gate": {"passed": bool(row.gate_passed), "reason": row.gate_reason or None},
        "feasibility_score": None if row.feasibility_score in ("", None) or pd.isna(row.feasibility_score)
        else float(row.feasibility_score),
        "route": row.route,
        "route_status": row.route_status,
        "evidence_ids": [e for e in str(row.evidence_ids or "").split(";") if e and e != "nan"],
    }


if __name__ == "__main__":
    main()
