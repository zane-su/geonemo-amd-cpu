#!/usr/bin/env bash
# Common environment for this checkout only. Source from the repository root.
set -euo pipefail
umask 077
if (( EUID == 0 )); then echo "Run as an unprivileged user, without sudo." >&2; exit 1; fi
unset VIRTUAL_ENV PYTHONOPTIMIZE PYTHONPATH
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 PYTHON_DOTENV_DISABLED=1
export GIT_TERMINAL_PROMPT=0 OPENBLAS_NUM_THREADS=1 PROJ_NETWORK=OFF NEXT_TELEMETRY_DISABLED=1
export UV_NO_CONFIG=1 UV_PYTHON_DOWNLOADS=never UV_HTTP_TIMEOUT=180 UV_HTTP_RETRIES=6 UV_NO_PROGRESS=1
export BASE="$PWD/local/geo" SRC="$PWD/geonemo"
export UV_CACHE_DIR="$BASE/cache/uv"
py=/usr/bin/python3.12
cpu="$BASE/cpu/bin/python"
svc="$BASE/venv/bin/python"
uvbin="$BASE/bin/uv"
wheel="$BASE/downloads/uv.whl"
source geo/locks/sources.sh
if [[ "${CPU_OFFLINE:-0}" == 1 ]]; then
  export UV_OFFLINE=1 npm_config_offline=true
fi

require_download() {
  if [[ "${CPU_OFFLINE:-0}" == 1 ]]; then
    printf 'Offline input missing: %s\n' "$1" >&2
    exit 1
  fi
}
mkdir -p "$BASE"/{artifacts,bin,cache,data,downloads,logs,models,src}
function geonemo_checkout() {
  local target="$1" remote="$2" revision="$3"
  if [[ ! -e "$target" ]]; then
    require_download "$target"
    git init -q "$target"
    git -C "$target" remote add origin "$remote"
  fi
  [[ -e "$target/.git" ]] || { echo "保留 $target，请核对已有目录。" >&2; exit 1; }
  if ! git -C "$target" rev-parse --verify --quiet HEAD >/dev/null; then
    [[ "$(git -C "$target" remote get-url origin)" == "$remote" ]]
    require_download "$target@$revision"
    git -C "$target" -c http.version=HTTP/1.1 fetch --depth 1 origin "$revision"
    git -C "$target" checkout --detach "$revision"
  fi
  if [[ "$(git -C "$target" rev-parse HEAD)" != "$revision" ]] || ! git -C "$target" diff --quiet HEAD --; then
    echo "保留本地改动，$target 和固定版本 $revision 不一致。" >&2; exit 1
  fi
}
function geonemo_checked_copy() {
  if [[ -e "$2" ]]; then cmp -- "$1" "$2"; else cp -- "$1" "$2"; fi
}
