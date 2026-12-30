"""CPU preparation of the five Sentinel-2 L2A scenes in the Similar Chips tour."""

from __future__ import annotations

import json
import os
import sys
from hashlib import file_digest
from time import monotonic
from xml.etree import ElementTree as ET

import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.warp import Resampling, reproject
from rasterio.windows import Window

from .kernels import check_border, corrected, double_grid
from .settings import BASE, DATA, SRC

INGEST = SRC / "packs/sentinel/pipelines/ingest"
sys.path.insert(0, str(INGEST))
from safe import SafeProduct

SIZE = 128
BOX = (-118.29, 33.63, -118.10, 33.78)
BANDS = ("B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12")
TEN = {"B02", "B03", "B04", "B08"}
CACHE = DATA / "chips"
PREVIEWS = DATA / "rgb"
DAYS = tuple(f"2026-10-{d:02d}" for d in (4, 9, 14, 19, 24))


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def radiometry(path):
    doc = ET.parse(path)

    def band(code):
        return f"B{int(code[1:]):02d}" if code[1:].isdigit() else code

    names = {
        info.attrib["bandId"]: band(info.attrib["physicalBand"])
        for info in doc.findall(".//{*}Spectral_Information")
    }
    offsets = {
        names[n.attrib["band_id"]]: float(n.text) for n in doc.findall(".//{*}BOA_ADD_OFFSET")
    }
    (missing,) = [
        float(v.findtext("{*}SPECIAL_VALUE_INDEX"))
        for v in doc.findall(".//{*}Special_Values")
        if v.findtext("{*}SPECIAL_VALUE_TEXT") == "NODATA"
    ]
    quant = float(doc.findtext(".//{*}BOA_QUANTIFICATION_VALUE"))
    if (
        not set(BANDS) <= offsets.keys()
        or quant <= 0
        or not np.isfinite([quant, missing, *offsets.values()]).all()
    ):
        raise ValueError(f"Missing SAFE radiometry {path.name}")
    return offsets, quant, missing


def origins(ds):
    rows, cols = np.mgrid[0 : ds.height - SIZE + 1 : SIZE, 0 : ds.width - SIZE + 1 : SIZE]
    x, y = ds.transform * (cols.ravel() + SIZE / 2, rows.ravel() + SIZE / 2)
    lon, lat = Transformer.from_crs(ds.crs, "EPSG:4326", always_xy=True).transform(x, y)
    west, south, east, north = BOX
    idx = np.flatnonzero((lon >= west) & (lon <= east) & (lat >= south) & (lat <= north))
    return [
        dict(
            chip_row=int(rows.ravel()[i]),
            chip_col=int(cols.ravel()[i]),
            center_lat=float(lat[i]),
            center_lon=float(lon[i]),
        )
        for i in idx
    ]


