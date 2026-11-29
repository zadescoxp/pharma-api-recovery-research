"""Initial confidence and ambiguity decisions for medicine matches.

RapidFuzz scores are normalized string-similarity scores, not probabilities.
The thresholds below are conservative starting points and should be recalibrated
against a labeled validation set before production use.
"""

from __future__ import annotations

import json
import re
from typing import Any

from rapidfuzz.fuzz import partial_ratio


# Scores are the normalized 0.0-1.0 values returned by medicine_matcher.
HIGH_THRESHOLD = 0.85
MEDIUM_THRESHOLD = 0.65
LOW_THRESHOLD = 0.50
AMBIGUITY_MARGIN = 0.05
API_TEXT_MATCH_THRESHOLD = 85.0

_STRENGTH_RE = re.compile(
    r"(?<![A-Za-z])(\d+(?:\.\d+)?)\s*(mcg|ug|mg|g|kg|ml|l|iu|units?)\b",
    re.IGNORECASE,
)
_DOSAGE_FORMS = (
    ("tablet", re.compile(r"\btablets?\b|\btabs?\b", re.I)),
    ("capsule", re.compile(r"\bcapsules?\b|\bcaps?\b", re.I)),
    ("syrup", re.compile(r"\bsyrup\b", re.I)),
    ("oral suspension", re.compile(r"\boral\s+suspension\b", re.I)),
    ("suspension", re.compile(r"\bsuspensions?\b", re.I)),
    ("injection", re.compile(r"\binjections?\b|\bampoule\b|\bvial\b", re.I)),
    ("cream", re.compile(r"\bcream\b", re.I)),
    ("ointment", re.compile(r"\bointment\b", re.I)),
    ("drops", re.compile(r"\bdrops?\b", re.I)),
    ("solution", re.compile(r"\bsolution\b", re.I)),
    ("gel", re.compile(r"\bgel\b", re.I)),
    ("powder", re.compile(r"\bpowder\b|\bsachet\b", re.I)),
    ("spray", re.compile(r"\bspray\b|\binhaler\b", re.I)),
    ("lozenge", re.compile(r"\blozenges?\b", re.I)),
)


def _normalized_score(score: Any) -> float | None:
    if score is None:
        return None
    try:
        value = float(score)
    except (TypeError, ValueError):
        return None
    # Accept either the matcher's normalized score or a raw RapidFuzz score.
    if value > 1.0:
        value /= 100.0
    return max(0.0, min(value, 1.0))


def classify_confidence(score: float | int | None) -> str:
    """Map a normalized similarity score to high, medium, low, or unmatched."""
    value = _normalized_score(score)
    if value is None or value < LOW_THRESHOLD:
        return "unmatched"
    if value >= HIGH_THRESHOLD:
        return "high"
    if value >= MEDIUM_THRESHOLD:
        return "medium"
    return "low"


def _decode_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value is None or value == "":
        return []
    try:
        decoded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    return decoded if isinstance(decoded, list) else []


def _normalize_api_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def _api_match(raw_ocr_text: str, composition: list[Any]) -> bool | None:
    api_names = [
        str(item.get("api_name", "")).strip()
        for item in composition
        if isinstance(item, dict) and str(item.get("api_name", "")).strip()
    ]
    if not raw_ocr_text or not api_names:
        return None

    ocr_normalized = _normalize_api_text(raw_ocr_text)
    return all(
        partial_ratio(_normalize_api_text(name), ocr_normalized)
        >= API_TEXT_MATCH_THRESHOLD
        for name in api_names
    )


def _observed_strengths(raw_ocr_text: str) -> set[tuple[str, str]]:
    return {
        (number.rstrip("0").rstrip(".") if "." in number else number,
         unit.casefold())
        for number, unit in _STRENGTH_RE.findall(raw_ocr_text or "")
    }


def _candidate_strengths(composition: list[Any]) -> set[tuple[str, str]]:
    strengths = set()
    for item in composition:
        if not isinstance(item, dict):
            continue
        strength = item.get("strength") or {}
        if not isinstance(strength, dict):
            continue
        value = str(strength.get("value", "")).strip()
        unit = str(strength.get("unit", "")).strip().casefold()
        if value and unit:
            strengths.add((value.rstrip("0").rstrip(".") if "." in value else value, unit))
        denominator = str(strength.get("denominator_value", "")).strip()
        denominator_unit = str(strength.get("denominator_unit", "")).strip().casefold()
        if denominator and denominator_unit:
            strengths.add((
                denominator.rstrip("0").rstrip(".") if "." in denominator else denominator,
                denominator_unit,
            ))
    return strengths


def _form_in_text(raw_ocr_text: str) -> str | None:
    for form, pattern in _DOSAGE_FORMS:
        if pattern.search(raw_ocr_text or ""):
            return form
    return None


def _composition_complete(match: dict[str, Any]) -> bool:
    value = str(match.get("composition_complete", "unknown")).strip().casefold()
    return value in {"true", "1", "yes", "complete"}


