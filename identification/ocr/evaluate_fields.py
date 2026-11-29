
import pandas as pd
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    ROOT / "identification" / "ocr" /
    "output" / "ocr_comparison.csv"
)

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def extract_batch_number(text):
    pattern = (
        r"\b(?:BATCH\s*(?:(?:NO|NUMBER)\b\.?\s*)?|"
        r"B\s*\.?\s*NO\b\.?\s*|LOT\s*(?:NO\b\.?\s*)?)"
        r"\s*[:#=\-]?\s*([A-Z0-9]+(?:[\-/][A-Z0-9]+)*)"
    )
    candidates = [
        match.group(1).strip(" .,:;-")
        for match in re.finditer(pattern, str(text), re.IGNORECASE)
    ]
    return Counter(candidates).most_common(1)[0][0] if candidates else ""


def extract_expiry_date(text):
    label = r"\b(?:EXP(?:IRY)?\.?|USE\s*BEFORE)(?:\s*DATE)?[\s:;#=.-]*"
    month_date = (
        r"(JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|"
        r"JUN(?:E)?|JUL(?:Y)?|AUG(?:UST)?|SEP(?:T(?:EMBER)?)?|"
        r"OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?)[\s./-]+(\d{4})"
    )
    candidates = []
    for match in re.finditer(label + month_date, str(text), re.IGNORECASE):
        candidates.append(f"{match.group(1)[:3].upper()}.{match.group(2)}")

    patterns = [
        label + r"(\d{1,2}[\/\-]\d{4})",
        label + r"(\d{4}[\/\-]\d{1,2})",
        label + r"(\d{2}[\/\-]\d{2})"
    ]

    for pattern in patterns:
        candidates.extend(
            match.group(1).strip()
            for match in re.finditer(pattern, str(text), re.IGNORECASE)
        )

    return Counter(candidates).most_common(1)[0][0] if candidates else ""


def normalize(value):
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


def normalize_expiry(value):
    # Ground-truth labels sometimes include the printed field name (for example,
    # "EXP JUL.2024"), while extracted predictions contain only the date.
    value = re.sub(r"^\s*EXP(?:IRY)?\.?\s*", "", str(value), flags=re.IGNORECASE)
    return normalize(value)


def calculate_accuracy(actual, predicted, normalize_value=normalize):
    valid = actual.astype(str).str.strip() != ""

    if valid.sum() == 0:
        return None

    correct = sum(
        normalize_value(a) == normalize_value(p)
        for a, p in zip(actual[valid], predicted[valid])
    )

    return round(correct / valid.sum() * 100, 2)


# Load previous OCR results
df = pd.read_csv(INPUT_FILE).fillna("")

# Extract fields from both engines
for engine in ["tesseract", "paddle"]:

    df[f"{engine}_batch"] = df[f"{engine}_text"].apply(
        extract_batch_number
    )

    df[f"{engine}_expiry"] = df[f"{engine}_text"].apply(
        extract_expiry_date
    )

# Calculate field accuracy
metrics = []

for engine in ["tesseract", "paddle"]:

    batch_accuracy = calculate_accuracy(
        df["ground_truth_batch"],
        df[f"{engine}_batch"]
    )

    expiry_accuracy = calculate_accuracy(
        df["ground_truth_expiry"],
        df[f"{engine}_expiry"],
        normalize_expiry
    )

    metrics.append({
        "OCR Engine": engine,
        "Batch Accuracy (%)": batch_accuracy,
        "Expiry Accuracy (%)": expiry_accuracy
    })

# Save detailed predictions
df.to_csv(
    OUTPUT_DIR / "field_extraction_results.csv",
    index=False
)

# Save accuracy summary
summary = pd.DataFrame(metrics)

summary.to_csv(
    OUTPUT_DIR / "field_accuracy_summary.csv",
    index=False
)

print("\n========== FIELD ACCURACY ==========")
print(summary.to_string(index=False))

print("\nResults saved in:", OUTPUT_DIR)
