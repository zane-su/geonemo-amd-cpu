#!/usr/bin/env bash
# Pinned installer used only by scripts/bootstrap.sh.
url='https://files.pythonhosted.org/packages/3c/02/3b4eb5ec9e7fa1dc7d195a09e46dbc828ba671f728d7fe257ae6ec77c7b5/uv-0.13.15-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl'
wheel_hash='58264a947daa2a6da71cd7d63542c0cb3369e70aec905fa13d936d7c67c93b28'
binary_hash='47c768c92ed361f861eb2dad29f78737499b32cb5c4580cbac094fcba02d68b4'

if [[ "$(uname -m)" != x86_64 || ! -x /usr/bin/python3.12 ]]; then
    echo '此安装脚本面向 x86_64 Ubuntu 和系统 Python 3.12。' >&2
    exit 1
fi
if [[ ! -f "$uvbin" ]]; then
    if [[ ! -f "$wheel" ]]; then
        require_download "$wheel"
        curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 3 -o "$wheel.part" "$url"
        printf '%s  %s\n' "$wheel_hash" "$wheel.part" | sha256sum -c -
        mv "$wheel.part" "$wheel"
    fi
    printf '%s  %s\n' "$wheel_hash" "$wheel" | sha256sum -c -
    /usr/bin/python3.12 -I - "$wheel" "$uvbin" <<'PY'
import sys
import zipfile
from pathlib import Path

with zipfile.ZipFile(sys.argv[1]) as archive:
    binary = archive.read("uv-0.13.15.data/scripts/uv")
target = Path(sys.argv[2])
temp = target.with_suffix(".part")
temp.write_bytes(binary)
temp.chmod(0o700)
temp.replace(target)
PY
fi
printf '%s  %s\n' "$binary_hash" "$uvbin" | sha256sum -c -
