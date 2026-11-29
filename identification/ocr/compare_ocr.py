
import cv2
import pytesseract
import pandas as pd
import tempfile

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


def prepare_ocr_image(image):
    """Upscale and improve local contrast for small package print."""
    height, width = image.shape[:2]
    enlarged = cv2.resize(
        image, (width * 2, height * 2), interpolation=cv2.INTER_CUBIC
    )
    lab = cv2.cvtColor(enlarged, cv2.COLOR_BGR2LAB)
    lightness, a_channel, b_channel = cv2.split(lab)
    lightness = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lightness)
    enhanced = cv2.cvtColor(
        cv2.merge((lightness, a_channel, b_channel)), cv2.COLOR_LAB2BGR
    )
    return cv2.addWeighted(enhanced, 1.35, cv2.GaussianBlur(enhanced, (0, 0), 2), -0.35, 0)


def paddle_text_from_results(results):
    lines = []
    for result in results:
        lines.extend(result["rec_texts"])
    return "\n".join(lines)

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
    if image is None:
        print(f"Could not read image: {filename}")
        continue
    enhanced_image = prepare_ocr_image(image)

    # Keep both original and enhanced reads; field extraction can use agreement
    # across these independent OCR passes.
    tess_original = pytesseract.image_to_string(image, lang="eng", config="--psm 11")
    tess_enhanced = pytesseract.image_to_string(
        enhanced_image, lang="eng", config="--psm 6"
    )
    tess_text = f"{tess_original}\n{tess_enhanced}"

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_file:
        paddle_image_path = Path(temp_file.name)
    try:
        # Re-encode through OpenCV to a canonical PNG. PaddleX's decoder can fail
        # on some source JPEGs even when OpenCV and Tesseract read them correctly.
        if not cv2.imwrite(str(paddle_image_path), image):
            raise OSError(f"Could not prepare PaddleOCR input for {filename}")
        # Keep PaddleOCR to one inference per image to limit runtime and memory
        # pressure from its static inference backend.
        paddle_text = paddle_text_from_results(
            paddle_ocr.predict(str(paddle_image_path))
        )
    except Exception as error:
        # A PaddleX runtime failure on one image should not stop the full batch.
        print(f"PaddleOCR failed for {filename}: {error}")
        paddle_text = ""
    finally:
        paddle_image_path.unlink(missing_ok=True)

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
