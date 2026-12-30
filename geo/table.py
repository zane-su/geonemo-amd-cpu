"""Publish an immutable, verified PyArrow table and cross-check exact squared L2."""

import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import faiss
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .embed import CONTRACT, OUTPUT, norm_error
from .sentinel import BANDS, CACHE, DAYS, sha
from .settings import BASE, DATA, REV, ROOT, save

DIR = DATA / "vectors"
TABLE = DIR / "sentinel2"
ART = BASE / "artifacts"
QUERY = ("2026-10-04", 7296, 9472)


def payload(r):
    meta = dict(
        r,
        type="sentinel-2-chip",
        chip_stride=128,
        chip_overlap=0,
        bands=list(BANDS),
        wavelengths_unit="micrometres",
        sensor=CONTRACT["sensor"],
        preprocessing=CONTRACT["preprocessing"],
        precision="fp32",
        vector_normalization="l2",
        gsd_encoding=10.0,
        embedding_contract=json.dumps(CONTRACT, sort_keys=True),
    )
    row = {
        k: meta[k]
        for k in (
            "chip_id",
            "page_number",
            "center_lat",
            "center_lon",
            "chip_row",
            "chip_col",
            "chip_size",
            "gsd",
            "view",
            "sensing_time",
            "preprocessing",
            "precision",
            "embedding_contract",
        )
    }
    return dict(
        row,
        text="",
        source_id=r["product_uri"] + "/MTD_MSIL2A.xml",
        source_name="MTD_MSIL2A.xml",
        content_type="sentinel-2-chip",
        metadata_json=json.dumps(meta, sort_keys=True),
    )


def verify(table):
    doc = json.loads((table / "manifest.json").read_text())
    if (
        doc["rows"],
        doc["parts"],
        doc["embedding_contract"],
        doc["vector_dim"],
        doc["metric"],
    ) != (910, 15, CONTRACT, 1024, "sqeuclidean"):
        raise ValueError("Unexpected dataset")
    names = doc["fragments"]
    assert len(set(names)) == len(names) == doc["parts"] and sorted(names) == sorted(
        x.name for x in (table / "parts").iterdir()
    )
    seq = []
    items = []
    files = []
    for name in names:
        assert Path(name).name == name and name.endswith(".parquet")
        f = table / "parts" / name
        assert not f.is_symlink() and f.stat().st_size <= 8 * 1024**2
        p = pq.ParquetFile(f)
        assert (
            sum(p.metadata.row_group(i).total_byte_size for i in range(p.metadata.num_row_groups))
            <= 64 * 1024**2
        )
        t = p.read().combine_chunks()
        assert 0 < len(t) <= 256 and t.schema.field("vector").type == pa.list_(pa.float32(), 1024)
        vecs = t["vector"].chunk(0).values.to_numpy().reshape(-1, 1024)
        seq.append(vecs)
        rows = t.drop_columns(["vector"]).to_pylist()
        if not all(
            json.loads(x["embedding_contract"]) == CONTRACT
            and json.loads(x["metadata_json"])["product_uri"]
            for x in rows
        ):
            raise ValueError("Inconsistent metadata")
        files.append(dict(file=name, sha256=sha(f), count=len(rows), bytes=f.stat().st_size))
        items.extend(rows)
    assert len(set(x["chip_id"] for x in items)) == len(items) == doc["rows"]
    vectors = np.ascontiguousarray(np.concatenate(seq))
    assert vectors.shape == (len(items), 1024)
    assert Counter(r["sensing_time"][:10] for r in items) == {d: 182 for d in DAYS}
    report = dict(
        files=files,
        manifest_sha256=sha(table / "manifest.json"),
        max_norm_error=norm_error(vectors),
    )
    return report, vectors, items


