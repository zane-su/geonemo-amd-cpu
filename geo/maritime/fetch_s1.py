"""Reassemble a single public Planetary Computer GRD by its original SAFE member paths."""

from __future__ import annotations

import hashlib
import os
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from . import PRODUCTS

ITEM = "S1C_IW_GRDH_1SDV_20261020T135137_20261020T135202_009969_013E10"
SOURCE = (
    "https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-1-grd/items/" + ITEM
)
PREFIX = (
    "https://sentinel1euwest.blob.core.windows.net/s1-grd/GRD/2026/10/20/IW/DV/" + ITEM + "_C93C/"
)
SAS_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-1-grd"
DIRECTORY = PRODUCTS / (ITEM + "_C93C.SAFE")


def hash_md5(path: Path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "md5").hexdigest()


def run():
    os.umask(0o077)
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=httpx.Timeout(110, connect=25), follow_redirects=False) as client:
        item = client.get(SOURCE).raise_for_status().json()
        if (
            item["id"] != ITEM
            or item["assets"]["safe-manifest"]["href"] != PREFIX + "manifest.safe"
        ):
            raise RuntimeError("STAC source changed")
        token = client.get(SAS_URL).raise_for_status().json()["token"].lstrip("?")

        def download(remote, target, size=None, digest=None):
            if target.exists() and size is not None:
                if target.stat().st_size != size or hash_md5(target) != digest:
                    raise ValueError("Existing member does not match its manifest")
                return
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(target.suffix + ".partial")
            for attempt in range(5):
                position = partial.stat().st_size if partial.exists() else 0
                if size and position >= size:
                    position = 0
                headers = {"Range": f"bytes={position}-"} if position else {}
                try:
                    with client.stream(
                        "GET", PREFIX + remote + "?" + token, headers=headers
                    ) as resp:
                        if resp.status_code not in (200, 206):
                            if resp.status_code == 404:
                                raise RuntimeError("Missing provider asset " + remote)
                            raise OSError("Blob unavailable")
                        append = resp.status_code == 206 and position > 0
                        if append and not resp.headers.get("Content-Range", "").startswith(
                            f"bytes {position}-"
                        ):
                            raise OSError("Invalid provider byte range")
                        with partial.open("ab" if append else "wb") as stream:
                            for block in resp.iter_bytes(1024 * 512):
                                stream.write(block)
                    if size is not None and (
                        partial.stat().st_size != size or hash_md5(partial) != digest
                    ):
                        raise RuntimeError(
                            f"SAFE identity mismatch for {remote}, got {partial.stat().st_size}, expected {size}"
                        )
                    if not size and target.exists() and target.read_bytes() != partial.read_bytes():
                        raise RuntimeError("Source manifest changed")
                    partial.replace(target)
                    print("OK", remote, target.stat().st_size, flush=True)
                    return
                except (httpx.HTTPError, OSError):
                    time.sleep(2**attempt)
            raise RuntimeError("Unable to transfer " + remote)

        manifest = DIRECTORY / "manifest.safe"
        download("manifest.safe", manifest)
        if b"<!DOCTYPE" in manifest.read_bytes().upper():
            raise ValueError("Invalid XML")
        files = []
        for entry in ET.parse(manifest).findall(".//{*}byteStream"):
            name = entry.find("{*}fileLocation").attrib["href"].removeprefix("./")
            if not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", name) or ".." in name:
                raise ValueError("Invalid member name")
            pol = re.search(r"-iw-grd-(v[vh])-", name)
            mapped = Path(name)
            if pol:
                prefix = mapped.name.split("s1c-iw-grd-")[0]
                mapped = mapped.with_name(prefix + "iw-" + pol[1] + mapped.suffix)
            files.append(
                (
                    mapped.as_posix(),
                    DIRECTORY / name,
                    int(entry.attrib["size"]),
                    entry.findtext("{*}checksum").lower(),
                )
            )
        if len(files) != 13:
            raise ValueError("GRD inventory changed")
        files.sort(key=lambda r: -r[2])
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(download, *f) for f in files]
            for future in futures:
                future.result()
        print("VERIFIED", DIRECTORY.name, len(files), sum(f[2] for f in files), flush=True)


if __name__ == "__main__":
    try:
        run()
    except httpx.HTTPError as e:
        raise SystemExit(
            "Public Planetary Computer metadata request failed: " + type(e).__name__
        ) from None
