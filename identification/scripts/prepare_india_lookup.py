#!/usr/bin/env python3
"""Clean the India medicine catalog into an OCR-ready product lookup.

Raw inputs are immutable. Outputs are written to knowledge_base/data/processed/.
The source has two composition slots; this script emits one long row per populated
slot and never implies that the source's ingredient list is complete.
"""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
RAW = REPO_ROOT / "knowledge_base" / "data" / "raw" / "A_Z_medicines_dataset_of_India.csv"
OUT = ROOT / "data" / "processed"

FORM_PATTERNS = [
    ("tablet", r"\btablets?\b|\btabcaps\b|\bcaplets?\b|\bcaptabs?\b"),
    ("lozenge", r"\blozenges?\b|\bpastilles?\b|\btroches?\b"),
    ("capsule", r"\bcapsules?\b|\bsoft gelatin capsules?\b|\btranscaps\b|\brespicaps\b|\brotacaps\b|\binstacaps?\b|\bredicaps?\b|\bnexcaps?\b"),
    ("injection", r"\binjections?\b|\bampoule\b|\bvial\b|\bpre[- ]?filled syringe\b"),
    ("dry syrup", r"\bdry syrup\b"),
    ("syrup", r"\bsyrup\b|\blinctus\b|\bexpectorant\b"),
    ("oral suspension", r"\boral suspension\b|\bsuspensions?\b|\bparticles?\b|\boxipule\b"),
    ("drops", r"\beye drops?\b|\bear drops?\b|\bnasal drops?\b|\bdrops?\b"),
    ("cream", r"\bcream\b"), ("ointment", r"\bointment\b"),
    ("gel", r"\bgel\b|\bjelly\b"), ("lotion", r"\blotion\b"),
    ("solution", r"\bsolution\b|\bmouthwash\b|\bgargle\b"),
    ("infusion", r"\binfusion\b"), ("powder", r"\bpowder\b|\bgranules?\b|\bsachet\b|\bpellets?\b|\bhusk\b|\bpouch\b"),
    ("spray", r"\bspray\b|\binhaler\b|\btranshaler\b|\bmultihaler\b|\baerosol\b|\baquanase\b|\bautohaler\b"),
    ("patch", r"\bpatch(?:es)?\b"), ("suppository", r"\bsuppositor(?:y|ies)\b|\bpessaries\b"),
    ("soap", r"\bsoap\b|\bsyndet bar\b"), ("shampoo", r"\bshampoo\b"), ("enema", r"\benema\b"),
    ("inhalation", r"\binhalation\b|\brespules\b|\btranspules\b"),
    ("elixir", r"\belixir\b"), ("serum", r"\bserum\b"), ("foam", r"\bfoam\b"),
    ("oral solution", r"\boral solution\b|\bnano shots?\b"),
    ("cartridge", r"\bcartridge\b"), ("pen", r"\bautopen\b|\bpen\b"),
    ("gummy", r"\bgummies\b|\bgummy\b"), ("strip", r"\bdisintegrating strips?\b|\bfilm strips?\b"),
    ("nebuliser", r"\bnebulisers?\b|\bnebulizers?\b"),
    ("suspension", r"\bsuspension\b"), ("emulsion", r"\bemulsion\b"),
    ("paint", r"\bpaint\b|\blacquer\b"), ("paste", r"\bpaste\b|\btoothpaste\b"),
    ("rinse", r"\bwash\b|\bscrub\b"), ("kit", r"\bkit\b|\bcombo pack\b|\bcombikit\b|\bcombipack\b"),
    ("liquid", r"\bliquid\b|\bliniment\b|\boil\b|\bconditioner\b|\btonic\b"),
    ("gum", r"\bchewing gums?\b|\bgums?\b"), ("gargle", r"\bgargle\b"),
    ("inhalation device", r"\bdiskettes?\b|\bnovocart\b|\brheocaps?\b|\boxycaps?\b|\bopticops\b"),
    ("device", r"\bdevice\b|\bintrauterine system\b|\bunit\b|\bapplicap\b|\balicaps?\b"),
    ("film", r"\brapid film\b|\bfilm\b|\bsoflets?\b|\brapitabs?\b"),
    ("dressing", r"\bbandage\b|\btulle\b"), ("bar", r"\bbar\b"),
]

DENOM_RE = re.compile(r"^\s*/\s*(?P<num>\d+(?:\.\d+)?)?\s*(?P<unit>ml|l|g|kg|actuation|dose)\b", re.I)


def clean_text(value: str | None) -> str:
    value = unicodedata.normalize("NFKC", value or "")
    return re.sub(r"\s+", " ", value).strip()


def norm_name(value: str) -> str:
    return clean_text(value).casefold()


