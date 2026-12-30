"""Local transport for GeoNeMo's immutable worker input and v1 result contract."""

from __future__ import annotations

import json
import os
import re
import subprocess
import uuid
from time import monotonic
from types import SimpleNamespace

from geonemo.client import CollectionRecordRef
from geonemo.packs.maritime.client.vessel_detection import VesselDetectionResult, VesselSensor
from geonemo.packs.maritime.vessel_detection.controller import ProductionVesselController
from geonemo.packs.maritime.vessel_detection.jobs import (
    SdkNeMoPlatformVesselJobsClient,
    VesselExpectedProfile,
    VesselJobProfile,
)
from geonemo.packs.maritime.vessel_detection.runtime_contract import VesselWorkerInput
from geonemo.packs.maritime.vessel_detection.runtime_profiles import S1, S2
from geonemo.packs.sentinel.resolver import ManifestCollectionResolver

from geo.settings import basic, save

from . import BASE, COLLECTION, PRODUCTS, ROOT
from .worker import identity

RUNS = BASE / "runs"


def sensor_name(sensor):
    return "s1" if sensor is VesselSensor.SENTINEL_1 else "s2"


def worker_env(work):
    env = basic()
    env.update(
        HOME=str(work),
        TMPDIR=str(work),
        MPLCONFIGDIR=str(work / "mpl"),
        WANDB_MODE="disabled",
        WANDB_DISABLED="true",
        WANDB_SILENT="true",
        HF_HUB_OFFLINE="1",
        PYTHONNOUSERSITE="1",
        GDAL_NUM_THREADS="1",
        OPJ_NUM_THREADS="1",
        OMP_NUM_THREADS="8",
        MKL_NUM_THREADS="8",
        PYTHONPATH=":".join(
            map(str, [ROOT, ROOT / "geonemo/contracts/client/src", ROOT / "geonemo/core/compat"])
        ),
    )
    return env


class Worker:
    def __init__(self, store=None):
        self.store = store

    def expected_profile(self, sensor):
        p = S1 if sensor is VesselSensor.SENTINEL_1 else S2
        return VesselExpectedProfile(
            p.preprocessing,
            p.model,
            p.model_revision,
            p.checkpoint_sha256,
            identity(sensor_name(sensor)),
        )

    def infer(self, run_id, manifest):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}", run_id):
            raise ValueError("Unexpected run ID")
        if manifest.source.collection != COLLECTION:
            raise ValueError("Only the registered Maritime SAFE sample is enabled")
        name = sensor_name(manifest.sensor)
        p = S1 if name == "s1" else S2
        work = RUNS / run_id
        work.mkdir(parents=True, mode=0o700, exist_ok=False)
        expected = self.expected_profile(manifest.sensor)
        profile = VesselJobProfile(sensor=manifest.sensor, name=p.name, image=expected.worker_image)
        request = SdkNeMoPlatformVesselJobsClient._input_request(run_id, manifest, profile)
        checked = VesselWorkerInput.model_validate(request)
        save(work / "request.json", checked.model_dump(mode="json"))
        python = BASE / f"{name}-venv/bin/python"
        start = monotonic()
        with (work / "worker.log").open("wb") as log:
            with subprocess.Popen(
                [python, "-Bu", "-m", "geo.maritime.worker", work],
                env=worker_env(work),
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            ) as proc:
                try:
                    while True:
                        try:
                            status = proc.wait(timeout=4)
                            break
                        except subprocess.TimeoutExpired:
                            if monotonic() - start > 10800:
                                raise TimeoutError("Local worker exceeded its time budget")
                            if (
                                self.store
                                and self.store.get_run(
                                    run_id, project_id="default"
                                ).cancel_requested
                            ):
                                raise InterruptedError("Local job cancelled")
                except BaseException:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    raise
        if status:
            raise RuntimeError(f"{run_id}: worker failed (exit {status})")
        result = VesselDetectionResult.model_validate_json((work / "result.json").read_bytes())
        run = SimpleNamespace(id=run_id, sensor=manifest.sensor, source=manifest.source)
        ProductionVesselController.validate_result(
            SimpleNamespace(jobs=self), SimpleNamespace(run=run), result, manifest
        )
        if not {"LOCAL_CPU_FP32_ADAPTATION_NO_CUDA_PARITY_CLAIM"} <= set(result.limitations):
            raise ValueError("Missing local provenance")
        return result


def resolve_local(record_id):
    """Run the pack's resolver against the exact local catalog receipt."""
    from geonemo.knowledge.collection_metadata import MEDIA_ASSETS_FIELD

    if not re.fullmatch(r"s[12]-[0-9]{8}", record_id):
        raise ValueError("Bad record ID")
    record = json.loads((BASE / "inventory" / (record_id + ".json")).read_text())
    source = CollectionRecordRef(collection=COLLECTION, record_id=record_id)
    item = SimpleNamespace(id=record_id, payload={MEDIA_ASSETS_FIELD: record["media"]})
    reader = SimpleNamespace(get_records=lambda ids: [item] if item.id in ids else [])
    runtime = SimpleNamespace(
        settings=SimpleNamespace(
            media_gateway_enabled=True,
            media_roots=[PRODUCTS],
            max_media_source_bytes=100_000_000,
            max_manifest_media_source_bytes=2**30,
        ),
        catalog_for_collection=lambda name: reader,
    )
    sensor = VesselSensor.SENTINEL_1 if record_id.startswith("s1-") else VesselSensor.SENTINEL_2
    return ManifestCollectionResolver(runtime).resolve(sensor, source)


def offline(record_id):
    """Independent offline verification against the same inventory before API comparison."""
    manifest = resolve_local(record_id)
    run_id = f"offline-{record_id}-{uuid.uuid4().hex[:8]}"
    print(run_id, flush=True)
    result = Worker().infer(run_id, manifest)
    print("OFFLINE validated", run_id, result.total, flush=True)


if __name__ == "__main__":
    import sys

    os.umask(0o077)
    offline(sys.argv[1])
