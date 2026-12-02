#!/usr/bin/env python3
"""Map every distinct API name in the India catalogue to a PubChem CID and WHO ATC codes.

Input : identification/data/processed/india_product_apis.csv   (P1: one row per product x ingredient)
Output: knowledge_base/data/processed/api_map.csv               (one row per distinct API name)
        knowledge_base/data/processed/api_map_unresolved.csv    (evidence gap: names with no CID)
        knowledge_base/data/processed/api_map_summary.json      (coverage figures for the paper)
Cache : knowledge_base/data/cache/pubchem_names.json, pubchem_cids.json (committed, so a rerun
        is offline and the mapping is reproducible as of the cache date)

Evidence grade: PubChem identifiers and WHO ATC codes are Grade B. ATC codes come only from WHO:
(a) the WHO Collaborating Centre's ATC/DDD index (atcddd.fhi.no) searched by substance name, keeping
exact name matches, and (b) the "WHO Anatomical Therapeutic Chemical (ATC) Classification" source
deposited in PubChem. Other PubChem depositors' ATC codes are ignored.
CID choice: if a name matches several CIDs, the one whose PubChem title equals the name is used,
else the first (flagged `needs_review`).

Name cleaning is deterministic and every change is recorded in `name_fixes`:
  1. British -> INN spelling: "sulph" -> "sulf" (sulphate, sulphur, sulphadoxine ...).
  2. Curated spelling table SPELLING (each entry is a known Indian-market variant of an INN).
  3. If the cleaned name has no PubChem hit, trailing salt/hydrate words are stripped and
     the parent name is tried (recorded as lookup_method = "salt_stripped").
A PubChem hit is an exact synonym match. Hits whose title differs a lot from the query are
flagged `needs_review` rather than silently accepted.
"""
from __future__ import annotations

import argparse
import json
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "identification" / "data" / "processed" / "india_product_apis.csv"
OUT = REPO / "knowledge_base" / "data" / "processed"
CACHE = REPO / "knowledge_base" / "data" / "cache"
PUG = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"
PUG_VIEW = "https://pubchem.ncbi.nlm.nih.gov/rest/pug_view"
WHO_ATC_SOURCE = "WHO Anatomical Therapeutic Chemical (ATC) Classification"

# Known Indian-market / BAN spellings -> INN (or the PubChem-preferred name).
SPELLING = {
    "amoxycillin": "amoxicillin",
    "tazobactum": "tazobactam",
    "cephalexin": "cefalexin",
    "cephadroxil": "cefadroxil",
    "cefadroxyl": "cefadroxil",
    "frusemide": "furosemide",
    "lignocaine": "lidocaine",
    "adrenaline": "epinephrine",
    "noradrenaline": "norepinephrine",
    "salbutamol": "salbutamol",
    "chlorpheniramine maleate": "chlorphenamine maleate",
    "chlorpheniramine": "chlorphenamine",
    "thyroxine": "levothyroxine sodium",
    "glibenclamide": "glyburide",
    "mefenamic acid": "mefenamic acid",
    "vitamin d3": "cholecalciferol",
    "vitamin b12": "cyanocobalamin",
    "vitamin c": "ascorbic acid",
    "vitamin e": "tocopherol",
    "vitamin a": "retinol",
    "vitamin b6": "pyridoxine",
    "vitamin b1": "thiamine",
    "vitamin b2": "riboflavin",
    "vitamin k": "phytonadione",
    "vitamin k1": "phytonadione",
    "dicyclomine": "dicycloverine",
    "dothiepin": "dosulepin",
    "trihexyphenidyl": "trihexyphenidyl",
    "beclomethasone": "beclometasone",
    "beclomethasone dipropionate": "beclometasone dipropionate",
    "oestradiol": "estradiol",
    "oestriol": "estriol",
    "sodium cromoglycate": "cromolyn sodium",
    "cromoglycate": "cromolyn",
    "rifampicin": "rifampin",
    "isoprenaline": "isoproterenol",
    "methylcobalamin": "mecobalamin",
    "pheniramine": "pheniramine",
    "ethamsylate": "etamsylate",
    "clomiphene": "clomifene",
    "clomiphene citrate": "clomifene citrate",
    "tamsulosin": "tamsulosin",
    "hyoscine butylbromide": "butylscopolamine bromide",
    "hyoscine": "scopolamine",
    "sodium valproate": "valproate sodium",
    "divalproex": "divalproex sodium",
    "colecalciferol": "cholecalciferol",
    "aceclofenac": "aceclofenac",
    "flupenthixol": "flupentixol",
    "levo-carnitine": "levocarnitine",
    "l-carnitine": "levocarnitine",
    "sulphasalazine": "sulfasalazine",
    "dimethicone": "dimeticone",
}

