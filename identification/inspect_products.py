
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent

file_path = (
    ROOT / "data" / "processed"
    / "india_products_normalized.csv"
)

# Read only the first 10 rows
df = pd.read_csv(file_path, nrows=10)

print("\nCOLUMNS:")
print(df.columns.tolist())

print("\nSAMPLE RECORDS:")
print(df.head(5).to_string())

print("\nDATA TYPES:")
print(df.dtypes)
