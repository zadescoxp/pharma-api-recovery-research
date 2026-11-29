"""Identify a medicine pack from an image and emit a structured JSON record.

Run from the repository root:
    python -m identification.pipeline.identification_pipeline IMAGE_PATH
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import cv2
from paddleocr import PaddleOCR

from ..confidence import decide_match
from ..medicine_matcher import match_medicine
from ..ocr.field_extraction import extract_batch_number, extract_expiry_date


_OCR: PaddleOCR | None = None
_NON_NAME_LINE = re.compile(
    r"\b(?:batch|lot\s*(?:no|number)?|b\.?\s*no|mfg|manufactur(?:ed|er)?|"
    r"expiry|exp\.?|use\s*before|mrp|price|licence|license|composition|"
    r"each\s+.*contains|dosage|storage|store|keep\s+out|schedule|"
    r"prescription|caution|warning|dangerous|temperature|exceeding|moisture|colour|color|oxide|excipients?|near|plot|district|goregaon|supervision|children|retail|preparation|marketed\s+by|distributed\s+by)\b",
    re.IGNORECASE,
)
_DOSAGE_FORMS = re.compile(
    r"\b(?:tablets?|capsules?|syrup|suspension|injection|cream|ointment|"
    r"drops?|solution|gel|powder|spray|inhaler|lozenge)\b",
    re.IGNORECASE,
)


def _get_ocr() -> PaddleOCR:
    """Create PaddleOCR lazily so importing this package has no model startup."""
    global _OCR
    if _OCR is None:
        _OCR = PaddleOCR(
            lang="en",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
    return _OCR


def _result_value(result: Any, key: str, default: Any = None) -> Any:
    try:
        return result[key]
    except (KeyError, TypeError, IndexError):
        return getattr(result, key, default)


def _read_text(image_path: Path) -> tuple[str, list[tuple[str, float | None]]]:
    image = cv2.imread(str(image_path))
    if image is None:
        raise ValueError(f"Could not read image: {image_path}")

    # PaddleOCR accepts an in-memory ndarray. Avoid temporary image files,
    # which can fail in restricted Windows workspaces and are unnecessary.
    results = _get_ocr().predict(image)
    lines: list[tuple[str, float | None]] = []
    for result in results:
        texts = _result_value(result, "rec_texts", [])
        scores = _result_value(result, "rec_scores", [])
        texts = [] if texts is None else list(texts)
        scores = [] if scores is None else list(scores)
        for index, text in enumerate(texts):
            score = None
            if index < len(scores):
                try:
                    score = float(scores[index])
                except (TypeError, ValueError):
                    pass
            cleaned = re.sub(r"\s+", " ", str(text)).strip()
            if cleaned:
                lines.append((cleaned, score))

    return "\n".join(text for text, _ in lines), lines


def extract_medicine_name_candidates(
    lines: list[tuple[str, float | None]], limit: int = 12
) -> list[str]:
    """Return plausible OCR name lines, ordered by text quality and pack cues."""
    candidates: list[tuple[float, int, str]] = []
    for index, (line, confidence) in enumerate(lines):
        if _NON_NAME_LINE.search(line):
            continue
        letters = sum(char.isalpha() for char in line)
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9+&'-]*", line)
        if letters < 5 or not tokens or len(tokens) > 14:
            continue
        if re.search(r"\bIP\b", line, re.IGNORECASE) and not _DOSAGE_FORMS.search(line) and len(tokens) <= 3:
            continue

        score = min(letters, 55) / 10
        if 2 <= len(tokens) <= 8:
            score += 1.5
        if _DOSAGE_FORMS.search(line):
            score += 2.0
        if re.search(r"\b\d+\s*(?:mg|mcg|g|ml)\b", line, re.IGNORECASE):
            score -= 0.5
        if confidence is not None:
            score += confidence * 2
        candidates.append((score, index, line))

    candidates.sort(key=lambda candidate: (-candidate[0], candidate[1]))
    unique = []
    seen = set()
    for _, _, line in candidates:
        key = re.sub(r"[^a-z0-9]", "", line.casefold())
        if key not in seen:
            unique.append(line)
            seen.add(key)
        if len(unique) >= limit:
            break
    return unique


def extract_medicine_name(lines: list[tuple[str, float | None]]) -> str | None:
    """Return the highest-ranked plausible product-title OCR line."""
    candidates = extract_medicine_name_candidates(lines, limit=1)
    return candidates[0] if candidates else None


def _decode_json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value is None or value == "":
        return []
    try:
        decoded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    return decoded if isinstance(decoded, list) else []


def _format_match(match: dict[str, Any], rank: int) -> dict[str, Any]:
    api_names = _decode_json_list(match.get("api_names"))
    api_strengths = _decode_json_list(match.get("api_strengths"))
    composition = []
    for index, api_name in enumerate(api_names):
        strength = api_strengths[index] if index < len(api_strengths) else {}
        composition.append({
            "api_name": api_name,
            "strength": strength,
        })

    return {
        "rank": rank,
        "product_id": str(match.get("product_id", "")),
        "product_name": str(match.get("product_name", "")),
        "matched_name": str(match.get("matched_name", "")),
        "match_confidence": match.get("match_confidence"),
        "dosage_form": str(match.get("dosage_form", "unknown")),
        "composition_complete": match.get("composition_complete", "unknown"),
        "api_composition": composition,
    }


def identify_medicine(image_path: str | Path, top_n: int = 3) -> dict[str, Any]:
    """Run OCR, extract pack fields, fuzzy match the name, and return JSON data."""
    image_path = Path(image_path).expanduser().resolve()
    if not image_path.is_file():
        raise FileNotFoundError(f"Medicine image not found: {image_path}")
    if top_n < 1:
        raise ValueError("top_n must be at least 1")
    top_n = min(top_n, 3)

    ocr_text, lines = _read_text(image_path)
    name_candidates = extract_medicine_name_candidates(lines)
    medicine_name = None
    matches = []
    best_rank = None
    for candidate_index, candidate in enumerate(name_candidates):
        candidate_matches = match_medicine(candidate, top_n=top_n)
        if not candidate_matches:
            continue
        rank = (candidate_matches[0]["match_confidence"], -candidate_index)
        if best_rank is None or rank > best_rank:
            best_rank = rank
            medicine_name = candidate
            matches = candidate_matches

    match_decision = decide_match(matches, ocr_text)
    selected_index = match_decision["selected_index"]
    if selected_index is not None:
        match_decision["similarity_rank_index"] = selected_index
        match_decision["selected_index"] = 0
        if selected_index:
            matches = [matches[selected_index]] + [
                match for index, match in enumerate(matches) if index != selected_index
            ]

    warnings = []
    if not ocr_text:
        warnings.append("PaddleOCR did not recognize any text.")
    if not medicine_name:
        warnings.append("Could not identify a plausible medicine-name line in OCR text.")
    if medicine_name and not matches:
        warnings.append("No catalog matches were returned for the extracted medicine name.")

    return {
        "image": str(image_path),
        "medicine_name": medicine_name,
        "batch_number": extract_batch_number(ocr_text),
        "expiry_date": extract_expiry_date(ocr_text),
        "raw_ocr_text": ocr_text,
        "top_matches": [
            _format_match(match, rank)
            for rank, match in enumerate(matches, start=1)
        ],
        "match_decision": match_decision,
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Identify a medicine from a package image and emit JSON."
    )
    parser.add_argument("image", type=Path, help="Path to a medicine package image")
    parser.add_argument(
        "--output", type=Path,
        help="Optional path for saving the JSON record (also prints it to stdout)",
    )
    args = parser.parse_args()

    try:
        record = identify_medicine(args.image)
    except FileNotFoundError as error:
        parser.error(str(error))

    rendered = json.dumps(record, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
