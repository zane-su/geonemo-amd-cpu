"""Clay v1.5 FP32 inference on the CPU, without importing CUDA libraries."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from time import monotonic

from .sentinel import BANDS, CACHE, DAYS, SIZE, sha
from .settings import BASE, DATA, REV, save

os.environ["CUGEO_PIPELINE_CLAY_DIR"] = str(BASE / "models")
os.environ["HF_HUB_OFFLINE"] = "1"
sys.path.insert(0, str(BASE / "src/claymodel"))
import clay_embed as clay
import numpy as np
import torch
from safe import sensing_timestamp

ART = BASE / "artifacts"
OUTPUT = DATA / "clay"
CONTRACT = dict(
    version=1,
    model_repo=clay.CLAY_HF_REPO,
    model_file=clay.CLAY_HF_FILE,
    sensor="sentinel-2-l2a",
    preprocessing="clay-v1.5-cog-dn-native-grid-bilinear-v1",
    precision="fp32",
    encoder_impl="pytorch",
    chip_size=128,
    vector_dim=1024,
    vector_normalization="l2",
)


def load_inputs():
    inputs = {}
    for d in DAYS:
        p = CACHE / f"{d}.npy"
        info = json.loads((CACHE / f"{d}.json").read_text())
        report = info["report"]
        if (
            report["sha256"] != sha(p)
            or tuple(report["bands"]) != BANDS
            or report["day"] != d
            or len(info["records"]) != 182
            or any(x["sensing_time"][:10] != d for x in info["records"])
        ):
            raise ValueError(f"Recheck inputs for {d}")
        data = np.load(p, mmap_mode="c", allow_pickle=False)
        assert data.shape == (182, SIZE, SIZE, 10) and data.dtype == np.float32
        inputs[d] = (data, info["records"], report["sha256"])
    return inputs


def load(threads):
    if torch.version.hip is not None or torch.version.cuda is not None:
        raise RuntimeError("Use the CPU-only torch wheel in local/geo/cpu")
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    p = BASE / "models" / clay.CLAY_HF_FILE
    if not p.exists():
        p.parent.mkdir(exist_ok=True)
        os.link(p.parent.parent / p.name, p)
    model = clay.ClayEncoder(chip_size=SIZE, device="cpu", impl="pytorch", precision="fp32")
    model.load()  # upstream validates the entire pinned checkpoint before torch.load
    torch.set_float32_matmul_precision("highest")
    assert all(
        t.device.type == "cpu" and t.dtype == torch.float32 for t in model._encoder.parameters()
    )
    assert not model._encoder.training
    print(
        "Clay",
        clay.CLAY_HF_REVISION,
        "torch",
        torch.__version__,
        threads,
        "threads",
        flush=True,
    )
    return model


def norm_error(v):
    if v.dtype != np.float32 or v.ndim != 2 or v.shape[1] != 1024 or not np.isfinite(v).all():
        raise ValueError("Non-finite or malformed embeddings")
    err = float(np.abs(np.linalg.norm(v.astype(np.float64), axis=1) - 1).max())
    if err > 2e-6:
        raise ValueError("Vectors must have unit L2 norm")
    return err


@torch.inference_mode()
def encode(model, samples):
    pixels, rows = zip(*samples)
    times = [
        sensing_timestamp(r["sensing_time"]).replace(minute=0, second=0, microsecond=0).isoformat()
        for r in rows
    ]
    # Historical method names. torch.from_dlpack receives CPU NumPy arrays.
    cube = model.prepare_cuda_batch(
        list(pixels),
        times=[clay.time_encoding(t) for t in times],
        latlons=[clay.latlon_encoding(r["center_lat"], r["center_lon"]) for r in rows],
        gsds=[r["gsd"] for r in rows],
    )
    assert cube["pixels"].shape == (len(rows), 10, 128, 128)
    assert all(t.device.type == "cpu" for t in cube.values())
    v = model.encode_cuda_batch(cube).contiguous().numpy()
    norm_error(v)
    return v


def smoke(model, inputs, batch):
    def position(n, r, c):
        return n, next(
            i
            for i, row in enumerate(inputs[DAYS[n]][1])
            if (r, c) == (row["chip_row"], row["chip_col"])
        )

    chosen = [
        position(0, 7296, 9472),
        position(2, 7040, 9472),
        position(4, 7296, 9344),
        position(2, 7040, 9344),
        (0, 0),
        (0, 13),
        (0, 168),
        (0, 181),
        (1, 0),
        (1, 181),
        (2, 13),
        (2, 168),
        (3, 0),
        (3, 181),
        (4, 13),
        (4, 168),
    ]
    assert len(set(chosen)) == 16
    pairs = [(inputs[DAYS[n]][0][i], inputs[DAYS[n]][1][i]) for n, i in chosen]
    start = monotonic()
    vecs = np.concatenate([encode(model, pairs[i : i + batch]) for i in range(0, 16, batch)])
    one = encode(model, pairs[:1])[0]
    delta = float(np.max(np.abs(one - vecs[0])))
    cosine = float(np.dot(one.astype(float), vecs[0].astype(float)))
    if delta > 5e-5 or abs(cosine - 1) > 2e-6:
        raise ValueError("Inconsistent CPU batch inference")
    report = dict(
        chips=[
            dict(
                id=r["chip_id"],
                day=r["sensing_time"][:10],
                input_sha256=hashlib.sha256(p).hexdigest(),
                vector_sha256=hashlib.sha256(v).hexdigest(),
            )
            for (p, r), v in zip(pairs, vecs)
        ],
        single_vs_batch_max_abs=delta,
        single_vs_batch_cosine=cosine,
        norm_error=norm_error(vecs),
        seconds=round(monotonic() - start, 3),
    )
    save(ART / "clay-16.json", report)
    print("16-chip verification", delta, cosine, report["seconds"], "s", flush=True)
    return {p["chip_id"]: v for (_, p), v in zip(pairs, vecs)}


def run(args):
    os.umask(0o077)
    OUTPUT.mkdir(exist_ok=True)
    start = monotonic()
    inputs = load_inputs()
    model = load(args.threads)
    load_time = monotonic() - start
    ref = smoke(model, inputs, args.batch)
    if args.smoke:
        return
    reports = []
    for d, (data, rows, digest) in inputs.items():
        p = OUTPUT / f"{d}.npy"
        desc = p.with_suffix(".json")
        identity = dict(
            day=d,
            input_sha256=digest,
            rows_sha256=sha(CACHE / f"{d}.json"),
            contract=CONTRACT,
            weights=clay.CLAY_CHECKPOINT_SHA256,
            torch=torch.__version__,
            threads=args.threads,
            encoder=sha(Path(__file__)),
            upstream=REV,
            batch=args.batch,
        )
        if p.exists() and desc.exists():
            info = json.loads(desc.read_text())
            if info["recipe"] == identity and sha(p) == info["sha256"]:
                reports.append(info)
                print("Verified cached vectors", d, flush=True)
                continue
            raise RuntimeError(
                f"Different CPU run already exists for {d}. Keep it and use a separate output directory."
            )
        begin = monotonic()
        vecs = []
        for i in range(0, len(rows), args.batch):
            vecs.append(
                encode(model, list(zip(data[i : i + args.batch], rows[i : i + args.batch])))
            )
            if (i + args.batch) % 64 == 0:
                print(d, i + args.batch, round(monotonic() - begin, 2), "s", flush=True)
        v = np.ascontiguousarray(np.concatenate(vecs))
        assert v.shape == (len(rows), 1024)
        delta = max(
            float(np.abs(x - ref[r["chip_id"]]).max())
            for x, r in zip(v, rows)
            if r["chip_id"] in ref
        )
        if delta > 5e-5:
            raise RuntimeError("Inconsistent 16-chip reference")
        with p.with_suffix(".tmp").open("wb") as f:
            np.save(f, v, allow_pickle=False)
        p.with_suffix(".tmp").replace(p)
        info = dict(
            recipe=identity,
            sha256=sha(p),
            count=len(v),
            norm_error=norm_error(v),
            max_abs_16=delta,
            seconds=round(monotonic() - begin, 3),
        )
        save(desc, info)
        reports.append(info)
        print(
            d,
            len(v),
            info["seconds"],
            "s, max norm err",
            info["norm_error"],
            flush=True,
        )
    save(
        ART / "clay.json",
        dict(
            scenes=reports,
            load_sec=round(load_time, 3),
            compute_sec=round(sum(x["seconds"] for x in reports), 3),
            total_wall_sec=round(monotonic() - start, 3),
            torch=torch.__version__,
            cuda=torch.version.cuda,
            hip=torch.version.hip,
            device="cpu",
            batch=args.batch,
            threads=args.threads,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--threads", type=int, choices=range(1, 17), default=8)
    parser.add_argument("--batch", type=int, choices=(1, 2, 4, 8, 16), default=8)
    parser.add_argument("--smoke", action="store_true")
    run(parser.parse_args())
