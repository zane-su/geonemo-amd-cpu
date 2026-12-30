"""Pull only the verified amd64 manifest and blobs for the upstream Milvus bundle."""

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest, sha256
from pathlib import Path

import httpx

BASE = Path(__file__).resolve().parents[1] / "local/geo"
OUT = BASE / "downloads/milvus"
IMAGE = "https://registry-1.docker.io/v2/milvusdb/milvus"
MANIFEST = "sha256:b9a5b6383c841d4b835ec348893f0d576df90066d7383b49939a50582ffa4aee"
AUTH = (
    "https://auth.docker.io/token?service=registry.docker.io&scope=repository:milvusdb/milvus:pull"
)


def ok(path, digest, size):
    if not path.exists() or path.stat().st_size != size:
        return False
    with path.open("rb") as f:
        return "sha256:" + file_digest(f, "sha256").hexdigest() == digest


def fetch(args):
    name, digest, size = args
    out = OUT / name
    if ok(out, digest, size):
        return
    if os.environ.get("CPU_OFFLINE") == "1":
        raise FileNotFoundError(f"Missing or corrupted: {out}")
    tmp = out.with_suffix(out.suffix + ".part")
    for i in range(10):
        try:
            with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(120, connect=20)) as c:
                token = c.get(AUTH).raise_for_status().json()["token"]
                headers = {"Authorization": "Bearer " + token, "Accept-Encoding": "identity"}
                done = tmp.stat().st_size if tmp.exists() else 0
                if done and done < size:
                    headers["Range"] = f"bytes={done}-"
                with c.stream("GET", IMAGE + "/blobs/" + digest, headers=headers) as r:
                    if r.status_code not in (200, 206):
                        raise RuntimeError("registry status " + str(r.status_code))
                    if r.status_code == 206 and not r.headers["content-range"].startswith(
                        f"bytes {done}-"
                    ):
                        raise RuntimeError("range mismatch")
                    with tmp.open("ab" if r.status_code == 206 else "wb") as f:
                        for chunk in r.iter_raw(524288):
                            f.write(chunk)
                if ok(tmp, digest, size):
                    tmp.replace(out)
                    print("SHA-256 OK", name, size, flush=True)
                    return
        except Exception as exc:
            print(
                name,
                i,
                type(exc).__name__,
                str(exc) if type(exc) is RuntimeError else "",
                flush=True,
            )
        time.sleep(min(30, 2**i))
    raise RuntimeError("failed " + name)


def main():
    os.umask(0o077)
    OUT.mkdir(exist_ok=True)
    f = OUT / "manifest.json"
    if not f.is_file():
        if os.environ.get("CPU_OFFLINE") == "1":
            raise FileNotFoundError(f)
        with httpx.Client(timeout=40) as c:
            token = c.get(AUTH).raise_for_status().json()["token"]
            r = c.get(
                IMAGE + "/manifests/" + MANIFEST,
                headers={
                    "Authorization": "Bearer " + token,
                    "Accept": "application/vnd.docker.distribution.manifest.v2+json",
                },
            )
            if "sha256:" + sha256(r.raise_for_status().content).hexdigest() != MANIFEST:
                raise ValueError("Manifest hash mismatch")
            f.write_bytes(r.content)
    if "sha256:" + sha256(f.read_bytes()).hexdigest() != MANIFEST:
        raise ValueError("Stored manifest hash mismatch")
    m = json.loads(f.read_bytes())
    blobs = [(f"layer{i:02d}.tgz", rec["digest"], rec["size"]) for i, rec in enumerate(m["layers"])]
    blobs.append(("config.json", m["config"]["digest"], m["config"]["size"]))
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, sorted(blobs, key=lambda t: -t[2])))
    print("Milvus 2.6.25", MANIFEST, "verified", len(blobs), "blobs")


if __name__ == "__main__":
    main()
