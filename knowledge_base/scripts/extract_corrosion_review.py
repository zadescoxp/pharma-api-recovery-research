#!/usr/bin/env python3
"""Extract Tables 1-9 of Vaszilcsin et al., Materials 2023 (doi:10.3390/ma16165555, open access,
PMC10456761) into one CSV, with each row's primary reference resolved to its citation/DOI.

The review is Grade B; each primary study it cites is a candidate Grade A source, to be verified
individually (DOI resolves on Crossref) before it enters kb/reuse_kb.csv.
Output: knowledge_base/data/processed/corrosion_review_rows.csv
"""
import csv
import re
import xml.etree.ElementTree as ET
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
XML = KB / "data/cache/evidence/fulltext/10.3390_ma16165555.xml"
OUT = KB / "data/processed/corrosion_review_rows.csv"

def txt(e):
    return " ".join("".join(e.itertext()).split())

t = ET.parse(XML)
refs = {}
for r in t.findall(".//ref"):
    doi = next((p.text for p in r.iter("pub-id") if p.get("pub-id-type") == "doi"), None)
    s = txt(r)
    if not doi:
        m = re.search(r"10\.\d{4,9}/[^\s;,]+", s)
        doi = m.group(0).rstrip(".") if m else None
    refs[r.get("id")] = (s, doi)

rows = []
for tw in t.findall(".//table-wrap"):
    cap = txt(tw.find("caption"))
    metal = re.sub(r"^Inhibitory efficiency of expired drugs (for|used for)?\s*", "", cap).rstrip(".")
    trs = tw.findall(".//tr")
    header = [txt(c) for c in trs[0]]
    prev = [""] * len(header)
    for tr in trs[1:]:
        cells = [txt(c) for c in tr]
        if len(cells) < len(header):
            cells = prev[: len(header) - len(cells)] + cells
        prev = cells
        rec = dict(zip(header, cells))
        rids = [x.get("rid") for x in tr.iter("xref")]
        ie = rec.get("IE (%) (Experimental Method)", "")
        vals = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*\(", ie)]
        for rid in rids or [None]:
            ref_text, doi = refs.get(rid, ("", None))
            rows.append({
                "table": tw.get("id").rsplit("-", 1)[-1], "metal": metal,
                "corrosive_solution": rec.get("Corrosive Solution", rec.get(header[0], "")),
                "expired_drug": rec.get("Expired Drug", ""),
                "inhibitor_concentration": rec.get("Inhibitor Concentration", ""),
                "ie_text": ie, "ie_max_pct": max(vals) if vals else "",
                "ref_id": rid or "", "ref_doi": (doi or "").lower(), "ref_text": ref_text,
            })
OUT.parent.mkdir(parents=True, exist_ok=True)
with OUT.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader(); w.writerows(rows)
print(len(rows), "rows ->", OUT)


# --- second step: resolve references the review printed without a DOI (Crossref bibliographic match) ---
def resolve_missing_dois():
    import json
    import time
    import requests
    cache_p = KB / "data/cache/crossref_bibliographic.json"
    cache = json.loads(cache_p.read_text()) if cache_p.exists() else {}
    with OUT.open() as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r.setdefault("doi_source", "review" if r["ref_doi"] else "")
        if r["ref_doi"] or not r["ref_text"]:
            continue
        q = re.sub(r"^\d+\.", "", r["ref_text"])
        if q not in cache:
            for attempt in range(5):
                time.sleep(0.5 * 2 ** attempt)
                resp = requests.get("https://api.crossref.org/works", timeout=30,
                                    params={"query.bibliographic": q, "rows": 1,
                                            "select": "DOI,title,score,issued"})
                if resp.ok and resp.text.startswith("{"):
                    js = resp.json()
                    break
            else:
                raise RuntimeError("Crossref unavailable")
            it = (js["message"]["items"] or [{}])[0]
            cache[q] = {"doi": it.get("DOI"), "title": (it.get("title") or [""])[0], "score": it.get("score")}
        hit = cache[q]
        title_words = set(re.findall(r"[a-z]{4,}", (hit["title"] or "").lower()))
        ref_words = set(re.findall(r"[a-z]{4,}", q.lower()))
        overlap = len(title_words & ref_words) / max(1, len(title_words))
        if hit["doi"] and overlap >= 0.8:
            r["ref_doi"], r["doi_source"] = hit["doi"].lower(), f"crossref_match(overlap={overlap:.2f})"
        else:
            r["doi_source"] = f"unresolved(best={hit['doi']},overlap={overlap:.2f})"
    cache_p.write_text(json.dumps(cache, indent=1))
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print("missing DOI after Crossref:", sum(1 for r in rows if not r["ref_doi"]))


resolve_missing_dois()
