#!/usr/bin/env bash
# Download the Hugging Face Ansh99/medicine-dataset master CSV and verify its checksum.
set -euo pipefail
cd "$(dirname "$0")/../data/raw"
mkdir -p hf
curl -sSL -o hf/Med_Ultimate_Master.csv \
  "https://huggingface.co/datasets/Ansh99/medicine-dataset/resolve/main/Med_Ultimate_Master(1).csv"
echo "1cbd75a39a429d2f5bb966a77c675eda329d9722b3f4a2106881c684398d835d  hf/Med_Ultimate_Master.csv" | sha256sum -c -
