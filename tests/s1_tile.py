"""Use a single real Sentinel-1 tile to check the CPU CircleNet execution path.

This check intentionally stops before scene-wide merging and geolocation. It
does not produce a vessel report or estimate a full-scene candidate count.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from geo.maritime import BASE, PRODUCTS, ROOT
from geo.settings import save

RECORD = "s1-20261020"


def prepare():
    from geonemo.packs.maritime.vessel_detection.jobs import (
        SdkNeMoPlatformVesselJobsClient,
        VesselJobProfile,
    )
    from geonemo.packs.maritime.vessel_detection.runtime_profiles import S1

    from geo.maritime.dispatch import Worker, resolve_local, worker_env

    src = resolve_local(RECORD)
    expected = Worker().expected_profile(src.sensor)
    profile = VesselJobProfile(sensor=src.sensor, name=S1.name, image=expected.worker_image)
    with tempfile.TemporaryDirectory(prefix="s1-smoke-", dir=BASE) as d:
        work = Path(d)
        request = SdkNeMoPlatformVesselJobsClient._input_request(work.name, src, profile)
        save(work / "request.json", request)
        subprocess.run(
            [BASE / "s1-venv/bin/python", "-Bu", "-m", "tests.s1_tile", d],
            cwd=ROOT,
            env=worker_env(work),
            check=True,
        )


def forward(work):
    import numpy as np
    import rasterio
    import torch
    from geonemo.packs.maritime.vessel_detection.runtime_contract import (
        VesselWorkerInput,
        verified_assets,
    )
    from geonemo.packs.maritime.vessel_detection.runtime_inference import S1_TILE_SIZE, S1_TILE_STEP
    from geonemo.packs.maritime.vessel_detection.runtime_preprocessing import select_s1_assets
    from geonemo.packs.maritime.vessel_detection.runtime_s1_calibration import calibrate_grd
    from geonemo.packs.maritime.vessel_detection.runtime_s1_tiling import (
        normalized_image,
        tiled_inference,
    )

    from geo.maritime.s1 import CPUModel, _cpu_tiler
    from geo.maritime.worker import identity

    assert work.parent == BASE and work.name.startswith("s1-smoke-")
    assert not (torch.cuda.is_available() or torch.version.cuda or torch.version.hip)
    torch.manual_seed(0)
    torch.set_num_threads(8)
    torch.set_num_interop_threads(1)
    os.environ["GEONEMO_VESSEL_WORKER_IMAGE"] = identity("s1")
    request = VesselWorkerInput.model_validate_json((work / "request.json").read_bytes())
    assert request.source.record_id == RECORD and request.run_id == work.name
    paths = verified_assets(request, PRODUCTS / request.source.canonical_product_name)
    selected = select_s1_assets(request, paths)
    hp, vp = calibrate_grd(selected, work / "calibrated")
    n = S1_TILE_SIZE
    with rasterio.open(hp) as vh, rasterio.open(vp) as vv:
        image = normalized_image(vh, vv, work / "normalized.f32")
        # Use an interior native-grid tile and the same overlap as the scene worker.
        row = vh.height // 2 // S1_TILE_STEP * S1_TILE_STEP
        col = vh.width // 2 // S1_TILE_STEP * S1_TILE_STEP
        tile = np.array(image[row : row + n, col : col + n], copy=True)
        del image
    assert tile.shape == (n, n, 2) and np.isfinite(tile).all()
    assert np.std(tile[:, :, 0]) > 0 and np.std(tile[:, :, 1]) > 0
    cpu = CPUModel(torch)
    coder = cpu.inference.get_box_coder_from_model(cpu.model)
    output = tiled_inference(
        torch,
        _cpu_tiler(cpu.inference, torch),
        cpu.model,
        tile,
        box_coder=coder,
        tile_size=n,
        tile_step=S1_TILE_STEP,
        fp16=False,
        accumulate_on_gpu=False,
        batch_size=1,
        channels_last=False,
    )
    assert len(output) >= 4
    for tensor in output.values():
        assert tensor.device.type == "cpu" and tensor.dtype == torch.float32
        assert tensor.numel() > 0 and torch.isfinite(tensor).all()
    report = dict(
        record=RECORD,
        sensor="S1",
        tile_origin_rc=[row, col],
        shape=list(tile.shape),
        strict_state_entries=cpu.keys,
        device="cpu",
        dtype="float32",
        finite_output_maps=len(output),
        full_scene=False,
    )
    save(BASE / "s1-tile-check.json", report)
    print(report)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run under normal Python without -O")
    os.umask(0o077)
    if len(sys.argv) == 1:
        prepare()
    else:
        forward(Path(sys.argv[1]))
