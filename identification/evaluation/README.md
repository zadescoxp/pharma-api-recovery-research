# Matching evaluation labels

`ground_truth_matching.csv` contains package images that were manually checked and have a matching product ID in `data/processed/india_products_normalized.csv`.

`actual_api_composition` is a JSON array of `{ "name", "strength" }` objects transcribed from the package image. Product IDs and product names were checked against the normalized catalog. The JSON cell format keeps multi-ingredient compositions unambiguous when parsed as CSV.

The source images are listed in `data/labels/ground_truth.csv` and stored under `data/raw/medicine_images/public_dataset/`. The evaluation CSV uses filenames so it stays portable across machines.

## Catalog coverage notes

Seven labeled source images were excluded because the normalized catalog has no exact product entry for their package product: `tab_1005_jpg.rf.5e8a5931e5c6f12c45b266b71f0a0ca4.jpg` (Depanol-MF), `tab_1006_jpg.rf.34317346d5bd741f583e56fceb7ca4d4.jpg` and `tab_1007_jpg.rf.0b27c24f4cf5bd45d2ed26ac532ba593.jpg` (Cefelin-AZ LB), `tab_1008_jpg.rf.e73f3ffbc1be838bba15ff952f74d6db.jpg` (Dailyglim M3), `tab_100_jpg.rf.6b51234a7f0e3709930d4143e81657fe.jpg` (GESTOKEY DSR), and `tab_1011_jpg.rf.680ad8f404ed49e62c316a0b60f9bb55.jpg` and `tab_1012_jpg.rf.6bc693db6bc64cbae194c9a89d5b9a24.jpg` (Pantanzr DSR). These are not assigned a different catalog product just because its ingredients look similar.

The source label for the Rabiwok DSR image says pantoprazole, but the package image identifies rabeprazole 20 mg with domperidone 30 mg. The matching ground truth follows the package and catalog entry (product ID `184657`).

The source label for `tab_1018_jpg.rf.468b086c3dba55f4e211bdf9021acc4f.jpg` says Vildalip M, but the package image clearly shows Vildader Met 50 mg/500 mg. The matching ground truth uses the corresponding Vildader Met catalog record (product ID `233714`).

The package for Glucozone lists glucosamine sulfate potassium chloride complex, methylsulfonylmethane, and diacerein. Its normalized catalog row (ID `94260`) lists only glucosamine and diacerein, so that row's catalog composition is incomplete relative to the package. The ground truth records the full package composition; retain this distinction when interpreting composition matching results.

## Run the matching evaluation

From the repository root, with the project's virtual environment active, run:

```powershell
python identification/evaluation/generate_matching_predictions.py
python identification/evaluation/evaluate_matching.py
```

The first command runs PaddleOCR per image, selects a medicine-name line with the existing pipeline logic, and stores the RapidFuzz top-three candidates and their IDs, similarity scores, dosage forms, and API compositions in `matching_results.csv`. The second command writes `matching_accuracy_summary.json` and `.csv`, per-image `matching_evaluation.csv`, and `incorrect_matches.csv`.

Product accuracy uses exact catalog product IDs. Top-three accuracy counts a hit only when the actual product ID appears in the three RapidFuzz-ranked candidates. API metrics compare top-one ingredient names after normalizing common salt forms; they do not score ingredient strengths. RapidFuzz similarity scores are string similarities, not probabilities.

The current run over 13 images completed without OCR/runtime errors: top-one product accuracy is 3/13 (23.08%), top-three product accuracy is 3/13 (23.08%), and top-one API exact accuracy is 6/13 (46.15%). API micro precision/recall/F1 are 73.68%/51.85%/60.87%. The results show that OCR name-line selection and catalog name/strength ranking are the main failure areas; inspect `incorrect_matches.csv` alongside raw OCR text before tuning either component.
