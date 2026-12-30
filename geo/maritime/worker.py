"""Checksum-bound, offline Maritime CPU worker. No network inputs or arbitrary model paths."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import resource
import sys
import tempfile
from pathlib import Path
from time import monotonic

from geonemo.packs.maritime.vessel_detection.runtime_contract import (
    VesselWorkerInput,
    verified_assets,
)
from geonemo.packs.maritime.vessel_detection.runtime_profiles import PROFILES, S1, S2
from geonemo.packs.maritime.vessel_detection.runtime_result import build_result

from geo.settings import save

from . import BASE, COLLECTION, PACK, PRODUCTS, REVISION


def identity(s):
    """Digest of local source/lock manifest, not an NVIDIA image digest."""
    if s not in ("s1", "s2"):
        raise ValueError("Unknown worker")
    sources = [Path(__file__), Path(__file__).with_name(s + ".py"), BASE / (s + "-frozen.txt")]
    digest = hashlib.sha256(REVISION.encode())
    for f in sources:
        digest.update(f.name.encode() + b"\x00" + hashlib.sha256(f.read_bytes()).digest())
    for f in sorted((PACK / "vessel_detection").glob("runtime*.py")):
        digest.update(hashlib.sha256(f.read_bytes()).digest())
    return f"local-cpu/geonemo-maritime-{s}@sha256:{digest.hexdigest()}"


def main(work):
    os.umask(0o077)
    start = monotonic()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    request = VesselWorkerInput.model_validate_json((work / "request.json").read_bytes())
    profile = PROFILES[request.profile]
    s = "s1" if profile == S1 else "s2"
    if not (
        profile in (S1, S2)
        and request.source.collection == COLLECTION
        and work.name == request.run_id
    ):
        raise ValueError("Worker identity mismatch")
    product = PRODUCTS / request.source.canonical_product_name
    if (
        product.resolve().parent != PRODUCTS
        or product.is_symlink()
        or not product.name.endswith(".SAFE")
    ):
        raise ValueError("Unsupported product root")
    for line in (BASE / (s + "-frozen.txt")).read_text().splitlines():
        name, version = line.split("==")
        if importlib.metadata.version(name) != version:
            raise ValueError("Worker version mismatch " + name)
    os.environ["GEONEMO_VESSEL_WORKER_IMAGE"] = identity(s)
    paths = verified_assets(request, product)
    print(s, request.source.record_id, "verified assets", len(paths), flush=True)
    verified = monotonic()
    import torch

    torch.manual_seed(0)
    torch.set_num_threads(8)
    torch.set_num_interop_threads(1)
    if torch.cuda.is_available() or torch.version.cuda or torch.version.hip:
        raise RuntimeError("Expected isolated CPU runtime")
    if s == "s1":
        from .s1 import CPUModel, predict
    else:
        from .s2 import CPUModel, predict
    model = CPUModel(torch)
    loaded = monotonic()
    print("Loaded", profile.model, "state entries", model.keys, flush=True)
    with tempfile.TemporaryDirectory(prefix="compute-", dir=work) as tmp:
        scratch = Path(tmp)
        proposals, points = predict(model, request, paths, scratch)
        scratch_bytes = sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file())
    result = build_result(request, profile, proposals, points)
    result = result.model_copy(
        update={
            "limitations": result.limitations
            + (
                "LOCAL_CPU_FP32_ADAPTATION_NO_CUDA_PARITY_CLAIM",
                "CANDIDATE_COUNT_IS_NOT_A_UNIQUE_VESSEL_COUNT",
            )
        }
    )
    if not all(c.confidence >= 0.05 and not c.calibrated for c in result.detections):
        raise ValueError("Unexpected score")
    metrics = dict(
        run_id=request.run_id,
        source=request.source.record_id,
        candidates=result.total,
        profile=profile.name,
        device="cpu",
        dtype="float32",
        threads=torch.get_num_threads(),
        pytorch=torch.__version__,
        torchvision=importlib.metadata.version("torchvision"),
        worker=identity(s),
        checkpoint=profile.checkpoint_sha256,
        strict_state_entries=model.keys,
        verify_seconds=round(verified - start, 3),
        load_seconds=round(loaded - verified, 3),
        elapsed_seconds=round(monotonic() - start, 3),
        scratch_bytes=scratch_bytes,
        peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        **model.stats,
    )
    save(work / "metrics.json", metrics)
    save(work / "result.json", result.model_dump(mode="json"))
    print(json.dumps(metrics, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