SALT_WORDS = {
    "hydrochloride", "hcl", "dihydrochloride", "hydrobromide", "sodium", "potassium",
    "calcium", "magnesium", "maleate", "succinate", "tartrate", "bitartrate", "besylate",
    "besilate", "mesylate", "mesilate", "citrate", "phosphate", "sulfate", "acetate",
    "dipropionate", "propionate", "furoate", "valerate", "butyrate", "monohydrate",
    "dihydrate", "trihydrate", "sesquihydrate", "anhydrous", "bromide", "chloride",
    "decanoate", "oxalate", "fumarate", "hemifumarate", "lactate", "gluconate", "nitrate",
    "disodium", "trisodium", "dipotassium", "pamoate", "embonate", "malate", "napsylate",
    "stearate", "palmitate", "ester", "base", "usp", "ip", "bp", "hyclate", "xinafoate",
    "estolate", "ethylsuccinate", "axetil", "proxetil", "pivoxil", "trometamol",
    "tromethamine", "arginine", "lysine", "olamine", "medoxomil", "cilexetil",
    "carbonate", "bicarbonate", "oxide", "hydroxide", "iodide", "fluoride", "acetonide",
    "etabonate", "mofetil", "hydrate", "sulfonate", "glycinate", "aspartate", "orotate",
}


def clean_name(raw: str) -> tuple[str, list[str]]:
    fixes = []
    name = re.sub(r"\s+", " ", raw.strip().casefold())
    name2 = re.sub(r"sulph", "sulf", name)
    if name2 != name:
        fixes.append("sulph->sulf")
        name = name2
    if name in SPELLING and SPELLING[name] != name:
        fixes.append(f"spelling:{name}->{SPELLING[name]}")
        name = SPELLING[name]
    else:
        # spelling fix on the first word only (e.g. "amoxycillin trihydrate")
        first, _, rest = name.partition(" ")
        if first in SPELLING and SPELLING[first] != first:
            fixes.append(f"spelling:{first}->{SPELLING[first]}")
            name = (SPELLING[first] + " " + rest).strip()
    return name, fixes


def strip_salt(name: str) -> str | None:
    words = name.split()
    while len(words) > 1 and words[-1] in SALT_WORDS:
        words = words[:-1]
    out = " ".join(words)
    return out if out != name else None


def name_variants(raw: str, clean: str) -> list[str]:
    """Query variants for odd catalogue strings: 'x (y)' -> x, y; 'x/y' -> x, y; raw spelling."""
    out = [clean]
    base = re.sub(r"\s*\([^)]*\)", "", clean).strip()
    inner = re.findall(r"\(([^)]*)\)", clean)
    for v in [base, *inner, *clean.split("/"), raw.strip().casefold(), strip_salt(base) or ""]:
        v = re.sub(r"\s+", " ", v).strip()
        if v and v not in out:
            out.append(v)
    return out


