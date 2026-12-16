#!/usr/bin/env bash
# Chủ sở hữu: B. Tải mô hình embedding đa ngôn ngữ 384 chiều vào ./models (chỉ một lần, sau đó chạy offline).
# Chỉ lấy safetensors + tokenizer + cấu hình sentence-transformers (bỏ onnx/openvino/tf/pytorch_model.bin).
set -euo pipefail
cd "$(dirname "$0")/.."

MODEL_REPO="${EMBED_MODEL_REPO:-sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2}"
MODEL_REV="${EMBED_MODEL_REV:-main}"
DEST="models/$(basename "$MODEL_REPO")"

if [[ -f "$DEST/config.json" && -f "$DEST/model.safetensors" ]]; then
  echo "[models] đã có $DEST"
  exit 0
fi
mkdir -p models
echo "[models] tải $MODEL_REPO@$MODEL_REV -> $DEST"
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD/models:/models" python:3.12-slim sh -c "
  pip install -q --disable-pip-version-check 'huggingface_hub==0.36.0' &&
  python -c \"
from huggingface_hub import snapshot_download
snapshot_download('$MODEL_REPO', revision='$MODEL_REV', local_dir='/models/$(basename "$MODEL_REPO")',
  allow_patterns=['*.json', '*.txt', 'model.safetensors', 'sentencepiece.bpe.model', '1_Pooling/*', 'modules.json'])
\" && chmod -R a+rX /models"
test -f "$DEST/model.safetensors"
du -sh "$DEST"
