"""Evaluate top-one/top-three product matches and top-one API predictions."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
IDENTIFICATION_ROOT = REPOSITORY_ROOT / "identification"
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

GROUND_TRUTH_PATH = IDENTIFICATION_ROOT / "evaluation" / "ground_truth_matching.csv"
PREDICTIONS_PATH = IDENTIFICATION_ROOT / "evaluation" / "matching_results.csv"
SUMMARY_JSON_PATH = IDENTIFICATION_ROOT / "evaluation" / "matching_accuracy_summary.json"
SUMMARY_CSV_PATH = IDENTIFICATION_ROOT / "evaluation" / "matching_accuracy_summary.csv"
DETAILS_PATH = IDENTIFICATION_ROOT / "evaluation" / "matching_evaluation.csv"
ERRORS_PATH = IDENTIFICATION_ROOT / "evaluation" / "incorrect_matches.csv"


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def _json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    try:
        decoded = json.loads(value) if value else []
    except (TypeError, json.JSONDecodeError):
        return []
    return decoded if isinstance(decoded, list) else []


def _canonical_api(name: Any) -> str:
    """Normalize salts/strength wording to the active ingredient name."""
    value = str(name or "").casefold()
    value = re.sub(r"\bmethyl\s*sulfonyl\s*methane\b", "methylsulfonylmethane", value)
    value = re.sub(r"\bamoxicillin\b", "amoxycillin", value)
    if "methylsulfonylmethane" in value or re.search(r"\bmsm\b", value):
        return "methylsulfonylmethane"
    if "glucosamine" in value:
        return "glucosamine"
    if "clavulan" in value:
        return "clavulanic"
    if "cefuroxime" in value:
        return "cefuroxime"
    if "amoxycillin" in value:
        return "amoxycillin"

    value = re.sub(r"\([^)]*\)", " ", value)
    value = re.sub(
        r"\b(?:hydrochloride|hydrobromide|sulfate|sulphate|sodium|potassium|"
        r"chloride|axetil|acid|complex|equivalent|to|as|usp|ip)\b",
        " ",
        value,
    )
    return re.sub(r"[^a-z0-9]+", "", value)


def _actual_api_names(row: dict[str, str]) -> set[str]:
    components = _json_list(row.get("actual_api_composition"))
    return {
        canonical
        for component in components
        if isinstance(component, dict)
        and (canonical := _canonical_api(component.get("name")))
    }


def _predicted_api_names(candidates: list[Any]) -> set[str]:
    if not candidates or not isinstance(candidates[0], dict):
        return set()
    composition = candidates[0].get("api_composition", [])
    return {
        canonical
        for component in composition
        if isinstance(component, dict)
        and (canonical := _canonical_api(component.get("api_name")))
    }


def _score(candidate: Any) -> str:
    if not isinstance(candidate, dict):
        return ""
    value = candidate.get("similarity_score")
    return "" if value is None else str(value)


def evaluate_matching(
    ground_truth_path: Path = GROUND_TRUTH_PATH,
    predictions_path: Path = PREDICTIONS_PATH,
) -> dict[str, Any]:
    labels = _read_csv(ground_truth_path)
    predictions = _read_csv(predictions_path)
    if not labels:
        raise ValueError(f"No labeled examples found in {ground_truth_path}")

    prediction_by_image = {row["image_filename"]: row for row in predictions}
    if len(prediction_by_image) != len(predictions):
        raise ValueError(f"Duplicate image rows found in {predictions_path}")

    details: list[dict[str, Any]] = []
    incorrect: list[dict[str, Any]] = []
    correct_top1 = 0
    correct_top3 = 0
    api_exact = 0
    api_tp = api_fp = api_fn = 0
    errors = 0

    for label in labels:
        filename = label["image_filename"]
        prediction = prediction_by_image.get(filename, {})
        candidates = _json_list(prediction.get("top_candidates_json"))
        actual_id = str(label["actual_product_id"])
        candidate_ids = [
            str(candidate.get("product_id", ""))
            for candidate in candidates
            if isinstance(candidate, dict)
        ]
        top1_id = candidate_ids[0] if candidate_ids else ""
        top1_correct = top1_id == actual_id
        top3_correct = actual_id in candidate_ids[:3]
        expected_apis = _actual_api_names(label)
        predicted_apis = _predicted_api_names(candidates)
        api_is_exact = bool(expected_apis) and expected_apis == predicted_apis
        tp = len(expected_apis & predicted_apis)
        fp = len(predicted_apis - expected_apis)
        fn = len(expected_apis - predicted_apis)
        error = prediction.get("prediction_error", "")
        if error or not prediction:
            errors += 1

        correct_top1 += int(top1_correct)
        correct_top3 += int(top3_correct)
        api_exact += int(api_is_exact)
        api_tp += tp
        api_fp += fp
        api_fn += fn

        top1 = candidates[0] if candidates and isinstance(candidates[0], dict) else {}
        detail = {
            "image_filename": filename,
            "actual_product_id": actual_id,
            "actual_product_name": label["actual_product_name"],
            "extracted_medicine_name": prediction.get("extracted_medicine_name", ""),
            "top1_product_id": top1_id,
            "top1_product_name": top1.get("product_name", ""),
            "top1_similarity_score": _score(top1),
            "top3_product_ids": json.dumps(candidate_ids[:3]),
            "top1_product_correct": top1_correct,
            "top3_contains_actual_product": top3_correct,
            "actual_api_names": json.dumps(sorted(expected_apis)),
            "top1_predicted_api_names": json.dumps(sorted(predicted_apis)),
            "top1_api_exact_match": api_is_exact,
            "api_true_positives": tp,
            "api_false_positives": fp,
            "api_false_negatives": fn,
            "prediction_error": error,
        }
        details.append(detail)

        if not top1_correct or not api_is_exact:
            if error or not prediction:
                cause = "ocr_or_matching_error"
            elif not candidate_ids:
                cause = "no_candidates"
            elif not top1_correct and top3_correct:
                cause = "actual_product_in_top3_but_not_ranked_first"
            elif not top3_correct:
                cause = "actual_product_not_in_top3"
            else:
                cause = "product_correct_but_api_composition_differs"
            incorrect.append({**detail, "error_category": cause})

    total = len(labels)
    api_precision = api_tp / (api_tp + api_fp) if api_tp + api_fp else 0.0
    api_recall = api_tp / (api_tp + api_fn) if api_tp + api_fn else 0.0
    api_f1 = (
        2 * api_precision * api_recall / (api_precision + api_recall)
        if api_precision + api_recall else 0.0
    )
    summary = {
        "total_images": total,
        "prediction_errors": errors,
        "top1_product_correct": correct_top1,
        "top1_product_accuracy": round(correct_top1 / total, 4),
        "top3_product_contains_actual": correct_top3,
        "top3_product_accuracy": round(correct_top3 / total, 4),
        "top1_api_exact_matches": api_exact,
        "top1_api_exact_accuracy": round(api_exact / total, 4),
        "api_true_positives": api_tp,
        "api_false_positives": api_fp,
        "api_false_negatives": api_fn,
        "api_micro_precision": round(api_precision, 4),
        "api_micro_recall": round(api_recall, 4),
        "api_micro_f1": round(api_f1, 4),
        "api_normalization": "Salt forms and wording are normalized to active ingredient names; strengths are not included in API identity scores.",
    }

    DETAILS_PATH.parent.mkdir(parents=True, exist_ok=True)
    for path, rows in ((DETAILS_PATH, details), (ERRORS_PATH, incorrect)):
        fieldnames = list(rows[0]) if rows else list(details[0])
        with path.open("w", encoding="utf-8-sig", newline="") as destination:
            writer = csv.DictWriter(destination, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    SUMMARY_JSON_PATH.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    with SUMMARY_CSV_PATH.open("w", encoding="utf-8-sig", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=list(summary))
        writer.writeheader()
        writer.writerow(summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Calculate matching and API accuracy for the labeled image set."
    )
    parser.add_argument("--ground-truth", type=Path, default=GROUND_TRUTH_PATH)
    parser.add_argument("--predictions", type=Path, default=PREDICTIONS_PATH)
    args = parser.parse_args()
    summary = evaluate_matching(args.ground_truth, args.predictions)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"Detailed results: {DETAILS_PATH.resolve()}")
    print(f"Incorrect matches: {ERRORS_PATH.resolve()}")


if __name__ == "__main__":
    main()
