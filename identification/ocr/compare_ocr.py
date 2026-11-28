
import cv2
import pytesseract
import pandas as pd

from pathlib import Path
from paddleocr import PaddleOCR

# Project paths
ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = ROOT / "identification" / "data"
IMAGE_DIR = DATA_DIR / "raw" / "medicine_images" / "public_dataset"

GROUND_TRUTH = DATA_DIR / "labels" / "ground_truth.csv"

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Tesseract location
pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# Initialise PaddleOCR once, outside the loop
paddle_ocr = PaddleOCR(
    lang="en",
    use_doc_orientation_classify=False,
    use_doc_unwarping=False,
    use_textline_orientation=False
)

# Load ground truth
df = pd.read_csv(GROUND_TRUTH).fillna("")

results = []

for _, row in df.iterrows():

    filename = str(row["filename"]).strip()
    image_path = IMAGE_DIR / filename

    # The dataset keeps images in split folders rather than at its root.
    if not image_path.exists():
        image_path = next(
            (split_dir / filename
             for split_dir in (IMAGE_DIR / "train", IMAGE_DIR / "valid")
             if (split_dir / filename).exists()),
            image_path,
        )

    if not image_path.exists():
        print(f"Image not found: {filename}")
        continue

    print(f"Processing: {filename}")

    image = cv2.imread(str(image_path))

    # Tesseract OCR
    tess_text = pytesseract.image_to_string(
        image,
        lang="eng"
    )

    # PaddleOCR
    paddle_results = paddle_ocr.predict(str(image_path))

    paddle_text = []

    for result in paddle_results:
        paddle_text.extend(result["rec_texts"])

    paddle_text = " ".join(paddle_text)

    # Store results
    results.append({
        "filename": filename,

        "ground_truth_name": row["medicine_name"],
        "ground_truth_batch": row["batch_number"],
        "ground_truth_expiry": row["expiry_date"],

        "tesseract_text": tess_text,
        "paddle_text": paddle_text
    })

# Save results
output_df = pd.DataFrame(results)

output_path = OUTPUT_DIR / "ocr_comparison.csv"

output_df.to_csv(output_path, index=False)

print("\nOCR comparison completed!")
print(f"Results saved to: {output_path}")
