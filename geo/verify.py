"""Read-only checks from the real MCP gateway back to the frozen CPU producer."""

import argparse
import asyncio
import hashlib
import json
import os
import re
from datetime import datetime

import numpy as np

from . import live
from .runtime import readiness
from .settings import BASE, DATA, DATASET, ROOT, save

ART = BASE / "artifacts"
DAYS = ["2026-10-04", "2026-10-09", "2026-10-14", "2026-10-19", "2026-10-24"]
QUERY = (DAYS[0], 33.673, -118.129)


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def read(name):
    return json.loads((ART / (name + ".json")).read_text())


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def canonical(x):
    data = json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def local_rows():
    table = DATA / "vectors/sentinel2"
    manifest, space = read("table"), read("space")
    check(
        digest(table / "manifest.json") == space["manifest_sha256"] == manifest["manifest_sha256"],
        "manifest 摘要不符",
    )
    check(len(manifest["files"]) == 15 and space["index"] == "FLAT", "表分片或索引类型错误")
    for name, value in manifest["source_sha256"].items():
        check(digest(ROOT / "geo" / name) == value, f"产表代码已变化，请核对 {name}")
    result = {}
    for scene, day in enumerate(DAYS):
        meta = DATA / "chips" / (day + ".json")
        info = json.loads((DATA / "clay" / (day + ".json")).read_text())
        array = DATA / "clay" / (day + ".npy")
        check(
            info["recipe"]["rows_sha256"] == digest(meta) and digest(array) == info["sha256"],
            day + " 缓存变化",
        )
        vecs = np.load(array, allow_pickle=False)
        records = json.loads(meta.read_text())["records"]
        check(
            len(records) == 182 and vecs.shape == (182, 1024) and vecs.dtype == "<f4",
            day + " 形状不符",
        )
        check(
            np.max(np.abs(np.linalg.norm(vecs.astype("float64"), axis=1) - 1.0)) < 2e-6,
            day + " 向量未归一化",
        )
        for batch in range(3):
            part = manifest["files"][3 * scene + batch]
            subset = records[64 * batch : 64 * (batch + 1)]
            check(
                len(subset) == part["count"]
                and digest(table / "parts" / part["file"]) == part["sha256"],
                part["file"],
            )
            for idx, record in enumerate(subset):
                vhash = hashlib.sha256(vecs[batch * 64 + idx].tobytes()).hexdigest()
                key = "producer_chip_" + canonical([1, "producer_chip", record["chip_id"]])
                result[key] = (record, part, idx, vhash)
    check(len(result) == 910, "切片身份有重复")
    return result


def verify_rows(rows):
    lookup = local_rows()
    manifest, space = read("table"), read("space")
    check(len(rows) == 910 and len({x["artifact_id"] for x in rows}) == 910, "在线数量不符")
    locators = {}
    for row in rows:
        loc = row["locator"]
        check(loc["chip_id"] in lookup, "未知或重复切片")
        record, part, idx, vhash = lookup.pop(loc["chip_id"])
        fields = (
            "chip_row",
            "chip_col",
            "center_lat",
            "center_lon",
            "sensing_time",
            "chip_size",
            "gsd",
            "view",
        )
        check(
            all(record[k] == loc[k] for k in fields)
            and loc["product_name"] == record["product_uri"],
            "坐标、日期或产品不符 " + loc["chip_id"],
        )
        check(
            loc["row"] == idx
            and loc["fragment_sha256"] == part["sha256"] == row["source"]["revision"]
            and json.loads(row["source"]["source_id"]) == [DATASET, part["file"]],
            "分片溯源不符",
        )
        check(
            row["vector_digest"] == vhash and row["content_digest"] == canonical(loc),
            "向量或定位摘要不符",
        )
        check(
            row["space_id"] == space["space_id"]
            and row["producer"]["dataset_revision"] == space["manifest_sha256"]
            and row["producer"]["producer_revision"] == manifest["producer_revision"]
            and row["dimension"] == 1024
            and row["dtype"] == "float32"
            and loc["precision"] == "fp32",
            "向量契约不符",
        )
        locators[live.chip(row)["ref"]] = loc
    return locators


