"""Complete the local public five-scene sample in an independent directory."""

import base64
import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from geo import fetch_safe

from . import BASE, LOCKS, PRODUCTS


def items(source: Path):
    listing = BASE / (source.name + ".json")
    prefix = "L2/tiles/11/S/LT/" + source.name + "/"
    if not listing.exists():
        data = [
            {k: item[k] for k in ("name", "size", "generation", "md5Hash")}
            for item in fetch_safe.retry_list(prefix)
            if not item["name"].endswith("/")
        ]
        listing.write_text(json.dumps(data, indent=1))
    rows = json.loads(listing.read_text())
    for item in rows:
        name = item["name"]
        if not name.startswith(prefix) or ".." in Path(name).parts or "\\" in name:
            raise ValueError("Unexpected product path")
        relative = name.removeprefix("L2/tiles/11/S/LT/")
        yield dict(
            path=relative,
            size=int(item["size"]),
            url=fetch_safe.official.FILE_URL
            + quote(name)
            + "?generation="
            + str(int(item["generation"])),
            md5=base64.b64decode(item["md5Hash"], validate=True).hex(),
        )


def obtain(row):
    path = PRODUCTS / row["path"]
    shared = fetch_safe.BASE / "data/safe" / row["path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or PRODUCTS.resolve() not in path.resolve().parents:
        raise ValueError("Destination must stay under the maritime data root")
    if not path.exists() and shared.is_file() and not shared.is_symlink():
        if fetch_safe.digest(shared)[0] != row["md5"]:
            raise ValueError(f"Existing SAFE cache differs from Google manifest: {path.name}")
        shutil.copyfile(shared, path)
    fetch_safe.fetch(row)
    if path.stat().st_size != row["size"] or fetch_safe.digest(path)[0] != row["md5"]:
        raise ValueError(f"Corrupt file {path.name}")


def main():
    os.umask(0o077)
    BASE.mkdir(exist_ok=True)
    records = json.loads((LOCKS / "scenes.json").read_text())
    sources = [PRODUCTS / v["filename"] for k, v in records.items() if k.startswith("s2-")]
    if len(sources) != 5:
        raise ValueError("Missing pinned S2 products")
    fetch_safe.OUT = PRODUCTS
    for source in sources:
        rows = list(items(source))
        if len(set(r["path"] for r in rows)) != len(rows) or len(rows) != 95:
            raise ValueError("Unexpected SAFE listing")
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(obtain, rows))
        print("VERIFIED", source.name, len(rows), sum(row["size"] for row in rows), flush=True)


if __name__ == "__main__":
    main()