def parse_ingredient(raw: str, product_id: str, index: int) -> dict[str, str]:
    text = clean_text(raw)
    m = re.search(r"\(([^()]*)\)\s*$", text)
    if not m:
        name, strength = text, ""
    else:
        name, strength = text[:m.start()].strip(), clean_text(m.group(1))
    result = {
        "product_id": product_id, "ingredient_index": str(index),
        "ingredient_raw": text, "api_name": name, "api_name_normalized": norm_name(name),
        "strength_raw": strength, "strength_value": "", "strength_unit": "",
        "strength_denominator_value": "", "strength_denominator_unit": "",
        "strength_basis": "", "strength_parse_status": "unparsed",
    }
    if not strength or strength.casefold() in {"na", "n/a", "not available"}:
        result["strength_parse_status"] = "not_reported"
        return result
    value = strength.strip().replace("?", "u").replace("?", "u")
    # Percent strengths (e.g. 0.1% w/w) are retained as percent and basis.
    pct = re.fullmatch(r"(\d+(?:\.\d+)?|\.\d+)\s*%\s*(.*)", value, re.I)
    if pct:
        result.update(strength_value=pct.group(1), strength_unit="%",
                      strength_basis=clean_text(pct.group(2)).casefold() or "unspecified",
                      strength_parse_status="parsed")
        return result
    # Concentrations such as 30mg/5ml or 250MG / ML.
    base = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(mcg|ug|mg|g|kg|iu|units?|ccid\s*50|ffu|pfu)\s*(.*?)\s*$", value, re.I)
    if base:
        number, unit, tail = base.groups()
        unit = re.sub(r"\s+", "", unit).casefold().replace("μ", "u")
        result.update(strength_value=number, strength_unit=unit, strength_basis="amount",
                      strength_parse_status="parsed")
        den = DENOM_RE.match(tail)
        if den:
            result["strength_denominator_value"] = den.group("num") or "1"
            result["strength_denominator_unit"] = den.group("unit").casefold()
            result["strength_basis"] = "concentration"
        elif tail.strip():
            # Keep nonstandard qualifier rather than silently misreading it.
            result["strength_basis"] = clean_text(tail).casefold()
            result["strength_parse_status"] = "parsed_with_qualifier"
        return result
    # Retain additional source units without forcing conversions (e.g. 5LF,
    # 100000AU, 5Billion Spores, 5ml, 1.4gm/5ml).
    extra = re.match(r"^\s*(\d+(?:\.\d+)?|\.\d+)\s*([a-zA-Z]+(?:\s+[a-zA-Z]+)?)\s*(.*?)\s*$", value, re.I)
    if extra:
        number, unit, tail = extra.groups()
        unit = re.sub(r"\s+", " ", unit).casefold()
        unit = unit.replace(".", "")
        unit = re.sub(r"(?i)^([0-9]*)(i)u$", r"\1iu", unit)
        if unit in {"gm", "mg", "g", "kg", "mcg", "ug", "ml", "iu", "i", "u", "lf", "au", "ffu", "pfu", "cu", "kiu", "miu", "units", "unit", "million spores", "billion spores", "million cells", "billion cells", "billion cfu", "d antigen units", "d antigen unit", "million iu", "millioncells", "millionspores", "billioncells", "billioncfu", "cfu", "cells", "lac units", "lacunits", "ppm", "k iu"}:
            if unit == "i" and tail.casefold().startswith(".u"):
                unit, tail = "iu", tail[2:]
            if unit == "u": unit = "units"
            if unit == "gm": unit = "g"
            if unit == "miu": unit = "million iu"
            if unit in {"millioncells", "billioncells", "millionspores", "billioncfu"}:
                unit = unit.replace("million", "million ").replace("billion", "billion ")
                unit = unit.replace("cells", "cells").replace("spores", "spores").replace("cfu", "cfu")
            result.update(strength_value=number, strength_unit=unit, strength_basis="amount",
                          strength_parse_status="parsed")
            den = DENOM_RE.match(tail)
            if den:
                result["strength_denominator_value"] = den.group("num") or "1"
                result["strength_denominator_unit"] = den.group("unit").casefold()
                result["strength_basis"] = "concentration"
            elif tail.strip():
                result["strength_basis"] = clean_text(tail).casefold()
                result["strength_parse_status"] = "parsed_with_qualifier"
            return result
    result["strength_parse_status"] = "unparsed"
    return result


