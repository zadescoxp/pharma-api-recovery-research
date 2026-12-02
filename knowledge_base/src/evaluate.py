#!/usr/bin/env python3
"""Case study on the five pilot APIs and weight-sensitivity analysis (evaluation plan, P2 rows).

Outputs (data/processed/eval/):
  case_study.csv            criteria, score and chosen route per pilot API (single-API tablet)
  ranking_agreement.json    Spearman rank correlation between the recovery-route score and the
                            published recovery yield (with and without the yield criterion Y,
                            since Y is itself an input), vs. random and single-criterion baselines
  sensitivity_oat.csv       one-at-a-time weight changes (+/-20%, +/-50%, renormalised):
                            share of products whose route changes; pilot route changes
  sensitivity_mc.json       Monte Carlo (Dirichlet) weights: how often each pilot keeps its route
  scenarios.csv             equal weights, E=0, thresholds 0.4/0.6: route distribution per scenario
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import route as R  # noqa: E402
from score import CRITERIA, SLEP_PRIOR, ahp_weights, matrix_score, score  # noqa: E402

OUT = R.OUT / "eval"
PILOTS = ["paracetamol", "metformin", "pregabalin", "losartan", "gabapentin"]
RNG = np.random.default_rng(20261201)


def renorm(w):
    s = sum(w.values())
    return {k: v / s for k, v in w.items()}


def pilot_options(feats, weights, form="tablet"):
    """Score both reuse routes for a single-API tablet of each pilot; pick as route.py does."""
    rows = []
    for api in PILOTS:
        best = None
        for route in ("recover_and_purify", "crude_extract_industrial"):
            f = feats[(feats.api == api) & (feats.route == route)]
            if f.empty:
                continue
            f = f.iloc[0]
            S = f.S_api if pd.notna(f.S_api) else SLEP_PRIOR
            crit = {"S": S, "M": matrix_score(form, 1), "Y": f.Y, "P": f.P, "V": f.V, "E": f.E, "D": f.D}
            sc = score(crit, weights)
            rows.append({"api": api, "route": route, "status": f.status, "n_grade_A": f.n_grade_A,
                         **{c: round(float(v), 3) for c, v in crit.items()}, "score": sc})
            rank = (f.status == "supported", sc)
            if best is None or rank > best[0]:
                best = (rank, route)
        for r in rows:
            if r["api"] == api:
                r["chosen"] = r["route"] == best[1]
                r["routed_to"] = best[1] if best[0][1] >= R.THRESHOLD else "safe_disposal"
    return pd.DataFrame(rows)


def spearman(a, b):
    a, b = pd.Series(a).rank(), pd.Series(b).rank()
    return float(np.corrcoef(a, b)[0, 1])


def ranking_agreement(feats, kb, weights):
    """APIs with a published Grade-A recovery yield: does the recovery-route score order them as
    the yields do? Y is an input, so the fair test is the score WITHOUT Y."""
    a = kb[(kb.grade == "A") & (kb.route == "recover_and_purify") & (kb.metric == "recovery_yield_pct")
           & kb.value.ne("")]
    yields = a.groupby("api").value.apply(lambda v: v.astype(float).mean())
    f = feats[(feats.route == "recover_and_purify") & feats.api.isin(yields.index)].set_index("api")
    w_noY = renorm({k: v for k, v in weights.items() if k != "Y"})
    res = {"n_apis": int(len(f)), "apis": {k: float(v) for k, v in yields.items()}}
    full, noY = [], []
    for api in yields.index:
        x = f.loc[api]
        crit = {"S": x.S_api if pd.notna(x.S_api) else SLEP_PRIOR, "M": 1.0, "Y": x.Y, "P": x.P,
                "V": x.V, "E": x.E, "D": x.D}
        full.append(score(crit, weights))
        noY.append(sum(w_noY[c] * crit[c] for c in w_noY))
    res["spearman_score_vs_yield"] = round(spearman(full, yields.values), 3)
    res["spearman_score_without_Y_vs_yield"] = round(spearman(noY, yields.values), 3)
    for c in ("D", "V", "S"):
        vals = [f.loc[api][c] if c != "S" else (f.loc[api].S_api if pd.notna(f.loc[api].S_api) else SLEP_PRIOR)
                for api in yields.index]
        res[f"spearman_single_criterion_{c}_vs_yield"] = round(spearman(vals, yields.values), 3) \
            if len(set(vals)) > 1 else None
    rand = [spearman(RNG.permutation(len(yields)), yields.values) for _ in range(10000)]
    res["random_baseline_mean_spearman"] = round(float(np.mean(rand)), 3)
    res["random_baseline_p_ge_observed_without_Y"] = round(
        float(np.mean(np.array(rand) >= res["spearman_score_without_Y_vs_yield"])), 4)
    res["caveat"] = ("n is small; Y enters the full score, so only the without-Y correlation is an "
                     "out-of-sample check of the other criteria.")
    return res


def route_change(base, alt):
    m = base[["product_id", "route"]].merge(alt[["product_id", "route"]], on="product_id", suffixes=("", "_alt"))
    return round(100 * (m.route != m.route_alt).mean(), 3)


def main(product_level: bool = True):
    OUT.mkdir(parents=True, exist_ok=True)
    data = R.load()
    api_map, apis, prods, kb = data
    kb_g = kb.copy()
    w0, cons = ahp_weights()
    _, feats = R.build_features(api_map, apis, prods, kb)

    cs = pilot_options(feats, w0)
    cs.to_csv(OUT / "case_study.csv", index=False)
    print(cs.to_string())
    ra = ranking_agreement(feats, kb_g, w0)
    (OUT / "ranking_agreement.json").write_text(json.dumps(ra, indent=2))
    print(json.dumps(ra, indent=2))

    base_pilot = cs[cs.chosen].set_index("api").routed_to
    # Monte Carlo: Dirichlet around AHP (concentration 50) and uniform Dirichlet(1)
    mc = {}
    for label, alpha in (("around_ahp_k50", np.array([w0[c] for c in CRITERIA]) * 50),
                         ("uniform_dirichlet", np.ones(len(CRITERIA)))):
        keep = {a: 0 for a in PILOTS}
        n = 2000
        for _ in range(n):
            w = dict(zip(CRITERIA, RNG.dirichlet(alpha)))
            alt = pilot_options(feats, w)
            alt = alt[alt.chosen].set_index("api").routed_to
            for a in PILOTS:
                keep[a] += int(alt.get(a) == base_pilot.get(a))
        mc[label] = {a: round(k / n, 3) for a, k in keep.items()}
    (OUT / "sensitivity_mc.json").write_text(json.dumps({"draws": 2000, "pilot_route_kept_share": mc}, indent=2))
    print(json.dumps(mc, indent=2))

    if not product_level:
        return
    base = R.run(w0, data=data)
    oat = []
    for c in CRITERIA:
        for f in (0.5, 0.8, 1.2, 1.5):
            w = renorm({**w0, c: w0[c] * f})
            alt = R.run(w, data=data)
            pa = pilot_options(feats, w)
            pa = pa[pa.chosen].set_index("api").routed_to
            oat.append({"criterion": c, "factor": f, "pct_products_route_changed": route_change(base, alt),
                        "pilots_changed": ";".join(a for a in PILOTS if pa.get(a) != base_pilot.get(a))})
            print(oat[-1], flush=True)
    pd.DataFrame(oat).to_csv(OUT / "sensitivity_oat.csv", index=False)

    scen = []
    for name, w, t in (("ahp_baseline", w0, R.THRESHOLD), ("equal_weights", {c: 1 / 7 for c in CRITERIA}, R.THRESHOLD),
                       ("economic_weight_zero", renorm({**w0, "E": 0.0}), R.THRESHOLD),
                       ("threshold_0.4", w0, 0.4), ("threshold_0.6", w0, 0.6)):
        alt = base if name == "ahp_baseline" else R.run(w, threshold=t, data=data)
        dist = alt.groupby(["route", "route_status"]).size()
        for (rt, st), k in dist.items():
            scen.append({"scenario": name, "route": rt, "route_status": st, "products": int(k),
                         "pct": round(100 * k / len(alt), 2),
                         "pct_route_changed_vs_baseline": route_change(base, alt)})
    pd.DataFrame(scen).to_csv(OUT / "scenarios.csv", index=False)
    print(pd.DataFrame(scen).to_string())


if __name__ == "__main__":
    main(product_level="--pilots-only" not in sys.argv)
