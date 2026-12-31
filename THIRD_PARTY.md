# Third-party components and licenses

**English** | [简体中文](docs/zh-CN/THIRD_PARTY.md)

[Project license](LICENSE) · [Copyright notices](NOTICE) · [Upstream license inventory](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/LICENSING.md) · [Architecture](docs/architecture.md)

## Files in the source distribution

| Files | Origin and changes |
|---|---|
| Installation scripts, configuration, raster algorithms, CPU batching, vector export, service integration, tests and documentation | Original contributions use the [MIT License](LICENSE). Dependencies retain their own licenses |
| [`geo/maritime/s1.py`](geo/maritime/s1.py) | Adapted from NVIDIA's [`runtime_inference.py`](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_inference.py) with reference to the [Sentinel-1 implementation](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_s1_reference.py). Changes cover weight verification, CPU loading, synchronization and FP32 tile processing |
| [`geo/maritime/s2.py`](geo/maritime/s2.py) | Adapted from NVIDIA's [`runtime_s2_model.py`](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_s2_model.py) to run FP32 inference on the CPU |
| [`LICENSES/Apache-2.0.txt`](LICENSES/Apache-2.0.txt) and [`LICENSES/NVIDIA-NOTICE.txt`](LICENSES/NVIDIA-NOTICE.txt) | The upstream Apache-2.0 license and NVIDIA notices apply to the two adapted files above. Each file header describes the changes |
| Lockfiles, public sample manifests, checksums and test results | These records identify download locations, versions, checksums and test conditions. The models, data and software retain their original licenses |

The [README screenshots](docs/screenshots) show a custom local GeoNeMo GKB report and the [Maritime review page](https://github.com/zane-su/geonemo-extensions-apps/blob/v0.1.0/geoext/maritime/review.html). They include processed Sentinel-2 true-color patches and detection markers. Contains modified Copernicus Sentinel data (2026).

## Model weights and annotations

The [upstream checkpoint inventory](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/licensing/third-party-provenance.md#model-checkpoints) lists three files and their hashes. The installer downloads the weights locally.

| Model | Weights used here | License information |
|---|---|---|
| Clay v1.5 | Sentinel-2 patch encoder | The [Clay model card](https://huggingface.co/made-with-clay/Clay/blob/70200ebcccdf67bf2a0cb9984c77ddee26c10ed2/README.md) lists Apache-2.0 |
| CircleNet B5 fold 0 | xView3 1.0 Sentinel-1 weights converted locally to SafeTensors | NVIDIA lists MIT based on the [original release](https://github.com/BloodAxe/xView3-The-First-Place-Solution/tree/c0cb66bffaf7f02a42710d5251e716b3e78511b8). Copyright Eugene Khvedchenya |
| Ai2 Sentinel-2 vessel detector | rslearn Sentinel-2 checkpoint | [Ai2's license statement](https://github.com/allenai/rslearn_projects/blob/3da8944d69adb33db34b9bd8a30c361cefcc18ce/README.md) lists Apache-2.0 for the weights and code and CC BY 4.0 for the labels |

See the [extensions inventory](https://github.com/zane-su/geonemo-extensions-apps/blob/main/THIRD_PARTY.md) for additional models and sample collections.

## Components fetched during installation

| Component | Pinned sources and use |
|---|---|
| NVIDIA GeoNeMo | [`d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/), with the upstream [license inventory](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/LICENSING.md), [dependency lockfile](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/uv.lock) and [Skill generator](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/ci/prepare-public-skills.sh). The Console build preserves the original license, NOTICE and third-party notices |
| Clay | [Model code `f14e698`](https://github.com/Clay-foundation/model/tree/f14e698f3c237cabf8d28dec669a362d66625381) and [Clay v1.5 weights `70200eb`](https://huggingface.co/made-with-clay/Clay/tree/70200ebcccdf67bf2a0cb9984c77ddee26c10ed2/v1.5). See [`sources.sh`](geo/locks/sources.sh) for revisions and checkpoint SHA-256 |
| Sentinel-1 detection | [xView3 CircleNet](https://github.com/BloodAxe/xView3-The-First-Place-Solution/tree/c0cb66bffaf7f02a42710d5251e716b3e78511b8), [public weights](https://github.com/BloodAxe/xView3-The-First-Place-Solution/releases/tag/1.0), [pytorch-toolbelt](https://github.com/BloodAxe/pytorch-toolbelt/tree/e52fbed6cca16151423c4ae396256308696dfc8f) and the [upstream converter](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/scripts/convert-s1-checkpoint.py). Both the original and converted weights stay local |
| Sentinel-2 detection | [AllenAI rslearn_projects](https://github.com/allenai/rslearn_projects/tree/3da8944d69adb33db34b9bd8a30c361cefcc18ce/rslp/sentinel2_vessels) and [NVIDIA's provenance record](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/vendor/allenai_s2/NOTICE.md). See the [installer](geo/maritime/install.py) and [upstream model configuration](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_profiles.py) for the weight source |
| Sentinel imagery | Copernicus Sentinel data (2026). Sentinel-2 comes from [Google Cloud Public Datasets](https://cloud.google.com/storage/docs/public-datasets/sentinel-2) and Sentinel-1 from [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-1-grd). See the [five-scene manifest](geo/locks/sentinel-inputs.json), [full-scene manifest](geo/maritime/locks/scenes.json) and [Copernicus terms](https://dataspace.copernicus.eu/terms-and-conditions). Temporary Sentinel-1 access parameters are used only during download |
| Raster and numerical libraries | [GDAL](https://gdal.org/), [Rasterio](https://github.com/rasterio/rasterio), [pyproj](https://github.com/pyproj4/pyproj), [NumPy](https://numpy.org/), [PyTorch](https://pytorch.org/), [Arrow](https://arrow.apache.org/) and [FAISS](https://github.com/facebookresearch/faiss). See the [CPU dependency hashes](geo/cpu.lock) and [Maritime version pins](geo/maritime/locks/) |
| Databases and tooling | [PostgreSQL](https://www.postgresql.org/), [PostGIS](https://postgis.net/) and [umoci](https://github.com/opencontainers/umoci) use Ubuntu packages with checksums. The [OCI digest](geo/milvus_image.py) pins [Milvus](https://github.com/milvus-io/milvus) 2.6.25. See the installation files for [uv](scripts/uv.sh), [Node.js](scripts/console.sh) and the [package inventory](geo/locks/postgres.json) |
| Upstream test inputs | The interpolation check reads the [GDAL reference example](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/tests/data/README.md) from the upstream ingestion module. The Sentinel-2 pixel test runs the reference code in the [upstream Maritime directory](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime) |

Before redistributing imagery, models, packages, container images or a built Console, check the license and attribution requirements for each version in the table.
