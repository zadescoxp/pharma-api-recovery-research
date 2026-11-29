
import re
from collections import Counter


def extract_batch_number(text):
    # Handle common print/OCR variants while requiring an explicit batch/lot label.
    pattern = (
        r"\b(?:BATCH\s*(?:(?:NO|NUMBER)\b\.?\s*)?|"
        r"B\s*\.?\s*NO\b\.?\s*|LOT\s*(?:NO\b\.?\s*)?)"
        r"\s*[:#=\-]?\s*([A-Z0-9]+(?:[ \t]+[A-Z0-9]+){0,2}(?:[\-/][A-Z0-9]+)*)"
        r"(?=$|[\r\n,;]|[ \t]+(?=(?:MFG|MFD|EXP(?:IRY)?|MRP)\b))"
    )
    candidates = [
        match.group(1).strip(" .,:;-")
        for match in re.finditer(pattern, str(text), re.IGNORECASE)
    ]
    return Counter(candidates).most_common(1)[0][0] if candidates else None


def extract_expiry_date(text):
    # Medicine packs often print month names, for example "EXP.JAN.2026".
    # Match those before numeric dates so both common formats are supported.
    label = (
        r"\b(?:EXP(?:IRY)?\.?(?:\s*(?:DATE|DT|BASE)\.?)?|USE\s*BEFORE)"
        r"(?:\s*DATE)?[\s:;#=.-]*"
    )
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
        label + r"(\d{1,2}(?:\s+\d)?\s*[\/\-]\s*\d{4})",
        label + r"(\d{4}\s*[\/\-]\s*\d{1,2})",
        label + r"(\d{2}[\/\-]\d{2})"
    ]

    for pattern in patterns:
        candidates.extend(
            re.sub(r"\s+", "", match.group(1).strip())
            for match in re.finditer(pattern, str(text), re.IGNORECASE)
        )

    return Counter(candidates).most_common(1)[0][0] if candidates else None


if __name__ == "__main__":
    import cv2
    import pytesseract
    from pathlib import Path
    from paddleocr import PaddleOCR

    root = Path(__file__).resolve().parents[2]
    image_path = (
        root / "identification" / "data" / "raw" / "medicine_images"
        / "public_dataset" / "train"
        / "tab_1106_jpg.rf.aeb38cc3d21cb6a2f6c5673513af060a.jpg"
    )

    if not image_path.exists():
        print("Image not found:", image_path)
        raise SystemExit(1)

    image = cv2.imread(str(image_path))
    if image is None:
        print("Could not read image:", image_path)
        raise SystemExit(1)

    pytesseract.pytesseract.tesseract_cmd = (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    )
    texts = {
        "Tesseract": pytesseract.image_to_string(image, lang="eng"),
    }
    ocr = PaddleOCR(
        lang="en",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )
    paddle_results = ocr.predict(str(image_path))
    texts["PaddleOCR"] = "\n".join(
        text
        for result in paddle_results
        for text in result["rec_texts"]
    )

    for engine, text in texts.items():
        print(f"\n========== {engine} ==========")
        print("Batch Number:", extract_batch_number(text))
        print("Expiry Date:", extract_expiry_date(text))