def publish():
    os.umask(0o077)
    DIR.mkdir(exist_ok=True)
    if TABLE.exists():
        report, vecs, rows = verify(TABLE)
        expected = json.loads((ART / "table.json").read_text())
        if report != {k: expected[k] for k in report}:
            raise RuntimeError(
                "Existing table changed. Restore the frozen snapshot before proceeding."
            )
        return vecs, rows
    with TemporaryDirectory(dir=DIR, prefix=".stage-") as tmp:
        out = Path(tmp) / "sentinel2"
        (out / "parts").mkdir(parents=True)
        names = []
        full = []
        for d in DAYS:
            info = json.loads((OUTPUT / f"{d}.json").read_text())
            assert info["recipe"]["contract"] == CONTRACT
            assert sha(OUTPUT / f"{d}.npy") == info["sha256"]
            assert sha(CACHE / f"{d}.json") == info["recipe"]["rows_sha256"]
            records = json.loads((CACHE / f"{d}.json").read_text())["records"]
            v = np.load(OUTPUT / f"{d}.npy", allow_pickle=False)
            assert v.shape == (len(records), 1024)
            norm_error(v)
            full.append(v)
            for i in range(0, len(v), 64):
                name = f"part-{len(names):05d}.parquet"
                t = pa.Table.from_pylist([payload(r) for r in records[i : i + 64]])
                a = pa.FixedSizeListArray.from_arrays(
                    pa.array(v[i : i + 64].ravel(), type=pa.float32()), 1024
                )
                pq.write_table(
                    t.append_column("vector", a),
                    out / "parts" / name,
                    compression="zstd",
                    use_dictionary=False,
                )
                names.append(name)
        doc = dict(
            vector_dim=1024,
            metric="sqeuclidean",
            rows=910,
            parts=len(names),
            fragments=names,
            generation=uuid4().hex,
            stale=True,
            embedding_contract=CONTRACT,
        )
        save(out / "manifest.json", doc)
        report, vecs, rows = verify(out)
        np.testing.assert_array_equal(vecs, np.concatenate(full))
        code = {
            k: sha(ROOT / "geo" / k) for k in ("kernels.py", "embed.py", "sentinel.py", "table.py")
        }
        producer = hashlib.sha256(json.dumps([REV, code], sort_keys=True).encode()).hexdigest()
        report.update(
            source_sha256=code,
            producer_revision="sha256:" + producer,
            pyarrow=pa.__version__,
            generation=doc["generation"],
        )
        save(ART / "table.json", report)
        out.rename(TABLE)
    return vecs, rows


def offline(v, rows):
    faiss.omp_set_num_threads(2)
    idx = faiss.IndexFlatL2(1024)
    idx.add(v)
    assert idx.ntotal == 910
    q = next(
        i
        for i, x in enumerate(rows)
        if (x["sensing_time"][:10], x["chip_row"], x["chip_col"]) == QUERY
    )
    # Compute and independently check all 910 distances, including the 14/15 boundary.
    distances, labels = idx.search(v[q : q + 1], len(v))
    order = labels[0]
    reference = ((v.astype(np.float64) - v[q]) ** 2).sum(axis=1)
    assert order[0] == q and distances[0, 0] == 0 and set(order) == set(range(len(v)))
    np.testing.assert_array_equal(order[:15], np.argsort(reference)[:15])
    err = float(np.max(np.abs(distances[0] - reference[order])))
    if err > 2e-6:
        raise ValueError("Exact L2 comparison failed")

    def item(n):
        x = rows[order[n]]
        return dict(
            chip_id=x["chip_id"],
            chip=f"r{x['chip_row']} c{x['chip_col']}",
            date=x["sensing_time"][:10],
            score=-float(distances[0, n]),
            rank=n,
            lat=x["center_lat"],
            lon=x["center_lon"],
            product=json.loads(x["metadata_json"])["product_uri"],
        )

    found = [item(i) for i in range(1, 15)]
    counts = {d: sum(r["date"] == d for r in found) for d in DAYS}
    result = dict(
        index="FAISS IndexFlatL2",
        faiss=faiss.__version__,
        query=item(0),
        matches=found,
        by_date=counts,
        rows=len(v),
        max_abs_float64=err,
        next_gap=float(distances[0, 15] - distances[0, 14]),
    )
    save(ART / "offline.json", result)
    print("Exact L2 verified ·", len(v), "vectors · max error", err)
    for x in found:
        print(x["rank"], x["date"], x["chip"], f"{x['score']:.7f}")
    print("Dates", counts)


if __name__ == "__main__":
    offline(*publish())
