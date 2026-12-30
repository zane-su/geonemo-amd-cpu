"""Build and register verified SAFE manifests with the official Sentinel pack."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

from geonemo.client import CatalogIngestRequest
from geonemo.packs.sentinel.catalog import media_manifest_from_receipt
from geonemo.packs.sentinel.operations import _inventory_tree
from geonemo.packs.sentinel.state import canonical_json_sha256

from geo.settings import save

from . import BASE, COLLECTION, LOCKS, PRODUCTS


def record_id(safe):
    return (
        safe.name[:2].lower()
        + "-"
        + safe.name.split("_")[2 if safe.name.startswith("S2") else 4][:8]
    )


def verify_members(safe, manifest):
    files = []
    for entry in manifest.findall(".//{*}byteStream"):
        name = entry.find("{*}fileLocation").attrib["href"].removeprefix("./")
        path = safe / name
        if (
            path.is_symlink()
            or safe not in path.resolve().parents
            or path.stat().st_size != int(entry.attrib["size"])
        ):
            raise ValueError(f"Unexpected SAFE member {name}")
        checksum = entry.find("{*}checksum")
        name_algo = checksum.attrib["checksumName"].upper()
        algo = {"MD5": "md5", "SHA3-256": "sha3_256", "SHA-256": "sha256"}[name_algo]
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, algo).hexdigest() != checksum.text.lower():
                raise ValueError(f"File differs from SAFE {name}")
        files.append(name)
    if len(files) != len(set(files)) or not files:
        raise ValueError("Non-unique SAFE file references")
    return len(files)


def build(safe):
    radar = safe.name.startswith("S1")
    files, size, tree = _inventory_tree(safe, full=True)
    pinned = json.loads((LOCKS / "scenes.json").read_text()).get(record_id(safe))
    if pinned != dict(filename=safe.name, files=len(files), sha256=tree):
        raise ValueError(f"Product differs from pinned SAFE {safe.name}, {len(files)} files")
    xml = ET.parse(safe / "manifest.safe")
    verified_members = verify_members(safe, xml)
    coords = xml.find(".//{*}coordinates").text.replace(",", " ").split()
    ring = [[float(lon), float(lat)] for lat, lon in zip(coords[::2], coords[1::2], strict=True)]
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    dt = datetime.fromisoformat(xml.find(".//{*}startTime").text).replace(tzinfo=timezone.utc)
    if not radar:
        dt = datetime.fromisoformat(
            ET.parse(next(safe.glob("GRANULE/*/MTD_TL.xml"))).find(".//{*}SENSING_TIME").text
        )
    provider = "sentinel-1-grd" if radar else "sentinel-2-l2a"
    source = "Microsoft Planetary Computer" if radar else "Google Cloud Public Datasets"
    metadata = {
        "product:type": "GRD" if radar else "S2MSI2A",
        "product_name": safe.name,
        "provider_collection": provider,
        "platform": safe.name[:3],
        "filename": safe.name,
        "sensor": "Sentinel-1" if radar else "Sentinel-2",
        "modality": "sar" if radar else "multispectral",
        "provider": source,
        "source_checksum": tree,
        "safe_members_checked": verified_members,
    }
    inventory = canonical_json_sha256([{"path": f["path"], "bytes": f["bytes"]} for f in files])
    receipt = dict(
        verified=True,
        status="adopted",
        safe_name=safe.name,
        relative_path=safe.name,
        provider_collection=provider,
        provider_item_id=safe.stem,
        inventory_sha256=inventory,
        tree_sha256=tree,
        files=files,
        bytes=size,
        catalog={"metadata": metadata},
    )
    media = media_manifest_from_receipt(receipt, destination=PRODUCTS, media_root=PRODUCTS)
    if media is None or media.completeness != "complete-safe" or len(media.assets) != len(files):
        raise RuntimeError("Official Sentinel pack rejected SAFE")
    body = dict(
        id=record_id(safe),
        acquired_at=dt.isoformat(),
        text=f"{metadata['sensor']} {provider} Los Angeles Long Beach {dt.date()}",
        geometry={"type": "Polygon", "coordinates": [ring]},
        metadata=metadata,
        media=media.model_dump(mode="json"),
    )
    CatalogIngestRequest(collection=COLLECTION, records=(body,))
    save(BASE / "inventory" / (body["id"] + ".json"), body)
    print(
        "SAFE",
        body["id"],
        len(media.assets),
        "files",
        verified_members,
        "manifest-linked",
        size,
        "B",
        flush=True,
    )
    return body


def verify_sources(only=None):
    scenes = json.loads((LOCKS / "scenes.json").read_text())
    if only is not None and only not in scenes:
        raise ValueError("No matching SAFE")
    names = {scene["filename"] for rid, scene in scenes.items() if only is None or rid == only}
    sources = sorted(PRODUCTS / name for name in names)
    if only is None and {p.name for p in PRODUCTS.glob("*.SAFE")} != names:
        raise ValueError("Expected exactly the six pinned SAFE products")
    if any(p.is_symlink() or not p.is_dir() or p.resolve().parent != PRODUCTS for p in sources):
        raise ValueError("Missing or redirected SAFE product")
    (BASE / "inventory").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(build, sources))


def register():
    from .client import services

    records = verify_sources()
    if len(records) != 6:
        raise ValueError("Expected five S2 and one S1")
    with services() as api:
        existing = {c.name for c in api.catalog.list_collections()}
        if COLLECTION not in existing:
            body = CatalogIngestRequest(collection=COLLECTION, records=tuple(records))
            receipt = api.catalog.ingest(body, idempotency_key="maritime-amd-safe-202610-v1")
            if set(receipt.record_ids or ()) != {r["id"] for r in records}:
                raise RuntimeError("Partial catalog ingestion")
            save(BASE / "ingest.json", receipt.model_dump(mode="json"))
        for r in records:
            found = api.catalog.get_record(COLLECTION, r["id"])
            if (
                not found
                or found.metadata.get("source_checksum") != r["metadata"]["source_checksum"]
            ):
                raise RuntimeError("Catalog collision, existing collection left intact")
            print("Confirmed catalog record", r["id"], flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--register", action="store_true")
    parser.add_argument("--only")
    args = parser.parse_args()
    if args.register:
        register()
    else:
        verify_sources(args.only)
