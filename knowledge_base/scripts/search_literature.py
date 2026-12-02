#!/usr/bin/env python3
"""Systematic literature search (OpenAlex) for reuse evidence on each top-50 API.

For every API x query template, the top OpenAlex hits are recorded with the query string and the
search date, so the search is reportable (PRISMA-style) in the paper. A hit is kept as a
candidate only if its title or abstract names the API (or a listed synonym) AND a reuse keyword.
Candidates are then read by hand; only verified figures go into kb/reuse_kb.csv.

Output: knowledge_base/data/processed/lit_candidates.csv, lit_search_log.csv
"""
import csv
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests

KB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KB / "src"))
from evidence import _openalex_abstract  # noqa: E402

UA = {"User-Agent": "expired-api-reuse-kb/0.1 (research; python-requests)"}
TEMPLATES = {
    "recovery": "{api} recovery extraction expired OR unused tablets pharmaceutical waste",
    "corrosion": "expired {api} drug corrosion inhibitor",
    "electroplating": "expired {api} drug electrodeposition additive",
    "upcycling": "{api} expired pharmaceutical upcycling synthesis",
    "stability": "{api} stability beyond expiration date potency expired",
}
REUSE_KW = re.compile(r"expired|unused|waste|recover|recycl|upcycl|valori|corrosion|inhibit|"
                      r"electrodeposit|electroplat|beyond.{0,20}expir|shelf.life", re.I)
SYNONYMS = {
    "paracetamol": ["acetaminophen", "paracetamol"], "metformin": ["metformin"],
    "mecobalamin": ["mecobalamin", "methylcobalamin"], "chlorphenamine maleate": ["chlorphenamine", "chlorpheniramine"],
    "metoprolol succinate": ["metoprolol"], "phenylephrine": ["phenylephrine"],
}


def api_terms(api):
    return SYNONYMS.get(api, [api.split()[0]])


def main(apis):
    today = date.today().isoformat()
    cand_p, log_p = KB / "data/processed/lit_candidates.csv", KB / "data/processed/lit_search_log.csv"
    seen, cands, log = set(), [], []
    for api in apis:
        terms = api_terms(api)
        for kind, tpl in TEMPLATES.items():
            q = tpl.format(api=terms[0])
            for attempt in range(4):
                r = requests.get("https://api.openalex.org/works", headers=UA, timeout=30, params={
                    "search": q, "per-page": 15,
                    "select": "doi,title,publication_year,type,primary_location,abstract_inverted_index,cited_by_count"})
                if r.ok:
                    break
                time.sleep(2 ** attempt)
            hits = r.json().get("results", []) if r.ok else []
            kept = 0
            for w in hits:
                ab = _openalex_abstract(w.get("abstract_inverted_index")) or ""
                text = f"{w.get('title') or ''} {ab}"
                if not any(re.search(rf"\b{re.escape(t)}", text, re.I) for t in terms):
                    continue
                if not REUSE_KW.search(text):
                    continue
                key = (api, (w.get("doi") or w.get("title") or "").lower())
                if key in seen:
                    continue
                seen.add(key)
                kept += 1
                src = ((w.get("primary_location") or {}).get("source") or {})
                cands.append({"api": api, "query_kind": kind, "doi": (w.get("doi") or "").replace("https://doi.org/", "").lower(),
                              "year": w.get("publication_year"), "type": w.get("type"),
                              "venue": src.get("display_name"), "cited_by": w.get("cited_by_count"),
                              "title": w.get("title"), "abstract": ab})
            log.append({"api": api, "query_kind": kind, "query": q, "engine": "OpenAlex /works?search=",
                        "date": today, "hits_returned": len(hits), "candidates_kept": kept})
            time.sleep(0.15)
        print(api, sum(1 for c in cands if c["api"] == api), flush=True)
    for path, rows in ((cand_p, cands), (log_p, log)):
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader(); w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1:])
