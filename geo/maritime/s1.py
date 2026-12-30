# SPDX-License-Identifier: Apache-2.0
# Adapted from NVIDIA GeoNeMo d7d7f93, packs/maritime/vessel_detection/runtime_inference.py.
# Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
"""Local FP32 evaluation of the upstream MIT-licensed CircleNet release.

Use real local hashes. This is not a protected NVIDIA container build or release.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import sys
import types
from time import monotonic

from . import BASE

DIR = BASE / "s1-model"
CONFIG_SHA = "473f5676362fea4823ccac3a2a55d7ea90afb49ad1c9a14d24cc14cd2b2324f3"
TENSOR_SHA = "6e7be13b0b6291cbc3d09b5e7cd4c54629ab055038728c272f78321e7f5a607c"


def check_bundle():
    from geonemo.packs.maritime.vessel_detection.runtime_s1_bundle import (
        SOURCE_CHECKPOINT_SHA256,
        SOURCE_CHECKPOINT_SIZE,
        SOURCE_TREE,
        _git_tree,
    )

    if _git_tree(DIR / "xview3") != SOURCE_TREE:
        raise ValueError("The pinned xView3 Git tree does not match")
    original = BASE / "xview3.pth"
    if original.stat().st_size != SOURCE_CHECKPOINT_SIZE:
        raise ValueError("Unexpected xView3 file size")
    for file, sha in [
        (original, SOURCE_CHECKPOINT_SHA256),
        (DIR / "model-config.json", CONFIG_SHA),
        (DIR / "model.safetensors", TENSOR_SHA),
    ]:
        with file.open("rb") as stream:
            if file.is_symlink() or hashlib.file_digest(stream, "sha256").hexdigest() != sha:
                raise ValueError("xView3 file changed: " + file.name)


class CPUModel:
    def __init__(self, torch):
        from hydra.utils import instantiate
        from omegaconf import OmegaConf
        from safetensors.torch import load_file

        check_bundle()
        self.torch = torch
        config = json.loads((DIR / "model-config.json").read_text())
        if (
            config["channels"] != ["vh", "vv"]
            or config["model"]["config"]["encoder"]["pretrained"] is not False
        ):
            raise ValueError("S1 runtime configuration changed")
        for name, root in (
            ("xview3", DIR / "xview3/xview3"),
            ("xview3.centernet", DIR / "xview3/xview3/centernet"),
        ):
            module = types.ModuleType(name)
            module.__path__ = [str(root)]
            sys.modules[name] = module
        sys.modules["xview3"].ignore_value = lambda: 255
        sys.path.insert(0, str(DIR / "xview3"))
        try:
            bboxer = importlib.import_module("xview3.centernet.bboxer")
            sys.modules[
                "xview3.centernet"
            ].MultilabelCircleNetCoder = bboxer.MultilabelCircleNetCoder
            model = instantiate(OmegaConf.create(config["model"]), _recursive_=False)
            state = load_file(str(DIR / "model.safetensors"), device="cpu")
            model.load_state_dict(state, strict=True)
            self.keys = len(state)
            self.model = model.eval().to("cpu")
            self.inference = importlib.import_module("xview3.centernet.models.inference")
        finally:
            sys.path.pop(0)
        self.stats = {}


def _cpu_tiler(inference, torch):
    """Scope the upstream GPU-to-host copy barrier to its one synchronous CPU loop.

    NVIDIA's tiled_inference clones the wrapped function to inject _PrePadded.
    Supply a separate function namespace in the same way. Do not reassign
    global torch.cuda functions, enable autocast, or change model inference.
    """
    original = inference.multilabel_centernet_tiled_inference.__wrapped__
    if torch.cuda.is_available() or torch.version.cuda is not None:
        raise ValueError("Synchronous transfer adapter requires a CPU build")

    def cpu_barrier():
        # Both source and destination live in synchronous host memory.
        return None

    cuda = types.SimpleNamespace(amp=torch.cuda.amp, synchronize=cpu_barrier)
    host = types.SimpleNamespace(**{**vars(torch), "cuda": cuda})
    work = types.FunctionType(
        original.__code__,
        {**original.__globals__, "torch": host},
        original.__name__,
        original.__defaults__,
        original.__closure__,
    )
    work.__kwdefaults__ = original.__kwdefaults__
    return types.SimpleNamespace(
        multilabel_centernet_tiled_inference=types.SimpleNamespace(__wrapped__=work)
    )


def predict(cpu, request, paths, scratch):
    import rasterio
    from geonemo.packs.maritime.vessel_detection.runtime_inference import S1_TILE_SIZE, S1_TILE_STEP
    from geonemo.packs.maritime.vessel_detection.runtime_postprocess import wgs84_points
    from geonemo.packs.maritime.vessel_detection.runtime_preprocessing import select_s1_assets
    from geonemo.packs.maritime.vessel_detection.runtime_s1_calibration import calibrate_grd
    from geonemo.packs.maritime.vessel_detection.runtime_s1_tiling import (
        normalized_image,
        tiled_inference,
    )

    selected = select_s1_assets(request, paths)
    start = monotonic()
    print("S1 paired GRD radiometric calibration", flush=True)
    hp, vp = calibrate_grd(selected, scratch / "calibrated")
    with rasterio.open(hp) as vh, rasterio.open(vp) as vv:
        image = normalized_image(vh, vv, scratch / "s1-network-input.f32")
        prepared = monotonic()
        cpu.stats.update(
            width=vh.width,
            height=vh.height,
            grid="native-grd",
            padded_shape=list(image.shape),
            tile_size=S1_TILE_SIZE,
            step=S1_TILE_STEP,
            prepare_seconds=round(prepared - start, 3),
        )
        print("S1 calibrated image", cpu.stats, flush=True)
        coder = cpu.inference.get_box_coder_from_model(cpu.model)
        output = tiled_inference(
            cpu.torch,
            _cpu_tiler(cpu.inference, cpu.torch),
            cpu.model,
            image,
            box_coder=coder,
            tile_size=S1_TILE_SIZE,
            tile_step=S1_TILE_STEP,
            fp16=False,
            accumulate_on_gpu=False,
            batch_size=1,
            channels_last=False,
        )
        constants = importlib.import_module("xview3.centernet.constants")
        decoded = coder.decode(
            objectness_map=output[constants.CENTERNET_OUTPUT_OBJECTNESS_MAP],
            is_vessel_map=output[constants.CENTERNET_OUTPUT_VESSEL_MAP],
            is_fishing_map=output[constants.CENTERNET_OUTPUT_FISHING_MAP],
            length_map=output[constants.CENTERNET_OUTPUT_SIZE],
            offset_map=output.get(constants.CENTERNET_OUTPUT_OFFSET),
            max_objects=min(50000, math.ceil(image.shape[0] * image.shape[1] / 4)),
            apply_activation=True,
        )
        keep = decoded.scores[0] >= 0.05
        centers = decoded.centers[0][keep].detach().float().cpu().numpy()
        scores = decoded.scores[0][keep]
        vessels = decoded.is_vessel[0][keep]
        fishing = decoded.is_fishing[0][keep]
        proposals = [
            dict(
                pixel_x=float(center[0]),
                pixel_y=float(center[1]),
                score=float(scores[i]),
                vessel_probability=float(vessels[i]),
                fishing_probability=float(fishing[i]),
                estimated_length_m=None,
                tile_id="merged",
            )
            for i, center in enumerate(centers)
        ]
        points = wgs84_points(proposals, vh)
        cpu.stats.update(
            graph_and_merge_seconds=round(monotonic() - prepared, 3),
            outside_native_grid=sum(
                not (0 <= x < vh.width and 0 <= y < vh.height) for x, y in centers
            ),
        )
        return proposals, points
