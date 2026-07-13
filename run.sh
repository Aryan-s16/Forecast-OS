#!/usr/bin/env bash
set -euo pipefail

# Hackathon contract: ./run.sh <DATA_DIR> <MODEL_PATH> <OUTPUT_PATH>
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DATA_DIR="${1:-${ROOT_DIR}/data}"
MODEL_PATH="${2:-${ROOT_DIR}/pickle/model.pkl}"
OUTPUT_PATH="${3:-${ROOT_DIR}/output/predictions.csv}"
FEATURES_PATH="$(dirname "${OUTPUT_PATH}")/.forecastos_features.json"

mkdir -p "$(dirname "${OUTPUT_PATH}")"
trap 'rm -f "${FEATURES_PATH}"' EXIT

python3 "${ROOT_DIR}/src/generate_features.py" --data-dir "${DATA_DIR}" --out "${FEATURES_PATH}"
python3 "${ROOT_DIR}/src/predict.py" --features "${FEATURES_PATH}" --model "${MODEL_PATH}" --output "${OUTPUT_PATH}"
