"""Convert an authenticated pinned Docker v2 manifest into a rootless local OCI bundle."""

import hashlib
import json
import os
import subprocess

from .settings import BASE

OUT = BASE / "downloads/milvus"
OCI = BASE / "cache/oci"
BUNDLE = BASE / "mv-bundle"
EXPECTED = "sha256:b9a5b6383c841d4b835ec348893f0d576df90066d7383b49939a50582ffa4aee"


def main():
    os.umask(0o077)
    store = OCI / "blobs/sha256"
    store.mkdir(exist_ok=True, parents=True)
    manifest = (OUT / "manifest.json").read_bytes()
    if "sha256:" + hashlib.sha256(manifest).hexdigest() != EXPECTED:
        raise RuntimeError("Milvus manifest mismatch")
    doc = json.loads(manifest)
    ctype = "application/vnd.oci.image."
    doc["mediaType"] = ctype + "manifest.v1+json"
    doc["config"]["mediaType"] = ctype + "config.v1+json"
    for i, part in enumerate([doc["config"], *doc["layers"]]):
        path = OUT / ("config.json" if not i else f"layer{i - 1:02d}.tgz")
        with path.open("rb") as f:
            if (
                path.stat().st_size != part["size"]
                or "sha256:" + hashlib.file_digest(f, "sha256").hexdigest() != part["digest"]
            ):
                raise RuntimeError(f"Incorrect layer: {path.name}")
        blob = store / part["digest"].split(":")[1]
        if not blob.exists():
            os.link(path, blob)
        if i:
            part["mediaType"] = ctype + "layer.v1.tar+gzip"
    v = json.dumps(doc).encode()
    digest = hashlib.sha256(v).hexdigest()
    (store / digest).write_bytes(v)
    (OCI / "oci-layout").write_text(json.dumps({"imageLayoutVersion": "1.0.0"}))
    (OCI / "index.json").write_text(
        json.dumps(
            dict(
                schemaVersion=2,
                manifests=[
                    dict(
                        mediaType=doc["mediaType"],
                        size=len(v),
                        digest="sha256:" + digest,
                        annotations={"org.opencontainers.image.ref.name": "geonemo"},
                    )
                ],
            )
        )
    )
    if not BUNDLE.exists():
        subprocess.run(
            [
                BASE / "umoci/usr/bin/umoci",
                "unpack",
                "--rootless",
                "--image",
                f"{OCI}:geonemo",
                BUNDLE,
            ],
            check=True,
        )
    if not (BUNDLE / "rootfs/milvus/bin/milvus").is_file():
        raise RuntimeError("Incomplete unpacked image")
    print("Verified and unpacked", EXPECTED)


if __name__ == "__main__":
    main()
