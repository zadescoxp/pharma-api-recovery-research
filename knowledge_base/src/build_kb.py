#!/usr/bin/env python3
"""Build the graded reuse knowledge base (kb/reuse_kb.csv) from curated, machine-checked entries.

Every entry names a DOI and a verbatim `quote` that carries the figure. The build FAILS unless:
  * the DOI's metadata is cached (Crossref resolved it: title, journal, year), and
  * the quote occurs (whitespace/case-insensitive) in the cached abstract, the cached open-access
    full text, or the extracted Vaszilcsin et al. 2023 review-table row citing that DOI.
So every number in the KB can be re-verified offline: `python knowledge_base/src/build_kb.py`.

Grading (CLAUDE.md evidence rules), applied by code, not by hand:
  A  journal article, experimental, on that exact API (salt allowed)
  B  review, conference proceedings, regulator/pharmacopoeia documents, multi-product programmes
     (SLEP) that do not report the API itself
  C  never stored here
Route support (kb/route_support.csv):
  supported  >= 1 Grade-A row for that API x route on expired or unused finished product
  candidate  only B rows, or A rows on fresh (non-waste) API, for that API x route
  none       no evidence row; recorded in kb/evidence_gaps.csv
"""
from __future__ import annotations

import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
CACHE = KB / "data" / "cache" / "evidence"
REVIEW_ROWS = KB / "data" / "processed" / "corrosion_review_rows.csv"
REVIEW_DOI = "10.3390/ma16165555"
ROUTES = ["recover_and_purify", "crude_extract_industrial", "mineral_agriculture", "compost", "safe_disposal"]

