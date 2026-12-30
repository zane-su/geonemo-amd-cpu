#!/usr/bin/env bash
# Reference workload. No database or GPU is required.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:---full}" in
  --help|-h) echo "bash scripts/produce.sh [--smoke|--full]"; exit 0 ;;
  --smoke|--full) mode="${1:---full}" ;;
  *) echo "Expected --smoke or --full" >&2; exit 2 ;;
esac
source scripts/shared.sh
if [[ ! -x "$cpu" ]]; then echo "Run bash scripts/bootstrap.sh cpu first." >&2; exit 1; fi
geonemo_checkout "$SRC" https://github.com/NVIDIA/GeoNeMo.git "$REV"
geonemo_checkout "$BASE/src/claymodel" https://github.com/Clay-foundation/model.git "$CLAY_REV"
exec 9>"$BASE/produce.lock"
flock -n 9 || { echo "Another CPU producer is active." >&2; exit 1; }
"$py" -Bu -m geo.fetch_safe
model="$BASE/models/clay-v1.5.ckpt"
if [[ ! -e "$model" ]]; then
  require_download "$model"
  curl -q -fsSL --proto '=https' --proto-redir '=https' --retry-all-errors --retry 6 --http1.1 \
    --connect-timeout 25 --speed-limit 8192 --speed-time 180 -C - -o "$model.part" \
    "https://huggingface.co/made-with-clay/Clay/resolve/$WEIGHT_REV/v1.5/clay-v1.5.ckpt?download=true"
  printf '%s  %s\n' "$WEIGHT_SHA" "$model.part" | sha256sum -c -
  mv "$model.part" "$model"
fi
printf '%s  %s\n' "$WEIGHT_SHA" "$model" | sha256sum -c -
export OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 OPJ_NUM_THREADS=2 GDAL_NUM_THREADS=2 HF_HUB_OFFLINE=1
export PYTHONPATH="$PWD:$BASE/src/claymodel:$SRC/packs/sentinel/pipelines/ingest"
if [[ ! -f "$BASE/artifacts/raster.json" ]]; then "$cpu" -Bu -m geo.sentinel; fi
if [[ "$mode" == --smoke ]]; then
  "$cpu" -Bu -m geo.embed --threads 8 --batch 8 --smoke
else
  "$cpu" -Bu -m geo.embed --threads 8 --batch 8
  "$cpu" -Bu -m geo.table
fi
