<h1 align="center">
  <img src="https://repository-images.githubusercontent.com/1518127213/182574f4-4f9b-4538-907c-72e18ca47c0d" alt="GeoNeMo AMD CPU" width="800">
</h1>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
  &nbsp; | &nbsp;
  <a href="#quick-start"><strong>Quick start</strong></a> ·
  <a href="#cpu-support">CPU support</a> ·
  <a href="#maritime-vessel-detection">Vessel detection</a> ·
  <a href="#services-and-integrations">Services</a>
</p>

Run [NVIDIA GeoNeMo](https://github.com/NVIDIA/GeoNeMo) on AMD CPUs. Search satellite imagery and detect vessels without CUDA or ROCm.

We reproduced both upstream examples on a Linux workstation with an AMD Ryzen AI Max+ 395. For Pi Agent and the visual task center, see [GeoNeMo Extensions & Apps](https://github.com/zane-su/geonemo-extensions-apps).

**Docs** &nbsp; [Installation](docs/setup.md) · [Architecture](docs/architecture.md) · [Test results](docs/validation.md)

## Finding similar patches

The query at the top left shows a vessel off Long Beach on October 4. We used Clay v1.5 to search 910 Sentinel-2 patches. The closest match came from October 14. FAISS and the GeoNeMo retrieval service returned the [same 14 patches in the same order](docs/validation.md#similar-patches-near-the-ports) as the upstream example.

![Clay retrieval report with the query at top left and 14 harbor patches ranked by similarity](docs/screenshots/clay-retrieval-en.png)

*Our local GKB report shows the acquisition date and location under each patch. Scores closer to zero indicate a closer match.*

## CPU support

The project retains GeoNeMo's REST and MCP interfaces, geographic knowledge base (GKB) and reference Console. Image processing and inference run on the CPU, leaving the Radeon 8060S available for a local language model.

| Step | GPU | CPU |
|---|---|---|
| Raster I/O | [cuGeo](docs/architecture.md#cpu-implementations-of-cuda-operations) | [Rasterio, GDAL, pyproj](geo/sentinel.py) and [NumPy](geo/kernels.py) |
| Encoding | Clay v1.5 on GPU | [PyTorch FP32](geo/embed.py) using the upstream Clay encoder |
| Search | cuVS | [FAISS](geo/table.py) exact L2 search |
| Vessels | Remote jobs | [Local worker](geo/maritime/jobs.py) with [CircleNet](geo/maritime/s1.py) or [AllenAI](geo/maritime/s2.py) |

GDAL decodes JPEG 2000 imagery in place of nvJPEG2000. Offline search uses FAISS `IndexFlatL2`. Online retrieval uses [Milvus CPU FLAT](geo/publish.py). The upstream configuration [switches index types](docs/architecture.md#cpu-implementations-of-cuda-operations) at 1,024 vectors.

## Quick start

For Pi Agent and the task center, pair this CPU release (`v0.1.0`) with [GeoNeMo Extensions & Apps v0.1.0](https://github.com/zane-su/geonemo-extensions-apps/tree/v0.1.0). Both use [NVIDIA GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81).

Search five Sentinel-2 scenes covering the ports of Los Angeles and Long Beach. This example runs offline once the inputs are downloaded. It needs no database or web service.

Use a regular user account on Ubuntu 24.04 x86-64 with Python 3.12, Bash, Git, curl, flock and sha256sum. The first run downloads about 8.17 GB of imagery and model weights in addition to software dependencies.

```bash
git clone --branch v0.1.0 https://github.com/zane-su/geonemo-amd-cpu.git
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

Each row lists rank, date, row, column and score. The script saves the full results to `local/geo/artifacts/offline.json`.

## Maritime vessel detection

Maritime locates vessel candidates in Sentinel-1 radar and Sentinel-2 optical imagery. On the October 24 Sentinel-2 scene, the [offline run and the MCP job](docs/validation.md#maritime-vessel-detection) each returned **304 candidates**. Of those, [93 fell inside the Los Angeles and Long Beach port area](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/validation.md#4-maritime-and-three-reference-cases).

![Maritime review showing 93 port candidates on the left and a close-up of candidate 000162 on the right](docs/screenshots/maritime-port.png)

*The yellow circle marks candidate 000162, shown at right. It falls within the footprint of the October 4 query patch. The screenshot comes from the [Maritime review page](https://github.com/zane-su/geonemo-extensions-apps/blob/v0.1.0/geoext/maritime/review.html) in the extensions project.*

## Services and integrations

- [Start GeoNeMo](docs/setup.md#2-start-geonemo-services) to import the vectors and query them over REST or MCP. Keep the services on loopback. The development profile disables REST authentication.
- [Run Maritime](docs/setup.md#3-run-maritime-vessel-detection) to download full scenes and detector weights, then export candidate locations and scores.
- Install [GeoNeMo Extensions & Apps](https://github.com/zane-su/geonemo-extensions-apps) to call models from Pi Agent and inspect segmentation masks and vessel overlays in the task center.

## License

Contains modified Copernicus Sentinel data (2026).

Original contributions use the [MIT License](LICENSE). The two inference files adapted from NVIDIA retain [Apache-2.0](LICENSES/Apache-2.0.txt). See [third-party sources](THIRD_PARTY.md) and [NOTICE](NOTICE).

[Troubleshooting](docs/setup.md#troubleshooting) · [Issues](https://github.com/zane-su/geonemo-amd-cpu/issues) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)