def scene(folder):
    start = monotonic()
    product = SafeProduct.from_dir(folder)
    meta = folder / "MTD_MSIL2A.xml"
    offsets, quant, missing = radiometry(meta)
    day = product.sensing_time[:10]
    name = product.product_uri
    if name != folder.name or day not in DAYS:
        raise ValueError("Unexpected product identity")
    (granule,) = folder.glob("GRANULE/*/MTD_TL.xml")
    tile = ET.parse(granule)
    crs = tile.findtext(".//{*}HORIZONTAL_CS_CODE")
    arrays = {}
    rgb = {}
    checks = {}
    for band in BANDS:
        res = 10 if band in TEN else 20
        (src,) = folder.glob(f"GRANULE/*/IMG_DATA/R{res}m/*_{band}_{res}m.jp2")
        with rasterio.open(src, driver="JP2OpenJPEG") as ds:
            if ds.count != 1 or ds.dtypes[0] != "uint16" or ds.crs.to_string() != crs:
                raise ValueError(f"JP2 grid does not match tile metadata: {src.name}")
            geo = tile.find(f".//{{*}}Geoposition[@resolution='{res}']")
            size = tile.find(f".//{{*}}Size[@resolution='{res}']")
            gt = tuple(float(geo.findtext("{*}" + k)) for k in ("ULX", "XDIM", "ULY", "YDIM"))
            if (
                (ds.transform.c, ds.transform.a, ds.transform.f, ds.transform.e) != gt
                or ds.transform.b
                or ds.transform.d
            ):
                raise ValueError("Invalid affine transform")
            assert ds.shape == (
                int(size.findtext("{*}NROWS")),
                int(size.findtext("{*}NCOLS")),
            )
            if not arrays:
                positions = origins(ds)
                trans = ds.transform
                shape = ds.shape
                r0 = min(p["chip_row"] for p in positions)
                c0 = min(p["chip_col"] for p in positions)
                r1 = max(p["chip_row"] for p in positions) + SIZE
                c1 = max(p["chip_col"] for p in positions) + SIZE
                window = Window(c0, r0, c1 - c0, r1 - r0)
                tgt = ds.window_transform(window)
            factor = res // 10
            assert ds.transform.almost_equals(trans * trans.scale(factor, factor), precision=1e-9)
            assert tuple(factor * i for i in ds.shape) == shape
            w = (
                window
                if res == 10
                else Window(c0 // 2 - 1, r0 // 2 - 1, (c1 - c0) // 2 + 2, (r1 - r0) // 2 + 2)
            )
            dn = ds.read(1, window=w, boundless=True, fill_value=missing)
            if band in ("B04", "B03", "B02"):
                rgb[band] = dn
            raw = corrected(dn, offsets[band], quant, missing)
            if res == 10:
                arrays[band] = raw
            else:
                values = double_grid(raw)
                # Independently check native pixel boundaries against GDAL's resampler.
                other = np.zeros(values.shape, dtype=np.float32)
                reproject(
                    raw,
                    other,
                    src_transform=ds.window_transform(w),
                    src_crs=crs,
                    src_nodata=0,
                    dst_transform=tgt,
                    dst_crs=crs,
                    dst_nodata=0,
                    resampling=Resampling.bilinear,
                )
                err = float(np.max(np.abs(values - other)))
                if err > 0.002:
                    raise ValueError(f"{day}/{band} resampling mismatch {err}")
                checks[band] = err
                arrays[band] = values
    out = PREVIEWS / name
    out.mkdir(parents=True, exist_ok=True)
    chips = []
    records = []
    for p in positions:
        row, col = p["chip_row"], p["chip_col"]
        r, c = row - r0, col - c0
        cut = np.s_[r : r + SIZE, c : c + SIZE]
        chip = np.stack([arrays[b][cut] for b in BANDS], axis=-1)
        fraction = float(np.any(chip == 0, axis=-1).mean())
        if fraction > 0.1:
            continue
        if chip.shape != (SIZE, SIZE, 10) or not np.isfinite(chip).all():
            raise ValueError("Invalid chip shape or values")
        # Same radiometric stretch as the upstream render_matches.py, using original DN.
        color = np.stack([rgb[b][cut] for b in ("B04", "B03", "B02")], axis=-1).astype("float32")
        assert quant == 10000 and all(offsets[b] == -1000 for b in rgb)
        show = (np.clip((color - 1000) / 2500, 0, 1) ** 0.6 * 255).astype("uint8")
        path = out / f"r{row}_c{col}_s{SIZE}.webp"
        Image.fromarray(show).save(path, lossless=True, method=3)
        chips.append(chip)
        records.append(
            dict(
                p,
                chip_id=f"{product.discriminator}:r{row}_c{col}_s{SIZE}",
                product_uri=name,
                tile_id=product.tile_id,
                sensing_time=product.sensing_time,
                chip_size=SIZE,
                gsd=10.0,
                view="10m",
                page_number=len(records),
                nodata_fraction=fraction,
            )
        )
    assert len(records) == 182 and len(positions) == 182
    array = CACHE / f"{day}.npy"
    with array.with_suffix(".part").open("wb") as f:
        np.save(f, np.stack(chips), allow_pickle=False)
    array.with_suffix(".part").replace(array)
    report = dict(
        day=day,
        product=name,
        count=len(chips),
        sha256=sha(array),
        bands=BANDS,
        box=BOX,
        crs=crs,
        read_window=[r0, c0, r1, c1],
        quantification=quant,
        nodata=missing,
        offsets=offsets,
        max_gdal_delta=checks,
        max_invalid=max(r["nodata_fraction"] for r in records),
        seconds=round(monotonic() - start, 3),
    )
    (CACHE / f"{day}.json").write_text(
        json.dumps(dict(records=records, report=report), indent=2) + "\n"
    )
    print(
        day,
        len(records),
        report["seconds"],
        "s",
        "max abs GDAL error",
        max(checks.values()),
        flush=True,
    )
    return report


def main():
    os.umask(0o077)
    CACHE.mkdir(exist_ok=True)
    check_border()
    folders = sorted((DATA / "safe").glob("*.SAFE"), key=lambda p: p.name.split("_")[2])
    assert len(folders) == 5
    with rasterio.Env(GDAL_NUM_THREADS="2", GDAL_CACHEMAX=268435456) as env:
        assert "JP2OpenJPEG" in env.drivers()
        reports = [scene(f) for f in folders]
    assert [r["day"] for r in reports] == list(DAYS)
    q = json.loads((CACHE / f"{DAYS[0]}.json").read_text())["records"]
    p = min(
        q,
        key=lambda r: (r["center_lat"] - 33.673) ** 2 + (r["center_lon"] + 118.129) ** 2,
    )
    assert (p["chip_row"], p["chip_col"]) == (7296, 9472)
    print("nearest:", p["chip_id"], p["center_lat"], p["center_lon"])
    (BASE / "artifacts/raster.json").write_text(
        json.dumps(
            dict(
                scenes=reports,
                query=p,
                rasterio=rasterio.__version__,
                gdal=rasterio.__gdal_version__,
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
