#!/usr/bin/env python3
"""Hazard gate: exact WHO ATC rules (plus explicit name rules for substances without an ATC code).

A product fails the gate if ANY of its ingredients falls in an excluded class. An ingredient
with no ATC code and no name-rule hit is `unclassified`; by the precautionary principle the
product then fails with reason `unclassified_ingredient`, and coverage reports it separately
(it is an evidence gap, not a hazard finding).

Rules live in GATE_RULES (data, not code). Each rule cites the source that justifies it.
Matching is by ATC prefix against every WHO ATC code of the ingredient (a substance with
several codes, e.g. metronidazole P01AB01 + J01XD01, is excluded if any code matches).

Run: python knowledge_base/src/gate.py   -> data/processed/product_gate.csv + gate_summary.json
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[2]
PROCESSED = REPO / "knowledge_base" / "data" / "processed"
APIS = REPO / "identification" / "data" / "processed" / "india_product_apis.csv"

WHO_ATC = "https://atcddd.fhi.no/atc_ddd_index/"
NIOSH_2024 = "https://www.cdc.gov/niosh/docs/2025-103/"  # NIOSH List of Hazardous Drugs in Healthcare Settings, 2024
WHO_AMR = "https://www.who.int/publications/i/item/9789241509763"  # WHO Global Action Plan on AMR (2015)
NDPS = "https://dor.gov.in/narcotic-drugs-and-psychotropic-substances"  # India NDPS Act 1985 schedules

# Hazard classes, in reporting priority order (a product's primary reason is the first hit).
CLASSES = ["biologic", "cytotoxic", "controlled", "antimicrobial", "hormone"]

# (class, ATC prefix, description, source)
GATE_RULES: list[tuple[str, str, str, str]] = [
    # --- antimicrobials (AMR risk; systemic and local anti-infectives) ---
    ("antimicrobial", "J01", "antibacterials for systemic use", WHO_AMR),
    ("antimicrobial", "J02", "antimycotics for systemic use", WHO_AMR),
    ("antimicrobial", "J04", "antimycobacterials", WHO_AMR),
    ("antimicrobial", "J05", "antivirals for systemic use", WHO_AMR),
    ("antimicrobial", "P01", "antiprotozoals (incl. nitroimidazoles, antimalarials)", WHO_AMR),
    ("antimicrobial", "P02", "anthelmintics", WHO_AMR),
    ("antimicrobial", "P03", "ectoparasiticides", WHO_AMR),
    ("antimicrobial", "A01AB", "anti-infectives for local oral treatment", WHO_AMR),
    ("antimicrobial", "A07A", "intestinal anti-infectives", WHO_AMR),
    ("antimicrobial", "D01", "antifungals for dermatological use", WHO_AMR),
    ("antimicrobial", "D06", "antibiotics and chemotherapeutics for dermatological use", WHO_AMR),
    ("antimicrobial", "D10AF", "anti-infectives for acne", WHO_AMR),
    ("antimicrobial", "G01", "gynecological anti-infectives", WHO_AMR),
    ("antimicrobial", "R02AB", "antibiotics (throat preparations)", WHO_AMR),
    ("antimicrobial", "S01A", "ophthalmological anti-infectives", WHO_AMR),
    ("antimicrobial", "S02A", "otological anti-infectives", WHO_AMR),
    ("antimicrobial", "S03A", "ophthalmological and otological anti-infectives", WHO_AMR),
    # --- cytotoxics / hazardous immunosuppressants ---
    ("cytotoxic", "L01", "antineoplastic agents", NIOSH_2024),
    ("cytotoxic", "L04", "immunosuppressants", NIOSH_2024),
    # --- hormones (endocrine activity) ---
    ("hormone", "H", "systemic hormonal preparations (excl. sex hormones and insulins)", WHO_ATC),
    ("hormone", "G03", "sex hormones and modulators of the genital system", NIOSH_2024),
    ("hormone", "A14", "anabolic agents for systemic use", WHO_ATC),
    ("hormone", "L02", "endocrine therapy (antineoplastic)", NIOSH_2024),
    ("hormone", "G02AD", "prostaglandins (uterotonic)", NIOSH_2024),
    # --- biologics (proteins, vaccines, sera; do not survive extraction) ---
    ("biologic", "J06", "immune sera and immunoglobulins", WHO_ATC),
    ("biologic", "J07", "vaccines", WHO_ATC),
    ("biologic", "A10A", "insulins and analogues", WHO_ATC),
    ("biologic", "B01AB", "heparin group", WHO_ATC),
    ("biologic", "B01AD", "enzymes (thrombolytics)", WHO_ATC),
    ("biologic", "B02BD", "blood coagulation factors", WHO_ATC),
    ("biologic", "B03XA", "erythropoiesis stimulants", WHO_ATC),
    ("biologic", "B05AA", "blood substitutes and plasma protein fractions", WHO_ATC),
    ("biologic", "L03", "immunostimulants (interferons, colony stimulating factors)", WHO_ATC),
    ("biologic", "M09AB", "enzymes (musculo-skeletal)", WHO_ATC),
    ("biologic", "A09A", "digestives incl. enzymes", WHO_ATC),
    ("biologic", "A07FA", "antidiarrheal microorganisms (probiotics)", WHO_ATC),
    ("biologic", "V01", "allergens", WHO_ATC),
    # --- controlled substances (narcotics / psychotropics) — ATC class proxy ---
    # TODO(P2): replace/confirm with the explicit India NDPS Act schedule list (official URL).
    ("controlled", "N02A", "opioids", NDPS),
    ("controlled", "N01AH", "opioid anesthetics", NDPS),
    ("controlled", "N01AX03", "ketamine", NDPS),
    ("controlled", "N03AA", "barbiturates", NDPS),
    ("controlled", "N03AE", "benzodiazepine antiepileptics (clonazepam)", NDPS),
    ("controlled", "N05BA", "benzodiazepine anxiolytics", NDPS),
    ("controlled", "N05CD", "benzodiazepine hypnotics", NDPS),
    ("controlled", "N05CF", "benzodiazepine-related hypnotics (Z-drugs)", NDPS),
    ("controlled", "N05CA", "barbiturates, plain", NDPS),
    ("controlled", "N06BA", "centrally acting sympathomimetics", NDPS),
    ("controlled", "N07BC", "drugs used in opioid dependence", NDPS),
    ("controlled", "R05DA04", "codeine", NDPS),
    ("controlled", "R05DA", "opium alkaloids and derivatives (cough)", NDPS),
]
# R05DA also holds dextromethorphan (R05DA09) and noscapine (R05DA07), which are not NDPS-scheduled.
ATC_EXCEPTIONS = {"R05DA09", "R05DA07"}

# Name rules for substances that usually have no CID/ATC in PubChem (biologics, live organisms,
# enzymes) or whose name alone identifies the class. Applied only when ATC gives no hit.
NAME_RULES: list[tuple[str, str, str]] = [
    # beta-lactamase inhibitors have WHO codes only inside J01C combinations
    ("antimicrobial", r"clavulan|sulbactam|tazobactam|avibactam|relebactam", "beta-lactamase inhibitor (J01C combinations)"),
    ("biologic", r"vaccin|virus|virion|toxoid|antitoxin|antivenom|anti.?venin|immunoglobulin|"
                 r"\bserum\b|antigen|recombinant|\binsulin|interferon|filgrastim|erythropoietin|"
                 r"epoetin|albumin|factor (vii|viii|ix)|mab\b|cept\b|\bheparin|enoxaparin|"
                 r"hyaluronidase|streptokinase|urokinase|somatropin|teriparatide|"
                 r"gonadotrophin|gonadotropin|menotropin|follitropin|thyrotropin", "biologic product"),
    ("biologic", r"lactobacill|bacillus|bifidobacter|saccharomyces|streptococcus|clostridium|"
                 r"lactic acid bacill|spores|probiotic|\bcfu\b", "live microorganism (probiotic)"),
    ("biologic", r"ase\b|ases\b|trypsin|bromelain|papain|pepsin|pancreatin|rutoside.*trypsin",
                 "enzyme (protein)"),
    ("hormone", r"oxytocin|estrogen|oestrogen|progest|testosterone|hormone|corticotrophin|"
                r"chorionic", "hormone (name rule)"),
]

KNOWN_NON_ENZYME_ASE = {"base", "phase"}


@dataclass
class Verdict:
    hazard_class: str | None  # one of CLASSES, "unclassified", or None (clean)
    rule: str | None
    source: str | None


def classify_ingredient(name: str, atc_codes: list[str], combo_codes: list[str] = ()) -> Verdict:
    """atc_codes: the substance's own WHO codes. combo_codes: WHO combination entries it is part of,
    used only when the substance has no own code (e.g. imipenem -> J01DH51 imipenem and cilastatin)."""
    own = [c for c in atc_codes if c and c not in ATC_EXCEPTIONS]
    combo = [c for c in combo_codes if c] if not any(atc_codes) else []
    hits = []
    for codes, tag in ((own, "ATC"), (combo, "ATC (WHO combination entry)")):
        for cls, prefix, desc, src in GATE_RULES:
            if any(c.startswith(prefix) for c in codes):
                hits.append((CLASSES.index(cls), cls, f"{tag} {prefix}: {desc}", src))
    if hits:
        _, cls, rule, src = min(hits)
        return Verdict(cls, rule, src)
    for cls, pattern, desc in NAME_RULES:
        n = name.casefold()
        if re.search(pattern, n) and not any(n.endswith(w) for w in KNOWN_NON_ENZYME_ASE):
            return Verdict(cls, f"name rule: {desc}", WHO_ATC)
    if not any(atc_codes) and not combo:
        return Verdict("unclassified", "no WHO ATC code and no name rule", None)
    return Verdict(None, None, None)


def gate_product(ingredients: list[Verdict]) -> dict:
    """Combine ingredient verdicts into the shared-record `assessment.gate` block."""
    hazards = [v for v in ingredients if v.hazard_class in CLASSES]
    if hazards:
        primary = min(hazards, key=lambda v: CLASSES.index(v.hazard_class))
        return {"passed": False, "reason": primary.hazard_class, "rule": primary.rule,
                "classes": sorted({v.hazard_class for v in hazards}, key=CLASSES.index)}
    if any(v.hazard_class == "unclassified" for v in ingredients):
        return {"passed": False, "reason": "unclassified_ingredient",
                "rule": "precautionary: ingredient could not be mapped to WHO ATC", "classes": []}
    return {"passed": True, "reason": None, "rule": None, "classes": []}


def main():
    api_map = pd.read_csv(PROCESSED / "api_map.csv", dtype=str, keep_default_na=False)
    verdicts = {r.api_name_raw: classify_ingredient(r.api_name_clean, r.atc_codes.split(";"),
                                                    r.atc_who_combination.split(";"))
                for r in api_map.itertuples()}
    api_map["gate_class"] = api_map.api_name_raw.map(lambda n: verdicts[n].hazard_class or "pass")
    api_map["gate_rule"] = api_map.api_name_raw.map(lambda n: verdicts[n].rule or "")
    api_map["gate_source"] = api_map.api_name_raw.map(lambda n: verdicts[n].source or "")
    api_map[["api_name_raw", "api_name_clean", "pubchem_cid", "atc_codes", "n_products",
             "gate_class", "gate_rule", "gate_source"]].to_csv(PROCESSED / "api_gate.csv", index=False)

    apis = pd.read_csv(APIS, dtype=str, keep_default_na=False, usecols=["product_id", "api_name_normalized"])
    rows = []
    for pid, names in apis.groupby("product_id", sort=False)["api_name_normalized"]:
        g = gate_product([verdicts[n] for n in names])
        rows.append({"product_id": pid, "gate_passed": g["passed"], "gate_reason": g["reason"] or "",
                     "gate_rule": g["rule"] or "", "gate_classes": ";".join(g["classes"])})
    pg = pd.DataFrame(rows)
    pg.to_csv(PROCESSED / "product_gate.csv", index=False)

    n = len(pg)
    reason = pg.gate_reason.replace("", "passed").value_counts()
    any_class = {c: int(pg.gate_classes.str.contains(c).sum()) for c in CLASSES}
    summary = {
        "products": n,
        "passed": int(pg.gate_passed.sum()),
        "passed_pct": round(100 * pg.gate_passed.mean(), 2),
        "primary_reason_counts": {k: int(v) for k, v in reason.items()},
        "primary_reason_pct": {k: round(100 * v / n, 2) for k, v in reason.items()},
        "products_containing_class": any_class,
        "note": "Primary reason priority: " + " > ".join(CLASSES) +
                "; 'unclassified_ingredient' = no ATC and no name rule (precautionary fail).",
    }
    (PROCESSED / "gate_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