# metric: recovery_yield_pct | inhibition_efficiency_pct | retained_potency_pct | extension_pct | qualitative
# material: expired | unused | fresh (fresh = reagent-grade API, not waste)
# figure_from: abstract | fulltext | review_table
E = dict  # brevity
ENTRIES = [
    # ---------------- recover_and_purify: API recovered from finished dosage forms ----------------
    E(api="paracetamol", route="recover_and_purify", doi="10.1021/acsomega.0c03878", material="unused",
      use="API recovery (SLE, filtration, crystallisation) from tablets; HPLC purity", metric="recovery_yield_pct",
      value=58.7, quote="Recovery yields of 58.7 wt %, 73.1 wt %, and 67.6 wt % for acetaminophen", figure_from="abstract"),
    E(api="ibuprofen", route="recover_and_purify", doi="10.1021/acsomega.0c03878", material="unused",
      use="API recovery from tablets", metric="recovery_yield_pct", value=67.6,
      quote="67.6 wt % for acetaminophen, tetracycline HCl, and (R,S)-(±)-ibuprofen", figure_from="abstract"),
    E(api="paracetamol", route="recover_and_purify", doi="10.1021/acs.oprd.5c00093", material="expired",
      use="API recovery, 5 APIs (range; per-API value in full text, not retrieved)", metric="recovery_yield_pct",
      value=None, value_low=47, value_high=81,
      quote="efficiency of the active pharmaceutical ingredient recovery is between 47 and 81%", figure_from="abstract"),
    E(api="carbamazepine", route="recover_and_purify", doi="10.1021/acs.oprd.5c00093", material="expired",
      use="API recovery, 5 APIs (range)", metric="recovery_yield_pct", value=None, value_low=47, value_high=81,
      quote="efficiency of the active pharmaceutical ingredient recovery is between 47 and 81%", figure_from="abstract"),
    E(api="metformin", route="recover_and_purify", doi="10.1016/j.jpba.2025.117090", material="expired",
      use="API recovery from expired tablets; NMR/HPLC/XRD purity; bioassay", metric="recovery_yield_pct",
      value=37, quote="recovery yields of 88 % for Losartan and 37 % for Metformin", figure_from="abstract"),
    E(api="losartan", route="recover_and_purify", doi="10.1016/j.jpba.2025.117090", material="expired",
      use="API recovery from expired tablets; new polymorph Form M", metric="recovery_yield_pct",
      value=88, quote="recovery yields of 88 % for Losartan and 37 % for Metformin", figure_from="abstract"),
    E(api="gabapentin", route="recover_and_purify", doi="10.3390/molecules29204811", material="expired",
      use="methanol extraction from expired tablets; feedstock for lactam synthesis", metric="recovery_yield_pct",
      value=95, quote="Gabapentin 1 was obtained as a white solid (95% yield)", figure_from="fulltext"),
    E(api="pregabalin", route="recover_and_purify", doi="10.3390/molecules29204811", material="expired",
      use="methanol extraction from expired capsules; crude used for lactam synthesis (no yield %)",
      metric="qualitative", value=None,
      quote="Pregabalin 2 was slightly impure and contained excipients", figure_from="fulltext"),
    E(api="guaifenesin", route="recover_and_purify", doi="10.1021/acs.jchemed.6b00671", material="expired",
      use="extraction from expired tablets and synthesis of guaifenesin acetonide (teaching lab)",
      metric="qualitative", value=None, quote="Synthesis of Guaifenesin Acetonide", figure_from="title"),

    # ---------------- crude_extract_industrial: corrosion inhibitors / electroplating ----------------
    E(api="paracetamol", route="crude_extract_industrial", doi="10.1016/j.ijpharm.2012.04.015", material="expired",
      use="corrosion inhibitor, carbon steel, acetate buffer", metric="inhibition_efficiency_pct", value=85,
      quote="corrosion inhibition efficiency of the same material in the 0.25 mol L(-1) acetic acid-0.25 mol L(-1) sodium acetate buffer solution was about 85%",
      figure_from="abstract"),
    E(api="carbamazepine", route="crude_extract_industrial", doi="10.1016/j.ijpharm.2012.04.015", material="expired",
      use="corrosion inhibitor, carbon steel, 0.1 M H2SO4", metric="inhibition_efficiency_pct", value=90,
      quote="the corrosion inhibition of carbon steel in 0.1 mol L(-1) sulfuric acid solution was about 90%",
      figure_from="abstract"),
    E(api="paracetamol", route="crude_extract_industrial", doi="10.4028/p-ry1luu", material="expired",
      use="corrosion inhibitor, mild steel, HCl (tablet dissolved directly)", metric="inhibition_efficiency_pct",
      value=73.24, quote="reaching a maximum of 73.24% for 8.0 mM of expired paracetamol", figure_from="abstract"),
    E(api="paracetamol", route="crude_extract_industrial", doi="10.20964/2021.07.73", material="expired",
      use="corrosion inhibitor, low carbon steel, 1 M H2SO4", metric="inhibition_efficiency_pct", value=94.2,
      quote="94.2 (PDP); 92.1 (EIS)", figure_from="review_table"),
    E(api="paracetamol", route="crude_extract_industrial", doi="10.1088/1757-899x/416/1/012043", material="expired",
      use="corrosion inhibitor, carbon steel, 0.5 M H2SO4", metric="inhibition_efficiency_pct", value=96.4,
      quote="93.7 (PDP); 96.4 (EIS)", figure_from="review_table"),
    E(api="metformin", route="crude_extract_industrial", doi="10.1021/acsomega.0c03364", material="expired",
      use="corrosion inhibitor, C1018 steel, CO2-saturated brine (oil & gas)", metric="inhibition_efficiency_pct",
      value=90, quote="inhibition efficiency of ∼90% at 200 ppm", figure_from="abstract"),
    E(api="metformin", route="crude_extract_industrial", doi="10.1016/j.molliq.2020.113716", material="expired",
      use="corrosion inhibitor, steel, 15% HCl well acidizing", metric="inhibition_efficiency_pct", value=74.72,
      quote="68.79 (WL); 74.72 (EIS); 73.46 (PDP)", figure_from="review_table"),
    E(api="levocetirizine", route="crude_extract_industrial", doi="10.1007/s44373-025-00018-w", material="expired",
      use="corrosion inhibitor, low carbon steel, 0.5 M H2SO4", metric="inhibition_efficiency_pct", value=95.16,
      quote="95.16 percentage inhibition efficiency", figure_from="abstract"),
    E(api="diclofenac", route="crude_extract_industrial", doi="10.1016/j.molliq.2021.117656", material="expired",
      use="corrosion inhibitor, Al 6061 alloy, 0.1 M HCl", metric="inhibition_efficiency_pct", value=99.98,
      quote="99.98 (PDP)", figure_from="review_table"),
    E(api="pantoprazole", route="crude_extract_industrial", doi="10.20964/2018.07.33", material="expired",
      use="corrosion inhibitor, high carbon steel, 1 M HCl", metric="inhibition_efficiency_pct", value=95.1,
      quote="93.3 (WL); 95.1 (PDP); 92.2 (EIS)", figure_from="review_table"),
    E(api="glimepiride", route="crude_extract_industrial", doi="10.20964/2020.10.37", material="expired",
      use="corrosion inhibitor, mild steel, 0.5 M H2SO4", metric="inhibition_efficiency_pct", value=90.4,
      quote="86.3 (WL); 88.0 (PDP); 90.4 (EIS)", figure_from="review_table"),
    E(api="ambroxol", route="crude_extract_industrial", doi="10.1007/s40735-018-0205-5", material="expired",
      use="corrosion inhibitor, mild steel, 1 M HCl", metric="inhibition_efficiency_pct", value=64.89,
      quote="64.89 (WL); 60.52 (PDP); 61.95 (EIS)", figure_from="review_table"),
    E(api="ambroxol", route="crude_extract_industrial", doi="10.1080/23312009.2015.1091558", material="expired",
      use="corrosion inhibitor, mild steel, 1 M H2SO4", metric="inhibition_efficiency_pct", value=81.10,
      quote="81.10 (WL); 68.61 (PDP); 68.93 (EIS)", figure_from="review_table"),
    E(api="amlodipine", route="crude_extract_industrial", doi="10.1007/s40735-016-0037-0", material="expired",
      use="corrosion inhibitor, low carbon steel, 1 M HCl", metric="inhibition_efficiency_pct", value=94.3,
      quote="84.0 (WL); 83.5 (PDP); 94.3 (EIS)", figure_from="review_table"),
    E(api="amlodipine", route="crude_extract_industrial", doi="10.1108/acmm-07-2024-3060", material="expired",
      use="corrosion inhibitor, cupronickel, neutral chloride", metric="inhibition_efficiency_pct", value=91.92,
      quote="maximum inhibition efficiency of 91.92", figure_from="abstract"),
    E(api="rosuvastatin", route="crude_extract_industrial", doi="10.1016/j.jmrt.2019.08.052", material="fresh",
      use="corrosion inhibitor, mild steel, HCl and H2SO4 (non-expired API)", metric="inhibition_efficiency_pct",
      value=92, quote="maximum inhibition efficiency of 92% has been achieved at 600 ppm", figure_from="abstract"),
    E(api="atorvastatin", route="crude_extract_industrial", doi="10.1007/s40090-017-0120-5", material="expired",
      use="corrosion inhibitor, mild steel, 1 M HCl; expired ≈ fresh", metric="inhibition_efficiency_pct",
      value=99.08, quote="99.08 (PDP); 96.38 (EIS); 96.47 (WL)", figure_from="review_table"),
    E(api="omeprazole", route="crude_extract_industrial", doi="10.17675/2305-6894-2022-11-2-7", material="expired",
      use="corrosion inhibitor, carbon steel, HCl and H2SO4", metric="inhibition_efficiency_pct", value=90,
      quote="protective effect of the inhibitor at a concentration of 40 mg/L reaches 90% in both media",
      figure_from="abstract"),
    E(api="omeprazole", route="crude_extract_industrial", doi="10.1016/j.ijoes.2026.101303", material="expired",
      use="corrosion inhibitor, copper, nitric acid", metric="inhibition_efficiency_pct", value=97.7,
      quote="inhibition efficiency of 97.7 % was achieved when 900 ppm of expired omeprazole", figure_from="abstract"),
    E(api="omeprazole", route="crude_extract_industrial", doi="10.1016/j.rechem.2026.103904", material="expired",
      use="corrosion inhibitor, AISI 1018 steel", metric="inhibition_efficiency_pct", value=70,
      quote="reaching inhibition efficiencies of 70% and 66% according to LPR and EIS", figure_from="abstract"),
    E(api="guaifenesin", route="crude_extract_industrial", doi="10.1016/s1452-3981(23)06691-9", material="expired",
      use="corrosion inhibitor, C-steel, 2 M HCl", metric="inhibition_efficiency_pct", value=80.3,
      quote="71.4 (WL); 61.2 (PDP); 80.3 (EIS)", figure_from="review_table"),
    E(api="hydrochlorothiazide", route="crude_extract_industrial", doi="10.1016/s1452-3981(23)06691-9", material="expired",
      use="corrosion inhibitor, C-steel, 2 M HCl", metric="inhibition_efficiency_pct", value=83.1,
      quote="81.8 (WL); 73.5 (PDP); 83.1 (EIS)", figure_from="review_table"),
    E(api="thiocolchicoside", route="crude_extract_industrial", doi="10.1038/s41598-025-07609-y", material="expired",
      use="corrosion inhibitor, carbon steel, HCl", metric="inhibition_efficiency_pct", value=93.3,
      quote="up to 93.3, 90.7, and 91.4%, as shown by EIS, PDP, and WL", figure_from="abstract"),
    E(api="metoprolol", route="crude_extract_industrial", doi="10.3390/coatings15070742", material="expired",
      use="corrosion inhibitor, carbon steel, saline", metric="inhibition_efficiency_pct", value=69.1,
      quote="achieving a maximum IE of 69.1%", figure_from="abstract"),
    E(api="metoprolol", route="crude_extract_industrial", doi="10.1080/01694243.2025.2462162", material="expired",
      use="corrosion inhibitor (Beloc: metoprolol tartrate), mild steel, 0.5 M HCl", metric="inhibition_efficiency_pct",
      value=89.8, quote="81.6%, 84.4%, 85.3%, and 89.8% for 200, 300, 400, and 500 ppm", figure_from="abstract"),
    E(api="fexofenadine", route="crude_extract_industrial", doi="10.1038/s41598-026-53696-w", material="expired",
      use="corrosion inhibitor, copper, MSF desalination", metric="inhibition_efficiency_pct", value=96.4,
      quote="inhibition efficiency reaching 96.4% at 120 ppm", figure_from="abstract"),
    E(api="gabapentin", route="crude_extract_industrial", doi="10.1016/j.ijoes.2025.101264", material="expired",
      use="corrosion inhibitor, 316 stainless steel, HCl", metric="inhibition_efficiency_pct", value=93.11,
      quote="protection efficiency (PE%) of up to 93.11%", figure_from="abstract"),
    E(api="etoricoxib", route="crude_extract_industrial", doi="10.1016/j.molliq.2019.01.169", material="expired",
      use="corrosion inhibitor, steel, 0.5 M H3PO4", metric="inhibition_efficiency_pct", value=80.63,
      quote="80.63 (PDP)", figure_from="review_table"),
    E(api="ibuprofen", route="crude_extract_industrial", doi="10.1038/s41598-019-51299-2", material="fresh",
      use="corrosion inhibitor, copper, synthetic acid rain (non-expired API)", metric="inhibition_efficiency_pct",
      value=97.3, quote="96.5 (WL); 97.2 (PDP); 97.3 (EIS)", figure_from="review_table"),
    E(api="ceftazidime", route="crude_extract_industrial", doi="10.3390/ijerph18189476", material="expired",
      use="levelling additive, Cu and Ni electroplating (gate excludes: antimicrobial)", metric="qualitative",
      value=None, quote="expired Ceftamil® is suitable as additive in copper and nickel electroplating",
      figure_from="abstract"),
    E(api="(multiple)", route="crude_extract_industrial", doi="10.3390/ma16165555", material="expired",
      use="review of expired drugs as corrosion inhibitors since 2009", metric="qualitative", value=None,
      quote="the possibility of using expired drugs as corrosion inhibitors has been investigated since 2009",
      figure_from="abstract"),

    # ---------------- stability after expiry (feeds the score; route = "stability") ----------------
    E(api="(multiple)", route="stability", doi="10.1002/jps.20636", material="expired",
      use="SLEP: 122 products, 3,005 lots, US DoD/FDA", metric="extension_pct", value=88,
      quote="88% of the lots were extended at least 1 year beyond their original expiration date for an average extension of 66 months",
      figure_from="abstract"),
    E(api="montelukast", route="stability", doi="10.1016/j.heliyon.2022.e10104", material="expired",
      use="HPLC assay of post-expiry lots", metric="retained_potency_pct", value=90,
      quote="exceeded 90% of the listed strength in most analyzed lots", figure_from="abstract"),
    E(api="metformin", route="stability", doi="10.1016/j.jpba.2025.117090", material="expired",
      use="12-month stability of recovered API", metric="qualitative", value=None,
      quote="a twelve-month stability study showed no degradation for either API", figure_from="abstract"),
    E(api="losartan", route="stability", doi="10.1016/j.jpba.2025.117090", material="expired",
      use="12-month stability of recovered API", metric="qualitative", value=None,
      quote="a twelve-month stability study showed no degradation for either API", figure_from="abstract"),
]

