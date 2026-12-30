#!/usr/bin/env python3
"""Print a bounded JSON summary of the local reference checks. Never reads credentials or logs."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "local/geo"
ART = BASE / "artifacts"
MARINE = BASE / "maritime"


def require(condition, what):
    if not condition:
        raise ValueError(what)


def read(path):
    return json.loads(path.read_text())


def choose(values, *keys):
    return {key: values[key] for key in keys}


def cpu_model():
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return platform.machine()


def validate():
    from datetime import date

    def artifact(name):
        return read(ART / (name + ".json"))

    raster = artifact("raster")
    embed = artifact("clay")
    smoke = artifact("clay-16")
    offline = artifact("offline")
    table = artifact("table")
    dataset = artifact("dataset")
    full = artifact("verified-full")
    cloud = artifact("cloud-gkb")
    health = full["health"]
    locks = ROOT / "geo/locks"
    sources = dict(
        row.split("=", 1)
        for row in (locks / "sources.sh").read_text().splitlines()
        if "=" in row and not row.startswith("#")
    )
    inputs = read(locks / "sentinel-inputs.json")
    require(
        len(inputs) == full["source_files"] == 90 and full["empty_results"], "Run verify --full"
    )
    require(len(embed["scenes"]) == len(raster["scenes"]) == 5, "Expected 5 scenes")
    require(
        embed["device"] == "cpu" and embed["cuda"] is embed["hip"] is None, "Unexpected backend"
    )
    require(offline["rows"] == full["count"] == dataset["vectors"] == 910, "Expected 910 vectors")
    require(
        len(offline["matches"]) == 14 and full["top14"] and full["by_date"] == offline["by_date"],
        "Ranking mismatch",
    )
    require(
        full["fragments"] == dataset["fragments"] == 15 and dataset["index_type"] == "FLAT",
        "Unexpected online dataset",
    )
    require(health["http"] == 200 and health["ready"], "Services were not ready")
    for name, sha in table["source_sha256"].items():
        require(
            name in {"sentinel.py", "kernels.py", "embed.py", "table.py"}, "Unexpected source file"
        )
        require(
            hashlib.sha256((ROOT / "geo" / name).read_bytes()).hexdigest() == sha,
            "Stale producer output",
        )
    deltas = [delta for s in raster["scenes"] for delta in s["max_gdal_delta"].values()]
    require(len(deltas) == 30, "Expected 30 comparisons")
    hashes = {}
    for s in embed["scenes"]:
        day = date.fromisoformat(s["recipe"]["day"]).isoformat()
        sha = hashlib.sha256((BASE / "data/clay" / (day + ".npy")).read_bytes()).hexdigest()
        require(sha == s["sha256"], "Recheck stored vectors")
        hashes[day] = sha
    return dict(
        schema_version=1,
        verified_utc_date=full["finished"][:10],
        upstream=sources["REV"],
        host=dict(
            cpu=cpu_model(),
            os=platform.freedesktop_os_release()["PRETTY_NAME"],
            python=platform.python_version(),
        ),
        raster=dict(
            rasterio=raster["rasterio"],
            gdal=raster["gdal"],
            members=len(inputs),
            bytes=sum(f["size"] for f in inputs),
            chips_by_date={s["day"]: s["count"] for s in raster["scenes"]},
            gdal_comparisons=len(deltas),
            max_abs_gdal_delta=max(deltas),
        ),
        clay={
            **choose(
                embed,
                "torch",
                "device",
                "cuda",
                "hip",
                "batch",
                "threads",
                "load_sec",
                "compute_sec",
                "total_wall_sec",
            ),
            "single_vs_batch_max_abs": smoke["single_vs_batch_max_abs"],
            "dim": embed["scenes"][0]["recipe"]["contract"]["vector_dim"],
            "max_norm_error": table["max_norm_error"],
            "npy_sha256": hashes,
        },
        table=choose(table, "producer_revision", "pyarrow"),
        offline={
            **choose(offline, "index", "faiss", "rows", "max_abs_float64", "next_gap", "by_date"),
            "query": choose(offline["query"], "date", "chip"),
            "matches": [choose(row, "rank", "date", "chip", "score") for row in offline["matches"]],
        },
        online={
            **choose(dataset, "fragments", "vectors", "state", "index_type"),
            **choose(full, "top14", "max_abs_score", "empty_results", "references"),
            "scope": choose(cloud, "committed", "duplicate", "write_denied"),
            "health": {
                **choose(health, "http", "ready", "status"),
                "ready_checks": sorted(k for k, v in health["checks"].items() if v == "ready"),
                "failed_checks": sorted(k for k, v in health["checks"].items() if v == "failed"),
            },
        },
    )


def maritime():
    record = "s2-20261024"
    evidence = MARINE / "evidence" / record
    run = read(evidence / "current.json")["run_id"]
    require(re.fullmatch(r"[0-9a-f-]{36}", run), "Invalid run ID")
    proof = read(evidence / run / "proof.json")
    require(
        proof["record"] == record and proof["run_id"] == run and proof.get("offline_identical"),
        "Run both offline and API checks on this S2 product",
    )
    other = proof["offline_run"]
    require(re.fullmatch("offline-" + record + "-[0-9a-f]{8}", other), "Invalid offline record")

    def worker(identifier):
        metrics = read(MARINE / "runs" / identifier / "metrics.json")
        require(
            metrics["candidates"] == proof["count"] and metrics["device"] == "cpu",
            "Unexpected worker metrics",
        )
        return choose(
            metrics,
            "device",
            "dtype",
            "pytorch",
            "threads",
            "elapsed_seconds",
            "peak_rss_kib",
            "crops",
            "width",
            "height",
            "proposals_before_seam",
            "proposals_after_seam",
        )

    pixels = read(MARINE / "parity/result.json")
    s1 = read(MARINE / "s1-tile-check.json")
    require(
        pixels["all_pixels_and_metadata_equal"]
        and not s1["full_scene"]
        and s1["finite_output_maps"] >= 4,
        "Check S2 preprocessing and S1 tile",
    )
    return dict(
        ready_checks=sorted(
            k for k, v in read(MARINE / "discovery.json")["cpu_checks"].items() if v == "ready"
        ),
        s1_tile=choose(
            s1,
            "record",
            "shape",
            "tile_origin_rc",
            "strict_state_entries",
            "device",
            "dtype",
            "finite_output_maps",
            "full_scene",
        ),
        s2_pixel_comparison=dict(
            equal=pixels["all_pixels_and_metadata_equal"],
            crop_counts=[c["crops"] for c in pixels["cases"]],
        ),
        s2=choose(
            proof,
            "record",
            "count",
            "pages",
            "worker_matches",
            "rest_matches_mcp",
            "idempotent",
            "all_ids_unique",
            "offline_identical",
        ),
        s2_offline=worker(other),
        s2_service=worker(run),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--maritime", action="store_true", help="Include the optional S1 tile and dual S2 checks"
    )
    args = parser.parse_args()
    summary = validate()
    if args.maritime:
        summary["maritime"] = maritime()
    print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
