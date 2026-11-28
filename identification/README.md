# Identification module: India medicine lookup

This module prepares the Indian medicine catalog for OCR identification and product matching.

Run from the repository root:

```powershell
python identification/scripts/prepare_india_lookup.py
```

The script reads the retained raw source at `knowledge_base/data/raw/A_Z_medicines_dataset_of_India.csv` and writes:

- `identification/data/processed/india_products_normalized.csv` — one lookup row per product ID, including normalized product and manufacturer keys, inferred dosage form, and JSON ingredient/strength arrays.
- `identification/data/processed/india_product_apis.csv` — one row per ingredient slot, including parsed strength fields and source slot.
- `identification/data/processed/india_dataset_audit.json` — row counts, duplicate note, coverage, and limitations.

The project audit names `indian_medicine_data.csv` as a duplicate, but that file is absent from this checkout and was not ingested. The raw source remains unchanged. Source composition has at most two slots, so completeness is marked unknown. API name normalization handles whitespace and case; it does not map chemical synonyms or PubChem/ATC IDs. Strength values remain in source units, without unit conversion. Dosage form is inferred from pack-size label and product name by keyword rules.
