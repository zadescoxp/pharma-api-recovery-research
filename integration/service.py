#!/usr/bin/env python3
"""Integration service: one web app that runs P1 -> P2 -> P3 on a single medicine pack.

  P1 identification  OCR on a pack image (PaddleOCR) or a typed name -> catalogue match + decision
  P2 assessment      hazard gate, feasibility score and route for the matched product (live, using
                     knowledge_base/src/route.py on the same data as the full-catalogue run)
  P3 ledger          builds the shared record and writes lifecycle events through the ledger REST
                     API (ledger/, `npm run dev`), then shows the timeline and integrity check

Run:  bash integration/run_demo.sh      (starts the ledger on :3000 and this app on :8000)
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "knowledge_base" / "src"))

import route as R  # noqa: E402  (P2)
from gate import classify_ingredient  # noqa: E402
from score import CRITERIA, NAMES, SLEP_PRIOR, ahp_weights, is_solid, matrix_score, score  # noqa: E402
from identification.confidence import decide_match  # noqa: E402  (P1)
from identification.medicine_matcher import match_medicine  # noqa: E402

LEDGER_URL = os.environ.get("LEDGER_URL", "http://127.0.0.1:3000").rstrip("/")
SAMPLES = REPO / "identification" / "data" / "raw" / "medicine_images" / "public_dataset" / "train"
UI = Path(__file__).resolve().parent / "ui"
EVAL = R.OUT / "eval"

app = FastAPI(title="Expired-medicine API reuse framework: integrated demo")
STATE: dict = {}
OCR_LOCK = asyncio.Lock()


# ---------------------------------------------------------------- startup: load P1 + P2 data once
def _clean(v):
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    return v


def load_state():
    api_map, apis, prods, kb = R.load()
    weights, cons = ahp_weights()
    key, feats = R.build_features(api_map, apis, prods, kb)
    STATE.update(
        api_map=api_map.set_index("api_name_raw"), apis=apis, kb=kb, feats=feats, key=key,
        prods=pd.read_csv(R.P1 / "india_products_normalized.csv", dtype=str, keep_default_na=False,
                          usecols=["product_id", "product_name", "price_inr", "dosage_form", "is_discontinued",
                                   "manufacturer", "pack_size_label", "api_strengths_json",
                                   "composition_complete"]).set_index("product_id"),
        weights=weights, consistency=cons,
        apis_by_pid=apis.groupby("product_id").api_name_normalized.apply(list).to_dict(),
        ctx=R.make_context(api_map, kb, key, feats, weights),
        gate=pd.read_csv(R.OUT / "api_gate.csv", dtype=str, keep_default_na=False).set_index("api_name_raw"),
    )


@app.on_event("startup")
def _startup():
    load_state()


# ---------------------------------------------------------------- P1
def _ocr():
    """PaddleOCR with oneDNN off (paddlepaddle 3.3 on CPU fails in oneDNN with the default)."""
    import identification.pipeline.identification_pipeline as ip
    if ip._OCR is None:
        os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
        os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        from paddleocr import PaddleOCR
        ip._OCR = PaddleOCR(lang="en", use_doc_orientation_classify=False, use_doc_unwarping=False,
                            use_textline_orientation=False, enable_mkldnn=False)
    return ip


def ocr_available() -> bool:
    try:
        import paddleocr  # noqa: F401
        return True
    except Exception:
        return False


@app.get("/api/samples")
def samples(n: int = 24):
    files = sorted(p.name for p in SAMPLES.glob("*.jpg"))[:n] if SAMPLES.exists() else []
    return {"images": files}


@app.get("/samples/{name}")
def sample_image(name: str):
    p = (SAMPLES / name).resolve()
    if p.parent != SAMPLES.resolve() or not p.is_file():
        raise HTTPException(404, "no such sample")
    return FileResponse(p)


@app.post("/api/identify/image")
async def identify_image(file: UploadFile | None = File(None), sample: str | None = None):
    if not ocr_available():
        raise HTTPException(503, "PaddleOCR is not installed; use name search instead")
    if sample:
        path = (SAMPLES / sample).resolve()
        if path.parent != SAMPLES.resolve() or not path.is_file():
            raise HTTPException(404, "no such sample")
        tmp = None
    elif file is not None:
        suffix = Path(file.filename or "x.jpg").suffix or ".jpg"
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tmp.write(await file.read()); tmp.close()
        path = Path(tmp.name)
    else:
        raise HTTPException(400, "send an image file or a sample name")
    try:
        async with OCR_LOCK:
            rec = await asyncio.to_thread(lambda: _ocr().identify_medicine(path))
    finally:
        if tmp:
            os.unlink(tmp.name)
    rec["image"] = sample or (file.filename if file else "")
    rec["source"] = "ocr"
    return rec


@app.get("/api/identify/search")
def identify_search(q: str, top_n: int = 3):
    """Typed-name path through the same P1 matcher and confidence rules (no OCR)."""
    import identification.pipeline.identification_pipeline as ip
    matches = match_medicine(q, top_n=top_n)
    decision = decide_match(matches, q)
    return {"medicine_name": q, "batch_number": None, "expiry_date": None, "raw_ocr_text": q,
            "top_matches": [ip._format_match(m, i) for i, m in enumerate(matches, 1)],
            "match_decision": decision, "warnings": [], "source": "typed"}


# ---------------------------------------------------------------- P2
def _strength_mg(strength: dict) -> float | None:
    try:
        v = float(strength.get("value"))
    except (TypeError, ValueError):
        return None
    unit = str(strength.get("unit", "")).casefold()
    if strength.get("denominator_value"):
        return None
    return {"mg": v, "mcg": v / 1000, "ug": v / 1000, "g": v * 1000}.get(unit)


def ingredient_rows(pid: str) -> list[dict]:
    names = STATE["apis_by_pid"].get(pid, [])
    prod = STATE["prods"].loc[pid]
    try:
        strengths = json.loads(prod.api_strengths_json)
    except Exception:
        strengths = []
    out = []
    amap, gate = STATE["api_map"], STATE["gate"]
    for i, n in enumerate(names):
        m = amap.loc[n] if n in amap.index else None
        g = gate.loc[n] if n in gate.index else None
        v = classify_ingredient(m.api_name_clean, m.atc_codes.split(";"), m.atc_who_combination.split(";")) \
            if m is not None else None
        cid = m.pubchem_cid if m is not None else ""
        out.append({
            "dataset_name": n,
            "name": m.api_name_clean if m is not None else n,
            "pubchem_cid": int(cid) if str(cid).isdigit() else None,
            "pubchem_title": m.pubchem_title if m is not None else None,
            "atc": (m.atc_codes.split(";")[0] if m is not None and m.atc_codes else None),
            "atc_codes": m.atc_codes.split(";") if m is not None and m.atc_codes else [],
            "kb_api": STATE["key"].get(n),
            "gate_class": (v.hazard_class or "pass") if v else "unclassified",
            "gate_rule": v.rule if v else None,
            "gate_source": v.source if v else None,
            "strength_mg": _strength_mg(strengths[i]) if i < len(strengths) else None,
            "n_products": int(g.n_products) if g is not None and str(g.n_products).isdigit() else None,
        })
    return out


def route_options(names: list[str], form: str) -> list[dict]:
    """Both reuse routes, for every ingredient with KB evidence, scored as route.py scores them."""
    fidx, key, w = STATE["ctx"]["fidx"], STATE["key"], STATE["weights"]
    M = matrix_score(form, len(names))
    opts = []
    for n in names:
        kapi = key.get(n)
        for route in ("recover_and_purify", "crude_extract_industrial"):
            f = fidx.get((kapi, route)) if kapi else None
            if f is None:
                opts.append({"api": n, "kb_api": kapi, "route": route, "status": "none", "score": None})
                continue
            S = f.S_api if pd.notna(f.S_api) else (SLEP_PRIOR if is_solid(form) else 0.0)
            crit = {"S": S, "M": M, "Y": f.Y, "P": f.P, "V": f.V, "E": f.E, "D": f.D}
            opts.append({"api": n, "kb_api": kapi, "route": route, "status": f.status,
                         "n_grade_A": int(f.n_grade_A), "S_source": f.S_source,
                         "score": score(crit, w) if f.status != "none" else None,
                         "criteria": {c: round(float(v), 4) for c, v in crit.items()}})
    return opts


@app.get("/api/products/{pid}")
def product(pid: str):
    if pid not in STATE["prods"].index:
        raise HTTPException(404, "product not in catalogue")
    p = STATE["prods"].loc[pid]
    names = STATE["apis_by_pid"].get(pid, [])
    rec = R.route_product(pid, names, p.dosage_form, STATE["ctx"])
    kb = STATE["kb"]
    ids = [e for e in rec["evidence_ids"].split(";") if e]
    anchor = rec["anchor_api"]
    evidence = kb[kb.evidence_id.isin(ids) & (kb.route == rec["route"]) & (kb.api == anchor)] if ids else kb.iloc[0:0]
    stab = kb[(kb.api == anchor) & (kb.route == "stability")] if anchor else kb.iloc[0:0]
    cols = ["evidence_id", "api", "route", "metric", "value", "value_low", "value_high", "quote",
            "figure_location", "grade", "source_type", "doi", "url", "title", "journal", "year",
            "first_author", "supports_route", "material"]
    crit = {c: (None if rec[c] == "" else rec[c]) for c in CRITERIA}
    w = STATE["weights"]
    return {
        "product": {"product_id": pid, "product_name": p.product_name, "dosage_form": p.dosage_form,
                    "manufacturer": p.get("manufacturer"), "price_inr": float(p.price_inr) if p.price_inr else None,
                    "pack_size_label": p.get("pack_size_label"), "is_discontinued": p.is_discontinued,
                    "composition_complete": p.get("composition_complete")},
        "ingredients": ingredient_rows(pid),
        "assessment": {
            "gate": {"passed": bool(rec["gate_passed"]), "reason": rec["gate_reason"] or None},
            "feasibility_score": None if rec["feasibility_score"] == "" else float(rec["feasibility_score"]),
            "route": rec["route"], "route_status": rec["route_status"],
            "route_reason": rec["route_reason"] or None, "anchor_api": anchor or None,
            "evidence_ids": ids,
        },
        "criteria": [{"key": c, "name": NAMES[c], "weight": float(w[c]), "value": crit[c],
                      "contribution": None if crit[c] is None else round(float(w[c]) * float(crit[c]), 4)}
                     for c in CRITERIA],
        "threshold": R.THRESHOLD,
        "options": route_options(names, p.dosage_form) if rec["gate_passed"] else [],
        "evidence": evidence[cols].to_dict(orient="records"),
        "stability_evidence": stab[cols].to_dict(orient="records"),
    }


@app.get("/api/overview")
def overview():
    def j(p):
        return json.loads(p.read_text()) if p.exists() else None
    cs = EVAL / "case_study.csv"
    return {
        "gate": j(R.OUT / "gate_summary.json"), "routes": j(R.OUT / "route_summary.json"),
        "coverage": j(R.OUT / "coverage_summary.json"), "ranking": j(EVAL / "ranking_agreement.json"),
        "sensitivity_mc": j(EVAL / "sensitivity_mc.json"),
        "case_study": pd.read_csv(cs).where(lambda d: d.notna(), None).to_dict(orient="records") if cs.exists() else [],
        "weights": {k: float(v) for k, v in STATE["weights"].items()}, "consistency": STATE["consistency"],
        "criteria_names": NAMES,
    }


# ---------------------------------------------------------------- shared record (P1 + P2 -> P3)
@app.post("/api/records")
async def build_record(req: Request):
    """Assemble the CLAUDE.md shared record from the chosen match, P2 assessment and collection."""
    b = await req.json()
    pid = str(b["product_id"])
    info = product(pid)
    ident = b.get("identification") or {}
    units = int(b.get("units_collected") or 30)
    return {
        "record_id": b.get("record_id") or f"item-{uuid.uuid4()}",
        "collection": {"site_id": b.get("site_id") or "TB-DEMO-001",
                       "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "units_collected": units},
        "identification": {
            "ocr_text": {"name": ident.get("medicine_name"), "batch": ident.get("batch_number"),
                         "expiry": ident.get("expiry_date")},
            "source": ident.get("source"),
            "matched_product_id": int(pid) if pid.isdigit() else pid,
            "matched_product_name": info["product"]["product_name"],
            "match_confidence": ident.get("match_confidence"),
            "match_decision": ident.get("decision"),
            "apis": [{"name": i["name"], "pubchem_cid": i["pubchem_cid"], "atc": i["atc"],
                      "strength_mg": i["strength_mg"]} for i in info["ingredients"]],
            "dosage_form": info["product"]["dosage_form"],
        },
        "assessment": info["assessment"],
        "quantities": {"units_tested": 0, "units_recovered": 0, "units_left": units},
        "ledger": {"tx_hashes": [], "record_hash": None},
    }


# ---------------------------------------------------------------- P3 proxy
def _ledger(method: str, path: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    rq = urllib.request.Request(f"{LEDGER_URL}{path}", data=data, method=method,
                                headers={"content-type": "application/json"})
    key = os.environ.get("LEDGER_API_KEY")
    if key:
        rq.add_header("x-api-key", key)
    try:
        with urllib.request.urlopen(rq, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {"error": str(e)}
    except (urllib.error.URLError, OSError) as e:
        return 503, {"error": f"ledger not reachable at {LEDGER_URL}: {e}"}


@app.get("/api/ledger/health")
def ledger_health():
    s, b = _ledger("GET", "/api/health")
    return JSONResponse(b, status_code=s)


@app.post("/api/ledger/{rid}/events")
async def ledger_write(rid: str, req: Request):
    s, b = await asyncio.to_thread(_ledger, "POST", f"/api/records/{rid}/events", await req.json())
    return JSONResponse(b, status_code=s)


@app.get("/api/ledger/{rid}")
def ledger_read(rid: str):
    s, b = _ledger("GET", f"/api/records/{rid}")
    return JSONResponse(b, status_code=s)


@app.get("/api/ledger/{rid}/verify")
def ledger_verify(rid: str):
    s, b = _ledger("GET", f"/api/records/{rid}/verify")
    return JSONResponse(b, status_code=s)


@app.get("/api/status")
def status():
    s, b = _ledger("GET", "/api/health")
    return {
        "p1": {"ok": True, "catalogue_products": int(len(STATE["prods"])), "ocr_available": ocr_available()},
        "p2": {"ok": True, "kb_rows": int(len(STATE["kb"])), "weights": {k: float(v) for k, v in STATE["weights"].items()}},
        "p3": {"ok": s == 200, **b},
    }


app.mount("/", StaticFiles(directory=UI, html=True), name="ui")
