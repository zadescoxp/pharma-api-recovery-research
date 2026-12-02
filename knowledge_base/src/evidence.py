#!/usr/bin/env python3
"""Fetch and cache bibliographic metadata + abstract for a DOI (evidence trail for the KB).

Sources: Crossref (metadata, DOI resolves), OpenAlex and Europe PMC (abstract text).
Cache: knowledge_base/data/cache/evidence/<doi with / -> _>.json (committed), so every figure in
kb/reuse_kb.csv can be checked against the stored abstract without network access.

Usage:
  python knowledge_base/src/evidence.py 10.1021/acs.oprd.5c00093 [more DOIs...]
  python knowledge_base/src/evidence.py --show 10.1021/acs.oprd.5c00093
  python knowledge_base/src/evidence.py --search "expired drug corrosion inhibitor steel"
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import requests

CACHE = Path(__file__).resolve().parents[1] / "data" / "cache" / "evidence"
UA = {"User-Agent": "expired-api-reuse-kb/0.1 (research; python-requests)"}


def _get(url, **kw):
    """GET with retries (Crossref/Europe PMC occasionally time out or return empty bodies)."""
    import time
    kw.setdefault("timeout", 30)
    kw.setdefault("headers", UA)
    for attempt in range(5):
        try:
            r = requests.get(url, **kw)
            if r.status_code in (200, 404) and (r.status_code == 404 or r.text.strip()):
                return r
        except requests.RequestException:
            pass
        time.sleep(2 ** attempt)
    raise RuntimeError(f"unavailable: {url}")


def _path(doi: str) -> Path:
    return CACHE / (re.sub(r"[^A-Za-z0-9._-]", "_", doi.lower()) + ".json")


def _openalex_abstract(inv: dict | None) -> str | None:
    if not inv:
        return None
    pos = sorted((i, w) for w, idx in inv.items() for i in idx)
    return " ".join(w for _, w in pos)


def fetch(doi: str, refresh: bool = False) -> dict:
    doi = doi.lower().removeprefix("https://doi.org/").removeprefix("doi:")
    p = _path(doi)
    if p.exists() and not refresh:
        return json.loads(p.read_text())
    rec = {"doi": doi, "title": None, "journal": None, "year": None, "authors": [],
           "type": None, "abstract": None, "abstract_source": None, "pmid": None, "is_oa": None}
    r = _get(f"https://api.crossref.org/works/{doi}")
    if r.status_code == 200:
        m = r.json()["message"]
        rec.update(title=" ".join(((m.get("title") or [""])[0] or "").split()) or None, journal=(m.get("container-title") or [None])[0],
                   year=(m.get("issued", {}).get("date-parts") or [[None]])[0][0], type=m.get("type"),
                   authors=[f"{a.get('family','')}, {a.get('given','')}".strip(", ") for a in m.get("author", [])])
        if m.get("abstract"):
            rec["abstract"] = re.sub(r"<[^>]+>", " ", m["abstract"]).strip()
            rec["abstract_source"] = "crossref"
    rec["crossref_status"] = r.status_code
    r = _get(f"https://api.openalex.org/works/doi:{doi}")
    if r.status_code == 200:
        w = r.json()
        rec["is_oa"] = w.get("open_access", {}).get("is_oa")
        rec["pmid"] = (w.get("ids", {}).get("pmid") or "").rsplit("/", 1)[-1] or None
        rec["oa_url"] = w.get("open_access", {}).get("oa_url")
        ab = _openalex_abstract(w.get("abstract_inverted_index"))
        if ab and not rec["abstract"]:
            rec["abstract"], rec["abstract_source"] = ab, "openalex"
    if not rec["abstract"]:
        r = _get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                 params={"query": f'DOI:"{doi}"', "resultType": "core", "format": "json"})
        if r.status_code == 200 and r.json().get("resultList", {}).get("result"):
            res = r.json()["resultList"]["result"][0]
            if res.get("abstractText"):
                rec["abstract"] = re.sub(r"<[^>]+>", " ", res["abstractText"]).strip()
                rec["abstract_source"] = "europepmc"
            rec["pmid"] = rec["pmid"] or res.get("pmid")
    CACHE.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    return rec


def fulltext(doi: str) -> Path | None:
    """Save open-access full text (JATS XML from Europe PMC) next to the metadata cache."""
    doi = doi.lower()
    out = CACHE / "fulltext" / (_path(doi).stem + ".xml")
    if out.exists():
        return out
    r = requests.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                     params={"query": f'DOI:"{doi}"', "format": "json"}, timeout=30).json()
    res = (r.get("resultList", {}).get("result") or [{}])[0]
    if not res.get("pmcid") or res.get("isOpenAccess") != "Y":
        return None
    x = requests.get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/{res['pmcid']}/fullTextXML", timeout=60)
    if x.status_code != 200:
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(x.content)
    return out


def search(q: str, n: int = 10):
    r = requests.get("https://api.openalex.org/works", headers=UA, timeout=30,
                     params={"search": q, "per-page": n, "select": "doi,title,publication_year,primary_location,type,cited_by_count"})
    for w in r.json().get("results", []):
        src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name")
        print(f"{w.get('doi')} | {w.get('publication_year')} | {w.get('type')} | cites={w.get('cited_by_count')} | {src} | {w.get('title')}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dois", nargs="*")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--search")
    a = ap.parse_args()
    if a.search:
        search(a.search)
    for d in a.dois:
        rec = fetch(d, a.refresh)
        if a.show:
            print(json.dumps(rec, indent=1, ensure_ascii=False))
        else:
            print(f"{rec['doi']} | {rec['year']} | {rec['journal']} | abstract={rec['abstract_source']} | {rec['title']}")
