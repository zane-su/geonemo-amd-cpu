# GeoNeMo AMD CPU

[中文](README.md) · [Installation](docs/setup.md) · [Architecture](docs/architecture.md) · [Test results](docs/validation.md)

Run [NVIDIA GeoNeMo](https://github.com/NVIDIA/GeoNeMo) image retrieval and vessel detection on a CPU without CUDA or ROCm.

We reproduced two upstream examples on a Linux workstation with an AMD Ryzen AI Max+ 395.

- **[Clay image retrieval](docs/validation.md#港区相似切片检索)** searches 910 Sentinel-2 patches. FAISS and the GeoNeMo retrieval service returned the same top 14 matches in the same order as the upstream example.
- **[Maritime vessel detection](docs/validation.md#maritime-船舶检测)** processes Sentinel-1 radar and Sentinel-2 optical imagery. On the same Sentinel-2 scene, an offline run and a job submitted through MCP each returned 304 vessel candidates.

## CPU support

The project retains GeoNeMo's REST and MCP interfaces, geographic knowledge base (GKB) and reference Console. Image processing and inference run on the CPU, leaving the Radeon 8060S available for a local language model.

| Operation | Upstream | CPU |
|---|---|---|
| Raster processing | cuGeo and nvJPEG2000 | [Rasterio, GDAL, pyproj](geo/sentinel.py) and [NumPy](geo/kernels.py) |
| Patch embeddings | Clay v1.5 on GPU | [PyTorch FP32](geo/embed.py) using the upstream Clay encoder |
| Offline vector search | cuVS | [FAISS](geo/table.py) exact L2 search |
| Vessel detection | Remote GPU jobs | [Local worker](geo/maritime/jobs.py) with [CircleNet](geo/maritime/s1.py) or [AllenAI](geo/maritime/s2.py) |

Online retrieval uses [Milvus CPU FLAT](geo/publish.py). The upstream configuration [switches index types](docs/architecture.md#cuda-相关操作如何在-cpu-上运行) at 1,024 vectors.

## Quick start

Search five Sentinel-2 scenes covering the ports of Los Angeles and Long Beach. This example runs offline once the inputs are downloaded. It needs no database or web service.

Use a regular user account on Ubuntu 24.04 x86-64 with Python 3.12, Bash, Git, curl, flock and sha256sum. The first run downloads about 8.17 GB of imagery and model weights in addition to software dependencies.

```bash
git clone https://github.com/swooshzq1012/geonemo-amd-cpu.git
cd geonemo-amd-cpu
bash scripts/bootstrap.sh cpu
bash scripts/produce.sh --full
```

Clay encodes 910 patches, each 128 × 128 pixels. The script uses `r7296 c9472` from October 4, 2026 as the query and prints its 14 nearest neighbors, excluding the query itself. These were the top three matches on our test machine.

```text
1 2026-10-14 r7040 c9472 -0.0355845
2 2026-10-24 r7296 c9344 -0.0597222
3 2026-10-14 r7040 c9344 -0.0613763
```

Each row lists rank, date, row, column and score. Scores closer to zero indicate a closer match. The script saves the full results to `local/geo/artifacts/offline.json`.

## Services and integrations

- [Start GeoNeMo](docs/setup.md#2-启动-geonemo-服务) to import the vectors and query them over REST or MCP. Keep the services on loopback. The development profile disables REST authentication.
- [Run Maritime](docs/setup.md#3-运行-maritime-船舶检测) to download full scenes and detector weights, then export candidate locations and scores.
- Install [GeoNeMo Extensions & Apps](https://github.com/swooshzq1012/geonemo-extensions-apps) to call models from Pi Agent and inspect segmentation masks and vessel overlays in the task center.

## License

Original contributions use the [MIT License](LICENSE). The two inference files adapted from NVIDIA retain [Apache-2.0](LICENSES/Apache-2.0.txt). See [third-party sources](THIRD_PARTY.md) and [NOTICE](NOTICE).

[Troubleshooting](docs/setup.md#常见问题) · [Issues](https://github.com/swooshzq1012/geonemo-amd-cpu/issues) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)
