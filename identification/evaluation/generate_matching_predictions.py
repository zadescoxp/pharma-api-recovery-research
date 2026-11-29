"""Run OCR and generate top-three RapidFuzz matches for labeled images."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
IDENTIFICATION_ROOT = REPOSITORY_ROOT / "identification"
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from identification.medicine_matcher import match_medicine  # noqa: E402
from identification.pipeline.identification_pipeline import identify_medicine  # noqa: E402


GROUND_TRUTH_PATH = IDENTIFICATION_ROOT / "evaluation" / "ground_truth_matching.csv"
IMAGE_ROOT = IDENTIFICATION_ROOT / "data" / "raw" / "medicine_images" / "public_dataset"
DEFAULT_OUTPUT_PATH = IDENTIFICATION_ROOT / "evaluation" / "matching_results.csv"
OUTPUT_FIELDS = [
    "image_filename",
    "actual_product_id",
    "extracted_medicine_name",
    "raw_ocr_text",
    "top_candidates_json",
    "top1_product_id",
    "top1_product_name",
    "top1_similarity_score",
    "top1_dosage_form",
    "top1_api_composition_json",
    "top2_product_id",
    "top2_product_name",
    "top2_similarity_score",
    "top2_dosage_form",
    "top2_api_composition_json",
    "top3_product_id",
    "top3_product_name",
    "top3_similarity_score",
    "top3_dosage_form",
    "top3_api_composition_json",
    "prediction_error",
]


def _candidate_record(candidate: dict[str, Any], rank: int) -> dict[str, Any]:
    api_names = candidate.get("api_names", [])
    api_strengths = candidate.get("api_strengths", [])
    if isinstance(api_names, str):
        try:
            api_names = json.loads(api_names)
        except json.JSONDecodeError:
            api_names = []
    if isinstance(api_strengths, str):
        try:
            api_strengths = json.loads(api_strengths)
        except json.JSONDecodeError:
            api_strengths = []

    composition = []
    for index, name in enumerate(api_names if isinstance(api_names, list) else []):
        strength = api_strengths[index] if isinstance(api_strengths, list) and index < len(api_strengths) else {}
        composition.append({"api_name": str(name), "strength": strength})

    return {
        "rank": rank,
        "product_id": str(candidate.get("product_id", "")),
        "product_name": str(candidate.get("product_name", "")),
        "similarity_score": candidate.get("match_confidence"),
        "dosage_form": str(candidate.get("dosage_form", "unknown")),
        "api_composition": composition,
        "composition_complete": str(candidate.get("composition_complete", "unknown")),
    }


def _record_for_image(image_filename: str, actual_product_id: str) -> dict[str, Any]:
    matches: list[dict[str, Any]] = []
    medicine_name = ""
    raw_ocr_text = ""
    error = ""
    try:
        image_path = next(IMAGE_ROOT.rglob(image_filename), None)
        if image_path is None:
            raise FileNotFoundError(f"Image not found under {IMAGE_ROOT}: {image_filename}")

        # identify_medicine runs PaddleOCR and chooses a plausible OCR name line.
        # Re-run the matcher on that exact chosen line so evaluation uses the
        # original RapidFuzz ranking, unaffected by the pipeline's review tie-break.
        identification = identify_medicine(image_path, top_n=3)
        medicine_name = identification.get("medicine_name") or ""
        raw_ocr_text = identification.get("raw_ocr_text") or ""
        if medicine_name:
            matches = match_medicine(medicine_name, top_n=3)
    except Exception as exc:  # Keep the batch moving and record per-image failures.
        error = f"{type(exc).__name__}: {exc}"

    candidates = [
        _candidate_record(candidate, rank)
        for rank, candidate in enumerate(matches[:3], start=1)
    ]
    row: dict[str, Any] = {
        "image_filename": image_filename,
        "actual_product_id": actual_product_id,
        "extracted_medicine_name": medicine_name,
        "raw_ocr_text": raw_ocr_text,
        "top_candidates_json": json.dumps(candidates, ensure_ascii=False),
        "prediction_error": error,
    }
    for rank in range(1, 4):
        candidate = candidates[rank - 1] if len(candidates) >= rank else {}
        row[f"top{rank}_product_id"] = candidate.get("product_id", "")
        row[f"top{rank}_product_name"] = candidate.get("product_name", "")
        row[f"top{rank}_similarity_score"] = candidate.get("similarity_score", "")
        row[f"top{rank}_dosage_form"] = candidate.get("dosage_form", "")
        row[f"top{rank}_api_composition_json"] = json.dumps(
            candidate.get("api_composition", []), ensure_ascii=False
        )
    return row


def generate_predictions(
    ground_truth_path: Path = GROUND_TRUTH_PATH,
    output_path: Path = DEFAULT_OUTPUT_PATH,
) -> list[dict[str, Any]]:
    with ground_truth_path.open("r", encoding="utf-8-sig", newline="") as source:
        ground_truth = list(csv.DictReader(source))
    if not ground_truth:
        raise ValueError(f"No labeled images found in {ground_truth_path}")

    rows = []
    for index, label in enumerate(ground_truth, start=1):
        filename = label["image_filename"]
        print(f"[{index}/{len(ground_truth)}] Processing {filename}", flush=True)
        row = _record_for_image(filename, label["actual_product_id"])
        rows.append(row)
        if row["prediction_error"]:
            print(f"  OCR/matching error: {row['prediction_error']}", flush=True)
        elif row["top1_product_id"]:
            print(
                f"  OCR: {row['extracted_medicine_name']} | "
                f"Top 1: {row['top1_product_id']} "
                f"({row['top1_similarity_score']})",
                flush=True,
            )
        else:
            print("  OCR completed without a medicine-name match", flush=True)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run PaddleOCR and generate top-three product matches."
    )
    parser.add_argument("--ground-truth", type=Path, default=GROUND_TRUTH_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()
    rows = generate_predictions(args.ground_truth, args.output)
    failures = sum(bool(row["prediction_error"]) for row in rows)
    print(f"Saved {len(rows)} rows ({failures} OCR/matching errors) to {args.output.resolve()}")


if __name__ == "__main__":
    main()
