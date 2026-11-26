# Data inventory (P2)

Raw files are read-only. Derived files go to `processed/`.

| File | Rows | Source | Status |
|---|---|---|---|
| `raw/A_Z_medicines_dataset_of_India.csv` | 253,973 | Project upload "Medical Dataset.zip" | Core identification table |
| `raw/medicine_composition_dataset.csv` | 19 | Project upload | **Unsourced** — to be rebuilt under the evidence rules; not used as evidence |
| `raw/hf/Med_Ultimate_Master.csv` | 256,232 | [Ansh99/medicine-dataset](https://huggingface.co/datasets/Ansh99/medicine-dataset), file `Med_Ultimate_Master(1).csv`, sha256 `1cbd75a3…6b71` | Not in git (122 MB); run `scripts/fetch_hf.sh` |
| `indian_medicine_data.csv` | 253,973 | Project upload | Duplicate of the A–Z file — not stored |

## Hugging Face set — profiled on the full file (2026-11-26)
Columns: Medicine_Name, Active_Ingredients, Manufacturer, Price_INR, Pack_Size,
Primary_Use_Cases, Dosage_Instructions, Side_Effects, Substitutes_Available, Data_Source.

- **Data_Source: 221,413 "Indian Market" + 34,819 "Global (FDA)".** Only 13.6% are FDA-label
  rows, so this is not a 256k FDA set as earlier notes said. The US cross-walk can use only the 34,819 FDA rows.
- In the FDA rows, Price_INR is "Varies globally" and Pack_Size is "Data not provided." (both 13.6% of the file).
- 23,681 distinct Active_Ingredients strings (lower-cased), un-normalised.
- No stability, storage or expiry fields — as the audit found from a 20-row sample.
- The repo also holds `Med_Instruct_Dataset(2).jsonl` (277 MB, instruction-tuning format) and an
  `.arrow` copy of the master; neither is needed.