# Reviews and multi-product programmes are Grade B whatever the journal type.
REVIEW_OR_PROGRAMME = {"10.3390/ma16165555", "10.1002/jps.20636"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().casefold()


def load_meta(doi):
    p = CACHE / (re.sub(r"[^A-Za-z0-9._-]", "_", doi.lower()) + ".json")
    if not p.exists():
        raise SystemExit(f"[FAIL] {doi}: metadata not cached; run src/evidence.py {doi}")
    return json.loads(p.read_text())


def fulltext(doi):
    p = CACHE / "fulltext" / (re.sub(r"[^A-Za-z0-9._-]", "_", doi.lower()) + ".xml")
    if not p.exists():
        return ""
    return " ".join("".join(ET.parse(p).getroot().itertext()).split())


def review_rows():
    with REVIEW_ROWS.open() as f:
        return list(csv.DictReader(f))


def main():
    rows, failures = [], []
    rev = review_rows()
    for i, e in enumerate(ENTRIES, 1):
        meta = load_meta(e["doi"])
        if meta.get("crossref_status") != 200 or not meta.get("title"):
            failures.append(f"{e['doi']}: DOI not resolved on Crossref")
            continue
        q = norm(e["quote"])
        where = {"abstract": meta.get("abstract") or "", "fulltext": fulltext(e["doi"]),
                 "title": meta.get("title") or ""}
        if e["figure_from"] == "review_table":
            hits = [r for r in rev if r["ref_doi"] == e["doi"].lower() and q in norm(r["ie_text"])]
            found = bool(hits)
            loc = f"Vaszilcsin 2023 review, table {hits[0]['table']} ({hits[0]['corrosive_solution']})" if hits else ""
        else:
            found = q in norm(where[e["figure_from"]])
            loc = e["figure_from"]
        if not found:
            failures.append(f"{e['doi']} [{e['api']}]: quote not found in {e['figure_from']}: {e['quote']!r}")
            continue
        is_journal = meta.get("type") == "journal-article"
        grade = "B" if (e["doi"] in REVIEW_OR_PROGRAMME or not is_journal or e["api"] == "(multiple)") else "A"
        rows.append({
            "evidence_id": f"doi:{e['doi']}", "api": e["api"], "route": e["route"], "use": e["use"],
            "material": e["material"], "metric": e["metric"],
            "value": "" if e.get("value") is None else e["value"],
            "value_low": e.get("value_low", ""), "value_high": e.get("value_high", ""),
            "quote": e["quote"], "figure_location": loc, "grade": grade,
            "source_type": "review" if e["doi"] in REVIEW_OR_PROGRAMME else meta.get("type"),
            "doi": e["doi"], "url": f"https://doi.org/{e['doi']}", "title": meta["title"],
            "journal": meta.get("journal"), "year": meta.get("year"),
            "first_author": (meta.get("authors") or [""])[0],
            "supports_route": grade == "A" and e["material"] in {"expired", "unused"} and e["route"] in ROUTES,
            "figure_via_review": e["figure_from"] == "review_table",
        })
    if failures:
        print("\n".join("[FAIL] " + f for f in failures))
        sys.exit(1)
    out = KB / "kb" / "reuse_kb.csv"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print(f"{len(rows)} KB rows written, all quotes verified -> {out.relative_to(KB.parent)}")


if __name__ == "__main__":
    main()