def _attribute_checks(match: dict[str, Any], raw_ocr_text: str) -> dict[str, bool | None]:
    composition = match.get("api_composition")
    if composition is None:
        # Raw matcher results carry API names and strengths separately.
        names = _decode_list(match.get("api_names"))
        strengths = _decode_list(match.get("api_strengths"))
        composition = [
            {"api_name": name, "strength": strengths[index] if index < len(strengths) else {}}
            for index, name in enumerate(names)
        ]
    if isinstance(composition, str):
        composition = _decode_list(composition)
    composition = composition if isinstance(composition, list) else []

    observed_strengths = _observed_strengths(raw_ocr_text)
    expected_strengths = _candidate_strengths(composition)
    strength_match = (
        None if not observed_strengths or not expected_strengths
        else expected_strengths.issubset(observed_strengths)
    )

    observed_form = _form_in_text(raw_ocr_text)
    candidate_form = str(match.get("dosage_form", "unknown")).casefold()
    dosage_form_match = (
        None if observed_form is None or candidate_form in {"", "unknown", "nan"}
        else observed_form == candidate_form
    )

    return {
        "strength_match": strength_match,
        "dosage_form_match": dosage_form_match,
        "api_composition_match": _api_match(raw_ocr_text, composition),
    }


def _evidence_rank(checks: dict[str, bool | None]) -> tuple[int, int]:
    known = [value for value in checks.values() if value is not None]
    return (-sum(value is False for value in known), sum(value is True for value in known))


def decide_match(
    matches: list[dict[str, Any]],
    raw_ocr_text: str = "",
) -> dict[str, Any]:
    """Choose a candidate and return accepted, manual_review, or rejected.

    Name similarity drives the initial confidence. Strength, dosage form, and
    API checks can resolve close name-score ties. Conflicts and unknown catalog
    composition completeness always require manual review for high/medium hits.
    """
    if not matches:
        return {
            "status": "rejected",
            "confidence_category": "unmatched",
            "similarity_score": None,
            "score_gap": None,
            "ambiguous": False,
            "top_two_comparison": None,
            "ambiguity_resolved_by_attributes": False,
            "selected_index": None,
            "selected_product_name": None,
            "attribute_checks": None,
            "reasons": ["No catalog candidates were returned."],
        }

    scores = [_normalized_score(match.get("match_confidence")) or 0.0 for match in matches]
    raw_gap = scores[0] - scores[1] if len(scores) > 1 else None
    ambiguous = raw_gap is not None and raw_gap < AMBIGUITY_MARGIN
    checks = [_attribute_checks(match, raw_ocr_text) for match in matches]

    selected_index = 0
    resolved_by_attributes = False
    if ambiguous and len(matches) > 1:
        # Stage ambiguity around the top two name matches; lower-ranked results
        # remain visible in top_matches but do not override this comparison.
        top_two = range(min(2, len(matches)))
        evidence_ranks = [_evidence_rank(checks[index]) for index in top_two]
        best_rank = max(evidence_ranks)
        best_indices = [i for i, rank in enumerate(evidence_ranks) if rank == best_rank]
        if len(best_indices) == 1 and best_rank > min(evidence_ranks):
            selected_index = best_indices[0]
            resolved_by_attributes = True

    selected = matches[selected_index]
    score = scores[selected_index]
    category = classify_confidence(score)
    selected_checks = checks[selected_index]
    complete = _composition_complete(selected)
    reasons: list[str] = []

    if ambiguous:
        if resolved_by_attributes:
            reasons.append("The top name scores are close; package attributes selected the stronger candidate.")
        else:
            reasons.append("The top two name scores are within the ambiguity margin.")
    for key, label in (
        ("strength_match", "strength"),
        ("dosage_form_match", "dosage form"),
        ("api_composition_match", "API composition"),
    ):
        value = selected_checks[key]
        if value is False:
            reasons.append(f"The OCR {label} conflicts with the catalog candidate.")
        elif value is None:
            reasons.append(f"The OCR or catalog does not provide enough information to verify {label}.")
    if not complete:
        reasons.append("The catalog does not confirm that the API composition is complete.")

    top_two_comparison = None
    if len(matches) > 1:
        top_two_comparison = {
            "top1": {
                "product_name": str(matches[0].get("product_name", "")),
                "similarity_score": round(scores[0], 3),
                "attribute_checks": checks[0],
            },
            "top2": {
                "product_name": str(matches[1].get("product_name", "")),
                "similarity_score": round(scores[1], 3),
                "attribute_checks": checks[1],
            },
            "score_gap": round(raw_gap, 3) if raw_gap is not None else None,
            "within_ambiguity_margin": ambiguous,
        }

    if category in {"unmatched", "low"}:
        status = "rejected"
        reasons.insert(0, "Name similarity is below the manual-review band." if category == "low" else "No usable similarity score was returned.")
    elif category == "medium":
        status = "manual_review"
        reasons.insert(0, "Name similarity is in the medium band.")
    else:
        checks_complete = all(value is True for value in selected_checks.values())
        if (ambiguous and not resolved_by_attributes) or not checks_complete or not complete:
            status = "manual_review"
        else:
            status = "accepted"
            reasons.append("High name similarity and all available package/catalog checks agree.")

    return {
        "status": status,
        "confidence_category": category,
        "similarity_score": round(score, 3),
        "score_gap": round(raw_gap, 3) if raw_gap is not None else None,
        "ambiguous": ambiguous,
        "top_two_comparison": top_two_comparison,
        "ambiguity_resolved_by_attributes": resolved_by_attributes,
        "selected_index": selected_index,
        "selected_product_name": str(selected.get("product_name", "")),
        "attribute_checks": selected_checks,
        "catalog_composition_complete": complete,
        "reasons": reasons,
    }
