#!/usr/bin/env bash
# All test modes use local files only. No packages, weights or scenes are downloaded.
set -euo pipefail
cd "$(dirname "$0")/.."
unset PYTHONPATH PYTHONOPTIMIZE VIRTUAL_ENV
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 PROJ_NETWORK=OFF
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export CPU_OFFLINE=1 UV_OFFLINE=1
usage="bash scripts/check.sh [basic|cpu|services|maritime|s1-tile|--help]"
case "${1:-basic}" in
  basic) exec python3 -B -m unittest discover -s tests -p 'test_*.py' -v ;;
  cpu) exec local/geo/cpu/bin/python -B -m unittest -v tests.cpu_checks ;;
  services) exec local/geo/venv/bin/python -B -m pytest -p no:cacheprovider -q tests/service_checks.py ;;
  maritime) exec local/geo/venv/bin/python -B -m pytest -p no:cacheprovider -q tests/maritime_checks.py ;;
  s1-tile) exec local/geo/venv/bin/python -Bu -m tests.s1_tile ;;
  --help|-h) echo "$usage" ;;
  *) echo "$usage" >&2; exit 2 ;;
esac
