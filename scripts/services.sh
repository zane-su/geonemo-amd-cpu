#!/usr/bin/env bash
# Sourced by bootstrap.sh. Do not start or modify a running server here.
mkdir -p "$BASE/downloads/deb"
geonemo_checked_copy geo/locks/postgres.json "$BASE/downloads/postgres.json"
geonemo_checked_copy geo/locks/umoci.json "$BASE/downloads/umoci.json"
if [[ ! -e "$BASE/pg/.unpacked" ]]; then
  "$py" -Bu -m geo.postgres_install
  touch "$BASE/pg/.unpacked"
fi
if [[ ! -x "$BASE/umoci/usr/bin/umoci" ]]; then
  "$py" -B - <<'PY'
import json, subprocess
from geo.postgres_install import download, ROOT
entry=json.loads((ROOT/"downloads/umoci.json").read_text())
subprocess.run(["dpkg-deb","-x",download(entry),ROOT/"umoci"],check=True)
PY
fi
(
  cd "$SRC"
  export UV_PROJECT_ENVIRONMENT="$BASE/venv"
  "$uvbin" sync --locked --all-packages --extra dev --python "$py"
  if [[ ! -e core/mcp/src/geonemo/mcp/_skills ]]; then sh ci/prepare-public-skills.sh; fi
  "$uvbin" pip check --python "$svc"
)
if [[ ! -x "$BASE/mv-bundle/rootfs/milvus/bin/milvus" ]]; then
  "$svc" -Bu -m geo.milvus_image
  "$py" -Bu -m geo.unpack
fi
echo "Services installed. No process started. Run python3 geoctl.py doctor before initializing."