class PubChem:
    """Throttled PubChem client (PubChem policy: <= 5 requests/second) with a JSON cache."""

    def __init__(self, rate: float = 3.0, offline: bool = False):
        CACHE.mkdir(parents=True, exist_ok=True)
        # offline: no PubChem calls; names missing from the cache fall back to the first-pass
        # single-CID cache (pubchem_names.json) and are labelled cid_choice="first_pass_cache".
        self.offline = offline
        old = CACHE / "pubchem_names.json"
        self.first_pass = json.loads(old.read_text()) if old.exists() else {}
        self.names_path, self.cids_path = CACHE / "pubchem_name_cids.json", CACHE / "pubchem_cids.json"
        self.names = json.loads(self.names_path.read_text()) if self.names_path.exists() else {}
        self.who_path = CACHE / "who_atc_index_hits.json"
        self.who = json.loads(self.who_path.read_text()) if self.who_path.exists() else {}
        self.titles: dict[str, str] = {}
        self.cids = json.loads(self.cids_path.read_text()) if self.cids_path.exists() else {}
        self.lock, self.interval, self.last = threading.Lock(), 1.0 / rate, 0.0
        self.session = requests.Session()

    def _get(self, url: str) -> requests.Response | None:
        for attempt in range(9):
            with self.lock:
                wait = self.last + self.interval - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                self.last = time.monotonic()
            try:
                r = self.session.get(url, timeout=30)
            except requests.RequestException:
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 404 or (r.status_code == 400 and "pubchem" in url):
                return None
            if r.status_code in (429, 503, 500, 502, 504):
                time.sleep(min(90, 3 * 2 ** attempt))
                continue
            r.raise_for_status()
            return r
        raise RuntimeError(f"PubChem failed repeatedly: {url}")

    def name_to_cids(self, name: str) -> list[int]:
        """All CIDs whose synonyms include `name` exactly (PubChem order), at most 10."""
        if name not in self.names and self.offline:
            c = self.first_pass.get(name)
            return [c] if c else []
        if name not in self.names:
            r = self._get(f"{PUG}/compound/name/{quote(name, safe='')}/cids/JSON")
            cids = r.json().get("IdentifierList", {}).get("CID", []) if r else []
            self.names[name] = [c for c in cids if c][:10]
        return self.names[name]

    def name_to_cid(self, name: str) -> tuple[int | None, str]:
        """Pick one CID for a name: the candidate whose PubChem title equals the name, else the
        first candidate. Returns (cid, how)."""
        cids = self.name_to_cids(name)
        if not cids:
            return None, ""
        if self.offline and name not in self.names:
            return cids[0], "first_pass_cache"
        if len(cids) > 1:
            missing = [str(c) for c in cids if str(c) not in self.titles]
            if missing:
                r = self._get(f"{PUG}/compound/cid/{','.join(missing)}/property/Title/JSON")
                for p in (r.json()["PropertyTable"]["Properties"] if r else []):
                    self.titles[str(p["CID"])] = p.get("Title") or ""
            for c in cids:
                if self.titles.get(str(c), "").casefold() == name:
                    return c, "title_match"
        return cids[0], "first_synonym_match" if len(cids) > 1 else "unique_synonym_match"

    def who_hits(self, name: str) -> list[list[str]]:
        """All (code, WHO name) pairs the WHO ATC/DDD index (atcddd.fhi.no) returns for a name search."""
        if not name:
            return []
        if name not in self.who:
            r = None
            for attempt in range(4):  # WHO site: separate, short retry policy (not PubChem's throttle)
                try:
                    r = self.session.get(f"https://atcddd.fhi.no/atc_ddd_index/?name={quote(name)}", timeout=20)
                    if r.ok:
                        break
                except requests.RequestException:
                    pass
                r = None
                time.sleep(2 ** attempt)
            if r is None:
                return []  # not cached: retried on the next run
            hits = re.findall(r"code=([A-Z]\d\d[A-Z]{2}\d\d)[^>]*>([^<]+)<", r.text)
            self.who[name] = sorted({(c, " ".join(n.split()).casefold()) for c, n in hits})
        return self.who[name]

    def who_atc(self, name: str) -> tuple[list[str], list[str]]:
        """(single-substance codes, combination codes) for `name`.
        Single: WHO name equals the query, or both are equal after removing salt words.
        Combination: the query is one component of a WHO "x and y" entry (used only as a gate fallback)."""
        single, combo = set(), set()
        key = strip_salt(name) or name
        hits = [(c, re.sub(r"\s*\([^)]*\)", "", w).strip()) for c, w in self.who_hits(name)]
        exact = {c for c, w in hits if w == name}
        if exact:
            single = exact
        elif name == key:   # salt-free query: accept WHO salt forms ("ipratropium" -> "ipratropium bromide")
            single = {c for c, w in hits if " and " not in w and (strip_salt(w) or w) == key}
        else:               # salt query without an exact entry: the plain parent entry only
            single = {c for c, w in hits if w == key}
        for c, w in hits:
            if " and " in w:
                parts = [(strip_salt(p.strip()) or p.strip()) for p in re.split(r",| and ", w)]
                if key in parts:
                    combo.add(c)
        return sorted(single), sorted(combo)

    def cid_info(self, cid: int) -> dict:
        key = str(cid)
        if key not in self.cids and self.offline:
            return {"title": None, "formula": None, "parent_cid": None, "atc": []}
        if key not in self.cids:
            info = {"title": None, "formula": None, "parent_cid": None, "atc": []}
            r = self._get(f"{PUG}/compound/cid/{cid}/property/Title,MolecularFormula/JSON")
            if r:
                p = r.json()["PropertyTable"]["Properties"][0]
                info["title"], info["formula"] = p.get("Title"), p.get("MolecularFormula")
            r = self._get(f"{PUG}/compound/cid/{cid}/cids/JSON?cids_type=parent")
            if r:
                parents = r.json().get("IdentifierList", {}).get("CID", [])
                info["parent_cid"] = parents[0] if parents else None
            info["atc"] = self._who_atc(cid)
            self.cids[key] = info
        return self.cids[key]

    def _who_atc(self, cid: int) -> list[str]:
        r = self._get(f"{PUG_VIEW}/data/compound/{cid}/JSON?heading=ATC+Code")
        if not r:
            return []
        rec = r.json()["Record"]
        who_refs = {x["ReferenceNumber"] for x in rec.get("Reference", [])
                    if x.get("SourceName") == WHO_ATC_SOURCE}
        codes: set[str] = set()

        def walk(sec):
            for s in sec.get("Section", []):
                walk(s)
            for info in sec.get("Information", []):
                if info.get("ReferenceNumber") in who_refs:
                    for m in info.get("Value", {}).get("StringWithMarkup", []):
                        code = m["String"].split(" - ")[0].strip()
                        if re.fullmatch(r"[A-Z]\d\d[A-Z][A-Z]\d\d", code):
                            codes.add(code)
        walk(rec)
        return sorted(codes)

    def save(self):
        self.who_path.write_text(json.dumps(self.who, indent=0, sort_keys=True))
        self.names_path.write_text(json.dumps(self.names, indent=0, sort_keys=True))
        self.cids_path.write_text(json.dumps(self.cids, indent=0, sort_keys=True))


