"""Install checked Ubuntu packages in a private prefix, without running maintainer scripts."""

import concurrent.futures
import hashlib
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "local/geo"
ARCHIVES = ROOT / "downloads/deb"
PREFIX = ROOT / "pg"
LOCK = ROOT / "downloads/postgres.json"
MIRRORS = (
    "https://archive.ubuntu.com/ubuntu",
    "https://mirrors.tuna.tsinghua.edu.cn/ubuntu",
    "https://mirrors.ustc.edu.cn/ubuntu",
    "https://mirrors.aliyun.com/ubuntu",
    "https://security.ubuntu.com/ubuntu",
)


def ok(filename, rec):
    if not filename.exists() or filename.stat().st_size != rec["size"]:
        return False
    with filename.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == rec["sha256"]


def download(rec):
    dest = ARCHIVES / Path(rec["file"]).name
    if ok(dest, rec):
        return dest
    if os.environ.get("CPU_OFFLINE") == "1":
        raise FileNotFoundError(f"Missing or corrupted: {dest}")
    tmp = dest.with_suffix(".part")
    for mirror in MIRRORS:
        url = mirror + "/" + rec["file"]
        proc = subprocess.run(
            [
                "curl",
                "-q",
                "-fsSL",
                "--connect-timeout",
                "12",
                "--max-time",
                "140",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "-o",
                str(tmp),
                url,
            ]
        )
        if proc.returncode == 0 and ok(tmp, rec):
            tmp.replace(dest)
            print("verified", dest.name, flush=True)
            return dest
    raise RuntimeError("No matching Ubuntu package for " + dest.name)


def link_controls():
    # Equivalent to the Debian postinst alternatives, only inside our prefix.
    for f in (PREFIX / "usr/share/postgresql/16/extension").glob("*-3.control"):
        alias = f.with_name(f.name.replace("-3.control", ".control"))
        if not alias.exists():
            alias.symlink_to(f.name)


if __name__ == "__main__":
    os.umask(0o077)
    ARCHIVES.mkdir(exist_ok=True)
    PREFIX.mkdir(exist_ok=True)
    records = json.loads(LOCK.read_text())
    print(len(records), "packages", sum(r["size"] for r in records), "bytes", flush=True)
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        files = list(pool.map(download, records))
    for deb in files:
        subprocess.run(["dpkg-deb", "-x", str(deb), str(PREFIX)], check=True)
    link_controls()
    print("Extracted", len(files), "archives under", PREFIX)
