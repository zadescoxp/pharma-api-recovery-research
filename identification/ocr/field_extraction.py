
import re
from collections import Counter


def extract_batch_number(text):
    # Handle common print/OCR variants while requiring an explicit batch/lot label.
    pattern = (
        r"\b(?:BATCH\s*(?:(?:NO|NUMBER)\b\.?\s*)?|"
        r"B\s*\.?\s*NO\b\.?\s*|LOT\s*(?:NO\b\.?\s*)?)"
        r"\s*[:#=\-]?\s*([A-Z0-9]+(?:[\-/][A-Z0-9]+)*)"
    )
    candidates = [
        match.group(1).strip(" .,:;-")
        for match in re.finditer(pattern, str(text), re.IGNORECASE)
    ]
    return Counter(candidates).most_common(1)[0][0] if candidates else None


def extract_expiry_date(text):
    # Medicine packs often print month names, for example "EXP.JAN.2026".
    # Match those before numeric dates so both common formats are supported.
    label = r"\b(?:EXP(?:IRY)?\.?|USE\s*BEFORE)(?:\s*DATE)?[\s:;#=.-]*"
    month_date = (
        r"(JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|"
        r"JUN(?:E)?|JUL(?:Y)?|AUG(?:UST)?|SEP(?:T(?:EMBER)?)?|"
        r"OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?)[\s./-]+(\d{4})"
    )
    candidates = []
    for match in re.finditer(label + month_date, str(text), re.IGNORECASE):
        # Keep the printed month and year in a consistent, readable form.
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

    return Counter(candidates).most_common(1)[0][0] if candidates else None


# Test the functions
sample_text = """
Cefixime IP as Trihydrate
Batch No: B12345
Mfg Date: 01/2025
Exp Date: 12/2027
"""

print("Batch Number:", extract_batch_number(sample_text))
print("Expiry Date:", extract_expiry_date(sample_text))


import cv2
import pytesseract
from pathlib import Path
from paddleocr import PaddleOCR

# Project root
ROOT = Path(__file__).resolve().parents[2]

# Update this filename to one of your labelled images
IMAGE_PATH = (
    ROOT / "identification" / "data" / "raw" / "medicine_images"
    / "public_dataset" / "train"
    / "tab_1106_jpg.rf.aeb38cc3d21cb6a2f6c5673513af060a.jpg"
)

# Tesseract configuration
pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

if not IMAGE_PATH.exists():
    print("Image not found:", IMAGE_PATH)
    raise SystemExit

# Load image
image = cv2.imread(str(IMAGE_PATH))

# Run Tesseract
tesseract_text = pytesseract.image_to_string(
    image,
    lang="eng"
)

# Initialise PaddleOCR
ocr = PaddleOCR(
    lang="en",
    use_doc_orientation_classify=False,
    use_doc_unwarping=False,
    use_textline_orientation=False
)

# Run PaddleOCR
paddle_results = ocr.predict(str(IMAGE_PATH))

paddle_text = []

for result in paddle_results:
    paddle_text.extend(result["rec_texts"])

paddle_text = "\n".join(paddle_text)


# Extract fields from both OCR outputs
for engine, text in [
    ("Tesseract", tesseract_text),
    ("PaddleOCR", paddle_text)
]:

    batch = extract_batch_number(text)
    expiry = extract_expiry_date(text)

    print(f"\n========== {engine} ==========")
    print("Batch Number:", batch)
    print("Expiry Date:", expiry)
