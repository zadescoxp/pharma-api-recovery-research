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

## Identify a medicine from an image

From the repository root, run:

```powershell
python -m identification.pipeline.identification_pipeline identification\data\raw\medicine_images\public_dataset\train\tab_1000_jpg.rf.1850a1c82eaa61a0337913fb524a89b6.jpg --output identification\pipeline\output\identification.json
```

Replace the image argument with the actual path to the medicine image you want to identify. The text `path\to\medicine_image.jpg` is a placeholder, not an existing file.

The pipeline runs PaddleOCR, extracts the medicine name, batch number, and expiry date, then uses RapidFuzz to return up to three catalog matches. Each match includes dosage form and the catalog's API names and strengths. `composition_complete` is included because the source catalog does not guarantee complete ingredient lists. The command prints the JSON record and optionally writes the same record to the path passed to `--output`.

The same workflow is available as a Python function:

```python
from identification.pipeline import identify_medicine

record = identify_medicine("path/to/medicine_image.jpg")
```

## Match confidence and ambiguity

`match_confidence` is a RapidFuzz name-similarity score normalized to `0.0`–`1.0`; it is not a probability. The initial bands in `identification/confidence.py` are high (at least `0.85`), medium (`0.65`–`0.849`), low (`0.50`–`0.649`), and unmatched (below `0.50`). High matches are accepted only when strength, dosage form, API composition, and catalog-completeness checks support the result. Medium matches and ambiguous or incomplete records go to manual review; low and unmatched results are rejected. These thresholds are starting values and should be tuned against labeled validation data.

Run the confidence decision tests with:

```powershell
python -m unittest discover -s identification/tests -v
```