async def audit():
    ships = await live.verified(live.similar(*QUERY))
    cloud = await live.verified(live.cloud())
    off, tour = read("offline"), read("matches")
    check(
        ships["days"] == DAYS
        and ships["by_date"] == off["by_date"]
        and list(ships["by_date"].values()) == [3, 0, 2, 4, 5],
        "按日分布不符",
    )
    check(
        [(r["id"], r["cloud_percent"]) for r in cloud["candidates"]]
        == [("preview-coast-001", 2.5), ("preview-coast-002", 8.0)]
        and cloud["lowest"] == "preview-coast-001"
        and cloud["acquired_at"] == "2026-08-01T12:00:00Z",
        "云量案例不符",
    )
    rows = []
    reports = {}
    async with live.client([]) as call:
        async for page in live.pages(
            call, "retrieval_list_artifacts", corpus_id=DATASET, limit=100
        ):
            rows.extend(page)
        for case in ("tour", "cloud"):
            cached = read(case + "-gkb")
            report = await call("gkb_get_artifact", artifact_id=cached["id"])
            reports[case] = (report, cached)
    lookup = verify_rows(rows)
    maximum = 0
    refs = [s["ref"] for s in [ships["query"], *ships["matches"]]]
    check(len(refs) == len(set(refs)) == 15, "查询图和命中条数不符")
    for ref, expected, control in zip(
        refs, [tour["query"], *tour["matches"]], [off["query"], *off["matches"]], strict=True
    ):
        check(
            lookup[ref] == expected
            and expected["chip_id"]
            == "producer_chip_" + canonical([1, "producer_chip", control["chip_id"]]),
            "官方 tour、FAISS 与在线 MCP 的顺序不同",
        )
    for a, b in zip(ships["matches"], off["matches"], strict=True):
        check(all(a[k] == b[k] for k in ("chip", "rank", "date")), "前 14 名顺序或坐标不符")
        maximum = max(maximum, abs(a["score"] - b["score"]))
    check(maximum < 2e-6, "在线与离线分数偏差过大")
    expected_refs = {"tour": set(refs), "cloud": {x["ref"] for x in cloud["candidates"]}}
    for case, (report, cached) in reports.items():
        check(
            all(
                report[k] == cached["report"][k]
                for k in ("artifact_id", "markdown", "content_hash")
            ),
            case + " 报告内容不符",
        )
        actual = set(re.findall(r"(?:catalog|retrieval)://[\w./-]+", json.dumps(report)))
        check(actual == expected_refs[case], f"{case} 引用不符，实际 {len(actual)} 条")
    for name, doc in (("cloud-live", cloud), ("ships-live", ships)):
        if not (ART / (name + ".json")).exists():
            save(ART / (name + ".json"), doc)
        else:
            previous = read(name)
            check(
                all(previous[k] == v for k, v in doc.items() if k != "mcp_calls"),
                name + " 与已验收结果不同",
            )
    print(
        "910 个向量与定位摘要、15 个分片、前 14 名顺序和两份报告的 15 + 2 条引用均通过。",
        flush=True,
    )
    print(
        "按日期命中",
        list(ships["by_date"].values()),
        "最大分数偏差",
        f"{maximum:.3g}",
        "合成目录最低云量 2.5%",
        flush=True,
    )
    return dict(
        count=len(rows),
        fragments=15,
        top14=True,
        by_date=ships["by_date"],
        max_abs_score=maximum,
        references={k: len(v) for k, v in expected_refs.items()},
        cloud=cloud["candidates"],
    )


def full_inputs():
    product = DATA / "safe"
    files = (DATA / "SAFE.sha256").read_text().splitlines()
    check(len(files) == 90, "SAFE 成员数量不符")
    for line in files:
        expected, name = line.split("  ", 1)
        path = (product / name).resolve()
        check(
            path.is_relative_to(product) and digest(path) == expected, "源文件 SHA-256 不符 " + name
        )
    check(
        digest(BASE / "models/v1.5/clay-v1.5.ckpt")
        == "21432069250b9b3f9a65ffd0071c5ad56b793247285ab0604edf7f531d4798d0",
        "Clay 权重摘要不符",
    )
    for day in DAYS:
        info = json.loads((DATA / "clay" / (day + ".json")).read_text())
        check(
            digest(DATA / "chips" / (day + ".npy")) == info["recipe"]["input_sha256"],
            day + " 波段输入不符",
        )
    print("90 个原始影像成员、五景输入和 Clay 权重通过 SHA-256 核对。", flush=True)
    return len(files)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--full", action="store_true")
    args = p.parse_args()
    report = dict(started=datetime.now().astimezone().isoformat(), health=readiness())
    report.update(asyncio.run(audit()))
    if args.full:
        report["source_files"] = full_inputs()
        offline = asyncio.run(live.verified(live.similar("2026-10-05", *QUERY[1:])))
        empty = asyncio.run(live.verified(live.cloud([0.0, 0.0, 0.01, 0.01])))
        check(
            offline["query"] is None and not offline["matches"] and not empty["candidates"],
            "空结果被替代",
        )
        report["empty_results"] = True
    report["finished"] = datetime.now().astimezone().isoformat()
    output = ART / ("verified-full.json" if args.full else "verified.json")
    save(output, report)
    print(output, flush=True)


if __name__ == "__main__":
    main()