def dosage_form(pack: str, name: str) -> str:
    text = f"{clean_text(pack).casefold()} {clean_text(name).casefold()}"
    for label, pattern in FORM_PATTERNS:
        if re.search(pattern, text, re.I):
            return label
    return "unknown"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    products_path = OUT / "india_products_normalized.csv"
    apis_path = OUT / "india_product_apis.csv"
    seen_ids: set[str] = set()
    seen_records: set[tuple[str, ...]] = set()
    counts = Counter()
    forms = Counter()
    parse_status = Counter()
    ingredients_per_product = Counter()

    with RAW.open("r", encoding="utf-8-sig", newline="") as src, \
         products_path.open("w", encoding="utf-8", newline="") as pf, \
         apis_path.open("w", encoding="utf-8", newline="") as af:
        reader = csv.DictReader(src)
        price_field = next(field for field in (reader.fieldnames or []) if field.startswith("price("))
        product_fields = ["product_id", "product_name", "product_name_normalized", "price_inr",
                          "is_discontinued", "manufacturer", "manufacturer_normalized", "product_type",
                          "pack_size_label", "dosage_form", "api_count", "api_names_json",
                          "api_strengths_json", "composition_source_slots", "composition_complete"]
        api_fields = ["product_id", "ingredient_index", "ingredient_raw", "api_name",
                      "api_name_normalized", "strength_raw", "strength_value", "strength_unit",
                      "strength_denominator_value", "strength_denominator_unit", "strength_basis",
                      "strength_parse_status", "source_composition_slot"]
        pw, aw = csv.DictWriter(pf, fieldnames=product_fields), csv.DictWriter(af, fieldnames=api_fields)
        pw.writeheader(); aw.writeheader()
        for row in reader:
            counts["input_rows"] += 1
            pid = clean_text(row.get("id"))
            if pid in seen_ids:
                counts["duplicate_ids_removed"] += 1
                continue
            seen_ids.add(pid)
            record = tuple(clean_text(row.get(k)) for k in reader.fieldnames or [])
            if record in seen_records:
                counts["duplicate_records_removed"] += 1
                continue
            seen_records.add(record)
            ingredient_rows = []
            for slot_index, key in enumerate(("short_composition1", "short_composition2"), 1):
                raw = clean_text(row.get(key))
                if not raw:
                    continue
                parsed = parse_ingredient(raw, pid, len(ingredient_rows) + 1)
                parsed["source_composition_slot"] = str(slot_index)
                ingredient_rows.append(parsed)
                aw.writerow(parsed)
                parse_status[parsed["strength_parse_status"]] += 1
            form = dosage_form(row.get("pack_size_label", ""), row.get("name", ""))
            forms[form] += 1
            ingredients_per_product[len(ingredient_rows)] += 1
            counts["products_written"] += 1
            if form == "unknown": counts["unknown_dosage_form"] += 1
            if len(ingredient_rows) == 2: counts["products_with_two_source_slots"] += 1
            pw.writerow({
                "product_id": pid,
                "product_name": clean_text(row.get("name")),
                "product_name_normalized": norm_name(row.get("name", "")),
                "price_inr": clean_text(row.get(price_field)),
                "is_discontinued": clean_text(row.get("Is_discontinued")).casefold() in {"true", "1", "yes"},
                "manufacturer": clean_text(row.get("manufacturer_name")),
                "manufacturer_normalized": norm_name(row.get("manufacturer_name", "")),
                "product_type": clean_text(row.get("type")).casefold(),
                "pack_size_label": clean_text(row.get("pack_size_label")),
                "dosage_form": form,
                "api_count": len(ingredient_rows),
                "api_names_json": json.dumps([x["api_name"] for x in ingredient_rows], ensure_ascii=False),
                "api_strengths_json": json.dumps([{
                    "raw": x["strength_raw"], "value": x["strength_value"], "unit": x["strength_unit"],
                    "denominator_value": x["strength_denominator_value"],
                    "denominator_unit": x["strength_denominator_unit"], "basis": x["strength_basis"],
                    "parse_status": x["strength_parse_status"]} for x in ingredient_rows], ensure_ascii=False),
                "composition_source_slots": ";".join(x["source_composition_slot"] for x in ingredient_rows),
                "composition_complete": "unknown",
            })
    counts["distinct_product_ids"] = len(seen_ids)
    counts["duplicate_ids_removed"] = counts.get("duplicate_ids_removed", 0)
    counts["duplicate_records_removed"] = counts.get("duplicate_records_removed", 0)
    audit = {
        "source": "knowledge_base/data/raw/A_Z_medicines_dataset_of_India.csv",
        "duplicate_note": "The audit identifies indian_medicine_data.csv as a duplicate (line endings differ); it is absent from the workspace. The only India catalog ingested was A_Z_medicines_dataset_of_India.csv. The raw source was retained unchanged.",
        "rows": dict(counts),
        "dosage_form_counts": dict(forms),
        "ingredient_count_per_product": dict(ingredients_per_product),
        "strength_parse_status_counts": dict(parse_status),
        "limitations": [
            "The source has at most two composition slots; composition_complete is unknown, not assumed true.",
            "API names are whitespace-normalized and case-folded, not chemically synonym-normalized or CID-mapped.",
            "Strength values retain source units; percentages, IU and concentration denominators are not converted.",
            "Dosage form is inferred by transparent keyword rules from pack-size label and product name.",
        ],
    }
    (OUT / "india_dataset_audit.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(audit, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
