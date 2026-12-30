"""Download and verify the selected GeoNeMo Sentinel-2 example using upstream rules."""

import importlib.util
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import md5, sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "local/geo"
OUT = BASE / "data/safe"
SPEC = importlib.util.spec_from_file_location(
    "fetch_scenes",
    ROOT / "geonemo/packs/sentinel/examples/similar-chips/fetch-scenes.py",
)
official = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(official)
MD = BASE / "data/sentinel-inputs.json"


def retry_list(prefix):
    for i in range(6):
        try:
            return official.listing(prefix)[0]
        except OSError:
            if i == 5:
                raise
            time.sleep(2**i)


def digest(path):
    hashes = (md5(usedforsecurity=False), sha256())
    with path.open("rb") as inp:
        for block in iter(lambda: inp.read(2**20), b""):
            for h in hashes:
                h.update(block)
    return tuple(h.hexdigest() for h in hashes)


def fetch(row):
    dst = OUT / row["path"]
    tmp = dst.with_suffix(dst.suffix + ".part")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        assert dst.stat().st_size == row["size"] and digest(dst)[0] == row["md5"], dst
        return
    for i in range(7):
        cmd = [
            "curl",
            "-q",
            "-fsSL",
            "--connect-timeout",
            "20",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--speed-time",
            "70",
            "--speed-limit",
            "10000",
            "-o",
            str(tmp),
        ]
        if tmp.exists() and 0 < tmp.stat().st_size < row["size"] and i % 3 != 2:
            cmd.extend(["-C", "-"])
        status = subprocess.run(cmd + [row["url"]]).returncode
        if not status and tmp.stat().st_size == row["size"]:
            if digest(tmp)[0] == row["md5"]:
                tmp.replace(dst)
                print(f"MD5 OK  {row['size']:10d} {dst.name}", flush=True)
                return
        time.sleep(min(20, 2**i))
    raise RuntimeError(f"download failed: {row['path']}")


def main():
    os.umask(0o077)
    lock = Path(__file__).parent / "locks" / "sentinel-inputs.json"
    if MD.exists() and MD.read_bytes() != lock.read_bytes():
        raise RuntimeError("Input list differs from the pinned version")
    files = json.loads(lock.read_text())
    if len(files) != 90 or len({f["path"] for f in files}) != 90:
        raise ValueError("Expected the pinned 90 SAFE members")
    for f in files:
        target = (OUT / f["path"]).resolve()
        if not target.is_relative_to(OUT) or not f["url"].startswith(official.FILE_URL):
            raise ValueError("Unexpected SAFE path or source")
        if os.environ.get("CPU_OFFLINE") == "1" and not target.is_file():
            raise FileNotFoundError(target)
    MD.write_bytes(lock.read_bytes())
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(fetch, files))
    entries = []
    for row in files:
        checksum, sha = digest(OUT / row["path"])
        assert checksum == row["md5"]
        entries.append(sha + "  " + row["path"] + "\n")
    checksums = "".join(entries)
    if checksums != lock.with_name("SAFE.sha256").read_text():
        raise ValueError("SAFE member SHA-256 mismatch")
    (BASE / "data/SAFE.sha256").write_text(checksums)
    print("Verified", len(files), "files", sum(f["size"] for f in files), "bytes")


if __name__ == "__main__":
    main()
