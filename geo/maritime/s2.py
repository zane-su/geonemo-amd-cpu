# SPDX-License-Identifier: Apache-2.0
# Adapted from NVIDIA GeoNeMo d7d7f93, packs/maritime/vessel_detection/runtime_s2_model.py.
# Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
"""Run the pinned rslearn graph in FP32 on CPU using the official prepared-band path."""

from pathlib import Path
from tempfile import TemporaryDirectory

from geonemo.packs.maritime.vessel_detection import runtime_s2_allenai as allenai
from geonemo.packs.maritime.vessel_detection.runtime_profiles import S2_BANDS
from geonemo.packs.maritime.vessel_detection.runtime_s2_model import InitializedS2Model
from geonemo.packs.maritime.vessel_detection.runtime_seam import merge_crop_predictions

from . import BASE


class CPUModel(InitializedS2Model):
    def __init__(self, torch):
        from geonemo.packs.maritime.vessel_detection.runtime_s2_data import PreparedBandDataset
        from rslearn.arg_parser import RslearnArgumentParser
        from rslearn.lightning_cli import RslearnLightningCLI
        from rslearn.train.data_module import RslearnDataModule
        from rslearn.train.lightning_module import RslearnLightningModule
        from rslearn.train.model_context import ModelContext
        from rslearn.train.prediction_writer import PendingCropOutput

        self.torch = torch
        self._dataset_class = PreparedBandDataset
        self._context_class = ModelContext
        self._pending_class = PendingCropOutput
        # Worker process is short lived. Only relocate the reviewed, hash-checked file.
        allenai.CHECKPOINT = BASE / "best.ckpt"
        payload = allenai._verify_checkpoint(torch)
        with TemporaryDirectory(prefix="s2-cpu-") as tmp:
            root = Path(tmp)
            config, _ = allenai._configs(root, {band: root / f"{band}.tif" for band in S2_BANDS})
            cli = RslearnLightningCLI(
                model_class=RslearnLightningModule,
                datamodule_class=RslearnDataModule,
                args=[
                    "--config",
                    str(config),
                    "--data.init_args.path",
                    str(root),
                    "--trainer.accelerator",
                    "cpu",
                    "--trainer.devices",
                    "1",
                    "--trainer.logger",
                    "false",
                    "--trainer.default_root_dir",
                    str(root),
                ],
                run=False,
                subclass_mode_model=True,
                subclass_mode_data=True,
                save_config_kwargs={"overwrite": True},
                parser_class=RslearnArgumentParser,
            )
        self.task = cli.datamodule.task
        self.split_config = cli.datamodule.split_configs["predict"]
        if cli.model.task is not self.task or self.task.tasks["detect"].score_threshold != 0.05:
            raise ValueError("S2 task link or detector threshold changed")
        cli.model.load_state_dict(payload["state_dict"], strict=True)
        self.keys = len(payload["state_dict"])
        self.model = cli.model.eval().to("cpu")
        self.gpu_transforms = None
        self.stats = {}

    def _predict_dataset(self, dataset, origin, *, check_cancel=None):
        pending = []
        batch_size = 8
        self.stats = {
            "crops": len(dataset),
            "batch_size": batch_size,
            "overlap": 51,
            "crop_size": 512,
        }
        try:
            with self.torch.inference_mode():
                for start in range(0, len(dataset), batch_size):
                    if check_cancel is not None:
                        check_cancel()
                    samples = [
                        dataset[i] for i in range(start, min(start + batch_size, len(dataset)))
                    ]
                    metadatas = [sample[2] for sample in samples]
                    output = self.model(
                        self._context_class(
                            inputs=[sample[0] for sample in samples], metadatas=metadatas
                        )
                    )
                    for prediction, metadata in zip(output.outputs, metadatas, strict=True):
                        features = self.task.process_output(prediction, metadata)["detect"]
                        pending.append(self._pending_class(metadata.crop_bounds, features))
                    if start % 32 == 0 or len(pending) == len(dataset):
                        print(f"S2 crops {len(pending)}/{len(dataset)}", flush=True)
            merged = merge_crop_predictions(pending, seam_tolerance_px=3.0, iou_threshold=0.5)
            self.stats.update(
                proposals_before_seam=sum(len(o.output) for o in pending),
                proposals_after_seam=len(merged),
            )
            return [
                dict(
                    pixel_x=float(int(f.geometry.shp.centroid.x) - origin[0]),
                    pixel_y=float(int(f.geometry.shp.centroid.y) - origin[1]),
                    score=float(f.properties["score"]),
                    tile_id="merged",
                )
                for f in merged
            ]
        finally:
            dataset.close()


def predict(model, request, paths, scratch):
    from time import monotonic

    import rasterio
    from geonemo.packs.maritime.vessel_detection.runtime_postprocess import (
        deduplicate_cross_tile,
        wgs84_points,
    )
    from geonemo.packs.maritime.vessel_detection.runtime_preprocessing import prepare_s2_inputs

    t = monotonic()
    inputs, metadata = prepare_s2_inputs(request, paths, scratch / "aligned")
    print("S2 prepared native B02 grid", metadata, flush=True)
    prepared = monotonic()
    proposals = deduplicate_cross_tile(model.predict(inputs))
    with rasterio.open(inputs["B02"]) as reference:
        points = wgs84_points(proposals, reference)
        model.stats.update(width=reference.width, height=reference.height, grid=str(reference.crs))
    model.stats.update(
        prepare_seconds=round(prepared - t, 3),
        graph_and_merge_seconds=round(monotonic() - prepared, 3),
    )
    return proposals, points
