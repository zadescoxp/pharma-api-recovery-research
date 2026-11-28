
import matplotlib

import pytesseract


# Use a backend that doesn't require a GUI
matplotlib.use("Agg")

import cv2
import pytesseract
import matplotlib.pyplot as plt

pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

image_path = r"C:\Users\DELL\pharma-api-recovery-research\identification\data\raw\medicine_images\public_dataset\train\tab_1_jpg.rf.eedde50ceae3c303da0eebce29daba17.jpg"

# Load original image
image = cv2.imread(image_path)

if image is None:
    print("Image not found!")
    exit()

# 1. Convert to grayscale
gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

# 2. Remove noise
denoised = cv2.medianBlur(gray, 3)

# 3. Improve contrast using CLAHE
clahe = cv2.createCLAHE(
    clipLimit=2.0,
    tileGridSize=(8, 8)
)
enhanced = clahe.apply(denoised)

# 4. Apply adaptive thresholding
threshold = cv2.adaptiveThreshold(
    enhanced,
    255,
    cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
    cv2.THRESH_BINARY,
    31,
    11
)

# Display all processing stages
images = [image, gray, denoised, enhanced, threshold]
titles = [
    "Original",
    "Grayscale",
    "Denoised",
    "Contrast Enhanced",
    "Threshold"
]

plt.figure(figsize=(15, 8))

for i in range(5):
    plt.subplot(2, 3, i + 1)

    if i == 0:
        plt.imshow(cv2.cvtColor(images[i], cv2.COLOR_BGR2RGB))
    else:
        plt.imshow(images[i], cmap="gray")

    plt.title(titles[i])
    plt.axis("off")

plt.tight_layout()
plt.savefig(
    "preprocessing_comparison.png",
    dpi=150,
    bbox_inches="tight"
)

plt.close()

print("Comparison saved successfully!")

# Run OCR on processed image
text = pytesseract.image_to_string(threshold)

print("\n--- PREPROCESSED OCR OUTPUT ---\n")
print(text)

# OCR on original image
original_text = pytesseract.image_to_string(image)

# OCR on preprocessed image
processed_text = pytesseract.image_to_string(threshold)

print("\n========== ORIGINAL OCR ==========\n")
print(original_text)

print("\n========== PREPROCESSED OCR ==========\n")
print(processed_text)