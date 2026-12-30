"""Pin the CPU table using the upstream generator and publish it exactly once."""

import hashlib
import json
import os
import re
import subprocess
import sys
import time

from . import runtime as rt
from .settings import BASE, DATA, DATASET, LOG, PY, RETRIEVAL, ROOT, SRC, basic, save

ART = BASE / "artifacts"
TABLE = DATA / "vectors/sentinel2"
GENERATOR = SRC / "packs/sentinel/examples/l1b-similarity/retrieval_config.py"


def configuration():
    verified = json.loads((ART / "table.json").read_text())
    if (
        hashlib.sha256((TABLE / "manifest.json").read_bytes()).hexdigest()
        != verified["manifest_sha256"]
    ):
        raise RuntimeError("Snapshot changed since publication")
    for part in verified["files"]:
        if (
            hashlib.sha256((TABLE / "parts" / part["file"]).read_bytes()).hexdigest()
            != part["sha256"]
        ):
            raise RuntimeError(f"Fragment changed: {part['file']}")
    cmd = [
        PY,
        "-B",
        GENERATOR,
        TABLE,
        "--dataset-id",
        DATASET,
        "--producer-revision",
        verified["producer_revision"],
        "--milvus-uri",
        "http://127.0.0.1:19530",
        "--artifact-root",
        DATA / "state/retrieval/artifacts",
    ]
    x = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=basic(), check=True)
    conf = json.loads(x.stdout)
    if conf["datasets"][0]["index_type"] != "FLAT":
        raise ValueError("Unexpected GPU indexing request")
    ids = dict(re.findall(r"(?m)^(space_id|profile_id)\s+(\S+)", x.stderr))
    if set(ids) != {"space_id", "profile_id"}:
        raise RuntimeError(x.stderr[:480])
    current = json.loads(RETRIEVAL.read_text()) if RETRIEVAL.is_file() else None
    if current is not None and current != conf:
        raise RuntimeError("An existing retrieval contract differs. Refusing to overwrite it.")
    if current != conf:
        save(RETRIEVAL, conf)
    save(
        ART / "space.json",
        dict(ids, dataset=DATASET, index="FLAT", manifest_sha256=verified["manifest_sha256"]),
    )
    print(x.stderr.strip(), flush=True)
    return ids["space_id"]


def run_cli(*args, optional=False):
    name = args[1]
    path = LOG / (name + ".log")
    with path.open("a") as log:
        x = subprocess.run(
            [sys.executable, "-B", "-m", "geo.runtime", "admin", *args],
            cwd=ROOT,
            env=basic(),
            text=True,
            stdout=subprocess.PIPE,
            stderr=log,
        )
        log.write(x.stdout)
    if x.returncode:
        if optional and any(
            v in path.read_text()[-2600:].lower()
            for v in ("not_found", "not found", "not provisioned", "does not exist")
        ):
            return {}
        raise RuntimeError(f"{name} returned {x.returncode}. Check {path}")
    try:
        result = json.loads(x.stdout.splitlines()[-1])
    except (ValueError, IndexError):
        if name == "dataset-status":
            raise
        result = {}
    print(name, result.get("state", "OK") if isinstance(result, dict) else "OK", flush=True)
    return result


def activate():
    space = configuration()
    rt.start("postgres")
    rt.start("milvus")
    run_cli("database", "migrate-retrieval")
    if rt.pid("api") and not rt.processes("api"):
        rt.stop("api")
    for name in ("retrieval", "api", "gkb", "mcp", "retention", "maintenance", "monitor"):
        rt.start(name)
    if (BASE / "current-ui/.amd-ready").is_file():
        rt.start("console")
    return space


def ingest(space, run=run_cli, *, dataset=DATASET, output=ART / "dataset.json"):
    def check():
        return run("retrieval", "dataset-status", dataset)

    status = run("retrieval", "dataset-status", dataset, optional=True)
    if status.get("state") != "ready":
        run("retrieval", "dataset-provision", dataset, dataset, space)
        state = check().get("state")
        if state == "importing":
            run("retrieval", "dataset-import", dataset)
        elif state not in ("building", "compacting"):
            raise RuntimeError(f"Unexpected dataset state: {state}")
        run("retrieval", "dataset-build", dataset)
        deadline = time.monotonic() + 360
        while (status := check()).get("state") != "ready":
            if time.monotonic() >= deadline or status.get("state") == "failed":
                raise RuntimeError("Dataset is not ready. Check local/geo/logs/dataset-status.log")
            time.sleep(4)
    if (
        status["dataset_id"] != dataset
        or status["space_id"] != space
        or status["vectors"] != status["expected_vectors"]
        or status["index_type"] != "FLAT"
    ):
        raise RuntimeError("Provisioned dataset does not match the pinned space")
    save(output, status)
    print(f"{dataset} ready", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    arg = sys.argv[1] if len(sys.argv) > 1 else "publish"
    if arg == "configure":
        configuration()
    elif arg == "activate":
        activate()
    elif arg == "ingest":
        ingest(configuration())
    elif arg == "publish":
        ingest(activate())
    else:
        raise SystemExit("Invalid action")
