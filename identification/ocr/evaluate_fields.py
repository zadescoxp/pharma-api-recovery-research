
import pandas as pd
import re
from pathlib import Path

try:
    from .field_extraction import extract_batch_number, extract_expiry_date
except ImportError:
    from field_extraction import extract_batch_number, extract_expiry_date

ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    ROOT / "identification" / "ocr" /
    "output" / "ocr_comparison.csv"
)

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def normalize(value):
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


def normalize_expiry(value):
    # Ground-truth labels sometimes include the printed field name (for example,
    # "EXP JUL.2024"), while extracted predictions contain only the date.
    value = re.sub(
        r"^\s*EXP(?:IRY)?\.?\s*(?:(?:DATE|DT)\.?\s*)?",
        "",
        str(value),
        flags=re.IGNORECASE,
    )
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
