#!/usr/bin/env bash
# Install into local/ only. No services, downloads of scenes or model weights by default.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-cpu}" in
  --help|-h) echo "bash scripts/bootstrap.sh [cpu|services|console]"; exit 0 ;;
  cpu|services|console) target="${1:-cpu}" ;;
  *) echo "Expected cpu, services or console." >&2; exit 2 ;;
esac
source scripts/shared.sh
source scripts/uv.sh
geonemo_checkout "$SRC" https://github.com/NVIDIA/GeoNeMo.git "$REV"
if [[ "$target" == cpu ]]; then
  geonemo_checkout "$BASE/src/claymodel" https://github.com/Clay-foundation/model.git "$CLAY_REV"
  if [[ ! -x "$cpu" ]]; then "$uvbin" venv --offline --python "$py" "$BASE/cpu"; fi
  "$uvbin" pip install --python "$cpu" --only-binary :all: --require-hashes \
    --default-index https://pypi.org/simple --index https://download.pytorch.org/whl/cpu \
    --index-strategy unsafe-best-match -r geo/cpu.lock
  "$uvbin" pip check --python "$cpu"
  "$cpu" -B -c 'import torch, rasterio, faiss; assert torch.version.hip is None and torch.version.cuda is None; print("CPU",torch.__version__,"GDAL",rasterio.__gdal_version__,"FAISS",faiss.__version__)'
elif [[ "$target" == services ]]; then
  source scripts/services.sh
else
  source scripts/console.sh
fi
