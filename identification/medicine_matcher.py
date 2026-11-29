
import pandas as pd
import re
import json

from pathlib import Path
from rapidfuzz import process, fuzz

ROOT = Path(__file__).resolve().parent
NON_DISTINCTIVE_TOKENS = {
    "tablet", "tablets", "tab", "capsule", "capsules", "cap", "syrup",
    "suspension", "injection", "cream", "ointment", "drops", "solution",
    "gel", "powder", "spray", "inhaler", "lozenge", "ip", "usp", "and",
    "ad", "p",
}
STRENGTH_RE = re.compile(
    r"\b[pq]?\s*\d+(?:\.\d+)?\s*(?:mg|mcg|ug|g|kg|ml|iu|units?)\b",
    re.IGNORECASE,
)

DATASET_PATH = (
    ROOT / "data" / "processed"
    / "india_products_normalized.csv"
)

# Load only the columns required for matching
df = pd.read_csv(
    DATASET_PATH,
    usecols=[
        "product_id",
        "product_name",
        "product_name_normalized",
        "dosage_form",
        "api_names_json",
        "api_strengths_json",
        "composition_complete",
    ]
)

df = df.dropna(subset=["product_name_normalized"])

# Create searchable medicine names
choices = df["product_name_normalized"].astype(str).tolist()


def normalize_name(name):
    name = str(name).lower()
    name = re.sub(r"[^a-z0-9\s]", " ", name)
    name = re.sub(r"\s+", " ", name)
    return name.strip()


def _match_key(name):
    """Remove dosage-form and strength boilerplate before name similarity."""
    name = normalize_name(name)
    name = STRENGTH_RE.sub(" ", name)
    tokens = [
        token for token in name.split()
        if token not in NON_DISTINCTIVE_TOKENS
    ]
    return " ".join(tokens)


match_choices = [_match_key(name) for name in choices]


def match_medicine(query, top_n=3):
    """Return nearest products with normalized name-similarity scores.

    ``match_confidence`` is the RapidFuzz ratio (0-100) divided by 100 after
    removing dosage-form and strength boilerplate. It is a similarity measure,
    not a calibrated probability that the product is correct.
    """

    query = _match_key(query)

    if not query:
        return []

    matches = process.extract(
        query,
        match_choices,
        scorer=fuzz.ratio,
        score_cutoff=50,
        limit=top_n,
    )

    results = []

    for _, score, index in matches:

        product = df.iloc[index]

        results.append({
            "product_id": product["product_id"],
            "product_name": product["product_name"],
            "matched_name": choices[index],
            "dosage_form": product["dosage_form"],
            "api_names": product["api_names_json"],
            "api_strengths": json.loads(product["api_strengths_json"]),
            "composition_complete": product["composition_complete"],
            "match_confidence": round(score / 100, 3)
        })

    return results


if __name__ == "__main__":
    test_names = [
        "Augmentin 625 Duo Tablet",
        "Azithrl 500 Tablet",
        "Allegra 120mg Tablet",
    ]

    for name in test_names:
        print(f"\nOCR INPUT: {name}")
        for rank, match in enumerate(match_medicine(name), start=1):
            print(
                f"{rank}. {match['product_name']} "
                f"| Confidence: {match['match_confidence']}"
            )
