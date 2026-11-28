
from paddleocr import PaddleOCR
from pathlib import Path

# Use the same image that you tested with Tesseract
image_path = Path(
    r"C:\Users\DELL\pharma-api-recovery-research\identification\data\raw\medicine_images\public_dataset\train\tab_1_jpg.rf.eedde50ceae3c303da0eebce29daba17.jpg"
)

if not image_path.exists():
    print(f"Image not found: {image_path.resolve()}")
    exit()

# Initialise PaddleOCR
print("Initialising PaddleOCR...")

ocr = PaddleOCR(
    lang="en",
    use_doc_orientation_classify=False,
    use_doc_unwarping=False,
    use_textline_orientation=False
)

# Run OCR
print("Processing image...")

results = ocr.predict(str(image_path))

# Display extracted text
print("\n========== PADDLEOCR OUTPUT ==========\n")

for result in results:
    texts = result["rec_texts"]
    scores = result["rec_scores"]

    for text, score in zip(texts, scores):
        print(f"{text}  | Confidence: {score:.3f}")

# Save annotated result
output_dir = Path("identification/ocr/output")
output_dir.mkdir(parents=True, exist_ok=True)

for result in results:
    result.save_to_img(str(output_dir))
    result.save_to_json(str(output_dir))

print(f"\nResults saved in: {output_dir.resolve()}")