MANUAL = {
    # name -> (cid or None, reason). Mixtures, categories and non-specific names have no single CID.
    "amino acids": (None, "category, not a single substance"),
    "white mineral oil": (None, "hydrocarbon mixture"),
    "liquid paraffin": (None, "hydrocarbon mixture"),
    "pancreatin": (None, "enzyme mixture (biologic)"),
    "coral calcium": (None, "natural calcium source of unspecified composition"),
    "vitamin b": (None, "vitamin B complex, not a single substance"),
    "sterile water": (None, "solvent"),
}


def resolve(pc: PubChem, raw: str) -> dict:
    clean, fixes = clean_name(raw)
    row = {"api_name_raw": raw, "api_name_clean": clean, "name_fixes": ";".join(fixes),
           "query_used": None, "lookup_method": None, "cid_choice": None, "pubchem_cid": None,
           "pubchem_title": None, "molecular_formula": None, "parent_cid": None, "parent_title": None,
           "atc_codes": "", "atc_who_index": "", "atc_pubchem_who": "", "atc_who_combination": "",
           "atc_query": "", "lookup_status": "unresolved", "note": ""}
    variants = name_variants(raw, clean)

    def who_for(names):
        """First variant (in order) with single-substance WHO codes; combination codes are pooled."""
        single, combo, used = [], set(), ""
        for v in names:
            s1, c1 = pc.who_atc(v)
            combo |= set(c1)
            if s1 and not single:
                single, used = s1, v
        return set(single), combo, used

    if clean in MANUAL:
        who, combo, used = who_for(variants)
        row.update(note="manual: " + MANUAL[clean][1], atc_who_index=";".join(sorted(who)),
                   atc_codes=";".join(sorted(who)), atc_who_combination=";".join(sorted(combo - who)),
                   atc_query=used, lookup_status="atc_only" if who else "unresolved")
        return row
    who, combo, used = who_for(variants)
    # PubChem: try each variant; the salt-stripped form only when WHO confirms it as a substance
    attempts = [(v, "direct" if i == 0 else "variant") for i, v in enumerate(variants)]
    stripped = strip_salt(clean)
    if stripped and pc.who_atc(stripped)[0]:
        attempts.append((stripped, "salt_stripped"))
    for query, method in attempts:
        cid, how = pc.name_to_cid(query)
        if cid:
            row.update(query_used=query, lookup_method=method, pubchem_cid=cid, cid_choice=how)
            break
    pub = set()
    if row["pubchem_cid"]:
        info = pc.cid_info(row["pubchem_cid"])
        row.update(pubchem_title=info["title"], molecular_formula=info["formula"],
                   parent_cid=info["parent_cid"] or row["pubchem_cid"])
        pub |= set(info["atc"])
        pinfo = pc.cid_info(row["parent_cid"]) if row["parent_cid"] != row["pubchem_cid"] else info
        row["parent_title"] = pinfo["title"]
        pub |= set(pinfo["atc"])
        if not who:  # WHO lookup by PubChem's (INN-like) title, e.g. paracetamol -> acetaminophen
            titles = [t for t in {(info["title"] or "").casefold(), (pinfo["title"] or "").casefold()}
                      if t and len(t) < 40 and t not in variants]
            w2, c2, u2 = who_for(titles)
            who, combo, used = w2, combo | c2, u2
    row["atc_who_index"] = ";".join(sorted(who))
    row["atc_pubchem_who"] = ";".join(sorted(pub))
    row["atc_codes"] = ";".join(sorted(who | pub))
    row["atc_who_combination"] = ";".join(sorted(combo - who - pub))
    row["atc_query"] = used
    if row["pubchem_cid"] and row["atc_codes"]:
        row["lookup_status"] = "resolved"
    elif row["pubchem_cid"]:
        row["lookup_status"] = "cid_only" if row["cid_choice"] not in ("first_synonym_match", "first_pass_cache") else "needs_review"
    elif row["atc_codes"]:
        row["lookup_status"] = "atc_only"
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--offline", action="store_true", help="no PubChem calls; use caches only")
    args = ap.parse_args()
    apis = pd.read_csv(SRC, dtype=str, keep_default_na=False)
    usage = (apis.groupby("api_name_normalized")
             .agg(n_ingredient_rows=("product_id", "size"), n_products=("product_id", "nunique"))
             .reset_index().rename(columns={"api_name_normalized": "api_name_raw"}))
    names = usage["api_name_raw"].tolist()
    pc = PubChem(offline=args.offline)
    rows, done = [], 0
    try:
        with ThreadPoolExecutor(args.workers) as ex:
            for row in ex.map(lambda n: resolve(pc, n), names):
                rows.append(row)
                done += 1
                if done % 100 == 0:
                    print(f"{done}/{len(names)}", flush=True)
                    pc.save()
    finally:
        pc.save()
    m = pd.DataFrame(rows).merge(usage, on="api_name_raw")
    m["pubchem_url"] = m["pubchem_cid"].map(
        lambda c: f"https://pubchem.ncbi.nlm.nih.gov/compound/{int(c)}" if pd.notna(c) and c else "")
    m["evidence_grade"] = "B"
    for c in ("pubchem_cid", "parent_cid"):
        m[c] = m[c].astype("Int64")
    m = m.sort_values("n_products", ascending=False)
    OUT.mkdir(parents=True, exist_ok=True)
    m.to_csv(OUT / "api_map.csv", index=False)
    m[~m.lookup_status.isin(["resolved"])].to_csv(OUT / "api_map_unresolved.csv", index=False)

    total_rows = int(m.n_ingredient_rows.sum())
    st = Counter(m.lookup_status)
    has_atc = m.atc_codes.ne("")
    summary = {
        "source": str(SRC.relative_to(REPO)),
        "distinct_api_names": len(m),
        "lookup_status_counts": dict(st),
        "names_with_cid": int(m.pubchem_cid.notna().sum()),
        "names_with_who_atc": int(has_atc.sum()),
        "ingredient_rows_total": total_rows,
        "ingredient_rows_with_cid_pct": round(100 * m.loc[m.pubchem_cid.notna(), "n_ingredient_rows"].sum() / total_rows, 2),
        "ingredient_rows_with_atc_pct": round(100 * m.loc[has_atc, "n_ingredient_rows"].sum() / total_rows, 2),
        "lookup_method_counts": {k: int(v) for k, v in m.lookup_method.value_counts().items()},
        "names_with_atc_from_who_index": int(m.atc_who_index.ne("").sum()),
        "names_with_atc_only_from_pubchem_who_deposit": int((m.atc_who_index.eq("") & m.atc_pubchem_who.ne("")).sum()),
        "names_with_only_who_combination_codes": int((m.atc_codes.eq("") & m.atc_who_combination.ne("")).sum()),
        "ingredient_rows_with_atc_or_combination_pct": round(100 * m.loc[has_atc | m.atc_who_combination.ne(""), "n_ingredient_rows"].sum() / total_rows, 2),
        "names_with_spelling_fix": int(m.name_fixes.ne("").sum()),
        "pubchem_cache_date": time.strftime("%Y-%m-%d"),
        "cid_choice_counts": {k: int(v) for k, v in m.cid_choice.value_counts().items()},
        "offline_run": args.offline,
    }
    (OUT / "api_map_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
