#!/usr/bin/env python3
"""Top-50 API route-support table and evidence-gap table (a result in its own right).

Output: kb/route_support_top50.csv  one row per top-50 API (+ pilots): gate class, products,
                                   status of each reuse route, n Grade-A sources, DOIs
        kb/evidence_gaps.csv       every (API, route) with status "none" or "candidate", and why
        data/processed/coverage_summary.json
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import route as R  # noqa: E402

KB = R.KB


def main():
    api_map, apis, prods, kb = R.load()
    gate = pd.read_csv(R.OUT / "api_gate.csv", dtype=str, keep_default_na=False)
    key, feats = R.build_features(api_map, apis, prods, kb)
    clean = api_map.set_index("api_name_raw").api_name_clean
    a = apis.assign(api=apis.api_name_normalized.map(clean))
    total = a.product_id.nunique()
    top = a.groupby("api").product_id.nunique().sort_values(ascending=False)
    top50 = list(top.head(50).index)
    pilots = ["paracetamol", "metformin", "pregabalin", "losartan", "gabapentin"]
    gclass = gate.groupby("api_name_clean").gate_class.first()
    kb_of = {clean[r]: k for r, k in key.items()}

    rows, gaps = [], []
    for api in top50 + [p for p in pilots if p not in top50]:
        g = gclass.get(api, "")
        kapi = kb_of.get(api, api)
        rec = {"api": api, "kb_name": kapi, "products": int(top.get(api, 0)),
               "share_pct": round(100 * top.get(api, 0) / total, 2), "in_top50": api in top50,
               "gate_class": g}
        for route in ("recover_and_purify", "crude_extract_industrial"):
            f = feats[(feats.api == kapi) & (feats.route == route)]
            st = f.status.iloc[0] if len(f) else "none"
            nA = int(f.n_grade_A.iloc[0]) if len(f) else 0
            dois = kb[(kb.api == kapi) & (kb.route == route)].doi.unique().tolist()
            rec[f"{route}_status"] = st if g == "pass" else f"gated ({st})"
            rec[f"{route}_n_grade_A"] = nA
            rec[f"{route}_dois"] = ";".join(dois)
            if g == "pass" and st != "supported":
                gaps.append({"api": api, "products": rec["products"], "route": route, "status": st,
                             "gap": "no Grade-A study found in the logged search" if st == "none"
                             else "only Grade-B or non-waste (fresh API) evidence"})
        st_rows = kb[(kb.api == kapi) & (kb.route == "stability")]
        rec["stability_evidence"] = ";".join(f"{r.grade}:{r.doi}" for r in st_rows.itertuples()) or "SLEP class prior (B)"
        if g == "pass" and not len(st_rows):
            gaps.append({"api": api, "products": rec["products"], "route": "stability", "status": "none",
                         "gap": "no API-specific post-expiry stability study; SLEP class prior used"})
        rows.append(rec)
    t = pd.DataFrame(rows)
    t.to_csv(KB / "kb" / "route_support_top50.csv", index=False)
    pd.DataFrame(gaps).to_csv(KB / "kb" / "evidence_gaps.csv", index=False)
    t50 = t[t.in_top50]
    passing = t50[t50.gate_class == "pass"]
    supported_any = passing[(passing.recover_and_purify_status == "supported") |
                            (passing.crude_extract_industrial_status == "supported")]
    summary = {
        "products": int(total),
        "top50_product_coverage_pct": round(100 * a[a.api.isin(top50)].product_id.nunique() / total, 2),
        "top50_gated": int((t50.gate_class != "pass").sum()),
        "top50_gate_classes": t50.gate_class.value_counts().to_dict(),
        "top50_passing": int(len(passing)),
        "top50_passing_with_supported_route": int(len(supported_any)),
        "top50_passing_recover_supported": int((passing.recover_and_purify_status == "supported").sum()),
        "top50_passing_crude_supported": int((passing.crude_extract_industrial_status == "supported").sum()),
        "top50_passing_without_any_evidence": sorted(passing[(passing.recover_and_purify_status == "none") &
                                                            (passing.crude_extract_industrial_status == "none")].api),
        "kb_rows": int(len(kb)), "kb_grade_counts": kb.grade.value_counts().to_dict(),
        "kb_distinct_dois": int(kb.doi.nunique()),
    }
    (R.OUT / "coverage_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
